"""
hecos/core/agent/guards/vision_guard.py
Anti-hallucination guard preventing plain-text visual fabrication (claiming to see the
user, webcam, or screen, or describing the AI's own avatar instead of inspecting a frame)
when WEBCAM tools are active and no image/snapshot was acquired in the current turn.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger
from hecos.core.agent.trace_labeler import tr

_SCREEN_VISION_QUERY_RE = re.compile(
    r"(?:"
    r"\b(?:guarda|analizza|vedi|osserva|leggi)\b[^\r\n]{0,30}\b(?:schermo|monitor|screen|display|desktop)\b"
    r"|\b(?:cosa\s+(?:c['’]è|vedi)|what(?:'s|\s+is))\s+(?:sul(?:lo)?|nel(?:lo)?|on)\s+(?:mio\s+|my\s+)?(?:schermo|monitor|screen|display|desktop)\b"
    r"|\b(?:look\s+at|check|see)\s+(?:my\s+)?(?:screen|monitor|desktop)\b"
    r")",
    re.IGNORECASE,
)

_WEBCAM_VISION_QUERY_RE = re.compile(
    r"(?:"
    r"\b(?:mi\s+vedi|riesci\s+a\s+vedermi|puoi\s+vedermi|can\s+you\s+see\s+me|do\s+you\s+see\s+me)\b"
    r"|\b(?:guarda(?:mi)?|osserva(?:mi)?|vedi(?:mi)?|look\s+at\s+me)\b(?:[^\r\n]{0,35}\b(?:webcam|cam|camera|fotocamera|bene|ora|adesso)\b|\s*[?!.]*$)"
    r"|\b(?:nella|dalla|in|via|tramite)\s+(?:webcam|videocamera|fotocamera)\b"
    r"|\b(?:descrivimi|describe\s+me)\b"
    r"|\b(?:ho\s+la\s+barba|porto\s+gli\s+occhiali|come\s+sono\s+vestit[oa]|cosa\s+indosso|cosa\s+ho\s+in\s+mano|"
    r"cosa\s+c['’]è\s+dietro\s+di\s+me|com['’]è\s+(?:la\s+)?(?:mia\s+)?stanza|"
    r"what\s+am\s+i\s+(?:wearing|holding)|do\s+i\s+have\s+a\s+beard|what(?:'s|\s+is)\s+behind\s+me)\b"
    r")",
    re.IGNORECASE,
)

_WEB_ONLY_EXCLUSION_RE = re.compile(
    r"\b(?:online|sul\s+web|in\s+rete|su\s+internet|google|duckduckgo|searxng|cerca\s+sul\s+web)\b",
    re.IGNORECASE,
)

_VISION_CLAIM_OR_DENIAL_RE = re.compile(
    r"(?:"
    r"\b(?:ti\s+vedo|certo\s+che\s+ti\s+vedo|vedo\s+che|eccoti|dalla\s+webcam|nella\s+webcam|sullo\s+schermo|nello\s+schermo|"
    r"hai\s+la\s+barba|non\s+hai\s+(?:la\s+)?barba|indossi|stai\s+indossando|stai\s+tenendo|in\s+mano\s+hai|"
    r"capelli\s+turchesi|occhi\s+azzurri|pelle\s+sintetica|seno\s+di\s+34d|"
    r"non\s+posso\s+vederti|non\s+riesco\s+a\s+vederti|non\s+ho\s+(?:occhi|webcam|fotocamera|accesso\s+alla\s+webcam)|"
    r"i\s+see\s+you|i\s+can\s+see\s+you|you(?:'re|\s+are)\s+(?:wearing|holding)|"
    r"i\s+(?:cannot|can['’]t)\s+see\s+you|no\s+camera\s+access)\b"
    r")",
    re.IGNORECASE,
)


def are_webcam_tools_enabled(cfg: Optional[dict]) -> bool:
    """Return True when WEBCAM plugin & Multimodal Perception tools can be invoked in this turn."""
    if not isinstance(cfg, dict):
        return True
    if cfg.get("disable_tools", False):
        return False

    plugins_cfg = cfg.get("plugins") or {}
    if plugins_cfg.get("VISION", {}).get("enabled", True) is False:
        return False
    if plugins_cfg.get("WEBCAM", {}).get("enabled", True) is False:
        return False

    try:
        from hecos.modules.web_ui.vision import load_vision_config
        if not (load_vision_config() or {}).get("enabled", True):
            return False
    except Exception:
        pass

    pctrl = cfg.get("payload_control") or {}
    if not pctrl.get("send_tools", True):
        return False
    mode = str(pctrl.get("tool_selection_mode") or "all").strip().lower()
    if mode != "custom":
        return True
    selected = {str(x).strip() for x in (pctrl.get("selected_tools") or [])}
    return any(s.startswith("WEBCAM__") or s == "WEBCAM" for s in selected)


def _has_turn_visual_evidence(
    *,
    user_text: str,
    images: Optional[List[Any]],
    accumulated_tool_results: List[Dict[str, Any]],
    agent_context: Optional[List[Dict[str, Any]]],
) -> bool:
    """Return True if at least one real image/frame or WEBCAM/Bridge analysis was acquired in this turn."""
    if images:
        return True

    if any(str(r.get("tag") or "").upper() in ("WEBCAM", "BROWSER") for r in (accumulated_tool_results or [])):
        return True

    markers = ("MULTIMODAL PERCEPTION SYSTEM", "VERIFIED IMAGE ANALYSIS", "MULTIMODAL PERCEPTION NOTICE")
    if any(m in (user_text or "") for m in markers):
        return True

    for msg in agent_context or []:
        if isinstance(msg, dict) and any(m in str(msg.get("content") or "") for m in markers):
            return True

    return False


def detect_unexecuted_vision_request(user_text: Optional[str], assistant_text: Optional[str]) -> Optional[str]:
    """
    Detect when the user asked about live webcam/user visibility or their screen, and the AI
    answered in plain text without executing any camera/screen tool.
    Returns `'desktop'`, `'webcam'`, or `None`.
    """
    if not user_text or not isinstance(user_text, str):
        return None
    clean_u = user_text.strip()
    if not clean_u or clean_u.startswith("/"):
        return None

    ans = (assistant_text or "").strip()
    if not ans:
        return None

    is_screen = bool(_SCREEN_VISION_QUERY_RE.search(clean_u))
    is_webcam = bool(_WEBCAM_VISION_QUERY_RE.search(clean_u))

    if not is_screen and not is_webcam:
        return None

    # Ignore pure web-search prompts unless user explicitly mentioned webcam or screen
    if _WEB_ONLY_EXCLUSION_RE.search(clean_u) and "webcam" not in clean_u.lower() and not is_screen:
        return None

    # Trigger if response claims/denies visual perception OR gave a substantial blind reply (>= 18 chars)
    if _VISION_CLAIM_OR_DENIAL_RE.search(ans) or len(ans) >= 18:
        return "desktop" if (is_screen and not is_webcam) else "webcam"

    return None


def check_vision_guard(
    user_text: str,
    extracted_text: Optional[str],
    accumulated_tool_results: List[Dict[str, Any]],
    current_cfg: Optional[dict],
    iteration: int,
    max_iterations: int,
    retries_state: Dict[str, int],
    *,
    images: Optional[List[Any]] = None,
    agent_context: Optional[List[Dict[str, Any]]] = None,
) -> Optional[Tuple[str, str]]:
    """
    Force real webcam/screen capture via `WEBCAM__*` when an LLM tries to hallucinate
    user/webcam/screen visibility (or describes its own avatar) with zero images captured.
    Returns `(guard_prompt, step_trace_preview)` or `None`.
    """
    if retries_state.get("vision", 0) >= 1 or iteration >= max_iterations:
        return None

    if not are_webcam_tools_enabled(current_cfg):
        return None

    if _has_turn_visual_evidence(
        user_text=user_text,
        images=images,
        accumulated_tool_results=accumulated_tool_results,
        agent_context=agent_context,
    ):
        return None

    kind = detect_unexecuted_vision_request(user_text, extracted_text)
    if not kind:
        return None

    retries_state["vision"] = retries_state.get("vision", 0) + 1
    logger.warning(
        f"[AGENT] Optical hallucination prevented ({kind}) — forcing WEBCAM tool call (retry {retries_state['vision']}/1)"
    )

    if kind == "desktop":
        guard_prompt = (
            "[SYSTEM VISION GUARD]: You tried to answer a screen-inspection request WITHOUT capturing the screen first! "
            "Do NOT guess or invent what is on the monitor, and do NOT say you cannot see the screen. "
            "Call `WEBCAM__desktop_screenshot()` RIGHT NOW, inspect the returned screenshot, and then answer."
        )
        preview = tr("Vision Guard — cattura schermo richiesta", "Vision Guard — forcing desktop screenshot")
        return guard_prompt, preview

    guard_prompt = (
        "[SYSTEM VISION GUARD]: You answered a live webcam / user-appearance question WITHOUT capturing a webcam photo first "
        "(or you described your own virtual character traits instead of looking at the user)! "
        "STOP hallucinating! You CANNOT know what the user looks like, whether they have a beard, what they are wearing, "
        "or what they are holding until you take a real snapshot. "
        "Call `WEBCAM__take_snapshot(target='server')` RIGHT NOW, inspect ONLY the real captured photo in the next step, "
        "and describe truthfully what appears in the image."
    )
    preview = tr("Vision Guard — scatto webcam richiesto", "Vision Guard — forcing webcam snapshot")
    return guard_prompt, preview
