"""
hecos/core/action_plans/io_import.py
Multi-format Import / Parse helpers for Hecos Action Plans (.md, .html, .yaml, .json).
"""

from __future__ import annotations

import html as html_mod
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

import yaml

from hecos.core.action_plans.io_export import (
    _CHECKBOX_RE,
    _FILE_TAG_RE,
    _FRONTMATTER_RE,
    _HEADING_STEP_RE,
    _HTML_EMBEDDED_JSON_RE,
    _NUMBERED_RE,
    _strip_checklist_section,
)
from hecos.core.action_plans.models import normalize_step_status, normalize_steps


def _extract_section(md: str, heading_keywords: Tuple[str, ...]) -> str:
    """Extract body of the first level-2 Markdown section matching any keyword."""
    lines = md.splitlines()
    capturing = False
    collected: List[str] = []
    for line in lines:
        m = re.match(r"^\s*##\s+(.+?)\s*$", line)
        if m:
            if capturing:
                break
            heading = m.group(1).strip().lower()
            if any(k in heading for k in heading_keywords):
                capturing = True
                continue
        elif capturing:
            collected.append(line)
    return "\n".join(collected).strip()


def _extract_file_tags(text: str) -> List[str]:
    found: List[str] = []
    seen = set()
    for m in _FILE_TAG_RE.finditer(text or ""):
        tag = m.group("tag").upper()
        path = m.group("path").strip().strip("`").strip("*").strip()
        if not path:
            continue
        item = f"[{tag}] {path}"
        if item not in seen:
            seen.add(item)
            found.append(item)
    return found


def _strip_step_prefix(text: str) -> str:
    clean = str(text or "").strip()
    clean = re.sub(r"^\*\*Step\s+\d+[:.)]?\*\*\s*", "", clean, flags=re.IGNORECASE)
    clean = re.sub(r"^Step\s+\d+[:.)]\s*", "", clean, flags=re.IGNORECASE)
    clean = re.sub(r"^\*\*(.+?)\*\*\s*(?:—|-|:)\s*", r"\1 — ", clean)
    return clean.strip()


def _parse_frontmatter(raw: str) -> Tuple[Dict[str, Any], str]:
    """Extract optional leading YAML frontmatter (`--- ... ---`) and return (meta, body)."""
    m = _FRONTMATTER_RE.match(raw)
    if not m:
        return {}, raw
    try:
        parsed = yaml.safe_load(m.group("yaml"))
        meta = parsed if isinstance(parsed, dict) else {}
    except Exception:
        meta = {}
    return meta, raw[m.end():].strip()


def _parse_markdown_plan(md_text: str, filename: str = "") -> Dict[str, Any]:
    """Parse a Markdown Action Plan (Hecos frontmatter or external/Antigravity MD) into structured fields."""
    raw_full = str(md_text or "").replace("\r\n", "\n").strip()
    if not raw_full:
        raise ValueError("Markdown file is empty")

    fm, raw = _parse_frontmatter(raw_full)
    if not raw:
        raise ValueError("Markdown file has no content body")

    # 1. Title from frontmatter or first H1 heading or filename stem
    title = str(fm.get("title") or "").strip()
    if not title:
        for line in raw.splitlines():
            m = re.match(r"^\s*#\s+(.+?)\s*$", line)
            if m:
                title = m.group(1).strip()
                title = re.sub(r"\s*(?:\*\(v\d+\)\*|·\s*\*\*v\d+\*\*|\(v\d+\))\s*$", "", title).strip()
                break
    if not title:
        stem = os.path.splitext(os.path.basename(filename or ""))[0]
        title = re.sub(r"[_\-]+", " ", stem).strip().title() or "Imported Action Plan"

    try:
        revision = max(1, int(fm.get("revision") or 1))
    except Exception:
        revision = 1

    # 2. Goal & Verification sections
    goal = _extract_section(raw, ("goal", "obiettivo", "overview", "scopo", "summary"))
    verification = _extract_section(raw, ("verification", "verifica", "testing", "test plan", "consistency checks"))

    # 3. Extract steps from Execution Checklist (supporting indented Files/Details/Notes),
    #    or checkbox bullets, or ### headings, or numbered lists.
    steps: List[Dict[str, Any]] = []

    checklist_sec = _extract_section(raw, ("execution checklist", "checklist", "steps", "piano", "tasks"))
    scan_source = checklist_sec if checklist_sec else raw

    # Pass A: Markdown task checkboxes (- [ ] / - [x]) with optional indented sub-bullets
    cur_cb: Optional[Dict[str, Any]] = None
    for line in scan_source.splitlines():
        m = _CHECKBOX_RE.match(line)
        if m:
            if cur_cb:
                steps.append(cur_cb)
            mark = m.group("mark").lower()
            body = _strip_step_prefix(m.group("text"))
            if not body:
                cur_cb = None
                continue
            status = "done" if mark == "x" else ("skipped" if mark in ("-", "~") else "pending")
            files = _extract_file_tags(body)
            clean_title = _FILE_TAG_RE.sub("", body).strip(" —-:")
            if not clean_title:
                clean_title = body
            cur_cb = {
                "title": clean_title[:280],
                "status": status,
                "files": files,
                "details": "",
                "notes": "",
            }
            continue

        if cur_cb is not None and re.match(r"^\s{2,}[-*•]\s+", line):
            sub_txt = re.sub(r"^\s*[-*•]\s+", "", line).strip()
            fm_sub = re.match(r"^\*\*Files:\*\*\s*(.+)$", sub_txt, re.IGNORECASE)
            dm_sub = re.match(r"^\*\*Details:\*\*\s*(.+)$", sub_txt, re.IGNORECASE)
            nm_sub = re.match(r"^\*\*Notes?:\*\*\s*(.+)$", sub_txt, re.IGNORECASE)
            if fm_sub:
                raw_files = fm_sub.group(1)
                tagged = _extract_file_tags(raw_files)
                if tagged:
                    for f in tagged:
                        if f not in cur_cb["files"]:
                            cur_cb["files"].append(f)
                else:
                    for tok in re.findall(r"`([^`]+)`", raw_files):
                        if tok.strip() and tok.strip() not in cur_cb["files"]:
                            cur_cb["files"].append(tok.strip())
            elif dm_sub:
                cur_cb["details"] = dm_sub.group(1).strip()[:1200]
            elif nm_sub:
                cur_cb["notes"] = nm_sub.group(1).strip().strip("*")[:800]
            else:
                for f in _extract_file_tags(sub_txt):
                    if f not in cur_cb["files"]:
                        cur_cb["files"].append(f)
    if cur_cb:
        steps.append(cur_cb)

    # Pass B: ### headings (common in Antigravity / Hecos Proposed Changes / Shot Sequences)
    if not steps:
        lines = raw.splitlines()
        cur_step: Optional[Dict[str, Any]] = None
        in_verif = False
        for line in lines:
            h2 = re.match(r"^\s*##\s+(.+?)\s*$", line)
            if h2:
                if cur_step:
                    steps.append(cur_step)
                    cur_step = None
                h2_low = h2.group(1).strip().lower()
                in_verif = any(k in h2_low for k in ("verification", "verifica", "goal", "obiettivo"))
                continue
            if in_verif:
                continue
            hm = _HEADING_STEP_RE.match(line)
            if hm:
                if cur_step:
                    steps.append(cur_step)
                heading_text = _strip_step_prefix(hm.group("text"))
                cur_step = {
                    "title": heading_text[:280],
                    "status": "pending",
                    "files": _extract_file_tags(heading_text),
                    "details": "",
                }
                continue
            if cur_step is not None:
                found_files = _extract_file_tags(line)
                if found_files:
                    for f in found_files:
                        if f not in cur_step["files"]:
                            cur_step["files"].append(f)
                stripped = line.strip()
                if stripped and not stripped.startswith("```") and not cur_step["details"]:
                    plain = re.sub(r"^[-*•]\s*", "", stripped)
                    plain = re.sub(r"^\*\*(?:Details|Files|Note|Notes)\s*:\*\*\s*", "", plain, flags=re.IGNORECASE)
                    if plain and not _FILE_TAG_RE.match(plain):
                        cur_step["details"] = plain[:400]
        if cur_step:
            steps.append(cur_step)

    # Pass C: Numbered lines (1. ..., 2. ...)
    if not steps:
        for line in scan_source.splitlines():
            m = _NUMBERED_RE.match(line)
            if not m:
                continue
            body = _strip_step_prefix(m.group("text"))
            if body:
                steps.append({
                    "title": body[:280],
                    "status": "pending",
                    "files": _extract_file_tags(body),
                })

    # Pass D: Fallback single step so any valid Markdown document imports cleanly
    if not steps:
        steps = [{
            "title": f"Implement {title}",
            "status": "pending",
            "files": _extract_file_tags(raw)[:8],
            "details": goal[:300] if goal else "",
        }]

    # Keep clean blueprint Markdown without duplicated Execution Checklist tail if body exists above it
    stripped_body = _strip_checklist_section(raw)
    clean_blueprint = stripped_body if stripped_body else raw

    return {
        "title": title[:220],
        "goal": goal[:1500],
        "plan_markdown": clean_blueprint[:24000],
        "verification_plan": verification[:3000],
        "revision": revision,
        "revision_history": [],
        "steps": normalize_steps(steps),
        "metadata": {"imported_format": "md"},
    }


def _sanitize_imported_steps(raw_steps: Any, reset_progress: bool = False) -> List[Dict[str, Any]]:
    steps = normalize_steps(raw_steps)
    if not steps:
        return []
    all_finished = all(s.get("status") in ("done", "skipped") for s in steps)
    for st in steps:
        if reset_progress or all_finished:
            st["status"] = "pending"
        else:
            norm = normalize_step_status(st.get("status"))
            st["status"] = "pending" if norm in ("running", "failed") else norm
    return steps


def _parse_structured_dict(
    data: Dict[str, Any],
    *,
    filename: str = "",
    imported_format: str = "json",
    reset_progress: bool = False,
) -> Dict[str, Any]:
    plan_obj = data.get("plan") if isinstance(data.get("plan"), dict) else data
    title = str(plan_obj.get("title") or "").strip()
    goal = str(plan_obj.get("goal") or "").strip()
    plan_md = str(plan_obj.get("plan_markdown") or "").strip()
    verif = str(plan_obj.get("verification_plan") or "").strip()
    raw_steps = plan_obj.get("steps")
    steps = _sanitize_imported_steps(raw_steps, reset_progress=reset_progress)

    if not steps and plan_md:
        parsed_md = _parse_markdown_plan(plan_md, filename=filename)
        steps = _sanitize_imported_steps(parsed_md["steps"], reset_progress=reset_progress)
        if not title:
            title = parsed_md["title"]
        if not goal:
            goal = parsed_md["goal"]
        if not verif:
            verif = parsed_md["verification_plan"]

    if not steps:
        raise ValueError(f"{imported_format.upper()} plan contains no steps and no parseable plan_markdown")

    if not title:
        stem = os.path.splitext(os.path.basename(filename or ""))[0]
        stem = re.sub(r"\.hecos-plan$", "", stem, flags=re.IGNORECASE)
        title = re.sub(r"[_\-]+", " ", stem).strip().title() or "Imported Action Plan"

    rev = max(1, int(plan_obj.get("revision") or 1))
    history = list(plan_obj.get("revision_history") or [])
    meta = dict(plan_obj.get("metadata") or {})
    meta["imported_format"] = imported_format
    if plan_obj.get("plan_id"):
        meta["imported_source_plan_id"] = str(plan_obj.get("plan_id"))

    return {
        "title": title[:220],
        "goal": goal[:1500],
        "plan_markdown": plan_md[:24000],
        "verification_plan": verif[:3000],
        "revision": rev,
        "revision_history": history[-20:],
        "steps": steps,
        "metadata": meta,
    }


def _parse_html_plan(html_text: str, *, filename: str = "", reset_progress: bool = False) -> Dict[str, Any]:
    """Parse an exported Hecos HTML report (lossless via embedded JSON) or generic HTML fallback."""
    m = _HTML_EMBEDDED_JSON_RE.search(html_text or "")
    if m:
        raw_json = m.group("json").strip().replace("<\\/", "</")
        try:
            data = json.loads(raw_json)
            if isinstance(data, dict):
                return _parse_structured_dict(
                    data,
                    filename=filename,
                    imported_format="html",
                    reset_progress=reset_progress,
                )
        except Exception as exc:
            raise ValueError(f"Corrupted embedded Hecos plan data in HTML: {exc}") from exc

    # Fallback: parse arbitrary HTML document headings & list items
    title_m = re.search(r"<h1[^>]*>(.*?)</h1>", html_text, re.IGNORECASE | re.DOTALL)
    title = html_mod.unescape(re.sub(r"<[^>]+>", "", title_m.group(1))).strip() if title_m else ""
    li_items = [
        html_mod.unescape(re.sub(r"<[^>]+>", "", x)).strip()
        for x in re.findall(r"<li[^>]*>(.*?)</li>", html_text, re.IGNORECASE | re.DOTALL)
    ]
    li_items = [x for x in li_items if x]
    md_synth = f"# {title or 'Imported HTML Plan'}\n\n" + "\n".join(f"- [ ] {x}" for x in li_items)
    parsed = _parse_markdown_plan(md_synth, filename=filename)
    parsed["steps"] = _sanitize_imported_steps(parsed["steps"], reset_progress=reset_progress)
    parsed["metadata"]["imported_format"] = "html"
    return parsed


def parse_imported_plan_content(
    content: str,
    *,
    filename: str = "",
    reset_progress: bool = False,
) -> Dict[str, Any]:
    """
    Parse an imported Action Plan from Markdown (.md), HTML (.html), YAML (.yaml/.yml), or JSON (.json).
    Raises ValueError with a clear message if the content is empty or malformed.
    """
    text = str(content or "").lstrip("\ufeff").strip()
    if not text:
        raise ValueError("Imported plan file is empty")

    ext = os.path.splitext(filename or "")[1].lower()

    # 1. HTML (.html / .htm or embedded hecos-plan-data / <!DOCTYPE html>)
    if ext in (".html", ".htm") or text.lower().startswith(("<!doctype html", "<html")) or _HTML_EMBEDDED_JSON_RE.search(text):
        return _parse_html_plan(text, filename=filename, reset_progress=reset_progress)

    # 2. JSON (.json or starts with '{')
    if ext == ".json" or text.startswith("{"):
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            if ext == ".json":
                raise ValueError(f"Invalid JSON plan file: {exc}") from exc
            data = None
        if isinstance(data, dict):
            return _parse_structured_dict(
                data,
                filename=filename,
                imported_format="json",
                reset_progress=reset_progress,
            )

    # 3. YAML (.yaml / .yml)
    if ext in (".yaml", ".yml"):
        try:
            data = yaml.safe_load(text)
        except Exception as exc:
            raise ValueError(f"Invalid YAML plan file: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("YAML plan file must contain a mapping object")
        return _parse_structured_dict(
            data,
            filename=filename,
            imported_format="yaml",
            reset_progress=reset_progress,
        )

    # 4. Markdown (.md or general text)
    parsed = _parse_markdown_plan(text, filename=filename)
    parsed["steps"] = _sanitize_imported_steps(parsed["steps"], reset_progress=reset_progress)
    return parsed
