"""
hecos/core/agent/hallucination_guards.py
Intent checks and anti-hallucination guards for missing image_gen, NetSearch, Streaming, and Executor file edits.
"""

from __future__ import annotations

import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger
from hecos.core.agent.traces import AgentTracer
from hecos.core.agent.trace_labeler import tr

# --- IMAGE GEN MISSING-PLUGIN GUARDS ---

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


# --- NETSEARCH ANTI-HALLUCINATION GUARDS ---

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


# --- MESSENGER ANTI-HALLUCINATION GUARDS ---

_MESSENGER_USER_INTENT_RE = re.compile(
    r'(?:'
    r'\b(?:manda\w*|invia\w*|scrivi\w*|spedisc\w*|inoltra\w*|rispondi\w*|send|text|message|forward)\b'
    r'[^\r\n]{0,95}\b(?:messaggi\w*|whatsapp|wazzap|wa|telegram|tg|chat|contatt\w*|numer\w*|telefon\w*)\b'
    r'|\b(?:whatsapp|wazzap|telegram)\b[^\r\n]{0,75}\b(?:manda\w*|invia\w*|scrivi\w*|spedisc\w*|saluta\w*|avvisa\w*|send|write)\b'
    r'|\b(?:su|via|tramite|on)\s+(?:whatsapp|wazzap|telegram)\b'
    r'|\bnon\s+hai\s+(?:mandat[oa]|inviat[oa]|spedit[oa])\b'
    r'|\b(?:mandane|inviane|scrivine)\s+(?:un\s+altro|ancora|uno|un[\'’]altra)\b'
    r'|\b(?:mandagliel[oaie]|inviagliel[oaie]|mandamel[oaie]|inviamel[oaie]|rimandal[oaie]|riscrivigli\w*)\b'
    r'|\b(?:send|write)\s+(?:another(?:\s+one)?|one\s+more)\b'
    r')',
    re.IGNORECASE,
)

_MESSENGER_SENT_CLAIM_RE = re.compile(
    r'(?:'
    r'\b(?:messaggio|altro\s+messaggio|wazzap|whatsapp|telegram|foto|selfie|documento)\s+(?:inviat[oa]|mandat[oa]|spedit[oa]|partit[oa]|consegnat[oa])\b'
    r'|\b(?:ho|abbiamo)\s+(?:appena\s+|gi[aà]\s+)?(?:inviato|mandato|spedito|inoltrato|rimesso\s+in\s+pista)\b'
    r'|\b(?:l[\'’]ho|te\s+l[\'’]ho|gliel[\'’]ho|ve\s+l[\'’]ho)\s+(?:appena\s+|gi[aà]\s+)?(?:inviat[oa]|mandat[oa]|spedit[oa]|scritt[oa])\b'
    r'|\b(?:ti|gli|le)\s+ho\s+(?:appena\s+)?scritto\s+su\s+(?:whatsapp|wazzap|telegram)\b'
    r'|\b(?:i(?:\s+have|\'ve)?\s+(?:just\s+|already\s+)?(?:sent|dispatched|delivered)|just\s+sent)\b'
    r'[^\r\n]{0,50}\b(?:message|photo|document|whatsapp|telegram|text|it|another\s+one)\b'
    r'|\bsent\s+(?:a\s+|the\s+)?(?:message|photo|selfie|document|text)\b'
    r'|\[[^\]]*(?:whatsapp|wazzap|telegram|group|gruppo)[^\]]*\]\s*(?:sent|inviat[oa]|mandat[oa]|message)'
    r'|\bmessage\s+(?:has\s+been\s+|was\s+)?(?:sent|delivered|dispatched)\b'
    r'|\b(?:mensaje\s+enviado|he\s+enviado\s+el\s+mensaje|acabo\s+de\s+enviar)\b'
    r')',
    re.IGNORECASE,
)

_NEGATIVE_MESSENGER_CLAIM_RE = re.compile(
    r'(?:'
    r'\b(?:non\s+(?:ho|posso|riesco|sono\s+riuscit[oa])[^\r\n]{0,35}(?:invia\w*|manda\w*|spedi\w*|genera\w*)|nessun\s+messaggio\s+(?:inviato|mandato))\b'
    r'|\b(?:haven\'t|have\s+not|did\s+not|didn\'t|cannot|can\'t|couldn\'t|unable\s+to)\s+(?:send|sent|deliver|generate)\b'
    r')',
    re.IGNORECASE,
)

_MESSENGER_CLARIFICATION_RE = re.compile(
    r'\b(?:a\s+chi\s+(?:devo|vuoi|lo|la)|quale\s+piattaforma|su\s+quale\s+piattaforma|'
    r'su\s+whatsapp\s+o\s+(?:su\s+)?telegram|su\s+telegram\s+o\s+(?:su\s+)?whatsapp|'
    r'to\s+whom\s+should\s+i\s+send|which\s+platform)\b',
    re.IGNORECASE,
)


def are_messenger_tools_enabled(cfg: Optional[dict]) -> bool:
    """Return True if Messenger plugin and at least one provider (WhatsApp/Telegram) are enabled."""
    if isinstance(cfg, dict):
        if cfg.get("disable_tools", False):
            return False
        plugins_cfg = cfg.get("plugins") or {}
        if plugins_cfg.get("MESSENGER", {}).get("enabled", True) is False:
            return False
        pctrl = cfg.get("payload_control") or {}
        if pctrl.get("send_tools", True):
            mode = str(pctrl.get("tool_selection_mode") or "all").strip().lower()
            if mode == "custom":
                selected = {str(x).strip() for x in (pctrl.get("selected_tools") or [])}
                if not any(s.startswith("MESSENGER__") or s in ("MESSENGER", "MESSENGER__*") for s in selected):
                    return False
    try:
        from hecos.hpm.messenger.messenger_config.config_manager import get_config_obj
        mcfg = get_config_obj()
        return bool(mcfg.whatsapp.enabled or mcfg.telegram.enabled)
    except Exception:
        return False


def detect_unexecuted_messenger_claim(
    user_text: Optional[str],
    assistant_text: Optional[str],
    *,
    require_explicit_claim: bool = False,
) -> bool:
    """
    Return True when the user asked to send via Messenger and the assistant replied in plain text
    without invoking MESSENGER (and without asking a clarification question or stating inability).
    When `require_explicit_claim=True` (used after a failed tool call), checks literal delivery claims.
    """
    if not user_text or not isinstance(user_text, str):
        return False
    clean_u = user_text.strip()
    if not clean_u or clean_u.startswith("/"):
        return False
    if not _MESSENGER_USER_INTENT_RE.search(clean_u):
        return False
    ans = (assistant_text or "").strip()
    if len(ans) < 12 or "[[IMG:" in ans or "[[IGEN_ALERT]]" in ans or "[[HSEARCH:" in ans:
        return False

    # Strip quoted substrings so echoing user complaints ('sempre il tuo "non hai mandato niente"') won't confuse filters
    unquoted_ans = re.sub(r'"[^"\r\n]{1,120}"', " ", ans)
    if _MESSENGER_CLARIFICATION_RE.search(unquoted_ans):
        return False
    if _NEGATIVE_MESSENGER_CLAIM_RE.search(unquoted_ans):
        return False

    if require_explicit_claim:
        return bool(_MESSENGER_SENT_CLAIM_RE.search(unquoted_ans))

    return True


def get_messenger_unexecuted_guard_message() -> Optional[str]:
    """Read the user-configurable Messenger anti-hallucination guard prompt from MessengerConfig (None if disabled)."""
    try:
        from hecos.hpm.messenger.messenger_config.config_manager import get_config_obj
        mcfg = get_config_obj()
        if not getattr(mcfg, "anti_hallucination_guard_enabled", True):
            return None
        msg = str(getattr(mcfg, "anti_hallucination_prompt", "") or "").strip()
        return msg or None
    except Exception:
        return None


# --- EXECUTOR FILE VERIFICATION & ANTI-HALLUCINATION GUARDS ---

_FILE_CLAIM_RE = re.compile(
    r'(?:\b(?:i(?:\s+have|\'ve)?\s+(?:already\s+)?(?:created|written|generated|saved|patched|updated|fixed|resolved|started|launched|verified)'
    r'|files?\s+(?:created|written|generated|saved|updated)'
    r'|ho\s+(?:gi[aà]\s+|preso\s+[^\n]{0,60}\be\s+ho\s+)?(?:creato|scritto|generato|salvato|sistemato|corretto|risolto|modificato|aggiornato|riparato|avviato|verificato|eseguito|applicato|patchato|iniziato\s+a\s+creare)'
    r'|file\s+(?:creati|scritti|salvati|aggiornati)'
    r'|progetto\s+[eè]\s+ora\s+(?:attivo|sincronizzato|pronto))\b'
    r'|`?[A-Za-z0-9_./\\-]+\.(?:py|js|ts|jsx|tsx|json|ya?ml|html?|css|sh|bat|md|txt)`?'
    r'(?:.{0,80}\b(?:created|written|saved|updated|fixed|started|creato|creati|salvato|aggiornato|aggiornati|corretto|pronto\s+per|ready)\b))',
    re.IGNORECASE | re.DOTALL,
)

_NEGATIVE_FILE_CLAIM_RE = re.compile(
    r'\b(?:haven\'t|have\s+not|did\s+not|didn\'t|no\s+files?\s+(?:were\s+)?(?:created|written|saved)'
    r'|non\s+ho\s+(?:ancora\s+)?(?:creato|scritto|salvato)|nessun\s+file)\b',
    re.IGNORECASE,
)

_WRITE_EXECUTOR_ACTIONS = frozenset({
    "write_file", "patch_file", "run_aider_task", "git_restore", "move_path", "create_dir", "delete_file",
})


def extract_verified_files_from_results(accumulated_tool_results: List[Dict[str, Any]]) -> List[Tuple[str, str, str]]:
    """
    Scan EXECUTOR tool results and return a deduplicated list of verified files
    that genuinely exist on disk: [(abs_path, file_uri, basename), ...].
    """
    verified: List[Tuple[str, str, str]] = []
    seen_lower = set()
    uri_re = re.compile(r'\|\s*URI:\s*(file:///[^\r\n]+)', re.IGNORECASE)
    legacy_re = re.compile(r'\[EXECUTOR\]\s+File\s+(?:written|patched)[^:]*:\s*([^\r\n(]+)', re.IGNORECASE)

    for res in accumulated_tool_results or []:
        tag = str(res.get("tag", "")).upper()
        if tag != "EXECUTOR":
            continue
        out = str(res.get("output", "") or "")
        candidates: List[str] = []
        for m in uri_re.finditer(out):
            uri_val = m.group(1).strip()
            raw_path = uri_val[8:] if uri_val.lower().startswith("file:///") else uri_val
            candidates.append(raw_path.replace("/", os.sep))
        if not candidates:
            for m in legacy_re.finditer(out):
                candidates.append(m.group(1).strip())

        for cand in candidates:
            abs_p = os.path.abspath(cand)
            key = abs_p.lower()
            if key in seen_lower:
                continue
            if os.path.isfile(abs_p):
                seen_lower.add(key)
                file_uri = "file:///" + abs_p.replace("\\", "/")
                verified.append((abs_p, file_uri, os.path.basename(abs_p)))
    return verified


def are_executor_write_tools_enabled(cfg: Optional[dict]) -> bool:
    """Return True if EXECUTOR file-writing tools are currently exposed in config/payload_control."""
    if not isinstance(cfg, dict):
        return True
    if cfg.get("disable_tools", False):
        return False
    pctrl = cfg.get("payload_control") or {}
    if not pctrl.get("send_tools", True):
        return False
    plugins_cfg = cfg.get("plugins") or {}
    if not plugins_cfg.get("EXECUTOR", {}).get("enabled", True):
        return False
    if not plugins_cfg.get("EXECUTOR", {}).get("llm_callable", True):
        return False
    mode = str(pctrl.get("tool_selection_mode") or "all").strip().lower()
    if mode != "custom":
        return True
    selected = {str(x).strip() for x in (pctrl.get("selected_tools") or [])}
    return bool(selected & {"EXECUTOR__*", "EXECUTOR__write_file", "EXECUTOR__patch_file", "EXECUTOR__run_aider_task"})


def is_executor_anti_hallucination_enabled(cfg: Optional[dict]) -> bool:
    """Return True if Executor anti-hallucination guard & retry is enabled (default True)."""
    if isinstance(cfg, dict):
        ex_cfg = (cfg.get("plugins") or {}).get("EXECUTOR")
        if isinstance(ex_cfg, dict) and "enable_anti_hallucination_guard" in ex_cfg:
            return bool(ex_cfg["enable_anti_hallucination_guard"])
    try:
        cfg_mgr = getattr(sys, "hecos_config_manager", None)
        if cfg_mgr:
            return bool(cfg_mgr.get_plugin_config("EXECUTOR", "enable_anti_hallucination_guard", True))
    except Exception:
        pass
    return True


_IMAGE_FILE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".avif")

_IMAGE_ONLY_USER_RE = re.compile(
    r'\b(?:foto|fotografi\w*|immagin[ei]|selfie|ritratt[oi]|scatt[oi]|disegn[ai]\w*|'
    r'photos?|pictures?|images?|pics?|portraits?|draw(?:ing)?|paint(?:ing)?|selfies?)\b',
    re.IGNORECASE,
)

_CODE_OR_TEXT_FILE_USER_RE = re.compile(
    r'(?:\b(?:codice|script|programma|progetto|software|app|webapp|sito|server|backend|frontend|'
    r'endpoint|api|funzione|classe|modulo|repo|repository|patch|fix|bug|refactor|test|pytest|'
    r'file\s+di\s+testo|documento|pdf|html|css|javascript|typescript|python|json|yaml|yml|toml|markdown|'
    r'code|coding|project|script|program|patch|refactor|write\s+file|edit\s+file|create\s+file)\b'
    r'|\.(?:py|js|ts|jsx|tsx|json|ya?ml|toml|html?|css|sh|bat|md|txt|sql|csv)\b)',
    re.IGNORECASE,
)


def _is_image_only_user_request(user_text: Optional[str]) -> bool:
    """Return True when the user asked for image/photo generation without code or disk-file editing intent."""
    if not user_text or not isinstance(user_text, str):
        return False
    return bool(_IMAGE_ONLY_USER_RE.search(user_text)) and not bool(_CODE_OR_TEXT_FILE_USER_RE.search(user_text))


def _has_nonexistent_file_uri(text: str, *, ignore_images: bool = True) -> bool:
    """Return True if text embeds a local file:/// link pointing to a path missing on disk."""
    for raw_uri in re.findall(r'file:///([^\s)\]\'"<>`]+)', text, re.IGNORECASE):
        norm = raw_uri.strip().rstrip(".,;:")
        lower = norm.lower()
        if not norm or "path/to/" in lower or "..." in lower:
            continue
        if ignore_images and lower.endswith(_IMAGE_FILE_EXTS):
            continue
        candidate = norm.replace("/", os.sep)
        if not os.path.exists(candidate):
            return True
    return False


def detect_unexecuted_file_claim(text: Optional[str], user_text: Optional[str] = None) -> bool:
    """Detect when plain assistant text claims code/text files were created or emits dead non-image file:/// links without tool execution."""
    if not text or not isinstance(text, str):
        return False
    if _is_image_only_user_request(user_text):
        return False
    if "[Image Gen Config]" in text or "[[IMG:" in text:
        # Never confuse image generation replies with EXECUTOR source/file writes
        if not re.search(
            r'[A-Za-z0-9_.-]+\.(?:py|js|ts|jsx|tsx|json|ya?ml|html?|css|sh|bat|md|txt)\b',
            text,
            re.IGNORECASE,
        ):
            return False
    if _has_nonexistent_file_uri(text, ignore_images=True):
        return True
    if _NEGATIVE_FILE_CLAIM_RE.search(text):
        return False
    if not _FILE_CLAIM_RE.search(text):
        return False
    return bool(re.search(
        r'(?:[A-Za-z0-9_.-]+\.(?:py|js|ts|jsx|tsx|json|ya?ml|html?|css|sh|bat|md|txt)\b|\b(?:cli|core|utils|src|tests)/)',
        text,
        re.IGNORECASE,
    ))


def append_verified_file_links(text: str, verified_files: List[Tuple[str, str, str]]) -> str:
    """Append real Markdown file links for disk-verified files missing from the response."""
    if not verified_files:
        return text
    existing_lower = text.lower()
    missing_links: List[str] = []
    for abs_p, file_uri, fname in verified_files:
        uri_slash = abs_p.replace("\\", "/").lower()
        if file_uri.lower() in existing_lower or uri_slash in existing_lower:
            continue
        missing_links.append(f"- [📄 {fname}]({file_uri})")
    if not missing_links:
        return text
    section = "### Verified Files Created on Disk\n" + "\n".join(missing_links)
    return f"{text.rstrip()}\n\n{section}".strip()


_LLM_ERROR_PREFIXES = ("⚠️", "❌", "⛔", "🔌", "🔑", "🚫", "[SYSTEM")


def is_llm_error_response(text: Optional[str]) -> bool:
    """Return True if text is a system/LLM error notice rather than a real model completion."""
    stripped = str(text or "").lstrip()
    return bool(stripped and stripped.startswith(_LLM_ERROR_PREFIXES))


def evaluate_plain_text_guards(
    *,
    user_text: str,
    raw_response: Any,
    extracted_text: Optional[str],
    accumulated_tool_results: List[Dict[str, Any]],
    current_cfg: Optional[dict],
    iteration: int,
    max_iterations: int,
    retries_state: Dict[str, int],
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """
    Evaluate streaming, Executor, and NetSearch anti-hallucination guards when a turn produced plain text.
    Mutates `retries_state` counters in place.
    Returns `(guard_prompt_to_retry, step_trace_preview, unverified_file_notice)`.
    """
    if is_llm_error_response(extracted_text):
        return None, None, None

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
            None,
        )

    verified_disk_files = extract_verified_files_from_results(accumulated_tool_results)
    executor_mutated_disk = bool(verified_disk_files) or any(
        str(r.get("tag", "")).upper() == "EXECUTOR"
        and str(r.get("action") or "") in _WRITE_EXECUTOR_ACTIONS
        and "SYNTAX ERROR" not in str(r.get("output", ""))
        and "Path not found:" not in str(r.get("output", ""))
        and "Text to replace not found" not in str(r.get("output", ""))
        for r in accumulated_tool_results
    )
    echoed_tool_resp = "<tool_response>" in str(raw_response or "").lower()
    parroted_loop_breaker = (
        "Loop Breaker: Stopped after" in (extracted_text or "")
        or ("> ⚠️" in (extracted_text or "") and "SYNTAX ERROR" in (extracted_text or ""))
    )

    unverified_file_notice: Optional[str] = None
    is_plan_only_turn = bool(
        isinstance(current_cfg, dict)
        and (
            current_cfg.get("_turn_plan_only")
            or (
                not current_cfg.get("_turn_execute_plan")
                and not current_cfg.get("_turn_fast_code")
                and str((current_cfg.get("plugins") or {}).get("ACTION_PLANS", {}).get("plan_mode") or "").lower() == "plan_only"
            )
        )
    )
    if (
        not is_plan_only_turn
        and (
            (not executor_mutated_disk and not verified_disk_files and detect_unexecuted_file_claim(extracted_text, user_text=user_text))
            or (echoed_tool_resp and not verified_disk_files and not _is_image_only_user_request(user_text))
            or parroted_loop_breaker
        )
        and is_executor_anti_hallucination_enabled(current_cfg)
    ):
        if are_executor_write_tools_enabled(current_cfg):
            if retries_state.get("file", 0) < 2 and iteration < max_iterations:
                retries_state["file"] = retries_state.get("file", 0) + 1
                logger.warning(
                    "[AGENT] Caught unexecuted EXECUTOR claim / <tool_response> / Loop Breaker parrot — forcing real EXECUTOR tool retry."
                )
                if echoed_tool_resp:
                    guard_content = (
                        "[SYSTEM GUARD]: Do NOT echo `<tool_response>` text! Output real tool calls only. "
                        "Invoke `EXECUTOR__run_aider_task` or write ONE concise file per turn via `EXECUTOR__write_file` "
                        "(with forward slashes `/` in Windows paths) right now."
                    )
                elif parroted_loop_breaker:
                    guard_content = (
                        "[SYSTEM GUARD]: You repeated an old Loop Breaker error from chat history instead of fixing the files! "
                        "Call `EXECUTOR__read_file` on the target files (e.g. `storage.py`, `app.py`, `static/app.js`, `index.html`) "
                        "and apply real fixes with `EXECUTOR__write_file` / `EXECUTOR__patch_file` now."
                    )
                else:
                    guard_content = (
                        "[SYSTEM GUARD]: You claimed files were created, patched, or fixed, "
                        "but NO file write/patch succeeded on disk yet (`_verified_disk_files` is empty). "
                        "Call `EXECUTOR__read_file` to inspect the actual file lines, then fix it cleanly with `EXECUTOR__write_file` "
                        "or `EXECUTOR__patch_file` (using forward slashes `/` in Windows paths)."
                    )
                return (
                    guard_content,
                    tr("Rilevata risposta simulata — richiamo EXECUTOR", "Detected unexecuted claim or echoed error — retrying EXECUTOR"),
                    None,
                )
            unverified_file_notice = (
                "> ⚠️ **System Notice:** No files were actually written or modified on disk in this turn "
                "(no `EXECUTOR` tool was invoked)."
            )
        else:
            unverified_file_notice = (
                "> ⚠️ **System Notice:** No files were written to disk because filesystem write tools "
                "(`EXECUTOR__write_file` / `patch_file`) are disabled in Payload & Tools Control."
            )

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
                None,
            )

    messenger_calls = [
        r for r in accumulated_tool_results
        if str(r.get("tag", "")).upper() == "MESSENGER"
        or str(r.get("action", "")).startswith("MESSENGER__")
    ]
    image_gen_failed_in_turn = any(
        "[[IGEN_ALERT]]" in str(r.get("output", ""))
        for r in accumulated_tool_results
    )
    if (
        not messenger_calls
        and not image_gen_failed_in_turn
        and retries_state.get("messenger", 0) < 1
        and iteration < max_iterations
        and are_messenger_tools_enabled(current_cfg)
        and detect_unexecuted_messenger_claim(user_text, extracted_text, require_explicit_claim=False)
    ):
        guard_msg = get_messenger_unexecuted_guard_message()
        if guard_msg:
            retries_state["messenger"] = retries_state.get("messenger", 0) + 1
            logger.warning("[AGENT] Caught unexecuted Messenger request/claim — forcing real MESSENGER tool retry.")
            return (
                guard_msg,
                tr("Invio non eseguito — richiamo MESSENGER", "Messenger skipped — invoking MESSENGER"),
                None,
            )
    elif messenger_calls and detect_unexecuted_messenger_claim(user_text, extracted_text, require_explicit_claim=True):
        messenger_sent_ok = any(
            "✅" in str(r.get("output", "")) or "⚠️" in str(r.get("output", ""))
            for r in messenger_calls
        )
        if not messenger_sent_ok and not unverified_file_notice:
            last_err = str(messenger_calls[-1].get("output", "")).strip()
            unverified_file_notice = (
                f"> ⚠️ **Messenger Notice:** The message was **not** sent (`{last_err[:180]}`)."
            )

    try:
        from hecos.core.agent.module_awareness.guards import evaluate_ecosystem_and_live_action_guards
        aw_guard_msg, aw_trace_preview = evaluate_ecosystem_and_live_action_guards(
            user_text=user_text,
            extracted_text=extracted_text,
            accumulated_tool_results=accumulated_tool_results,
            current_cfg=current_cfg,
            iteration=iteration,
            max_iterations=max_iterations,
            retries_state=retries_state,
        )
        if aw_guard_msg:
            return aw_guard_msg, aw_trace_preview, None
    except Exception as _awg_err:
        logger.debug(f"[AGENT] Awareness guard check skipped: {_awg_err}")

    # Reminder anti-hallucination guard: catch when user asks to set a reminder/timer
    # while REMINDER is active, yet no REMINDER / /reminder call succeeded.
    if iteration < max_iterations and retries_state.get("reminder", 0) < 1:
        u_clean = (user_text or "").strip()
        ans = (extracted_text or "").strip()
        rem_user_re = re.compile(
            r'\b(?:metti(?:mi)?|imposta(?:mi)?|crea(?:mi)?|setta(?:mi)?|aggiungi|fammi|ricorda(?:mi)?|'
            r'set|create|add|schedule)\b.{0,45}\b(?:reminder|promemoria|sveglia|timer|alarm)\b'
            r'|\b(?:metti|imposta|setta)\s+un\s+(?:reminder|promemoria)\b',
            re.IGNORECASE,
        )
        ran_reminder = any(
            str(r.get("tag", "")).upper() in ("REMINDER", "SLASH_COMMAND")
            and any(k in str(r.get("output", "")) for k in ("ID:", "✅", "⏰", "Promemoria", "Reminder"))
            for r in (accumulated_tool_results or [])
        )
        rem_enabled = True
        if isinstance(current_cfg, dict):
            if current_cfg.get("disable_tools", False):
                rem_enabled = False
            elif (current_cfg.get("plugins") or {}).get("REMINDER", {}).get("enabled", True) is False:
                rem_enabled = False
        if rem_enabled and u_clean and not u_clean.startswith("/") and len(ans) >= 10 and rem_user_re.search(u_clean) and not ran_reminder:
            try:
                from hecos.core.system.module_loader import get_active_tags
                active_tags = {str(t).upper() for t in (get_active_tags() or [])}
                is_rem_installed = (not active_tags) or ("REMINDER" in active_tags)
            except Exception:
                is_rem_installed = True
            if is_rem_installed:
                retries_state["reminder"] = retries_state.get("reminder", 0) + 1
                logger.warning("[AGENT] Caught unexecuted Reminder request — forcing REMINDER tool or /reminder retry.")
                return (
                    "[SYSTEM GUARD — REMINDER]: The user asked you to set a reminder, "
                    "but NO `REMINDER` tool or `/reminder` command was executed — so nothing appears in the Reminder widget! "
                    "Do NOT use `EXECUTOR` or pretend you set it in plain text. "
                    "Call `REMINDER__set_reminder(title='<concise title>', when='<time expression>')` "
                    "(optionally passing `interactive=True` or `interactive=False`) OR emit `/reminder <title> <time>` "
                    "(or `/reminder_simple` / `/reminder_interactive`) on its own line NOW.",
                    tr("Promemoria non salvato — richiamo REMINDER", "Reminder skipped — invoking REMINDER"),
                    None,
                )

    # Lists Manager anti-hallucination guard: reads transparent toggle & prompt from lists plugin config.
    if iteration < max_iterations and retries_state.get("lists", 0) < 1:
        u_clean = (user_text or "").strip()
        ans = (extracted_text or "").strip()
        lists_user_re = re.compile(
            r'\b(?:list\s*manager|gestore\s+liste|tutte\s+le\s+liste|all\s+lists|le\s+mie\s+liste|my\s+lists|'
            r'lista\s+(?:della\s+)?spesa|shopping\s+list|to-?do\s+list|altr[ao]\s+list[ae]?|nuov[ao]\s+list[ae]?)\b'
            r'|\b(?:fai|famm[ie]|fare|crea(?:mi)?|prepara(?:mi)?|imposta(?:mi)?|apri(?:mi)?|genera(?:mi)?|inizia|'
            r'nuov[ao]|altr[ao]|cancella(?:mi)?|elimina(?:mi)?|svuota|rimuovi|togli|mostra(?:mi)?|vedi|elenca|leggi|controlla|'
            r'aggiungi(?:mi)?|metti(?:mi)?|inserisci|segna|spunta|pulisci|archivia|'
            r'make|create|new|another|open|start|delete|clear|remove|add|put|insert|show|list|check|uncheck|archive)\b'
            r'.{0,55}\b(?:list[ae]?|lists|spesa)\b'
            r'|\b(?:chiamal[ao]|chiamandola|nominandola|col\s+nome|named|called|mettici|aggiungici|inseriscici|spuntaci|toglici|cancellal[ao]|eliminal[ao]|svuotal[ao]|puliscil[ao])\b',
            re.IGNORECASE,
        )
        lists_topic_re = re.compile(r'\b(?:list[ae]?|lists|spesa|to-?do|list\s*manager|gestore\s+liste)\b', re.IGNORECASE)
        lists_claim_re = re.compile(
            r'\b(?:ho\s+(?:gi[aà]\s+)?(?:creato|sbloccato|aggiunto|messo|rimesso|inserito|eliminato|cancellato|rimosso|spuntato|svuotato|aperto|battezzato|preparato)|'
            r'(?:è|e\')\s+(?:stata\s+)?(?:creata|eliminata|cancellata|svuotata|pronta)|'
            r'(?:creato|sbloccato|aggiunto|eliminato)\s+[^\n.]{0,40}(?:contenitore|lista)|'
            r'c[\'’]è\s+(?:il\s+tuo|la\s+tua|già)|'
            r'i(?:\s+have|\'ve)?\s+(?:created|added|deleted|removed|cleared))\b',
            re.IGNORECASE,
        )
        is_lists_intent = bool(
            (lists_topic_re.search(u_clean) and lists_user_re.search(u_clean))
            or re.search(r'\b(?:list\s*manager|gestore\s+liste|tutte\s+le\s+liste|all\s+lists|le\s+mie\s+liste|lista\s+(?:della\s+)?spesa|shopping\s+list)\b', u_clean, re.IGNORECASE)
            or (lists_topic_re.search(u_clean) and lists_claim_re.search(ans))
        )
        ran_lists = any(
            (
                str(r.get("tag", "")).upper() == "LISTS"
                and not str(r.get("output", "")).strip().lower().startswith("error:")
            )
            or (
                str(r.get("tag", "")).upper() == "SLASH_COMMAND"
                and any(
                    k in str(r.get("output", ""))
                    for k in ("📋", "📭 Non ci sono liste", "🗑️ Eliminate", "🗑️ Lista", "🗑️ Rimosso", "✅ Lista", "✅ Aggiunti", "✅ Completato", "🧹 Rimossi", "🔄 Ripristinato")
                )
            )
            for r in (accumulated_tool_results or [])
        )
        # If the user specifically asked to add items AND only an empty create_list ran without adding items, require add_to_list
        if ran_lists and re.search(r'\b(?:aggiung\w*|metti(?:ci|mi)?|inserisc\w*|add)\b', u_clean, re.IGNORECASE):
            has_add_output = any(
                str(r.get("tag", "")).upper() in ("LISTS", "SLASH_COMMAND")
                and ("Aggiunt" in str(r.get("output", "")) or "Nessun elemento" in str(r.get("output", "")))
                for r in (accumulated_tool_results or [])
            )
            if not has_add_output:
                ran_lists = False
                logger.warning("[AGENT] User requested adding items, but only list creation ran — forcing add_to_list.")
        lists_enabled = True
        guard_enabled = True
        guard_prompt = ""
        if isinstance(current_cfg, dict):
            if current_cfg.get("disable_tools", False):
                lists_enabled = False
            elif (current_cfg.get("plugins") or {}).get("LISTS", {}).get("enabled", True) is False:
                lists_enabled = False
        try:
            from hecos.hpm.lists.lists_config.config_manager import get_lists_config
            from hecos.hpm.lists.defaults import DEFAULT_LISTS_ANTI_HALLUCINATION_PROMPT
            lcfg = get_lists_config() or {}
            guard_enabled = bool(lcfg.get("anti_hallucination_guard_enabled", True))
            guard_prompt = str(lcfg.get("anti_hallucination_prompt") or DEFAULT_LISTS_ANTI_HALLUCINATION_PROMPT).strip()
        except Exception:
            guard_prompt = (
                "[SYSTEM GUARD — LISTS MANAGER]: Execute the requested Lists operation using "
                "`LISTS__*` native tools or `/list*` direct commands (`LISTS__delete_all_lists`, "
                "`LISTS__create_list`, `LISTS__add_to_list`, `LISTS__list_lists`, etc.). "
                "Do NOT use `EXECUTOR` or claim it was done in plain text."
            )

        if lists_enabled and guard_enabled and u_clean and not u_clean.startswith("/") and len(ans) >= 10 and is_lists_intent and not ran_lists:
            try:
                from hecos.core.system.module_loader import get_active_tags
                active_tags = {str(t).upper() for t in (get_active_tags() or [])}
                is_lists_installed = (not active_tags) or ("LISTS" in active_tags)
            except Exception:
                is_lists_installed = True
            if is_lists_installed:
                retries_state["lists"] = retries_state.get("lists", 0) + 1
                logger.warning("[AGENT] Caught unexecuted Lists Manager request — forcing LISTS tool or /list* retry.")
                return (
                    guard_prompt,
                    tr("Operazione Liste non eseguita — richiamo LISTS", "Lists action skipped — invoking LISTS"),
                    None,
                )

    # Weather Pro anti-hallucination guard: reads transparent toggle & prompt from weather_pro config.
    if iteration < max_iterations and retries_state.get("weather_pro", 0) < 1:
        u_clean = (user_text or "").strip()
        ans = (extracted_text or "").strip()
        is_store_req = bool(re.search(r'\b(?:installa|modulo|pacchetto|estensione|plugin|store|cerca\s+modulo)\b', u_clean, re.IGNORECASE))
        weather_user_re = re.compile(
            r'\b(?:meteo|che\s+tempo\s+fa|previsioni(?:\s+del\s+tempo)?|temperatura|piove(?:rà)?|piovera|pioggia|'
            r'weather|forecast|temperature|rain(?:ing)?|uv\s+index|alba\s+e\s+tramonto|sunrise|sunset)\b',
            re.IGNORECASE,
        )
        ran_weather = any(
            (
                str(r.get("tag", "")).upper() == "WEATHER_PRO"
                and not str(r.get("output", "")).strip().lower().startswith("error:")
            )
            or (
                str(r.get("tag", "")).upper() == "SLASH_COMMAND"
                and any(
                    k in str(r.get("output", ""))
                    for k in ("Current weather in", "-day forecast for", "🌡️ Temperature:")
                )
            )
            for r in (accumulated_tool_results or [])
        )
        wp_enabled = True
        wp_guard_enabled = True
        wp_guard_prompt = ""
        if isinstance(current_cfg, dict):
            if current_cfg.get("disable_tools", False):
                wp_enabled = False
            elif (current_cfg.get("plugins") or {}).get("WEATHER_PRO", {}).get("enabled", True) is False:
                wp_enabled = False
        try:
            from hecos.hpm.weather_pro.weather_pro_config.config_manager import get_weather_pro_config
            from hecos.hpm.weather_pro.defaults import DEFAULT_WEATHER_PRO_ANTI_HALLUCINATION_PROMPT
            wcfg = get_weather_pro_config() or {}
            wp_guard_enabled = bool(wcfg.get("anti_hallucination_guard_enabled", True))
            wp_guard_prompt = str(wcfg.get("anti_hallucination_prompt") or DEFAULT_WEATHER_PRO_ANTI_HALLUCINATION_PROMPT).strip()
        except Exception:
            wp_guard_prompt = (
                "[SYSTEM GUARD — WEATHER PRO]: Call `WEATHER_PRO__get_current_weather` or "
                "`WEATHER_PRO__get_weather_forecast` (or `/weather` / `/forecast`) NOW. Do not guess weather data."
            )

        if wp_enabled and wp_guard_enabled and not is_store_req and u_clean and not u_clean.startswith("/") and len(ans) >= 10 and weather_user_re.search(u_clean) and not ran_weather:
            try:
                from hecos.core.system.module_loader import get_active_tags
                active_tags = {str(t).upper() for t in (get_active_tags() or [])}
                is_wp_installed = ("WEATHER_PRO" in active_tags) if active_tags else False
            except Exception:
                is_wp_installed = False
            if is_wp_installed:
                retries_state["weather_pro"] = retries_state.get("weather_pro", 0) + 1
                logger.warning("[AGENT] Caught unexecuted Weather Pro request — forcing WEATHER_PRO tool or /weather retry.")
                return (
                    wp_guard_prompt,
                    tr("Meteo non interrogato — richiamo WEATHER_PRO", "Weather check skipped — invoking WEATHER_PRO"),
                    None,
                )

    # Mermaid Diagrams guard: catch fake markdown image tags / missing mermaid fence when user requested a diagram
    if iteration < max_iterations and retries_state.get("mermaid", 0) < 1:
        u_clean = (user_text or "").strip()
        ans = (extracted_text or "").strip()
        try:
            from hecos.core.package_manager import is_mermaid_enabled
            mermaid_active = is_mermaid_enabled()
        except Exception:
            mermaid_active = False

        if mermaid_active and isinstance(current_cfg, dict):
            if (current_cfg.get("plugins") or {}).get("MERMAID_DIAGRAMS", {}).get("enabled", True) is False:
                mermaid_active = False

        if mermaid_active and u_clean and not u_clean.startswith("/") and len(ans) >= 8:
            has_fenced_mermaid = bool(re.search(r'```(?:mermaid|mmd)\b', ans, re.IGNORECASE))
            ran_mermaid_tool = any(
                str(r.get("tag", "")).upper() in ("MERMAID_DIAGRAMS", "SLASH_COMMAND")
                and "```mermaid" in str(r.get("output", "")).lower()
                for r in (accumulated_tool_results or [])
            )
            fake_diagram_re = re.compile(
                r'!\[[^\]]*(?:diagram|mermaid|flowchart|chart|schema|flusso|sequenza)[^\]]*\]\(|mermaid\.ink',
                re.IGNORECASE,
            )
            asked_diagram_re = re.compile(
                r'(?:\b(?:mermaid|diagramm[ai]?|flowchart|mindmap|gantt|er\s*diagram|class\s*diagram|sequence\s*diagram)\b|'
                r'\b(?:disegna\w*|fammi|fammene|crea\w*|genera\w*|mostra\w*|draw|create|make|generate|plot)\b.{0,40}\b(?:diagramm[ai]?|diagram|flowchart|grafico\s+di\s+flusso|mappa\s+mentale|sequenza)\b)',
                re.IGNORECASE,
            )
            if not has_fenced_mermaid and not ran_mermaid_tool and (fake_diagram_re.search(ans) or asked_diagram_re.search(u_clean)):
                retries_state["mermaid"] = retries_state.get("mermaid", 0) + 1
                logger.warning("[AGENT] Caught missing/hallucinated Mermaid diagram — forcing fenced mermaid or MERMAID_DIAGRAMS tool retry.")
                return (
                    "[SYSTEM GUARD — MERMAID_DIAGRAMS]: The user asked for a diagram (or your reply used a fake markdown image link instead of Mermaid), "
                    "and NO valid ` ```mermaid ` code block or `MERMAID_DIAGRAMS` tool was executed! NEVER invent `![Diagram](...)` URLs or HTML `<img>`/`<svg>` tags. "
                    "Either include a valid fenced ```mermaid code block directly OR call `MERMAID_DIAGRAMS__render_diagram(diagram_code=...)` NOW.",
                    tr("Diagramma non valido — richiamo Mermaid", "Diagram missing — retrying with Mermaid"),
                    None,
                )

    return None, None, unverified_file_notice
