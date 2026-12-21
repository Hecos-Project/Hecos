"""
hecos/core/action_plans/io_export.py
Multi-format Export & Import codec for Hecos Action Plans:
  - Markdown (.md) — Default human-readable & hand-editable format with clean YAML frontmatter
  - Standalone HTML (.html) — Visual dark-glass / print-to-PDF report with lossless embedded JSON
  - Structured YAML (.yaml / .yml) — Clean multiline block YAML, 100% lossless
  - JSON (.hecos-plan.json / .json) — Machine-friendly lossless archive
"""

from __future__ import annotations

import html as html_mod
import json
import os
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import yaml

from hecos.core.action_plans.models import (
    build_plan_markdown_document,
    compute_plan_progress,
    normalize_step_status,
    normalize_steps,
)

EXPORT_SCHEMA_VERSION = "hecos.action_plan.v1"
SUPPORTED_EXPORT_FORMATS = ("md", "html", "yaml", "json")

_FILE_TAG_RE = re.compile(
    r"\[(?P<tag>NEW|MODIFY|DELETE|RENAME|TEST)\]\s*`?(?P<path>[^`\r\n,;()]+)`?",
    re.IGNORECASE,
)
_CHECKBOX_RE = re.compile(r"^\s*[-*•]\s*\[(?P<mark>[ xX\-~])\]\s*(?P<text>.+?)\s*$")
_NUMBERED_RE = re.compile(r"^\s*(?:Step\s+)?(?P<num>\d+)[.)]\s+(?P<text>.+?)\s*$", re.IGNORECASE)
_HEADING_STEP_RE = re.compile(r"^\s*#{3,4}\s+(?:Step\s+)?(?P<num>\d+)?[.):]?\s*(?P<text>.+?)\s*$", re.IGNORECASE)
_FRONTMATTER_RE = re.compile(r"^\s*---\s*\n(?P<yaml>.*?)\n---\s*(?:\n|$)", re.DOTALL)
_HTML_EMBEDDED_JSON_RE = re.compile(
    r'<script[^>]*\bid=["\']hecos-plan-data["\'][^>]*>(?P<json>.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)


class _LiteralStr(str):
    """String subclass serialized as YAML literal block (`|`) when multiline."""


class _PlanYamlDumper(yaml.SafeDumper):
    pass


def _represent_literal_str(dumper: yaml.SafeDumper, data: _LiteralStr):
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", str(data), style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", str(data))


_PlanYamlDumper.add_representer(_LiteralStr, _represent_literal_str)


def normalize_export_format(fmt: str = "md") -> str:
    """Normalize format aliases into one of: 'md', 'html', 'yaml', 'json' (default 'md')."""
    clean = str(fmt or "md").strip().lower().lstrip(".")
    if clean in ("", "md", "markdown"):
        return "md"
    if clean in ("html", "htm"):
        return "html"
    if clean in ("yaml", "yml"):
        return "yaml"
    if clean == "json":
        return "json"
    return "md"


def format_from_filename(filename: str, fallback: str = "md") -> str:
    """Infer export/import format from a filename extension."""
    ext = os.path.splitext(str(filename or ""))[1].lower().lstrip(".")
    if ext in ("md", "markdown"):
        return "md"
    if ext in ("html", "htm"):
        return "html"
    if ext in ("yaml", "yml"):
        return "yaml"
    if ext == "json":
        return "json"
    return normalize_export_format(fallback)


def suggest_plan_filename(plan: Dict[str, Any], fmt: str = "md") -> str:
    """Build a safe filesystem-friendly filename from a plan title and target format."""
    raw_title = str((plan or {}).get("title") or "action_plan").strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "_", raw_title).strip("_")[:60] or "action_plan"
    eff = normalize_export_format(fmt)
    if eff == "md":
        return f"{slug}.md"
    if eff == "html":
        return f"{slug}.html"
    if eff == "yaml":
        return f"{slug}.yaml"
    return f"{slug}.hecos-plan.json"


def _build_canonical_payload(plan: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "schema": EXPORT_SCHEMA_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "plan": {
            "plan_id": str(plan.get("plan_id") or ""),
            "title": str(plan.get("title") or "Action Plan"),
            "goal": str(plan.get("goal") or ""),
            "plan_markdown": str(plan.get("plan_markdown") or ""),
            "verification_plan": str(plan.get("verification_plan") or ""),
            "revision": int(plan.get("revision") or 1),
            "revision_history": list(plan.get("revision_history") or []),
            "status": str(plan.get("status") or "awaiting_approval"),
            "plan_mode": str(plan.get("plan_mode") or "plan_only"),
            "steps": list(plan.get("steps") or []),
            "metadata": dict(plan.get("metadata") or {}),
        },
    }


def _strip_checklist_section(md: str) -> str:
    """Remove any trailing/existing `## Execution Checklist` section to avoid duplicates on round-trip."""
    lines = str(md or "").splitlines()
    out: List[str] = []
    skipping = False
    for line in lines:
        m = re.match(r"^\s*##\s+(.+?)\s*$", line)
        if m:
            heading = m.group(1).strip().lower()
            if "execution checklist" in heading:
                skipping = True
                continue
            elif skipping:
                skipping = False
        if not skipping:
            out.append(line)
    return "\n".join(out).strip()


def _serialize_markdown_export(plan: Dict[str, Any]) -> str:
    """Render clean, human-editable Markdown with lightweight YAML frontmatter & full step checklist."""
    title = str(plan.get("title") or "Action Plan").strip()
    rev = max(1, int(plan.get("revision") or 1))
    status = str(plan.get("status") or "awaiting_approval").strip()
    exported_at = datetime.now(timezone.utc).isoformat()
    steps = plan.get("steps") or []

    fm_dict = {
        "hecos_schema": EXPORT_SCHEMA_VERSION,
        "title": title,
        "revision": rev,
        "status": status,
        "exported_at": exported_at,
    }
    fm_yaml = yaml.safe_dump(fm_dict, sort_keys=False, allow_unicode=True).strip()
    frontmatter = f"---\n{fm_yaml}\n---"

    # Build human-readable body without duplicating Execution Checklist
    plan_for_body = dict(plan)
    if plan_for_body.get("plan_markdown"):
        plan_for_body["plan_markdown"] = _strip_checklist_section(plan_for_body["plan_markdown"])
    body_md = build_plan_markdown_document(plan_for_body, include_step_checklist=False)

    parts = [frontmatter, body_md]

    if steps:
        icons = {"done": "[x]", "running": "[ ]", "failed": "[ ]", "skipped": "[-]", "pending": "[ ]"}
        cl_lines = ["## Execution Checklist"]
        for idx, s in enumerate(steps, start=1):
            st_num = int(s.get("index") or idx)
            mark = icons.get(str(s.get("status") or "pending").lower(), "[ ]")
            st_title = str(s.get("title") or f"Step {st_num}").strip()
            cl_lines.append(f"- {mark} **Step {st_num}:** {st_title}")
            sfiles = s.get("files") or []
            if sfiles:
                cl_lines.append("  - **Files:** " + ", ".join(f"`{f}`" for f in sfiles))
            sdetails = str(s.get("details") or "").strip()
            if sdetails:
                cl_lines.append(f"  - **Details:** {sdetails}")
            snotes = str(s.get("notes") or "").strip()
            if snotes:
                cl_lines.append(f"  - **Notes:** {snotes}")
        parts.append("\n".join(cl_lines))

    return "\n\n".join(p for p in parts if p.strip()).rstrip() + "\n"


def _serialize_yaml_export(plan: Dict[str, Any]) -> str:
    """Render clean, multiline-friendly YAML that is 100% lossless on re-import."""
    payload = _build_canonical_payload(plan)
    p = payload["plan"]
    for key in ("goal", "plan_markdown", "verification_plan"):
        if isinstance(p.get(key), str) and "\n" in p[key]:
            p[key] = _LiteralStr(p[key])
    for st in p.get("steps") or []:
        if isinstance(st, dict):
            for k in ("details", "notes"):
                if isinstance(st.get(k), str) and "\n" in st[k]:
                    st[k] = _LiteralStr(st[k])
    return yaml.dump(
        payload,
        Dumper=_PlanYamlDumper,
        sort_keys=False,
        allow_unicode=True,
        width=100,
    )


def _inline_md_to_html(text: str) -> str:
    esc = html_mod.escape(str(text or ""))
    esc = re.sub(r"`([^`]+)`", r"<code>\1</code>", esc)
    esc = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", esc)
    esc = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", esc)
    esc = esc.replace("[NEW]", '<span class="badge b-new">NEW</span>')
    esc = esc.replace("[MODIFY]", '<span class="badge b-mod">MODIFY</span>')
    esc = esc.replace("[DELETE]", '<span class="badge b-del">DELETE</span>')
    esc = esc.replace("[RENAME]", '<span class="badge b-info">RENAME</span>')
    esc = esc.replace("[TEST]", '<span class="badge b-test">TEST</span>')
    return esc


def _simple_markdown_to_html(md: str) -> str:
    """Lightweight offline-safe Markdown -> HTML converter for standalone HTML plan reports."""
    lines = str(md or "").replace("\r\n", "\n").splitlines()
    out: List[str] = []
    in_code = False
    code_buf: List[str] = []
    in_ul = False

    def close_ul():
        nonlocal in_ul
        if in_ul:
            out.append("</ul>")
            in_ul = False

    for line in lines:
        if line.strip().startswith("```"):
            close_ul()
            if not in_code:
                in_code = True
                code_buf = []
            else:
                out.append("<pre><code>" + html_mod.escape("\n".join(code_buf)) + "</code></pre>")
                in_code = False
                code_buf = []
            continue
        if in_code:
            code_buf.append(line)
            continue

        stripped = line.strip()
        if not stripped:
            close_ul()
            continue

        hm = re.match(r"^(#{1,4})\s+(.+)$", stripped)
        if hm:
            close_ul()
            lvl = min(4, len(hm.group(1)))
            out.append(f"<h{lvl}>{_inline_md_to_html(hm.group(2))}</h{lvl}>")
            continue

        bm = re.match(r"^[-*•]\s+(.+)$", stripped)
        if bm:
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{_inline_md_to_html(bm.group(1))}</li>")
            continue

        close_ul()
        out.append(f"<p>{_inline_md_to_html(stripped)}</p>")

    if in_code and code_buf:
        out.append("<pre><code>" + html_mod.escape("\n".join(code_buf)) + "</code></pre>")
    close_ul()
    return "\n".join(out)


def _serialize_html_export(plan: Dict[str, Any]) -> str:
    """Render a standalone, print-friendly Hecos HTML report with embedded lossless JSON."""
    payload = _build_canonical_payload(plan)
    p = payload["plan"]
    prog = compute_plan_progress(p)
    title_esc = html_mod.escape(p["title"])
    status_esc = html_mod.escape(str(p.get("status") or "awaiting_approval").replace("_", " ").title())
    rev = int(p.get("revision") or 1)
    exported_at = html_mod.escape(payload["exported_at"][:19].replace("T", " ") + " UTC")

    plan_for_body = dict(p)
    if plan_for_body.get("plan_markdown"):
        plan_for_body["plan_markdown"] = _strip_checklist_section(plan_for_body["plan_markdown"])
    body_md = build_plan_markdown_document(plan_for_body, include_step_checklist=False)
    blueprint_html = _simple_markdown_to_html(body_md)

    step_rows: List[str] = []
    for idx, s in enumerate(p.get("steps") or [], start=1):
        st = str(s.get("status") or "pending").lower()
        icon = "✓" if st == "done" else ("−" if st == "skipped" else ("✗" if st == "failed" else "○"))
        st_cls = f"st-{html_mod.escape(st)}"
        files_html = ""
        if s.get("files"):
            chips = "".join(f'<span class="file-chip">{_inline_md_to_html(f)}</span>' for f in s["files"])
            files_html = f'<div class="step-files">{chips}</div>'
        details_html = f'<div class="step-details">{html_mod.escape(s["details"])}</div>' if s.get("details") else ""
        notes_html = f'<div class="step-notes">Note: {html_mod.escape(s["notes"])}</div>' if s.get("notes") else ""
        step_rows.append(
            f'<div class="step {st_cls}">'
            f'<span class="step-icon">{icon}</span>'
            f'<div class="step-body">'
            f'<div class="step-title"><strong>{int(s.get("index") or idx)}.</strong> {html_mod.escape(str(s.get("title") or ""))}</div>'
            f'{files_html}{details_html}{notes_html}'
            f'</div></div>'
        )
    steps_html = "\n".join(step_rows)

    embedded_json = json.dumps(payload, indent=2, ensure_ascii=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title_esc} — Hecos Action Plan</title>
  <style>
    :root {{ --bg: #020617; --card: #0f172a; --border: rgba(56,189,248,0.28); --text: #e2e8f0; --muted: #94a3b8; --accent: #38bdf8; --ok: #10b981; --warn: #f59e0b; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; padding: 28px 18px; background: var(--bg); color: var(--text); font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; line-height: 1.55; }}
    .wrap {{ max-width: 960px; margin: 0 auto; display: flex; flex-direction: column; gap: 18px; }}
    .header {{ background: var(--card); border: 1px solid var(--border); border-radius: 14px; padding: 18px 22px; }}
    .pills {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 8px; }}
    .pill {{ font-size: 11px; font-weight: 700; text-transform: uppercase; padding: 3px 9px; border-radius: 999px; background: rgba(56,189,248,0.16); border: 1px solid rgba(56,189,248,0.45); color: #7dd3fc; }}
    .pill-rev {{ background: rgba(139,92,246,0.18); border-color: rgba(167,139,250,0.45); color: #ddd6fe; }}
    h1 {{ margin: 0 0 8px; font-size: 22px; }}
    .meta {{ font-size: 12px; color: var(--muted); }}
    .progress {{ height: 6px; border-radius: 999px; background: rgba(148,163,184,0.2); overflow: hidden; margin-top: 12px; }}
    .progress-fill {{ height: 100%; background: linear-gradient(90deg, var(--accent), var(--ok)); width: {prog["percent"]}%; }}
    .panel {{ background: var(--card); border: 1px solid rgba(148,163,184,0.2); border-radius: 14px; padding: 18px 22px; }}
    .panel > h2 {{ margin: 0 0 12px; font-size: 15px; color: #7dd3fc; border-bottom: 1px solid rgba(148,163,184,0.16); padding-bottom: 8px; }}
    .step {{ display: flex; gap: 10px; padding: 8px 10px; border-radius: 8px; border: 1px solid rgba(148,163,184,0.14); margin-bottom: 8px; background: rgba(2,6,23,0.35); }}
    .step.st-done {{ opacity: 0.78; border-color: rgba(16,185,129,0.32); }}
    .step-icon {{ font-weight: 700; min-width: 18px; text-align: center; color: var(--muted); }}
    .step.st-done .step-icon {{ color: var(--ok); }}
    .step-body {{ flex: 1; min-width: 0; }}
    .step-files {{ display: flex; flex-wrap: wrap; gap: 5px; margin-top: 5px; }}
    .file-chip {{ font-size: 11px; padding: 2px 7px; border-radius: 6px; background: rgba(30,41,59,0.85); border: 1px solid rgba(148,163,184,0.28); font-family: ui-monospace, Consolas, monospace; }}
    .step-details {{ font-size: 12.5px; color: var(--muted); margin-top: 4px; }}
    .step-notes {{ font-size: 12px; color: #7dd3fc; margin-top: 3px; font-style: italic; }}
    .blueprint h1, .blueprint h2, .blueprint h3 {{ color: #f1f5f9; margin-top: 16px; }}
    .blueprint code {{ background: rgba(2,6,23,0.7); padding: 1px 5px; border-radius: 4px; font-family: ui-monospace, Consolas, monospace; font-size: 0.92em; }}
    .blueprint pre {{ background: #020617; padding: 12px; border-radius: 8px; overflow-x: auto; border: 1px solid rgba(148,163,184,0.2); }}
    .badge {{ display: inline-block; font-size: 10px; font-weight: 700; padding: 1px 5px; border-radius: 4px; margin-right: 4px; }}
    .b-new {{ background: rgba(16,185,129,0.2); color: #6ee7b7; border: 1px solid rgba(16,185,129,0.45); }}
    .b-mod {{ background: rgba(245,158,11,0.2); color: #fcd34d; border: 1px solid rgba(245,158,11,0.45); }}
    .b-del {{ background: rgba(239,68,68,0.2); color: #fca5a5; border: 1px solid rgba(239,68,68,0.45); }}
    .b-info {{ background: rgba(56,189,248,0.2); color: #7dd3fc; border: 1px solid rgba(56,189,248,0.45); }}
    .b-test {{ background: rgba(139,92,246,0.2); color: #ddd6fe; border: 1px solid rgba(167,139,250,0.45); }}
    .footer {{ text-align: center; font-size: 11.5px; color: var(--muted); }}
    @media print {{
      body {{ background: #fff; color: #0f172a; padding: 0; }}
      .header, .panel, .step {{ background: #fff; color: #0f172a; border-color: #cbd5e1; }}
      .panel > h2, .blueprint h1, .blueprint h2, .blueprint h3 {{ color: #0f172a; }}
      .step-details, .meta, .footer {{ color: #475569; }}
      .blueprint pre, .blueprint code, .file-chip {{ background: #f1f5f9; color: #0f172a; }}
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="header">
      <div class="pills">
        <span class="pill">{status_esc}</span>
        <span class="pill pill-rev">v{rev}</span>
      </div>
      <h1>{title_esc}</h1>
      <div class="meta">Progress: {prog["done"]}/{prog["total"]} ({prog["percent"]}%) &middot; Exported {exported_at}</div>
      <div class="progress"><div class="progress-fill"></div></div>
    </header>
    <section class="panel">
      <h2>Execution Checklist</h2>
      {steps_html}
    </section>
    <section class="panel blueprint">
      <h2>Plan Blueprint</h2>
      {blueprint_html}
    </section>
    <div class="footer">Hecos Action Plan Report &middot; Re-importable directly into Hecos Chat</div>
  </div>
  <script type="application/json" id="hecos-plan-data">
{embedded_json}
  </script>
</body>
</html>
"""


def serialize_plan_for_export(plan: Dict[str, Any], fmt: str = "md") -> Tuple[str, str, str]:
    """
    Serialize an Action Plan into (content_text, mime_type, suggested_filename).
    Supports:
      - fmt='md' (default): Human-readable Markdown with clean YAML frontmatter & checklist
      - fmt='html': Standalone visual/printable HTML report with embedded lossless JSON
      - fmt='yaml': Clean multiline YAML, 100% lossless
      - fmt='json': Lossless .hecos-plan.json
    """
    if not isinstance(plan, dict):
        raise ValueError("Invalid plan object")

    eff = normalize_export_format(fmt)
    filename = suggest_plan_filename(plan, eff)

    if eff == "md":
        return _serialize_markdown_export(plan), "text/markdown; charset=utf-8", filename
    if eff == "html":
        return _serialize_html_export(plan), "text/html; charset=utf-8", filename
    if eff == "yaml":
        return _serialize_yaml_export(plan), "application/x-yaml; charset=utf-8", filename

    payload = _build_canonical_payload(plan)
    json_text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    return json_text, "application/json; charset=utf-8", filename
