"""
hecos/core/proactive/failover.py
Privacy-First Failover & Offline Safety Engine for Hecos Proactive Companion.

Golden Privacy Rules:
  1. Cloud -> Local (when internet drops): SAFE direction. Keeps data local
     by redirecting to local Ollama (if reachable) or fast offline templates.
  2. Local -> Cloud (when local backend is down): STRICTLY LOCKED BY DEFAULT.
     Never escalates to external Cloud APIs unless BOTH:
       - `cloud_failover_unlocked` is explicitly True (intentional unlock), AND
       - `allow_local_to_cloud_failover` is explicitly True, AND
       - active session is NOT in Incognito mode, AND
       - network is online.
     If any condition fails, Hecos falls back strictly to local offline templates.
"""
from __future__ import annotations

import copy
import threading
from dataclasses import dataclass
from typing import Any, Dict, Tuple

from hecos.core.logging import logger
from hecos.core.proactive.config.schema import FailoverPrivacyConfig

_state_lock = threading.RLock()
_network_offline: bool = False

LOCAL_BACKEND_TYPES = {"ollama", "llamacpp", "llama_cpp", "kobold", "local"}
CLOUD_BACKEND_TYPES = {"cloud", "openai", "gemini", "anthropic", "groq", "openrouter", "litellm"}


def set_network_offline(offline: bool) -> None:
    """Update the live network connectivity state used by the failover guard."""
    global _network_offline
    with _state_lock:
        _network_offline = bool(offline)


def is_network_offline() -> bool:
    """Return True if Hecos currently considers internet connectivity offline."""
    with _state_lock:
        return _network_offline


def _is_incognito() -> bool:
    try:
        from hecos.core.privacy import privacy_manager
        return bool(privacy_manager.is_incognito())
    except Exception:
        return False


def is_ollama_reachable(cfg: Dict[str, Any], timeout: float = 1.5) -> Tuple[bool, str]:
    """Probe local Ollama HTTP endpoint without blocking for long."""
    ollama_cfg = (cfg or {}).get("backend", {}).get("ollama", {}) or {}
    base_url = str(ollama_cfg.get("url") or "http://localhost:11434").rstrip("/")
    model_name = str(ollama_cfg.get("model") or "").strip()
    try:
        import urllib.request
        import json as _json

        req = urllib.request.Request(f"{base_url}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return False, ""
            if model_name:
                return True, model_name
            data = _json.loads(resp.read().decode("utf-8", errors="ignore") or "{}")
            models = data.get("models") or []
            if models and isinstance(models[0], dict):
                return True, str(models[0].get("name") or "")
            return False, ""
    except Exception:
        return False, ""


def _resolve_effective_backend_type(cfg: Dict[str, Any]) -> str:
    backend = (cfg or {}).get("backend", {}) or {}
    btype = str(backend.get("type") or "ollama").strip().lower()
    if btype == "hybrid":
        btype = str(backend.get("active_model_source") or "cloud").strip().lower()
    return btype


@dataclass
class FailoverDecision:
    use_llm: bool
    backend_type: str
    failover_mode: str  # "none" | "cloud_to_local_offline" | "template_offline_fallback" | "local_unavailable_template_only" | "local_to_cloud_opt_in"
    effective_config: Dict[str, Any]
    reason: str = ""


def resolve_execution_backend(
    merged_cfg: Dict[str, Any],
    failover_cfg: FailoverPrivacyConfig,
    *,
    force_offline: bool | None = None,
    ollama_probe_fn=None,
) -> FailoverDecision:
    """
    Determine the safe backend for proactive LLM composition while enforcing
    strict Privacy-First cloud failover locks.
    """
    cfg_copy = copy.deepcopy(merged_cfg or {})
    offline = is_network_offline() if force_offline is None else bool(force_offline)
    target_btype = _resolve_effective_backend_type(cfg_copy)
    probe = ollama_probe_fn or is_ollama_reachable

    # ── Case 1: Cloud backend selected while internet is offline ──────────────
    if target_btype in CLOUD_BACKEND_TYPES and offline:
        if failover_cfg.offline_fallback_to_local:
            ok, detected_model = probe(cfg_copy)
            chosen_model = (failover_cfg.local_fallback_model or "").strip() or detected_model
            if ok and chosen_model:
                cfg_copy.setdefault("backend", {})["type"] = "ollama"
                cfg_copy["backend"].setdefault("ollama", {})["model"] = chosen_model
                logger.info(
                    f"[Proactive:Failover] Offline detected: safely redirected Cloud -> local Ollama ('{chosen_model}')."
                )
                return FailoverDecision(
                    use_llm=True,
                    backend_type="ollama",
                    failover_mode="cloud_to_local_offline",
                    effective_config=cfg_copy,
                    reason=f"Network offline; safely switched to local Ollama ({chosen_model}).",
                )
        logger.info("[Proactive:Failover] Offline detected & local Ollama unavailable: using offline template.")
        return FailoverDecision(
            use_llm=False,
            backend_type="template",
            failover_mode="template_offline_fallback",
            effective_config=cfg_copy,
            reason="Network offline; using zero-network fallback template.",
        )

    # ── Case 2: Local backend selected — check availability & privacy gate ────
    if target_btype in LOCAL_BACKEND_TYPES:
        if target_btype == "ollama":
            ok, _ = probe(cfg_copy)
            if ok:
                return FailoverDecision(
                    use_llm=True,
                    backend_type="ollama",
                    failover_mode="none",
                    effective_config=cfg_copy,
                    reason="Local Ollama online.",
                )

            # Local Ollama is unreachable -> enforce HARD PRIVACY LOCK before touching Cloud
            cloud_allowed = (
                bool(failover_cfg.cloud_failover_unlocked)
                and bool(failover_cfg.allow_local_to_cloud_failover)
                and not offline
                and not _is_incognito()
            )
            cloud_model = str((cfg_copy.get("backend", {}).get("cloud", {}) or {}).get("model") or "").strip()
            if cloud_allowed and cloud_model:
                cfg_copy.setdefault("backend", {})["type"] = "cloud"
                logger.warning(
                    f"[Proactive:Failover] Local Ollama unavailable; user explicitly unlocked Local->Cloud failover ('{cloud_model}')."
                )
                return FailoverDecision(
                    use_llm=True,
                    backend_type="cloud",
                    failover_mode="local_to_cloud_opt_in",
                    effective_config=cfg_copy,
                    reason=f"Local backend unavailable; explicit opt-in Cloud failover active ({cloud_model}).",
                )

            logger.info(
                "[Proactive:Failover] Local Ollama unavailable; Cloud failover is LOCKED (privacy-first). "
                "Using local template instead."
            )
            return FailoverDecision(
                use_llm=False,
                backend_type="template",
                failover_mode="local_unavailable_template_only",
                effective_config=cfg_copy,
                reason="Local backend unavailable; Cloud failover locked by privacy policy -> template fallback.",
            )

        # Other local backends (llamacpp / kobold): pass through cleanly
        return FailoverDecision(
            use_llm=True,
            backend_type=target_btype,
            failover_mode="none",
            effective_config=cfg_copy,
            reason=f"Local backend '{target_btype}' selected.",
        )

    # ── Case 3: Cloud backend while online ────────────────────────────────────
    return FailoverDecision(
        use_llm=True,
        backend_type=target_btype,
        failover_mode="none",
        effective_config=cfg_copy,
        reason=f"Target backend '{target_btype}' active.",
    )
