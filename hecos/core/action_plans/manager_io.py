"""
hecos/core/action_plans/manager_io.py
Plan summary/blueprint formatting, fallback synthesis, and export/import mixin for ActionPlanManager.
"""

from __future__ import annotations

import time
from typing import Any, Dict, Optional

from hecos.core.action_plans.events import emit_plan_event
from hecos.core.action_plans.models import (
    ACTIVE_PLAN_STATUSES,
    compute_plan_progress,
    new_plan_dict,
)
from hecos.core.action_plans.store import find_latest_plan_for_source, save_plan


def resolve_active_session_context() -> Dict[str, Any]:
    """Inspect active TraceSession (if any) without creating UI coupling."""
    try:
        from hecos.core.agent.trace_session import get_active_session
        sess = get_active_session()
        if sess is not None:
            t_cfg = getattr(sess, "config", None) or {}
            return {
                "session_id": str(sess.session_id or ""),
                "has_trace_callback": sess.trace_callback is not None,
                "state_manager": sess.state_manager,
                "turn_plan_only": bool(isinstance(t_cfg, dict) and t_cfg.get("_turn_plan_only")),
                "turn_revise_plan_id": str(t_cfg.get("_turn_revise_plan_id") or "").strip() if isinstance(t_cfg, dict) else "",
                "turn_config": t_cfg if isinstance(t_cfg, dict) else {},
            }
    except Exception:
        pass
    return {
        "session_id": "",
        "has_trace_callback": False,
        "state_manager": None,
        "turn_plan_only": False,
        "turn_revise_plan_id": "",
        "turn_config": {},
    }


class _ActionPlanFormatIOMixin:
    """Mixin supplying plan formatting, markdown fallback synthesis, and export/import."""

    @staticmethod
    def format_plan_summary(plan: Dict[str, Any]) -> str:
        """Format compact multi-step checklist summary for LLM prompts and tool outputs."""
        if not isinstance(plan, dict):
            return ""
        prog = compute_plan_progress(plan)
        rev = int(plan.get("revision") or 1)
        rev_suffix = f", rev=v{rev}" if rev > 1 else ""
        lines = [
            f"Action Plan [{plan.get('plan_id')}] — {plan.get('title')} "
            f"(status={plan.get('status')}{rev_suffix}, progress={prog['done']}/{prog['total']} · {prog['percent']}%):"
        ]
        icons = {"done": "[✓]", "running": "[▶]", "failed": "[✗]", "skipped": "[-]", "pending": "[ ]"}
        for s in plan.get("steps") or []:
            mark = icons.get(s.get("status", "pending"), "[ ]")
            files_list = s.get("files") or []
            files_part = f" [files: {', '.join(files_list[:4])}]" if files_list else ""
            note = f" — {s['notes']}" if s.get("notes") else ""
            lines.append(f"  {mark} Step {s['index']}: {s['title']}{files_part}{note}")
        return "\n".join(lines)

    @staticmethod
    def format_plan_blueprint_for_coder(plan: Dict[str, Any], max_chars: int = 5500) -> str:
        """Format both checklist status and architectural blueprint for Coder execution turns."""
        if not isinstance(plan, dict):
            return ""
        summary = ActionPlanManager.format_plan_summary(plan)
        blueprint_parts = []
        goal = str(plan.get("goal") or "").strip()
        md = str(plan.get("plan_markdown") or "").strip()
        verif = str(plan.get("verification_plan") or "").strip()

        if md:
            blueprint_parts.append(md)
        else:
            if goal:
                blueprint_parts.append(f"Goal: {goal}")
            detail_lines = []
            for s in plan.get("steps") or []:
                files = s.get("files") or []
                det = str(s.get("details") or "").strip()
                if files or det:
                    line = f"- Step {s.get('index')} ({s.get('title')}):"
                    if files:
                        line += f" files={', '.join(files)}"
                    if det:
                        line += f" | {det}"
                    detail_lines.append(line)
            if detail_lines:
                blueprint_parts.append("Step Specifications:\n" + "\n".join(detail_lines))

        if verif and verif.lower()[:40] not in "\n".join(blueprint_parts).lower():
            blueprint_parts.append(f"Verification Plan:\n{verif}")

        blueprint_text = "\n\n".join(p for p in blueprint_parts if p.strip()).strip()
        if not blueprint_text:
            return summary

        budget = max(800, int(max_chars or 5500) - len(summary) - 80)
        if len(blueprint_text) > budget:
            blueprint_text = blueprint_text[:budget].rstrip() + "\n... [blueprint truncated for context budget]"

        return (
            f"{summary}\n\n"
            f"### ARCHITECTURAL BLUEPRINT (FOLLOW THESE SPECS) ###\n"
            f"{blueprint_text}"
        )

    def ensure_fallback_plan_from_text(
        self,
        *,
        user_text: str,
        assistant_text: str,
        source_id: str = "",
    ) -> Optional[Dict[str, Any]]:
        """
        Extract numbered/bulleted steps from plain assistant text when Plan-Only mode was requested
        but the model responded in markdown without calling `ACTION_PLANS__create_plan`.
        Preserves the full markdown blueprint so the UI and Coder keep all architectural detail.
        """
        import re

        raw = str(assistant_text or "").strip()
        if not raw:
            return None

        extracted_steps = []
        for line in raw.splitlines():
            clean = line.strip()
            if not clean or clean.startswith("```"):
                continue
            m = re.match(r"^(?:(?:\d+|[a-zA-Z])[.)]|[-*•]|#{2,4}\s+(?:Step\s+\d+[:.-]?|\d+[.)]))\s+(.+)$", clean, re.IGNORECASE)
            if m:
                step_txt = re.sub(r"\*\*([^*]+)\*\*", r"\1", m.group(1)).strip()
                if len(step_txt) >= 5 and len(extracted_steps) < 12:
                    extracted_steps.append(step_txt[:220])

        if len(extracted_steps) < 2:
            # Fallback: construct basic 3-step structure from the user request
            clean_req = re.sub(r"^/\w+\s*", "", str(user_text or "").strip()).strip()
            short_req = (clean_req[:120] + "...") if len(clean_req) > 120 else (clean_req or "Requested task")
            extracted_steps = [
                f"Analyze requirements and project structure for: {short_req}",
                "Implement core modules and application files in workspace",
                "Run syntax/test verification and summarize generated file links",
            ]

        clean_title = re.sub(r"^/\w+\s*", "", str(user_text or "").strip()).strip()
        title = (clean_title[:90] if clean_title else "Execution Plan")

        ctx = resolve_active_session_context()
        revise_target = str(ctx.get("turn_revise_plan_id") or "").strip()
        if revise_target:
            res = self.revise_plan(
                plan_id=revise_target,
                plan_markdown=raw,
                steps=extracted_steps,
                revision_note=clean_title[:240] or "Revised from text response",
                source_id=source_id,
                keep_awaiting_approval=True,
            )
            return res.get("plan") if isinstance(res, dict) else None

        res = self.create_plan(
            title=title,
            steps=extracted_steps,
            scope="agent",
            source_id=source_id,
            plan_markdown=raw,
            require_approval=True,
            wait_for_approval=False,
            metadata={"plan_only": True, "auto_extracted": True},
        )
        return res.get("plan") if isinstance(res, dict) else None

    def export_plan(self, plan_id: str, fmt: str = "md") -> Dict[str, Any]:
        """Serialize an existing plan for export as Markdown (.md), HTML (.html), YAML (.yaml), or JSON (.json)."""
        from hecos.core.action_plans.io_codec import normalize_export_format, serialize_plan_for_export

        plan = self.get_plan(plan_id=plan_id)
        if not plan:
            return {"ok": False, "error": f"Plan '{plan_id}' not found"}
        clean_fmt = normalize_export_format(fmt)
        content, mime, filename = serialize_plan_for_export(plan, fmt=clean_fmt)
        return {
            "ok": True,
            "plan_id": plan["plan_id"],
            "format": clean_fmt,
            "mime": mime,
            "filename": filename,
            "content": content,
        }

    def import_plan(
        self,
        *,
        content: Optional[str] = None,
        file_path: Optional[str] = None,
        filename: str = "",
        source_id: str = "",
        scope: str = "agent",
        reset_progress: bool = False,
    ) -> Dict[str, Any]:
        """Import a saved JSON (.hecos-plan.json / .json) or Markdown (.md) plan into the session."""
        import os
        from hecos.core.action_plans.io_codec import parse_imported_plan_content

        raw_text = content
        eff_filename = str(filename or "").strip()
        if file_path:
            if not os.path.isfile(file_path):
                return {"ok": False, "error": f"File not found: {file_path}"}
            if not eff_filename:
                eff_filename = os.path.basename(file_path)
            with open(file_path, "r", encoding="utf-8-sig") as fh:
                raw_text = fh.read()

        if not raw_text or not str(raw_text).strip():
            return {"ok": False, "error": "Empty plan content"}

        try:
            parsed = parse_imported_plan_content(
                str(raw_text),
                filename=eff_filename,
                reset_progress=bool(reset_progress),
            )
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}

        ctx = resolve_active_session_context()
        eff_source = str(source_id or ctx["session_id"] or "").strip()

        meta = dict(parsed.get("metadata") or {})
        meta["plan_only"] = True
        if eff_filename:
            meta["imported_from"] = eff_filename
        if file_path:
            meta["imported_path"] = os.path.abspath(file_path)

        plan = new_plan_dict(
            title=parsed["title"],
            steps=parsed["steps"],
            scope=scope,
            source_id=eff_source,
            plan_mode="plan_only",
            status="awaiting_approval",
            goal=parsed.get("goal", ""),
            plan_markdown=parsed.get("plan_markdown", ""),
            verification_plan=parsed.get("verification_plan", ""),
            metadata=meta,
        )
        plan["revision"] = max(1, int(parsed.get("revision") or 1))
        history = list(parsed.get("revision_history") or [])
        history.append({
            "revision": plan["revision"],
            "note": f"Imported from {eff_filename or 'file'}",
            "timestamp": time.time(),
        })
        plan["revision_history"] = history[-20:]

        with self._lock:
            if eff_source:
                prev = find_latest_plan_for_source(
                    eff_source, scope=scope, statuses=ACTIVE_PLAN_STATUSES, base_dir=self.base_dir
                )
                if prev and prev.get("plan_id") != plan["plan_id"]:
                    prev["status"] = "cancelled"
                    prev["summary"] = f"Superseded by imported plan {plan['plan_id']}"
                    prev["updated_at"] = time.time()
                    save_plan(prev, base_dir=self.base_dir)
            save_plan(plan, base_dir=self.base_dir)

        emit_plan_event("imported", plan)
        return {"ok": True, "plan": plan, "filename": eff_filename}
