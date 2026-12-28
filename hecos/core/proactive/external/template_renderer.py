"""
hecos/core/proactive/external/template_renderer.py
Optional HPM Templates library bridge with channel compatibility guards
and cleanup of leftover unrendered `{{ var }}` placeholders.
"""
from __future__ import annotations

import importlib
import re
from typing import Any, Dict, Tuple

from hecos.core.logging import logger


def load_templates_store() -> Any:
    for mod_path in ("hecos.hpm.libraries.templates.store", "hecos.hpm.templates.store"):
        try:
            return importlib.import_module(mod_path)
        except ImportError:
            continue
    return None


def _is_html_text(txt: str) -> bool:
    low = (txt or "").lower()
    return any(tok in low for tok in ("<html", "<body", "<!doctype html"))


def apply_template(
    template_id: str,
    subject: str,
    message: str,
    variables: Dict[str, Any],
    *,
    target_channel: str = "",
) -> Tuple[str, str, bool]:
    """
    Render an optional HPM Templates library template; falls back cleanly to plain text.
    Checks channel compatibility (`email` templates only apply to email; `telegram`/`whatsapp`
    only to matching platform) and strips leftover unrendered `{{ var }}` placeholders.
    """
    if not template_id:
        return subject, message, _is_html_text(message)
    tpl_store = load_templates_store()
    if tpl_store is None:
        logger.debug("PROACTIVE:EXT", f"Templates store unavailable; skipping template '{template_id}'.")
        return subject, message, _is_html_text(message)
    try:
        tpl_meta = tpl_store.get_template(template_id) if hasattr(tpl_store, "get_template") else None
        tpl_ch = str((tpl_meta or {}).get("channel") or "all").strip().lower()
        tgt = str(target_channel or "").strip().lower()
        if tgt and tpl_ch and tpl_ch != "all" and tpl_ch != tgt:
            logger.debug(
                "PROACTIVE:EXT",
                f"Template '{template_id}' skipped for target_channel='{tgt}' (template channel='{tpl_ch}').",
            )
            return subject, message, _is_html_text(message)

        rendered = tpl_store.render_template(template_id, variables=variables)
        if not rendered:
            logger.debug("PROACTIVE:EXT", f"Template '{template_id}' returned empty render; using plain text.")
            return subject, message, _is_html_text(message)
        if rendered:
            out_subj = str(rendered.get("subject") or subject)
            header = str(rendered.get("header") or "").strip()
            footer = str(rendered.get("footer") or "").strip()
            if tgt == "email" or (not tgt and rendered.get("body_html")):
                out_body = str(rendered.get("body_html") or rendered.get("body_text") or message)
                is_html = bool(rendered.get("body_html")) or _is_html_text(out_body)
                logger.debug(
                    "PROACTIVE:EXT",
                    f"Template '{template_id}' rendered for '{tgt or 'default'}' (is_html={is_html}, len={len(out_body)}).",
                )
                return out_subj, out_body, is_html
            body_txt = str(rendered.get("body_text") or message).strip()
            parts = [p for p in (header, body_txt, footer) if p]
            combined = "\n\n".join(parts) if parts else message
            combined = re.sub(r"\{\{\s*[a-zA-Z0-9_]+\s*\}\}", "", combined)
            combined = re.sub(r"[ \t]{2,}", " ", combined)
            combined = re.sub(r"\n{3,}", "\n\n", combined).strip()
            final_body = combined or message
            logger.debug(
                "PROACTIVE:EXT",
                f"Template '{template_id}' rendered for '{tgt or 'default'}' (plain text, len={len(final_body)}).",
            )
            return out_subj, final_body, False
    except Exception as exc:
        logger.warning(f"[PROACTIVE:EXT] Template '{template_id}' render skipped: {exc}")
    return subject, message, _is_html_text(message)
