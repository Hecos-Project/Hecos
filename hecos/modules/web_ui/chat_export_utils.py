"""
MODULE: Chat Export Formatter Utilities
DESCRIPTION: Clean serialization helpers for exporting single chat messages ("posts")
             or full conversations into Markdown (.md), printable standalone HTML (.html),
             plain text (.txt), and structured JSON (.json).
"""
from __future__ import annotations

from datetime import datetime, timezone
import html as _html
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple


_VALID_FORMATS = ("md", "html", "txt", "json")

_MIME_MAP = {
    "md": "text/markdown;charset=utf-8",
    "html": "text/html;charset=utf-8",
    "txt": "text/plain;charset=utf-8",
    "json": "application/json;charset=utf-8",
}

_THINK_RE = re.compile(r"<think>([\s\S]*?)</think>", re.IGNORECASE)
_HSEARCH_TOKEN_RE = re.compile(r"\[\[H(?:SEARCH|MEDIA):[a-zA-Z0-9_-]+\]\]")
_IMG_TOKEN_RE = re.compile(r"\[\[IMG:([^\]]+)\]\]")


def normalize_export_format(fmt: Optional[str]) -> str:
    clean = str(fmt or "md").strip().lower().lstrip(".")
    if clean == "htm":
        clean = "html"
    elif clean == "markdown":
        clean = "md"
    return clean if clean in _VALID_FORMATS else "md"


def format_from_filename(filename: Optional[str], fallback: str = "md") -> str:
    low = str(filename or "").strip().lower()
    if low.endswith((".html", ".htm")):
        return "html"
    if low.endswith(".txt"):
        return "txt"
    if low.endswith(".json"):
        return "json"
    if low.endswith((".md", ".markdown")):
        return "md"
    return normalize_export_format(fallback)


def _slugify(text: str, default: str = "export", max_len: int = 48) -> str:
    raw = re.sub(r"[#*_`\[\]()<>\"':/\\|?*]+", " ", str(text or "")).strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "_", raw).strip("_")
    return (slug[:max_len].strip("_") or default)


def suggest_chat_export_filename(scope: str, title: str, fmt: str) -> str:
    eff_fmt = normalize_export_format(fmt)
    date_prefix = datetime.now().strftime("%Y-%m-%d")
    prefix = "hecos_post" if scope == "message" else "hecos_chat"
    slug = _slugify(title, default="message" if scope == "message" else "conversation")
    return f"{prefix}_{date_prefix}_{slug}.{eff_fmt}"


def _extract_think_and_clean_body(raw_text: str) -> Tuple[str, str]:
    """Separate `<think>` reasoning (or JSON envelope text) and strip internal chat tokens."""
    text = str(raw_text or "")
    think_parts: List[str] = []

    stripped = text.strip()
    if stripped.startswith("{") and stripped.endswith("}"):
        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, dict) and isinstance(parsed.get("response"), dict):
                r_text = parsed["response"].get("text")
                if isinstance(r_text, str):
                    text = r_text
                t_block = (parsed.get("thought") or {}).get("reasoning")
                if isinstance(t_block, str) and t_block.strip():
                    think_parts.append(t_block.strip())
        except Exception:
            pass

    for m in _THINK_RE.finditer(text):
        part = (m.group(1) or "").strip()
        if part:
            think_parts.append(part)
    text = _THINK_RE.sub("", text)

    if "</think>" in text and not think_parts:
        head, _, tail = text.partition("</think>")
        if head.strip():
            think_parts.append(head.strip())
        text = tail

    text = _HSEARCH_TOKEN_RE.sub("", text)
    text = _IMG_TOKEN_RE.sub(lambda m: f"[Image: {os.path.basename(m.group(1).strip())}]", text)
    return text.strip(), "\n\n".join(think_parts).strip()


def _parse_model_info(raw_info: Any) -> dict:
    if isinstance(raw_info, dict):
        return raw_info
    if isinstance(raw_info, str) and raw_info.strip():
        try:
            parsed = json.loads(raw_info)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}


def _format_trace_lines(trace: dict) -> List[str]:
    if not isinstance(trace, dict) or not trace:
        return []
    lines: List[str] = []
    tools = [str(t) for t in (trace.get("tools_used") or []) if t]
    meta_bits: List[str] = []
    if trace.get("total_steps") is not None:
        meta_bits.append(f"{trace.get('total_steps')} step(s)")
    if isinstance(trace.get("duration_ms"), (int, float)):
        meta_bits.append(f"{trace['duration_ms'] / 1000.0:.1f}s")
    if tools:
        meta_bits.append("Tools: " + ", ".join(tools))
    if meta_bits:
        lines.append("Summary: " + " | ".join(meta_bits))

    for step in (trace.get("steps") or []):
        if not isinstance(step, dict):
            continue
        label = str(step.get("label") or step.get("module_name") or "").strip()
        detail = str(step.get("detail") or step.get("args_preview") or "").strip()
        preview = str(step.get("result_preview") or "").strip()
        row = " - ".join(bit for bit in (label, detail, preview) if bit)
        if row:
            lines.append(f"- {row[:220]}")
    return lines


def _normalize_message(raw: Dict[str, Any]) -> Dict[str, Any]:
    raw_role = str(raw.get("role") or "assistant").strip().lower()
    role = "user" if raw_role == "user" else "assistant"
    raw_content = raw.get("raw_content") or raw.get("message") or raw.get("content") or ""
    body, extracted_think = _extract_think_and_clean_body(raw_content)

    explicit_think = str(raw.get("think_text") or "").strip()
    think_text = explicit_think or extracted_think

    model_info = _parse_model_info(raw.get("model_info"))
    persona_raw = str(raw.get("persona_name") or model_info.get("persona") or "").strip()
    persona = persona_raw.replace(".yaml", "").replace("_", " ").strip() if persona_raw else "Hecos"
    author = "User" if role == "user" else persona

    sources = [s for s in (raw.get("sources") or []) if isinstance(s, dict) and s.get("url")]

    return {
        "role": role,
        "author": author,
        "timestamp": str(raw.get("timestamp") or "").strip(),
        "content": body,
        "think_text": think_text,
        "model": str(model_info.get("model") or "").strip(),
        "backend": str(model_info.get("backend") or "").strip(),
        "agent_trace": model_info.get("agent_trace") if isinstance(model_info.get("agent_trace"), dict) else None,
        "sources": sources,
    }


def _markdown_to_safe_html(md_text: str) -> str:
    """Escape HTML first, then render common Markdown structures safely into HTML."""
    lines = md_text.replace("\r\n", "\n").split("\n")
    out: List[str] = []
    in_code = False
    code_lang = ""
    code_buf: List[str] = []
    in_ul = False
    in_ol = False

    def _close_lists():
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    def _inline_format(raw_line: str) -> str:
        safe = _html.escape(raw_line, quote=False)
        safe = re.sub(r"`([^`]+)`", r"<code>\1</code>", safe)
        safe = re.sub(
            r"\[([^\]]+)\]\((https?://[^\s)]+)\)",
            r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>',
            safe,
        )
        safe = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", safe)
        safe = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", safe)
        return safe

    i = 0
    while i < len(lines):
        line = lines[i]
        fence = re.match(r"^\s*```([a-zA-Z0-9_-]*)\s*$", line)
        if fence:
            if not in_code:
                _close_lists()
                in_code = True
                code_lang = _html.escape(fence.group(1) or "")
                code_buf = []
            else:
                cls = f' class="lang-{code_lang}"' if code_lang else ""
                out.append(f"<pre><code{cls}>{_html.escape(chr(10).join(code_buf))}</code></pre>")
                in_code = False
            i += 1
            continue

        if in_code:
            code_buf.append(line)
            i += 1
            continue

        if not line.strip():
            _close_lists()
            i += 1
            continue

        if re.match(r"^\s*([-*_])\1\1+\s*$", line):
            _close_lists()
            out.append("<hr>")
            i += 1
            continue

        # Simple pipe-table detection
        if "|" in line and i + 1 < len(lines) and re.match(r"^\s*\|?[\s:|\-]+\|[\s:|\-]*$", lines[i + 1]):
            _close_lists()
            headers = [c.strip() for c in line.strip().strip("|").split("|")]
            out.append("<table><thead><tr>" + "".join(f"<th>{_inline_format(h)}</th>" for h in headers) + "</tr></thead><tbody>")
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                cols = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                out.append("<tr>" + "".join(f"<td>{_inline_format(c)}</td>" for c in cols) + "</tr>")
                i += 1
            out.append("</tbody></table>")
            continue

        h_match = re.match(r"^\s*(#{1,6})\s+(.*)$", line)
        if h_match:
            _close_lists()
            lvl = len(h_match.group(1))
            out.append(f"<h{lvl}>{_inline_format(h_match.group(2))}</h{lvl}>")
            i += 1
            continue

        if line.lstrip().startswith(">"):
            _close_lists()
            quote_text = line.lstrip()[1:].lstrip()
            out.append(f"<blockquote>{_inline_format(quote_text)}</blockquote>")
            i += 1
            continue

        ul_m = re.match(r"^\s*[-*+]\s+(.*)$", line)
        if ul_m:
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{_inline_format(ul_m.group(1))}</li>")
            i += 1
            continue

        ol_m = re.match(r"^\s*\d+\.\s+(.*)$", line)
        if ol_m:
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            out.append(f"<li>{_inline_format(ol_m.group(1))}</li>")
            i += 1
            continue

        _close_lists()
        out.append(f"<p>{_inline_format(line)}</p>")
        i += 1

    if in_code:
        out.append(f"<pre><code>{_html.escape(chr(10).join(code_buf))}</code></pre>")
    _close_lists()
    return "\n".join(out)


def _strip_markdown_to_txt(md_text: str) -> str:
    txt = str(md_text or "")
    txt = re.sub(r"```[a-zA-Z0-9_-]*\n?", "", txt)
    txt = re.sub(r"\[([^\]]+)\]\((https?://[^\s)]+)\)", r"\1 (\2)", txt)
    txt = re.sub(r"^#{1,6}\s+", "", txt, flags=re.MULTILINE)
    txt = re.sub(r"\*\*([^*]+)\*\*", r"\1", txt)
    txt = re.sub(r"`([^`]+)`", r"\1", txt)
    return txt.strip()


def render_export_content(
    *,
    scope: str,
    title: str,
    messages: List[Dict[str, Any]],
    fmt: str = "md",
    session_meta: Optional[Dict[str, Any]] = None,
    include_meta: bool = True,
    include_trace: bool = True,
    include_thinking: bool = False,
    ai_only: bool = False,
) -> Dict[str, Any]:
    """Render normalized messages into the requested export format."""
    eff_scope = "message" if str(scope).lower() == "message" else "conversation"
    eff_fmt = normalize_export_format(fmt)
    clean_title = str(title or ("Hecos Saved Response" if eff_scope == "message" else "Hecos Conversation")).strip()
    exported_at = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z").strip()

    normalized = [_normalize_message(m) for m in (messages or []) if isinstance(m, dict)]
    if ai_only:
        normalized = [m for m in normalized if m["role"] == "assistant"]
    normalized = [m for m in normalized if m["content"] or (include_thinking and m["think_text"])]

    if not normalized:
        return {"ok": False, "error": "No messages to export."}

    first_snippet = normalized[0]["content"].splitlines()[0] if normalized[0]["content"] else clean_title
    fname_seed = clean_title if eff_scope == "conversation" and clean_title != "Hecos Conversation" else first_snippet
    filename = suggest_chat_export_filename(eff_scope, fname_seed, eff_fmt)

    if eff_fmt == "json":
        payload = {
            "schema": "hecos.chat_export.v1",
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "scope": eff_scope,
            "title": clean_title,
            "session": session_meta or {},
            "options": {
                "include_meta": include_meta,
                "include_trace": include_trace,
                "include_thinking": include_thinking,
                "ai_only": ai_only,
            },
            "messages": [
                {
                    "role": m["role"],
                    "author": m["author"],
                    **({"timestamp": m["timestamp"]} if include_meta and m["timestamp"] else {}),
                    **({"model": m["model"], "backend": m["backend"]} if include_meta and m["model"] else {}),
                    "content": m["content"],
                    **({"sources": m["sources"]} if m["sources"] else {}),
                    **({"trace": m["agent_trace"]} if include_trace and m["agent_trace"] else {}),
                    **({"thinking": m["think_text"]} if include_thinking and m["think_text"] else {}),
                }
                for m in normalized
            ],
        }
        return {
            "ok": True,
            "format": "json",
            "filename": filename,
            "mime": _MIME_MAP["json"],
            "content": json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            "message_count": len(normalized),
        }

    if eff_fmt == "txt":
        lines: List[str] = [clean_title, "=" * min(72, max(16, len(clean_title)))]
        if include_meta:
            lines.append(f"Exported: {exported_at}")
            if session_meta and session_meta.get("privacy_mode"):
                lines.append(f"Mode: {session_meta['privacy_mode']}")
            lines.append("")
        for m in normalized:
            header_bits = [m["author"]]
            if include_meta and m["timestamp"]:
                header_bits.append(m["timestamp"])
            if include_meta and m["model"]:
                header_bits.append(m["model"])
            lines.append(f"[{ ' | '.join(header_bits) }]")
            lines.append(_strip_markdown_to_txt(m["content"]))
            if m["sources"]:
                lines.append("Sources:")
                for src in m["sources"]:
                    lines.append(f"  - {src.get('title') or src['url']}: {src['url']}")
            if include_trace and m["agent_trace"]:
                trace_lines = _format_trace_lines(m["agent_trace"])
                if trace_lines:
                    lines.append("Execution Trace:")
                    lines.extend("  " + tl for tl in trace_lines)
            if include_thinking and m["think_text"]:
                lines.append("Internal Reasoning:")
                lines.append(m["think_text"])
            lines.extend(["", "-" * 48, ""])
        return {
            "ok": True,
            "format": "txt",
            "filename": filename,
            "mime": _MIME_MAP["txt"],
            "content": "\n".join(lines).rstrip() + "\n",
            "message_count": len(normalized),
        }

    if eff_fmt == "md":
        md_lines: List[str] = [f"# {clean_title}"]
        if include_meta:
            md_lines.append("")
            md_lines.append(f"> **Exported:** {exported_at}  ")
            md_lines.append(f"> **Scope:** {'Single Post' if eff_scope == 'message' else 'Conversation'} ({len(normalized)} message{'s' if len(normalized) != 1 else ''})")
        for idx, m in enumerate(normalized):
            md_lines.extend(["", "---", ""])
            badge = "You" if m["role"] == "user" else m["author"]
            meta_inline: List[str] = []
            if include_meta and m["timestamp"]:
                meta_inline.append(m["timestamp"])
            if include_meta and m["model"]:
                meta_inline.append(f"`{m['model']}`")
            suffix = f" — {' · '.join(meta_inline)}" if meta_inline else ""
            if eff_scope == "conversation" or m["role"] == "user" or idx > 0 or include_meta:
                md_lines.append(f"### {badge}{suffix}")
                md_lines.append("")
            md_lines.append(m["content"])
            if m["sources"]:
                md_lines.extend(["", "#### Sources"])
                for src in m["sources"]:
                    label = src.get("title") or src["url"]
                    md_lines.append(f"- [{label}]({src['url']})")
            if include_trace and m["agent_trace"]:
                trace_lines = _format_trace_lines(m["agent_trace"])
                if trace_lines:
                    md_lines.extend(["", "<details>", "<summary>Execution Trace & Tools</summary>", ""])
                    md_lines.extend(trace_lines)
                    md_lines.extend(["", "</details>"])
            if include_thinking and m["think_text"]:
                md_lines.extend(["", "<details>", "<summary>Internal Reasoning</summary>", "", m["think_text"], "", "</details>"])
        return {
            "ok": True,
            "format": "md",
            "filename": filename,
            "mime": _MIME_MAP["md"],
            "content": "\n".join(md_lines).rstrip() + "\n",
            "message_count": len(normalized),
        }

    # Printable Standalone HTML Report
    cards_html: List[str] = []
    for m in normalized:
        meta_parts: List[str] = []
        if include_meta and m["timestamp"]:
            meta_parts.append(_html.escape(m["timestamp"]))
        if include_meta and m["model"]:
            meta_parts.append(f'<code>{_html.escape(m["model"])}</code>')
        meta_html = f'<span class="meta">{" · ".join(meta_parts)}</span>' if meta_parts else ""
        body_html = _markdown_to_safe_html(m["content"])

        sources_html = ""
        if m["sources"]:
            items = "".join(
                f'<li><a href="{_html.escape(str(s["url"]), quote=True)}" target="_blank" rel="noopener noreferrer">'
                f'{_html.escape(str(s.get("title") or s["url"]))}</a></li>'
                for s in m["sources"]
            )
            sources_html = f'<div class="sources"><strong>Sources</strong><ul>{items}</ul></div>'

        trace_html = ""
        if include_trace and m["agent_trace"]:
            tl = _format_trace_lines(m["agent_trace"])
            if tl:
                trace_items = "<br>".join(_html.escape(x) for x in tl)
                trace_html = f'<details class="extra"><summary>Execution Trace &amp; Tools</summary><div class="extra-body">{trace_items}</div></details>'

        think_html = ""
        if include_thinking and m["think_text"]:
            think_html = (
                f'<details class="extra"><summary>Internal Reasoning</summary>'
                f'<pre class="think-pre">{_html.escape(m["think_text"])}</pre></details>'
            )

        role_cls = "is-user" if m["role"] == "user" else "is-ai"
        cards_html.append(
            f'<article class="msg-card {role_cls}">'
            f'<header class="msg-head"><span class="author">{_html.escape(m["author"])}</span>{meta_html}</header>'
            f'<div class="msg-body">{body_html}</div>'
            f'{sources_html}{trace_html}{think_html}'
            f'</article>'
        )

    sub_meta = (
        f'<div class="doc-meta">Exported: {_html.escape(exported_at)} · Messages: {len(normalized)}</div>'
        if include_meta
        else ""
    )
    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_html.escape(clean_title)}</title>
<style>
  :root {{ --bg:#0d0f18; --card:#141726; --surface:#1c2033; --border:#273052; --text:#e2e8f0; --muted:#94a3b8; --accent:#6c8cff; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:32px 18px; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif; background:var(--bg); color:var(--text); line-height:1.6; }}
  main {{ max-width:880px; margin:0 auto; }}
  .doc-head {{ border-bottom:1px solid var(--border); padding-bottom:14px; margin-bottom:22px; }}
  .doc-head h1 {{ margin:0 0 6px; font-size:22px; color:#f8fafc; }}
  .doc-meta {{ font-size:12.5px; color:var(--muted); }}
  .msg-card {{ background:var(--card); border:1px solid var(--border); border-radius:12px; padding:18px 20px; margin-bottom:16px; }}
  .msg-card.is-user {{ border-left:3px solid var(--accent); }}
  .msg-head {{ display:flex; align-items:center; justify-content:space-between; gap:10px; flex-wrap:wrap; margin-bottom:10px; padding-bottom:8px; border-bottom:1px solid rgba(255,255,255,0.06); }}
  .author {{ font-weight:700; color:var(--accent); font-size:13.5px; text-transform:uppercase; letter-spacing:0.4px; }}
  .meta {{ font-size:11.5px; color:var(--muted); }}
  .msg-body h1,.msg-body h2,.msg-body h3 {{ color:#f8fafc; margin-top:14px; }}
  .msg-body a {{ color:#8fb0ff; }}
  .msg-body pre {{ background:var(--surface); border:1px solid var(--border); border-radius:8px; padding:12px; overflow-x:auto; font-size:12.5px; }}
  .msg-body code {{ background:var(--surface); padding:1px 5px; border-radius:4px; font-family:ui-monospace,Consolas,monospace; font-size:0.9em; }}
  .msg-body pre code {{ background:none; padding:0; }}
  .msg-body table {{ width:100%; border-collapse:collapse; margin:12px 0; font-size:13px; }}
  .msg-body th,.msg-body td {{ border:1px solid var(--border); padding:7px 10px; text-align:left; }}
  .msg-body th {{ background:var(--surface); }}
  .msg-body blockquote {{ border-left:3px solid var(--accent); margin:10px 0; padding:4px 12px; color:var(--muted); }}
  .sources {{ margin-top:12px; padding-top:10px; border-top:1px solid var(--border); font-size:12.5px; }}
  .sources ul {{ margin:6px 0 0 18px; padding:0; }}
  details.extra {{ margin-top:10px; font-size:12px; color:var(--muted); }}
  details.extra summary {{ cursor:pointer; font-weight:600; }}
  .extra-body,.think-pre {{ margin-top:6px; padding:10px; background:var(--surface); border-radius:8px; white-space:pre-wrap; }}
  @media print {{
    :root {{ --bg:#ffffff; --card:#ffffff; --surface:#f8fafc; --border:#cbd5e1; --text:#0f172a; --muted:#475569; --accent:#2563eb; }}
    body {{ padding:0; background:#fff; color:#0f172a; }}
    .msg-card {{ break-inside:avoid; border-color:#cbd5e1; }}
    .msg-body a {{ color:#1d4ed8; }}
  }}
</style>
</head>
<body>
<main>
  <header class="doc-head">
    <h1>{_html.escape(clean_title)}</h1>
    {sub_meta}
  </header>
  {"".join(cards_html)}
</main>
</body>
</html>
"""
    return {
        "ok": True,
        "format": "html",
        "filename": filename,
        "mime": _MIME_MAP["html"],
        "content": html_doc,
        "message_count": len(normalized),
    }


# ──────────────────────────────────────────────────────────────────────────────
# SERVER-SIDE / TOOL / DIRECT-COMMAND DISK SAVE HELPERS
# ──────────────────────────────────────────────────────────────────────────────

def resolve_active_session_context(
    session_id: Optional[str] = None,
    config: Optional[dict] = None,
) -> Tuple[str, dict]:
    """Resolve current chat session_id and WEB_UI export defaults without Flask."""
    sid = str(session_id or "").strip()
    if not sid:
        try:
            from hecos.core.agent.trace_session import get_active_session
            tsess = get_active_session()
            if tsess and getattr(tsess, "session_id", None):
                sid = str(tsess.session_id).strip()
        except Exception:
            pass
    if not sid:
        try:
            from hecos.core.privacy import privacy_manager
            sid = str(privacy_manager.get_session_id() or "").strip()
        except Exception:
            pass

    cfg = config if isinstance(config, dict) else None
    if cfg is None:
        try:
            import sys as _sys
            mgr = getattr(_sys, "hecos_config_manager", None)
            if mgr is not None and isinstance(getattr(mgr, "config", None), dict):
                cfg = mgr.config
        except Exception:
            pass
    if cfg is None:
        try:
            from hecos.app.config import ConfigManager
            cfg = ConfigManager().config
        except Exception:
            cfg = {}

    wui = (cfg or {}).get("plugins", {}).get("WEB_UI", {}) or {}
    return sid, {
        "default_format": normalize_export_format(wui.get("chatui_export_default_format") or "md"),
        "include_meta": bool(wui.get("chatui_export_include_meta", True)),
        "include_trace": bool(wui.get("chatui_export_include_trace", True)),
        "include_thinking": bool(wui.get("chatui_export_include_thinking", False)),
        "default_dir": str(wui.get("chatui_export_default_dir") or "").strip(),
    }


def resolve_export_target_dir(explicit_dir: str = "", config_dir: str = "") -> str:
    """Resolve destination folder (explicit -> Chat Interface default -> hecos/media/documents)."""
    for cand in (explicit_dir, config_dir):
        clean = str(cand or "").strip()
        if clean:
            os.makedirs(clean, exist_ok=True)
            return os.path.abspath(clean)

    try:
        from hecos.core.constants import MEDIA_DIR
        docs_dir = os.path.join(MEDIA_DIR, "documents")
    except Exception:
        hecos_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        docs_dir = os.path.join(hecos_root, "media", "documents")
    os.makedirs(docs_dir, exist_ok=True)
    return os.path.abspath(docs_dir)


def _ensure_unique_filepath(path: str) -> str:
    if not os.path.exists(path):
        return path
    stem, ext = os.path.splitext(path)
    idx = 1
    while idx < 1000:
        cand = f"{stem}_{idx}{ext}"
        if not os.path.exists(cand):
            return cand
        idx += 1
    return path


def save_chat_export_to_disk(
    *,
    scope: str = "message",
    fmt: str = "",
    title: str = "",
    filename: str = "",
    text: str = "",
    ai_only: bool = False,
    session_id: Optional[str] = None,
    config: Optional[dict] = None,
    target_dir: str = "",
) -> Dict[str, Any]:
    """
    Save the last AI post / custom text (`scope='message'`) or full active conversation
    (`scope='conversation'`) to disk using `chat_export_utils` and Chat Interface defaults.
    Used by both `MEMORY__*` LLM tools and `/save_post` / `/export_chat` HDCS commands.
    """
    eff_scope = "message" if str(scope or "").lower() == "message" else "conversation"
    sid, prefs = resolve_active_session_context(session_id=session_id, config=config)

    raw_fname = str(filename or "").strip().strip('"').strip("'")
    explicit_fmt = str(fmt or "").strip()
    if explicit_fmt:
        eff_fmt = normalize_export_format(explicit_fmt)
    elif raw_fname and os.path.splitext(raw_fname)[1]:
        eff_fmt = format_from_filename(raw_fname, fallback=prefs["default_format"])
    else:
        eff_fmt = prefs["default_format"]

    session_meta: Dict[str, Any] = {}
    export_title = str(title or "").strip()
    target_msgs: List[Dict[str, Any]] = []

    if eff_scope == "message" and str(text or "").strip():
        target_msgs = [{"role": "assistant", "raw_content": str(text).strip()}]
        if not export_title:
            first_line = str(text).strip().splitlines()[0].lstrip("#").strip()
            export_title = first_line[:64] or "Hecos Saved Post"
    else:
        if not sid:
            return {
                "ok": False,
                "error": "No active chat session ID found. Pass `text` explicitly when saving outside a chat session.",
            }
        from hecos.memory import session_manager
        sess = session_manager.get_session(sid) or {}
        if sess:
            session_meta = {
                "id": sess.get("id"),
                "title": sess.get("title"),
                "privacy_mode": sess.get("privacy_mode", "normal"),
                "created_at": sess.get("created_at"),
                "updated_at": sess.get("updated_at"),
            }
            if not export_title:
                export_title = str(sess.get("title") or "").strip()

        raw_msgs = session_manager.get_session_messages(sid) or []
        if eff_scope == "message":
            chosen = None
            for msg in reversed(raw_msgs):
                role_val = str(msg.get("role") or "").strip().lower()
                body_val = str(msg.get("message") or msg.get("content") or "").strip()
                if role_val in ("assistant", "ai") and body_val:
                    chosen = msg
                    break
            if not chosen and raw_msgs:
                for msg in reversed(raw_msgs):
                    if str(msg.get("message") or msg.get("content") or "").strip():
                        chosen = msg
                        break
            if not chosen:
                return {
                    "ok": False,
                    "error": "No saved assistant post found in this session yet. Pass `text` explicitly to save content.",
                }
            target_msgs = [chosen]
            if not export_title or export_title == str(sess.get("title") or "").strip():
                body_str, _ = _extract_think_and_clean_body(chosen.get("message") or chosen.get("content") or "")
                first_line = body_str.splitlines()[0].lstrip("#").strip() if body_str else ""
                export_title = first_line[:64] or export_title or "Hecos Saved Post"
        else:
            if not raw_msgs:
                return {"ok": False, "error": "The active conversation has no messages to export yet."}
            target_msgs = raw_msgs

    rendered = render_export_content(
        scope=eff_scope,
        title=export_title or ("Hecos Saved Post" if eff_scope == "message" else "Hecos Conversation"),
        messages=target_msgs,
        fmt=eff_fmt,
        session_meta=session_meta,
        include_meta=prefs["include_meta"],
        include_trace=prefs["include_trace"],
        include_thinking=prefs["include_thinking"],
        ai_only=bool(ai_only) and eff_scope == "conversation",
    )
    if not rendered.get("ok"):
        return rendered

    dest_dir = resolve_export_target_dir(target_dir, prefs["default_dir"])
    if raw_fname and os.path.isabs(raw_fname):
        out_path = os.path.abspath(raw_fname)
        parent = os.path.dirname(out_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        if not os.path.splitext(out_path)[1]:
            out_path = f"{out_path}.{eff_fmt}"
    elif raw_fname:
        safe_name = os.path.basename(raw_fname.replace("\\", "/"))
        safe_name = re.sub(r'[<>:"/|?*]+', "_", safe_name).strip(" .") or rendered["filename"]
        if not os.path.splitext(safe_name)[1]:
            safe_name = f"{safe_name}.{eff_fmt}"
        out_path = _ensure_unique_filepath(os.path.join(dest_dir, safe_name))
    else:
        out_path = _ensure_unique_filepath(os.path.join(dest_dir, rendered["filename"]))

    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(rendered["content"])

    size_bytes = os.path.getsize(out_path)
    norm_path = os.path.normpath(out_path).replace("\\", "/")
    from urllib.parse import quote
    url_path = f"/api/local_file?path={quote(norm_path)}"

    return {
        "ok": True,
        "scope": eff_scope,
        "format": eff_fmt,
        "filename": os.path.basename(out_path),
        "path": out_path,
        "norm_path": norm_path,
        "url_path": url_path,
        "message_count": rendered.get("message_count", 1),
        "size_bytes": size_bytes,
    }


def format_export_result_message(res: Dict[str, Any]) -> str:
    """Build a crisp Markdown confirmation with clickable `/api/local_file` link."""
    if not res or not res.get("ok"):
        return f"❌ Export error: {(res or {}).get('error', 'Unknown error')}"
    size_kb = res.get("size_bytes", 0) / 1024.0
    size_str = f"{size_kb:.1f} KB" if size_kb >= 1.0 else f"{res.get('size_bytes', 0)} B"
    fmt_up = str(res.get("format", "md")).upper()
    kind_lbl = "Post saved" if res.get("scope") == "message" else f"Conversation exported ({res.get('message_count', 0)} messages)"
    return (
        f"✅ **{kind_lbl}** (`{fmt_up}`, {size_str})\n"
        f"- File: [{res['filename']}]({res['url_path']})\n"
        f"- Path: `{res['norm_path']}`"
    )
