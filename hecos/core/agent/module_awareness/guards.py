"""
hecos/core/agent/module_awareness/guards.py
Transparent, user-configurable anti-hallucination guards strictly scoped to
Ecosystem Self-Awareness, Store Catalog Queries, and Package Acquisition.

Every guard reads its enable flag and editable prompt text from `AwarenessConfig`
(`awareness.yaml`), configured in Central Hub -> Ecosystem Self-Awareness.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger
from hecos.core.agent.trace_labeler import tr
from .config import resolve_effective_awareness_config

# 1. Fake package installation claim in assistant text
_FAKE_PKG_INSTALL_CLAIM_RE = re.compile(
    r'(?:'
    r'\bho\s+(?:appena\s+|gi[aà]\s+)?(?:ordinato\s+l[\'’]installazione|installato|scaricato\s+e\s+installato|abilitato|attivato)\s+'
    r'(?:il\s+|del\s+|lo\s+)?(?:pacchetto|modulo|plugin)\b'
    r'|\bil\s+sistema\s+ha\s+(?:gi[aà]\s+)?(?:preparato|installato)\s+il\s+pacchetto\b'
    r'|\bora\s+che\s+l[\'’]hai\s+installato\b'
    r'|\bi(?:\s+have|\'ve)?\s+(?:just\s+|already\s+)?(?:ordered\s+the\s+installation\s+of|installed|enabled)\s+(?:the\s+)?(?:package|module|plugin)\b'
    r')',
    re.IGNORECASE,
)

# 2. User asking about Store / Repository packages
_STORE_QUERY_USER_RE = re.compile(
    r'(?:'
    r'\b(?:quali|che|elenco|elenca\w*|lista|mostra\w*|vedi|controlla\w*)\b.{0,50}'
    r'\b(?:pacchett[io]|modul[io]|plugin|estension[ei])\b.{0,50}'
    r'\b(?:store|repository|repo|hpm|disponibil[ei]|installat[io]|non\s+ho\s+ancora\s+installato|disattivat[io]|aggiornament[io])\b'
    r'|\b(?:what|which|list|show)\b.{0,50}\b(?:packages?|modules?|plugins?)\b.{0,50}\b(?:store|repositor\w+|available|installed|uninstalled|hpm)\b'
    r')',
    re.IGNORECASE | re.DOTALL,
)


def _safe_fmt(template: str, **kwargs: str) -> str:
    """Safely substitute known `{placeholder}` tokens without failing on user curly braces."""
    out = template or ""
    for k, v in kwargs.items():
        out = out.replace("{" + k + "}", str(v))
    return out.strip()


def _is_module_enabled(tag_upper: str, cfg: Optional[dict]) -> bool:
    if isinstance(cfg, dict):
        if cfg.get("disable_tools", False):
            return False
        plugins_cfg = cfg.get("plugins") or {}
        if plugins_cfg.get(tag_upper, {}).get("enabled", True) is False:
            return False
    try:
        from hecos.core.system.module_loader import get_active_tags
        active = {str(t).upper() for t in (get_active_tags() or [])}
        if active and tag_upper not in active:
            return False
    except Exception:
        pass
    return True


def _did_package_acquire_succeed(accumulated_tool_results: List[Dict[str, Any]]) -> bool:
    for r in accumulated_tool_results or []:
        tag = str(r.get("tag", "")).upper()
        if tag not in ("AWARENESS", "SLASH_COMMAND"):
            continue
        out = str(r.get("output", "") or "")
        if any(
            marker in out
            for marker in (
                "INSTALLED & HOT-LOADED",
                "ENABLED & HOT-LOADED",
                "ALREADY installed and active",
                "installed successfully",
                "enabled successfully",
            )
        ):
            return True
    return False


def evaluate_ecosystem_and_live_action_guards(
    *,
    user_text: str,
    extracted_text: Optional[str],
    accumulated_tool_results: List[Dict[str, Any]],
    current_cfg: Optional[dict],
    iteration: int,
    max_iterations: int,
    retries_state: Dict[str, int],
) -> Tuple[Optional[str], Optional[str]]:
    """
    Inspect plain-text assistant responses using Awareness-scoped toggles and prompts
    from `AwarenessConfig`. Returns `(guard_prompt_to_retry, step_trace_preview)`.
    """
    if iteration >= max_iterations:
        return None, None
    u_clean = (user_text or "").strip()
    ans = (extracted_text or "").strip()
    if not u_clean or u_clean.startswith("/") or len(ans) < 15:
        return None, None

    aw_cfg = resolve_effective_awareness_config(current_cfg)
    if not aw_cfg.enabled or not aw_cfg.anti_hallucination_guards_enabled:
        return None, None

    # ── Guard 1: Fake package installation claim without real installation ──
    if (
        aw_cfg.guard_fake_install_enabled
        and (aw_cfg.guard_fake_install_prompt or "").strip()
        and retries_state.get("awareness_fake_install", 0) < 1
        and _FAKE_PKG_INSTALL_CLAIM_RE.search(ans)
        and not _did_package_acquire_succeed(accumulated_tool_results)
    ):
        retries_state["awareness_fake_install"] = retries_state.get("awareness_fake_install", 0) + 1
        logger.warning("[AGENT:AwarenessGuard] Caught fake package installation claim — forcing truthful retry.")
        return (
            aw_cfg.guard_fake_install_prompt.strip(),
            tr(
                "Rilevata falsa conferma installazione — correzione risposta",
                "Detected unexecuted install claim — correcting response",
            ),
        )

    ran_awareness = any(
        str(r.get("tag", "")).upper() in ("AWARENESS", "SLASH_COMMAND")
        and (
            "Hecos Ecosystem" in str(r.get("output", ""))
            or "Ecosystem Capability Matches" in str(r.get("output", ""))
            or "Repositories Synchronized" in str(r.get("output", ""))
            or "Available in Repositories" in str(r.get("output", ""))
        )
        for r in (accumulated_tool_results or [])
    )

    # ── Guard 2: User asked for Store / HPM packages, 0 ecosystem calls ran ─
    if (
        aw_cfg.guard_store_query_enabled
        and (aw_cfg.guard_store_query_prompt or "").strip()
        and not ran_awareness
        and retries_state.get("awareness_store", 0) < 1
        and _STORE_QUERY_USER_RE.search(u_clean)
        and _is_module_enabled("AWARENESS", current_cfg)
    ):
        retries_state["awareness_store"] = retries_state.get("awareness_store", 0) + 1
        logger.warning("[AGENT:AwarenessGuard] Store query answered without AWARENESS/slash call — forcing `/store`.")
        want_avail = bool(re.search(r'\b(?:non\s+ho\s+ancora|disponibil\w*|available|uninstalled|store)\b', u_clean, re.I))
        cmd_hint = "/store available" if want_avail else "/store all"
        return (
            _safe_fmt(aw_cfg.guard_store_query_prompt, cmd_hint=cmd_hint),
            tr("Catalogo Store non letto — eseguo /store", "Store catalog skipped — invoking /store"),
        )

    return None, None
