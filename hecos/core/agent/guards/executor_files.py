"""
hecos/core/agent/guards/executor_files.py
Executor disk-file verification, dead file:/// URI checks, and anti-hallucination retry prompts.
"""

from __future__ import annotations

import os
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger
from hecos.core.agent.trace_labeler import tr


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
    """Detect plain text claiming file creation or emitting missing non-image file:/// links."""
    if not text or not isinstance(text, str):
        return False
    if _is_image_only_user_request(user_text):
        return False
    if "[Image Gen Config]" in text or "[[IMG:" in text:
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


def check_executor_guard(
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
    """Evaluate EXECUTOR anti-hallucination guard and return (retry_prompt, trace_preview, notice)."""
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
            return (
                None,
                None,
                "> ⚠️ **System Notice:** No files were actually written or modified on disk in this turn "
                "(no `EXECUTOR` tool was invoked).",
            )
        return (
            None,
            None,
            "> ⚠️ **System Notice:** No files were written to disk because filesystem write tools "
            "(`EXECUTOR__write_file` / `patch_file`) are disabled in Payload & Tools Control.",
        )

    return None, None, None
