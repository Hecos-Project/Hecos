"""
hecos/core/processing/md_book_pdf_theme.py
Editorial light-theme HTML/CSS template, cover page, TOC, and offline Mermaid bootstrap
for the Hecos Markdown Book -> PDF generator.
"""

from __future__ import annotations

import html as html_lib
import os
from typing import Optional

_MERMAID_VENDOR_REL = os.path.join("hecos", "assets", "vendor", "mermaid", "mermaid.min.js")


def find_local_mermaid_js(start_dir: Optional[str] = None) -> Optional[str]:
    """Locate Hecos's vendored Mermaid.js for 100% offline vector SVG rendering."""
    candidates = []
    if start_dir:
        cur = os.path.abspath(start_dir)
        for _ in range(6):
            candidates.append(os.path.join(cur, _MERMAID_VENDOR_REL))
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent

    here = os.path.dirname(os.path.abspath(__file__))
    repo_root = os.path.abspath(os.path.join(here, "..", "..", ".."))
    candidates.append(os.path.join(repo_root, _MERMAID_VENDOR_REL))
    candidates.append(os.path.join(r"C:\Hecos", _MERMAID_VENDOR_REL))

    for cand in candidates:
        if os.path.isfile(cand):
            return os.path.abspath(cand)
    return None


def _file_url(path: str) -> str:
    return "file:///" + os.path.abspath(path).replace("\\", "/")


def build_book_css(running_title: str, running_footer_left: str) -> str:
    """Return print-ready A4 editorial book stylesheet."""
    safe_title = running_title.replace("\\", "\\\\").replace('"', '\\"')
    safe_footer = running_footer_left.replace("\\", "\\\\").replace('"', '\\"')
    return f"""
@page {{
    size: A4;
    margin: 20mm 16mm 19mm 16mm;
    @top-left {{
        content: "{safe_title}";
        font-family: 'Segoe UI', 'Inter', system-ui, sans-serif;
        font-size: 7.5pt;
        font-weight: 600;
        letter-spacing: 0.04em;
        text-transform: uppercase;
        color: #64748b;
        border-bottom: 0.5pt solid #e2e8f0;
        padding-bottom: 3mm;
        margin-bottom: 3mm;
        width: 100%;
    }}
    @bottom-left {{
        content: "{safe_footer}";
        font-family: 'Segoe UI', 'Inter', system-ui, sans-serif;
        font-size: 7.5pt;
        color: #94a3b8;
        border-top: 0.5pt solid #e2e8f0;
        padding-top: 2.5mm;
    }}
    @bottom-right {{
        content: "Page " counter(page) " / " counter(pages);
        font-family: 'Segoe UI', 'Inter', system-ui, sans-serif;
        font-size: 7.5pt;
        font-weight: 600;
        color: #475569;
        border-top: 0.5pt solid #e2e8f0;
        padding-top: 2.5mm;
    }}
}}

@page :first {{
    margin: 0;
    @top-left {{ content: none; border: none; }}
    @bottom-left {{ content: none; border: none; }}
    @bottom-right {{ content: none; border: none; }}
}}

* {{
    box-sizing: border-box;
}}

html, body {{
    margin: 0;
    padding: 0;
    background: #ffffff;
    color: #1e293b;
    font-family: 'Segoe UI', 'Inter', -apple-system, BlinkMacSystemFont, Roboto, sans-serif;
    font-size: 9.8pt;
    line-height: 1.58;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
}}

/* ── Dedicated Cover Page ───────────────────────────────────────────────── */
.book-cover {{
    width: 210mm;
    height: 297mm;
    padding: 28mm 22mm 24mm 22mm;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    background:
        radial-gradient(circle at 88% 12%, rgba(99, 102, 241, 0.12) 0%, rgba(255, 255, 255, 0) 42%),
        radial-gradient(circle at 12% 90%, rgba(14, 165, 233, 0.10) 0%, rgba(255, 255, 255, 0) 45%),
        linear-gradient(165deg, #0f172a 0%, #17203a 55%, #1e1b4b 100%);
    color: #f8fafc;
    page-break-after: always;
    break-after: page;
    position: relative;
    overflow: hidden;
}}

.cover-accent-bar {{
    width: 58mm;
    height: 2.2mm;
    border-radius: 2mm;
    background: linear-gradient(90deg, #6366f1 0%, #38bdf8 100%);
    margin-bottom: 10mm;
}}

.cover-kicker {{
    font-size: 9pt;
    font-weight: 700;
    letter-spacing: 0.18em;
    text-transform: uppercase;
    color: #93c5fd;
    margin-bottom: 8mm;
}}

.cover-title {{
    font-size: 32pt;
    line-height: 1.12;
    font-weight: 800;
    letter-spacing: -0.025em;
    margin: 0 0 6mm 0;
    color: #ffffff;
}}

.cover-subtitle {{
    font-size: 16pt;
    font-weight: 400;
    font-style: italic;
    color: #c7d2fe;
    margin: 0 0 5mm 0;
}}

.cover-tagline {{
    font-size: 11.2pt;
    line-height: 1.5;
    color: #cbd5e1;
    max-width: 145mm;
    margin: 0;
}}

.cover-bottom {{
    border-top: 0.8pt solid rgba(148, 163, 184, 0.35);
    padding-top: 7mm;
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    gap: 12mm;
}}

.cover-meta {{
    display: flex;
    flex-direction: column;
    gap: 2.2mm;
    font-size: 9pt;
    color: #e2e8f0;
}}

.cover-meta-row strong {{
    color: #93c5fd;
    font-weight: 600;
    margin-right: 4px;
}}

.cover-badge {{
    font-size: 8.5pt;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #e0e7ff;
    border: 0.8pt solid rgba(165, 180, 252, 0.45);
    background: rgba(99, 102, 241, 0.22);
    padding: 2.5mm 4.5mm;
    border-radius: 3mm;
    white-space: nowrap;
}}

/* ── Table of Contents ──────────────────────────────────────────────────── */
.book-toc {{
    page-break-after: always;
    break-after: page;
    padding-top: 4mm;
}}

.book-toc-title {{
    font-size: 20pt;
    font-weight: 800;
    color: #0f172a;
    margin: 0 0 2mm 0;
    letter-spacing: -0.02em;
}}

.book-toc-sub {{
    font-size: 9.5pt;
    color: #64748b;
    margin: 0 0 7mm 0;
    padding-bottom: 4mm;
    border-bottom: 1.5pt solid #4f46e5;
}}

.book-toc-list {{
    list-style: none;
    margin: 0;
    padding: 0;
}}

.book-toc-item {{
    display: flex;
    align-items: baseline;
    gap: 10px;
    padding: 3.1mm 2mm;
    border-bottom: 0.6pt dashed #cbd5e1;
}}

.book-toc-item:last-child {{
    border-bottom: none;
}}

.book-toc-num {{
    flex-shrink: 0;
    min-width: 14mm;
    font-size: 8.2pt;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: #4f46e5;
}}

.book-toc-link {{
    color: #0f172a;
    text-decoration: none;
    font-weight: 600;
    font-size: 10.2pt;
}}

.book-toc-file {{
    margin-left: auto;
    font-family: 'Cascadia Code', 'JetBrains Mono', Consolas, monospace;
    font-size: 7.4pt;
    color: #94a3b8;
    white-space: nowrap;
}}

/* ── Chapters & Typography ──────────────────────────────────────────────── */
.book-chapter {{
    margin: 0;
}}

.book-chapter.page-break {{
    page-break-before: always;
    break-before: page;
}}

.chapter-kicker {{
    display: inline-block;
    font-size: 7.8pt;
    font-weight: 700;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: #4f46e5;
    background: #eef2ff;
    border: 0.6pt solid #c7d2fe;
    border-radius: 3px;
    padding: 1mm 2.8mm;
    margin-bottom: 3mm;
}}

.book-content h1 {{
    font-size: 20pt;
    font-weight: 800;
    line-height: 1.2;
    letter-spacing: -0.02em;
    color: #0f172a;
    margin: 0 0 4.5mm 0;
    padding-bottom: 2.5mm;
    border-bottom: 1.6pt solid #4f46e5;
    break-after: avoid;
    page-break-after: avoid;
}}

.book-content h2 {{
    font-size: 13.6pt;
    font-weight: 700;
    line-height: 1.28;
    color: #1e293b;
    margin: 7mm 0 2.8mm 0;
    padding-bottom: 1.2mm;
    border-bottom: 0.6pt solid #e2e8f0;
    break-after: avoid;
    page-break-after: avoid;
}}

.book-content h3 {{
    font-size: 11.2pt;
    font-weight: 700;
    color: #334155;
    margin: 5mm 0 2mm 0;
    break-after: avoid;
    page-break-after: avoid;
}}

.book-content h4 {{
    font-size: 10pt;
    font-weight: 700;
    color: #475569;
    margin: 4mm 0 1.5mm 0;
    break-after: avoid;
    page-break-after: avoid;
}}

.book-content p {{
    margin: 0 0 2.8mm 0;
    orphans: 3;
    widows: 3;
}}

.book-content a {{
    color: #4338ca;
    text-decoration: none;
    border-bottom: 0.4pt solid rgba(67, 56, 202, 0.35);
}}

.book-content ul, .book-content ol {{
    margin: 0 0 3.2mm 0;
    padding-left: 6mm;
}}

.book-content li {{
    margin-bottom: 1.1mm;
}}

.book-content hr {{
    border: none;
    border-top: 0.75pt solid #cbd5e1;
    margin: 5mm 0;
}}

.book-content strong {{
    color: #0f172a;
}}

/* ── Inline Code & Code Blocks ──────────────────────────────────────────── */
.book-content code {{
    font-family: 'Cascadia Code', 'JetBrains Mono', 'Fira Code', Consolas, monospace;
    font-size: 8.1pt;
    background: #f1f5f9;
    color: #0f172a;
    border: 0.5pt solid #e2e8f0;
    border-radius: 3px;
    padding: 0.3mm 1.2mm;
    overflow-wrap: break-word;
    word-break: normal;
}}

.book-content pre {{
    background: #f8fafc;
    color: #0f172a;
    border: 0.75pt solid #cbd5e1;
    border-left: 2.5pt solid #4f46e5;
    border-radius: 4px;
    padding: 3.2mm 3.8mm;
    margin: 3mm 0 4mm 0;
    overflow: hidden;
    break-inside: avoid;
    page-break-inside: avoid;
}}

.book-content pre code {{
    background: transparent;
    border: none;
    padding: 0;
    font-size: 7.7pt;
    line-height: 1.48;
    white-space: pre-wrap;
    word-break: break-word;
    display: block;
}}

/* ── Tables ─────────────────────────────────────────────────────────────── */
.book-content table {{
    width: 100%;
    border-collapse: collapse;
    margin: 3.5mm 0 4.5mm 0;
    font-size: 8.4pt;
    line-height: 1.42;
    table-layout: auto;
}}

.book-content thead {{
    display: table-header-group;
}}

.book-content tr {{
    break-inside: avoid;
    page-break-inside: avoid;
}}

.book-content th {{
    background: #1e293b;
    color: #f8fafc;
    font-weight: 700;
    text-align: left;
    padding: 2.2mm 2.6mm;
    border: 0.5pt solid #1e293b;
    font-size: 8pt;
    letter-spacing: 0.02em;
}}

.book-content td {{
    padding: 2mm 2.6mm;
    border: 0.5pt solid #cbd5e1;
    vertical-align: top;
    overflow-wrap: break-word;
    word-break: normal;
}}

.book-content tbody tr:nth-child(even) td {{
    background: #f8fafc;
}}

/* ── Blockquotes & GitHub-Style Callouts ────────────────────────────────── */
.book-content blockquote {{
    margin: 3.2mm 0 4mm 0;
    padding: 2.8mm 4mm;
    background: #f8fafc;
    border-left: 2.8pt solid #64748b;
    border-radius: 0 4px 4px 0;
    color: #334155;
    font-size: 9.2pt;
    break-inside: avoid;
    page-break-inside: avoid;
}}

.book-content blockquote p:last-child {{
    margin-bottom: 0;
}}

.book-callout {{
    margin: 3.5mm 0 4.2mm 0;
    padding: 3mm 4mm;
    border-radius: 5px;
    border: 0.7pt solid #cbd5e1;
    border-left-width: 3pt;
    break-inside: avoid;
    page-break-inside: avoid;
    font-size: 9.1pt;
}}

.book-callout-title {{
    font-weight: 700;
    font-size: 8.1pt;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    margin-bottom: 1.4mm;
}}

.book-callout.note {{ background: #eff6ff; border-color: #bfdbfe; border-left-color: #2563eb; }}
.book-callout.note .book-callout-title {{ color: #1d4ed8; }}
.book-callout.tip {{ background: #ecfdf5; border-color: #a7f3d0; border-left-color: #059669; }}
.book-callout.tip .book-callout-title {{ color: #047857; }}
.book-callout.important {{ background: #eef2ff; border-color: #c7d2fe; border-left-color: #4f46e5; }}
.book-callout.important .book-callout-title {{ color: #4338ca; }}
.book-callout.warning {{ background: #fffbeb; border-color: #fde68a; border-left-color: #d97706; }}
.book-callout.warning .book-callout-title {{ color: #b45309; }}
.book-callout.caution {{ background: #fef2f2; border-color: #fecaca; border-left-color: #dc2626; }}
.book-callout.caution .book-callout-title {{ color: #b91c1c; }}

/* ── Mermaid Vector Diagrams ────────────────────────────────────────────── */
.mermaid-card {{
    margin: 4mm 0 5mm 0;
    padding: 3.5mm;
    background: #ffffff;
    border: 0.75pt solid #cbd5e1;
    border-radius: 6px;
    text-align: center;
    break-inside: avoid;
    page-break-inside: avoid;
    overflow: hidden;
}}

.mermaid-card .mermaid {{
    display: flex;
    justify-content: center;
    align-items: center;
    margin: 0 auto;
    max-width: 100%;
}}

.mermaid-card .mermaid svg {{
    max-width: 100% !important;
    width: auto !important;
    height: auto !important;
    max-height: 215mm;
    display: block;
    margin: 0 auto;
}}

.mermaid-error {{
    font-family: Consolas, monospace;
    font-size: 7.5pt;
    color: #b91c1c;
    background: #fef2f2;
    border: 0.6pt solid #fecaca;
    padding: 2mm;
    border-radius: 4px;
    text-align: left;
    white-space: pre-wrap;
}}
"""


def build_cover_html(
    title: str,
    subtitle: str,
    tagline: str,
    metadata_rows: list[tuple[str, str]],
    badge_text: str = "Hecos Book Edition",
    kicker: str = "Hecos Documentation & Manual",
) -> str:
    """Build dedicated cover page HTML."""
    meta_html = "\n".join(
        f'<div class="cover-meta-row"><strong>{html_lib.escape(k)}:</strong> {html_lib.escape(v)}</div>'
        for k, v in metadata_rows
        if k and v
    )
    sub_html = f'<div class="cover-subtitle">{html_lib.escape(subtitle)}</div>' if subtitle else ""
    tag_html = f'<p class="cover-tagline">{html_lib.escape(tagline)}</p>' if tagline else ""
    return f"""
<section class="book-cover">
  <div>
    <div class="cover-accent-bar"></div>
    <div class="cover-kicker">{html_lib.escape(kicker)}</div>
    <h1 class="cover-title">{html_lib.escape(title)}</h1>
    {sub_html}
    {tag_html}
  </div>
  <div class="cover-bottom">
    <div class="cover-meta">{meta_html}</div>
    <div class="cover-badge">{html_lib.escape(badge_text)}</div>
  </div>
</section>
"""


def build_toc_html(chapters: list[dict]) -> str:
    """Build a crisp Table of Contents page for multi-chapter books."""
    items = []
    for ch in chapters:
        items.append(
            f'<li class="book-toc-item">'
            f'<span class="book-toc-num">{html_lib.escape(ch["label"])}</span>'
            f'<a class="book-toc-link" href="#{html_lib.escape(ch["anchor"])}">{html_lib.escape(ch["title"])}</a>'
            f'<span class="book-toc-file">{html_lib.escape(ch["filename"])}</span>'
            f'</li>'
        )
    return f"""
<section class="book-toc">
  <h2 class="book-toc-title">Indice</h2>
  <p class="book-toc-sub">{len(chapters)} sezioni incluse in questo volume</p>
  <ul class="book-toc-list">
    {''.join(items)}
  </ul>
</section>
"""


def build_full_html_document(
    title: str,
    subtitle: str,
    footer_left: str,
    body_html: str,
    mermaid_js_path: Optional[str] = None,
) -> str:
    """Wrap rendered book HTML inside a complete standalone printable document."""
    css = build_book_css(title, footer_left)
    mermaid_script = ""
    if mermaid_js_path and os.path.isfile(mermaid_js_path):
        mermaid_url = _file_url(mermaid_js_path)
        mermaid_script = f"""
<script src="{html_lib.escape(mermaid_url)}"></script>
<script>
window.__HECOS_MERMAID_DONE__ = false;
window.__HECOS_MERMAID_ERRORS__ = [];
window.__HECOS_MERMAID_COUNT__ = 0;

(async () => {{
  const blocks = Array.from(document.querySelectorAll('.mermaid'));
  window.__HECOS_MERMAID_COUNT__ = blocks.length;
  if (!blocks.length || typeof window.mermaid === 'undefined') {{
    window.__HECOS_MERMAID_DONE__ = true;
    return;
  }}
  try {{
    window.mermaid.initialize({{
      startOnLoad: false,
      theme: 'default',
      securityLevel: 'loose',
      fontFamily: "'Segoe UI', 'Inter', system-ui, sans-serif",
      flowchart: {{ htmlLabels: true, curve: 'basis', useMaxWidth: true }},
      sequence: {{ useMaxWidth: true }},
      state: {{ useMaxWidth: true }},
      er: {{ useMaxWidth: true }},
      gantt: {{ useMaxWidth: true }}
    }});
    for (let i = 0; i < blocks.length; i++) {{
      const el = blocks[i];
      const src = (el.textContent || '').trim();
      if (!src) continue;
      try {{
        const {{ svg }} = await window.mermaid.render('hecos-book-mm-' + i, src);
        el.innerHTML = svg;
      }} catch (err) {{
        const msg = String(err && (err.message || err.str) || err);
        window.__HECOS_MERMAID_ERRORS__.push('Diagram #' + (i + 1) + ': ' + msg);
        el.innerHTML = '<div class="mermaid-error">Mermaid render error: ' + msg.replace(/</g, '&lt;') + '</div>';
      }}
    }}
  }} catch (outerErr) {{
    window.__HECOS_MERMAID_ERRORS__.push(String(outerErr));
  }} finally {{
    window.__HECOS_MERMAID_DONE__ = true;
  }}
}})();
</script>
"""
    else:
        mermaid_script = "<script>window.__HECOS_MERMAID_DONE__ = true; window.__HECOS_MERMAID_ERRORS__ = []; window.__HECOS_MERMAID_COUNT__ = 0;</script>"

    full_title = f"{title} — {subtitle}" if subtitle else title
    return f"""<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="UTF-8">
<title>{html_lib.escape(full_title)}</title>
<style>{css}</style>
</head>
<body>
{body_html}
{mermaid_script}
</body>
</html>
"""
