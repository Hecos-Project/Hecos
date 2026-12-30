"""
hecos/core/processing/md_book_pdf.py
Reusable Markdown (single file or multi-chapter folder) -> A4 Book PDF generator.
Uses Python-Markdown + offline vendored Mermaid.js (vector SVGs) + headless Playwright Chromium.
"""

from __future__ import annotations

import datetime
import html as html_lib
import os
import re
import tempfile
from typing import Optional

from . import md_book_pdf_theme as _theme

_MD_EXTS = {".md", ".markdown", ".mdx"}
_MERMAID_EXTS = {".mmd", ".mermaid"}
_TEXT_EXTS = {".txt"}
_SUPPORTED_EXTS = _MD_EXTS | _MERMAID_EXTS | _TEXT_EXTS

_MERMAID_FENCE_RE = re.compile(
    r"(^|\n)([`~]{3,})[ \t]*mermaid[^\n]*\n(.*?)\n\2[ \t]*(?=\n|$)",
    re.DOTALL | re.IGNORECASE,
)

_CALLOUT_TYPES = {
    "NOTE": "Nota",
    "TIP": "Suggerimento",
    "IMPORTANT": "Importante",
    "WARNING": "Attenzione",
    "CAUTION": "Cautela",
}


def _natural_sort_key(name: str):
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", name)]


def _slugify(text: str) -> str:
    s = re.sub(r"[^\w\s-]", "", text.lower(), flags=re.UNICODE).strip()
    return re.sub(r"[-\s]+", "-", s) or "section"


def _read_text(path: str) -> str:
    with open(path, "rb") as f:
        raw = f.read()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig", errors="replace")
    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _extract_heading_title(md_text: str, fallback: str) -> str:
    for line in md_text.splitlines():
        m = re.match(r"^\s*#\s+(.+?)\s*$", line)
        if m:
            clean = re.sub(r"[`*_]", "", m.group(1)).strip()
            if clean:
                return clean
    return fallback


def _extract_cover_metadata(md_text: str, fallback_title: str) -> dict:
    """Parse cover title, italic subtitle, tagline, and '> **Key:** Value' metadata block."""
    title = fallback_title
    subtitle = ""
    tagline = ""
    meta_rows: list[tuple[str, str]] = []

    lines = md_text.splitlines()
    for line in lines[:40]:
        s = line.strip()
        if not s:
            continue
        if s.startswith("# ") and title == fallback_title:
            title = re.sub(r"[`*_]", "", s[2:]).strip()
            continue
        if s.startswith("## ") and not subtitle:
            subtitle = re.sub(r"^\*+|\*+$", "", s[3:].strip()).strip()
            continue
        if s.startswith("### ") and not tagline:
            tagline = re.sub(r"[`*_]", "", s[4:]).strip()
            continue
        m_meta = re.match(r"^>\s*\*\*([^:*]+):\*\*\s*(.+?)\s*$", s)
        if m_meta:
            k = m_meta.group(1).strip()
            v = re.sub(r"`", "", m_meta.group(2).strip())
            meta_rows.append((k, v))

    if not meta_rows:
        meta_rows.append(("Data", datetime.date.today().strftime("%d/%m/%Y")))

    return {
        "title": title,
        "subtitle": subtitle,
        "tagline": tagline,
        "meta_rows": meta_rows,
    }


def _chapter_label_from_filename(filename: str, index: int) -> str:
    stem = os.path.splitext(filename)[0]
    if re.match(r"^00[_\-\s]", stem):
        return "Prefazione"
    m_num = re.match(r"^(\d+)[_\-\s]", stem)
    if m_num:
        return f"Cap. {m_num.group(1)}"
    m_app = re.match(r"^APPENDICE[_\-\s]?([A-Z0-9]+)", stem, re.IGNORECASE)
    if m_app:
        return f"App. {m_app.group(1).upper()}"
    return f"Sez. {index:02d}"


def _convert_github_callouts(html_str: str) -> str:
    """Turn Markdown blockquotes starting with [!NOTE|TIP|IMPORTANT|WARNING|CAUTION] into callouts."""
    pattern = re.compile(
        r"<blockquote>\s*<p>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*(?:<br\s*/?>|\n|\s)*(.*?)</p>(.*?)</blockquote>",
        re.DOTALL | re.IGNORECASE,
    )

    def _repl(match: re.Match) -> str:
        kind = match.group(1).upper()
        first_p = (match.group(2) or "").strip()
        rest = (match.group(3) or "").strip()
        label = _CALLOUT_TYPES.get(kind, kind.title())
        body = (f"<p>{first_p}</p>" if first_p else "") + rest
        return (
            f'<div class="book-callout {kind.lower()}">'
            f'<div class="book-callout-title">{html_lib.escape(label)}</div>'
            f'{body}'
            f'</div>'
        )

    return pattern.sub(_repl, html_str)


def _rewrite_internal_chapter_links(html_str: str, file_to_anchor: dict[str, str]) -> str:
    """Convert relative links pointing to included chapters into internal PDF anchor jumps."""
    if not file_to_anchor:
        return html_str

    def _repl(match: re.Match) -> str:
        prefix, raw_href, suffix = match.group(1), match.group(2), match.group(3)
        if re.match(r"^(?:https?:|mailto:|tel:|#|file:)", raw_href, re.IGNORECASE):
            return match.group(0)
        base = os.path.basename(raw_href.split("#", 1)[0].split("?", 1)[0]).lower()
        anchor = file_to_anchor.get(base)
        if anchor:
            return f'{prefix}#{anchor}{suffix}'
        return match.group(0)

    return re.sub(r'(<a\b[^>]*\bhref=")([^"]+)(")', _repl, html_str)


def _markdown_to_book_html(md_text: str, file_to_anchor: dict[str, str]) -> tuple[str, int]:
    """Convert Markdown text to HTML while keeping Mermaid fenced blocks unescaped as vector placeholders."""
    import markdown as md_lib

    placeholders: dict[str, str] = {}
    mermaid_count = 0

    def _stash_mermaid(match: re.Match) -> str:
        nonlocal mermaid_count
        mermaid_count += 1
        token = f"HECOS_MERMAID_SLOT_{mermaid_count}_TOKEN"
        diagram_src = (match.group(3) or "").strip()
        placeholders[token] = f'<div class="mermaid-card"><div class="mermaid">{html_lib.escape(diagram_src)}</div></div>'
        return f"{match.group(1)}\n\n{token}\n\n"

    prepared = _MERMAID_FENCE_RE.sub(_stash_mermaid, md_text)
    # Ensure tight lists right after a paragraph parse as real HTML lists without turning consecutive list items loose
    lines_prep = prepared.splitlines()
    out_lines: list[str] = []
    in_fence = False
    for i, ln in enumerate(lines_prep):
        if re.match(r"^\s*([`~]{3,})", ln):
            in_fence = not in_fence
            out_lines.append(ln)
            continue
        if (
            not in_fence
            and i > 0
            and re.match(r"^\s*(?:\d+\.\s+|[-*]\s+)", ln)
            and out_lines
            and out_lines[-1].strip() != ""
            and not re.match(r"^\s*(?:\d+\.\s+|[-*]\s+|>\s*|#)", out_lines[-1])
        ):
            out_lines.append("")
        out_lines.append(ln)
    prepared = "\n".join(out_lines)

    rendered = md_lib.markdown(
        prepared,
        extensions=["tables", "fenced_code", "sane_lists", "attr_list", "toc"],
        output_format="html5",
    )

    for token, card_html in placeholders.items():
        rendered = rendered.replace(f"<p>{token}</p>", card_html).replace(token, card_html)

    rendered = _convert_github_callouts(rendered)
    rendered = _rewrite_internal_chapter_links(rendered, file_to_anchor)
    return rendered, mermaid_count


def _collect_source_files(source_path: str) -> tuple[list[str], bool]:
    """Return (ordered_files, is_folder_book)."""
    abs_src = os.path.abspath(source_path)
    if os.path.isfile(abs_src):
        return [abs_src], False

    if not os.path.isdir(abs_src):
        raise FileNotFoundError(f"Source path not found: {source_path}")

    entries = sorted(os.listdir(abs_src), key=_natural_sort_key)
    md_files = []
    other_files = []
    for name in entries:
        if name.startswith(".") or name.endswith(".tmp"):
            continue
        full = os.path.join(abs_src, name)
        if not os.path.isfile(full):
            continue
        ext = os.path.splitext(name)[1].lower()
        if ext in _MD_EXTS:
            md_files.append(full)
        elif ext in _MERMAID_EXTS or ext in _TEXT_EXTS:
            other_files.append(full)

    chosen = md_files if md_files else other_files
    if not chosen:
        raise ValueError(f"No Markdown or readable text files found in folder: {source_path}")
    return chosen, True


def _default_output_path(source_path: str, is_folder: bool) -> str:
    abs_src = os.path.abspath(source_path)
    if is_folder:
        folder_name = os.path.basename(abs_src.rstrip("\\/")) or "Hecos_Book"
        return os.path.join(abs_src, f"{folder_name}.pdf")
    stem = os.path.splitext(os.path.basename(abs_src))[0]
    return os.path.join(os.path.dirname(abs_src), f"{stem}.pdf")


def _render_html_to_pdf_playwright(
    full_html: str,
    output_pdf_path: str,
) -> tuple[int, list[str]]:
    """Render standalone HTML (with offline Mermaid SVGs) to an A4 PDF via headless Chromium."""
    from playwright.sync_api import sync_playwright

    os.makedirs(os.path.dirname(os.path.abspath(output_pdf_path)), exist_ok=True)
    temp_html = None
    mermaid_count = 0
    mermaid_errors: list[str] = []

    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".html", mode="w", encoding="utf-8") as tmp:
            tmp.write(full_html)
            temp_html = tmp.name

        file_url = "file:///" + os.path.abspath(temp_html).replace("\\", "/")

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1240, "height": 1754}, device_scale_factor=2)
            page = context.new_page()
            try:
                page.goto(file_url, wait_until="load", timeout=60000)
                page.wait_for_function("() => window.__HECOS_MERMAID_DONE__ === true", timeout=60000)
                mermaid_count = int(page.evaluate("() => window.__HECOS_MERMAID_COUNT__ || 0"))
                mermaid_errors = list(page.evaluate("() => window.__HECOS_MERMAID_ERRORS__ || []"))
                page.wait_for_timeout(180)
                page.pdf(
                    path=output_pdf_path,
                    format="A4",
                    print_background=True,
                    prefer_css_page_size=True,
                )
            finally:
                page.close()
                context.close()
                browser.close()
    finally:
        if temp_html and os.path.exists(temp_html):
            try:
                os.remove(temp_html)
            except Exception:
                pass

    return mermaid_count, mermaid_errors


def _count_pdf_pages(pdf_path: str) -> int:
    try:
        import fitz
        with fitz.open(pdf_path) as doc:
            return len(doc)
    except Exception:
        try:
            from pypdf import PdfReader
            return len(PdfReader(pdf_path).pages)
        except Exception:
            return 0


def export_markdown_book_pdf(
    source_path: str,
    output_path: Optional[str] = None,
    title: Optional[str] = None,
    subtitle: Optional[str] = None,
    include_cover: bool = True,
    include_toc: Optional[bool] = None,
) -> dict:
    """
    Generate an editorial A4 PDF book from a single Markdown/text file or a folder of chapters.
    Returns metadata dict with ok, pdf_path, pages, chapters, mermaid_diagrams, mermaid_errors, size_bytes.
    """
    files, is_folder = _collect_source_files(source_path)
    out_pdf = os.path.abspath(output_path or _default_output_path(source_path, is_folder))

    if include_toc is None:
        include_toc = is_folder and len(files) > 1

    # Read files & build chapter descriptors
    raw_items: list[dict] = []
    file_to_anchor: dict[str, str] = {}
    for idx, fp in enumerate(files, start=1):
        fname = os.path.basename(fp)
        ext = os.path.splitext(fname)[1].lower()
        text = _read_text(fp)
        if ext in _MERMAID_EXTS:
            text = f"# {os.path.splitext(fname)[0]}\n\n```mermaid\n{text.strip()}\n```\n"
        elif ext in _TEXT_EXTS:
            escaped = text.replace("```", "'''")
            text = f"# {os.path.splitext(fname)[0]}\n\n```text\n{escaped}\n```\n"

        fallback_title = os.path.splitext(fname)[0].replace("_", " ").strip()
        ch_title = _extract_heading_title(text, fallback_title)
        anchor = f"chapter-{idx:02d}-{_slugify(ch_title)[:48]}"
        file_to_anchor[fname.lower()] = anchor
        raw_items.append({
            "path": fp,
            "filename": fname,
            "label": _chapter_label_from_filename(fname, idx),
            "title": ch_title,
            "anchor": anchor,
            "text": text,
        })

    # Cover metadata from first chapter
    fallback_book_title = (
        os.path.basename(os.path.abspath(source_path).rstrip("\\/")).replace("_", " ")
        if is_folder
        else raw_items[0]["title"]
    )
    cover_meta = _extract_cover_metadata(raw_items[0]["text"], fallback_book_title)
    final_title = (title or "").strip() or cover_meta["title"]
    final_subtitle = (subtitle or "").strip() or cover_meta["subtitle"]
    footer_left = f"{final_title} · {final_subtitle}" if final_subtitle else final_title

    parts: list[str] = []
    if include_cover:
        badge = "Hecos Book" if is_folder else "Hecos Document"
        kicker = "Hecos Documentation & Manual" if is_folder else "Hecos Document Reader Export"
        parts.append(_theme.build_cover_html(
            title=final_title,
            subtitle=final_subtitle,
            tagline=cover_meta["tagline"],
            metadata_rows=cover_meta["meta_rows"],
            badge_text=badge,
            kicker=kicker,
        ))

    if include_toc:
        parts.append(_theme.build_toc_html(raw_items))

    total_mermaid = 0
    for idx, ch in enumerate(raw_items):
        ch_html, mm_cnt = _markdown_to_book_html(ch["text"], file_to_anchor)
        total_mermaid += mm_cnt
        cls = "book-chapter book-content"
        if idx > 0:
            cls += " page-break"
        kicker_html = f'<div class="chapter-kicker">{html_lib.escape(ch["label"])}</div>' if is_folder else ""
        parts.append(f'<section id="{html_lib.escape(ch["anchor"])}" class="{cls}">{kicker_html}{ch_html}</section>')

    mermaid_js = _theme.find_local_mermaid_js(source_path)
    full_html = _theme.build_full_html_document(
        title=final_title,
        subtitle=final_subtitle,
        footer_left=footer_left,
        body_html="\n".join(parts),
        mermaid_js_path=mermaid_js,
    )

    rendered_mm, mermaid_errors = _render_html_to_pdf_playwright(full_html, out_pdf)
    pages = _count_pdf_pages(out_pdf)
    size_bytes = os.path.getsize(out_pdf) if os.path.isfile(out_pdf) else 0

    return {
        "ok": os.path.isfile(out_pdf) and size_bytes > 0,
        "pdf_path": out_pdf.replace("\\", "/"),
        "filename": os.path.basename(out_pdf),
        "title": final_title,
        "subtitle": final_subtitle,
        "pages": pages,
        "chapters": len(raw_items),
        "mermaid_diagrams": rendered_mm or total_mermaid,
        "mermaid_errors": mermaid_errors,
        "size_bytes": size_bytes,
        "mermaid_offline": bool(mermaid_js),
    }


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Export a Markdown file or folder as an A4 Book PDF.")
    parser.add_argument("source", help="Path to a Markdown file or folder of Markdown chapters.")
    parser.add_argument("-o", "--output", help="Output PDF path.", default=None)
    parser.add_argument("--title", help="Override book title.", default=None)
    parser.add_argument("--subtitle", help="Override book subtitle.", default=None)
    parser.add_argument("--no-cover", action="store_true", help="Omit dedicated cover page.")
    parser.add_argument("--no-toc", action="store_true", help="Omit Table of Contents page.")
    args = parser.parse_args()

    res = export_markdown_book_pdf(
        args.source,
        output_path=args.output,
        title=args.title,
        subtitle=args.subtitle,
        include_cover=not args.no_cover,
        include_toc=False if args.no_toc else None,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
