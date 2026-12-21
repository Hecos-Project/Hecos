"""
hecos/core/agent/guards/media_search.py
Image-gen missing-plugin, NetSearch, and Live Stream anti-hallucination guards.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger
from hecos.core.agent.traces import AgentTracer
from hecos.core.agent.trace_labeler import tr


_IMAGE_GEN_INTENT_RE = re.compile(
    r'(\b(?:genera|generami|generare|crea|creami|creare|disegna|disegnami|disegnare|'
    r'fai|fammi|fare|scatta|scattami|scattare|mandami|manda|inviami|invia|mostrami|mostra|'
    r'voglio\s+vedere|fammi\s+vedere|generate|create|draw|make|send\s+me|show\s+me|take)\b'
    r'[^\r\n]{0,45}\b(?:una?\s+tua\s+foto|una?\s+foto|foto\s+tua|selfie|immagine|immagini|'
    r'ritratto|illustrazione|disegno|photo|picture|image|portrait)\b'
    r'|\b(?:foto\s+tua|tuo\s+selfie|un\s+selfie)\b)',
    re.IGNORECASE,
)

_WEB_SEARCH_EXCLUSION_RE = re.compile(
    r'\b(?:cerca|cercami|cercare|trova|trovami|trovare|search|find|google|duckduckgo|searxng|'
    r'sul\s+web|in\s+rete|su\s+internet|online|webcam)\b',
    re.IGNORECASE,
)

_NETSEARCH_REQUEST_RE = re.compile(
    r'(?:'
    r'\b(?:cerca|cercami|cercare|trova|trovami|trovare|ricerca|recupera|scova|scarica|'
    r'search|find|look\s+up|fetch|scrape|browse)\b'
    r'.{0,60}\b(?:su\s+internet|in\s+rete|sul\s+web|online|web|video|filmat[io]|clip|'
    r'foto\s+e\s+video|immagini\s+e\s+video|foto\s+di|immagini\s+di|materiale|fonti|'
    r'notizie|articoli|documenti|pdf|torrent|archivi|siti?|link|onion|dark\s*web|osint|avvistament[io])\b'
    r'|\b(?:foto\s+e\s+video|immagini\s+e\s+video|video\s+e\s+foto|avvistament[io]|'
    r'cerca\s+sul\s+web|cerca\s+online|cerca\s+in\s+rete|trova\s+online)\b'
    r')',
    re.IGNORECASE | re.DOTALL,
)


def is_uninstalled_image_gen_request(user_text: str) -> bool:
    """Return True when the user asks for AI image/photo generation while `image_gen` plugin is inactive."""
    if not user_text or not isinstance(user_text, str):
        return False
    clean = user_text.strip()
    if clean.startswith("/"):
        return False
    if _WEB_SEARCH_EXCLUSION_RE.search(clean):
        return False
    if not _IMAGE_GEN_INTENT_RE.search(clean):
        return False
    try:
        from hecos.core.llm.prompt_builder import _is_image_gen_plugin_active
        return not _is_image_gen_plugin_active()
    except Exception:
        return False


def emit_missing_image_gen_warning() -> None:
    """Emit trace steps and UI action box informing that `image_gen` is not installed."""
    logger.warning("[AGENT] User requested image/photo generation, but 'image_gen' plugin is not installed.")
    err_step = AgentTracer.start_step(
        kind="error",
        label=tr("Pacchetto 'image_gen' non installato", "Package 'image_gen' is not installed"),
        icon="fa-triangle-exclamation",
        level="error",
        module_name=tr("Generazione Immagine", "Image Generation"),
    )
    AgentTracer.finish_step(
        err_step,
        status="error",
        result_preview=tr("Disponibile nello Store / HPM", "Available in Store / HPM"),
    )
    try:
        AgentTracer.emit_action(
            "IMAGE_GEN",
            "missing_plugin",
            "Plugin 'image_gen' is not installed (available in Store / HPM)",
        )
    except Exception:
        pass


def are_netsearch_tools_enabled(cfg: Optional[dict]) -> bool:
    """Return True if Net Search tools or direct search commands are enabled in config."""
    if not isinstance(cfg, dict):
        return True
    if cfg.get("disable_tools", False):
        return False
    plugins_cfg = cfg.get("plugins") or {}
    if plugins_cfg.get("NETSEARCH", {}).get("enabled", True) is False:
        return False
    try:
        from hecos.modules.net_search.search.config import is_netsearch_package_enabled
        if not is_netsearch_package_enabled():
            return False
    except Exception:
        pass
    pctrl = cfg.get("payload_control") or {}
    if not pctrl.get("send_tools", True):
        return True
    mode = str(pctrl.get("tool_selection_mode") or "all").strip().lower()
    if mode != "custom":
        return True
    selected = {str(x).strip() for x in (pctrl.get("selected_tools") or [])}
    return any(s.startswith("NETSEARCH__") or s == "NETSEARCH" for s in selected)


def detect_unexecuted_netsearch_request(user_text: Optional[str], assistant_text: Optional[str]) -> bool:
    """Return True when user asked to search online/media and assistant replied without searching."""
    if not user_text or not isinstance(user_text, str):
        return False
    clean_u = user_text.strip()
    if not clean_u or clean_u.startswith("/"):
        return False
    if not _NETSEARCH_REQUEST_RE.search(clean_u):
        return False
    ans = (assistant_text or "").strip()
    if len(ans) < 20:
        return False
    if "[[HSEARCH:" in ans or "[[HMEDIA:" in ans:
        return False
    return True


def get_netsearch_unexecuted_guard_message() -> Optional[str]:
    """Read the configurable Net Search anti-hallucination guard prompt (None if disabled)."""
    try:
        from hecos.modules.net_search.search.config import get_ai_prompts_config
        ai_cfg = get_ai_prompts_config()
        if not ai_cfg.get("enable_unexecuted_guard", True):
            return None
        msg = str(ai_cfg.get("unexecuted_guard_prompt") or "").strip()
        return msg or None
    except Exception:
        return None


def check_stream_guard(
    extracted_text: Optional[str],
    accumulated_tool_results: List[Dict[str, Any]],
    iteration: int,
    max_iterations: int,
    retries_state: Dict[str, int],
) -> Optional[Tuple[str, str]]:
    """Catch hallucinated stream-control status badges emitted without running stream tools."""
    fake_stream_claim = any(
        tok in (extracted_text or "")
        for tok in ("📺 Tuned to", "Launched in VLC Desktop", "⏹️ Live Stream stopped")
    )
    stream_tool_already_ran = any(
        r.get("action") in ("stream_control", "stream_search")
        or "📺 Tuned to" in str(r.get("output", ""))
        or "Live Stream stopped" in str(r.get("output", ""))
        for r in accumulated_tool_results
    )
    if (
        fake_stream_claim
        and not stream_tool_already_ran
        and retries_state.get("stream", 0) < 1
        and iteration < max_iterations
    ):
        retries_state["stream"] = retries_state.get("stream", 0) + 1
        logger.warning("[AGENT] Caught unexecuted stream status badge hallucination — forcing tool retry.")
        return (
            "[SYSTEM GUARD]: You wrote a fake '📺 Tuned to...' text line without actually calling any tool, "
            "so VLC/player was NOT changed. Emit `NETSEARCH__stream_control(action='play', query='<requested channel>', category='tv')` "
            "(or `/canale <channel>` on its own line) NOW to execute it for real.",
            tr("Rilevato falso stato streaming — richiamo il tool", "Detected unexecuted stream badge — retrying tool call"),
        )
    return None


def check_netsearch_guard(
    user_text: str,
    extracted_text: Optional[str],
    accumulated_tool_results: List[Dict[str, Any]],
    current_cfg: Optional[dict],
    iteration: int,
    max_iterations: int,
    retries_state: Dict[str, int],
) -> Optional[Tuple[str, str]]:
    """Force NetSearch tool invocation if the assistant skipped a requested online search."""
    netsearch_already_ran = any(
        str(r.get("tag", "")).upper() in ("NETSEARCH", "SLASH_COMMAND")
        or "[[HSEARCH:" in str(r.get("output", ""))
        or "[[HMEDIA:" in str(r.get("output", ""))
        for r in accumulated_tool_results
    )
    if (
        not netsearch_already_ran
        and retries_state.get("netsearch", 0) < 1
        and iteration < max_iterations
        and are_netsearch_tools_enabled(current_cfg)
        and detect_unexecuted_netsearch_request(user_text, extracted_text)
    ):
        guard_msg = get_netsearch_unexecuted_guard_message()
        if guard_msg:
            retries_state["netsearch"] = retries_state.get("netsearch", 0) + 1
            logger.warning("[AGENT] Caught unexecuted Net Search request — forcing real search tool retry.")
            return (
                guard_msg,
                tr("Ricerca non eseguita — richiamo Net Search", "Search skipped — retrying with Net Search"),
            )
    return None
