"""
hecos/modules/web_ui/vision/inspector.py
Vision Bridge / Sidecar Inspector.
Analyzes images using a dedicated multimodal worker (Gemini Cloud or local Ollama vision model)
and produces high-fidelity, objective descriptions for text-only models.
Strictly respects offline boundaries when local mode is selected.
"""
import os
import json
import time
import logging
import base64
from typing import Any, Dict, List, Optional

logger = logging.getLogger("hecos.web_ui.vision.inspector")
_OLLAMA_OFFLINE_BACKOFF: Dict[str, float] = {}


def _get_system_config() -> dict:
    """Helper to load system.yaml config safely from any context."""
    try:
        from hecos.core.processing import processore
        if getattr(processore, "current_config", None):
            return processore.current_config
    except Exception:
        pass
    try:
        from hecos.core.llm.brain import load_config
        cfg = load_config()
        if cfg:
            return cfg
    except Exception:
        pass
    try:
        import yaml
        root = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        path = os.path.join(root, "config", "data", "system.yaml")
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
    except Exception:
        pass
    return {}


def _resolve_effective_backend(cfg: dict) -> tuple[str, str]:
    """Resolve active (backend_type, model_name) via ModelManager with safe fallback."""
    try:
        try:
            from app.model_manager import ModelManager
        except ImportError:
            from hecos.app.model_manager import ModelManager
        btype, active_m = ModelManager.get_effective_model_info(cfg or {})
        return str(btype or "ollama").lower(), str(active_m or "")
    except Exception:
        b = (cfg or {}).get("backend") or {}
        src = str(b.get("active_model_source") or b.get("type") or "ollama").lower()
        m = (b.get(src) or {}).get("model") or ""
        return src, str(m)


def _is_cloud_vision_allowed(
    bridge_cfg: dict,
    sys_cfg: dict,
    *,
    require_cloud_backend: bool = False,
) -> tuple[bool, str]:
    """Verify privacy gates before sending any image to a Cloud Vision Inspector model."""
    llm_cfg = (sys_cfg or {}).get("llm") or {}
    if llm_cfg.get("allow_cloud") is False:
        return False, "global_cloud_disabled"

    cloud_model = str((bridge_cfg or {}).get("cloud_model") or "").strip().lower()
    if cloud_model in ("disabled", "none", "off"):
        return False, "cloud_model_disabled"

    if not bool((bridge_cfg or {}).get("cloud_enabled", False)):
        return False, "cloud_fallback_disabled"

    if require_cloud_backend:
        active_source, _ = _resolve_effective_backend(sys_cfg)
        if active_source != "cloud":
            return False, "active_backend_is_local"

    return True, "ok"


def inspect_image(
    image_dict: dict,
    custom_prompt: Optional[str] = None,
    config: Optional[dict] = None
) -> Optional[str]:
    """
    Analyzes an image and returns an objective textual description.

    Args:
        image_dict: Dict with "data_b64" and optionally "mime_type", "name".
        custom_prompt: Specific prompt to send to the inspector model.
        config: Full vision config dict (from load_vision_config()).

    Returns:
        String description of the image contents, or None if inspection fails.
    """
    if not image_dict or not image_dict.get("data_b64"):
        return None

    if config is None:
        from .config import load_vision_config
        config = load_vision_config()

    if not config.get("enabled", True):
        logger.debug("[VisionInspector] Multimodal Perception is disabled in config.")
        return None

    bridge_cfg = config.get("bridge", {})
    if not bridge_cfg.get("enabled", True):
        logger.debug("[VisionInspector] Bridge is disabled in config.")
        return None

    mode = bridge_cfg.get("mode", "local_ollama")
    prompt = custom_prompt or bridge_cfg.get(
        "inspection_prompt",
        "Describe in detail and objectively the visual elements of the image: subjects, actions, visible text, colors, setting, and notable details."
    )
    try:
        from hecos.modules.web_ui.vision.config import get_vision_anti_hallucination_directive
        guard = get_vision_anti_hallucination_directive(config)
        if guard and guard not in prompt and "STRICT VISUAL GROUNDING" not in prompt:
            prompt = f"{prompt.rstrip()}\n\n{guard}"
    except Exception:
        pass

    # 1. Active Chat Model Mode
    if mode == "active_model":
        desc = _inspect_via_active_model(image_dict, prompt)
        if desc:
            return desc
        return None

    # 2. Local-Only Mode (STRICT PRIVACY / OFFLINE BOUNDARY — NEVER CALLS CLOUD)
    if mode == "local_ollama":
        logger.info("[VisionInspector] Running in STRICT LOCAL OFFLINE mode (cloud calls forbidden).")
        return _inspect_via_ollama(image_dict, prompt, bridge_cfg)

    # 3. Cloud-Only Mode (still gated by cloud_enabled, allow_cloud, and cloud_model != 'disabled')
    if mode == "cloud":
        sys_cfg = _get_system_config()
        allowed, reason = _is_cloud_vision_allowed(bridge_cfg, sys_cfg, require_cloud_backend=False)
        if not allowed:
            logger.warning(f"[VisionInspector] Cloud mode blocked by privacy policy ({reason}).")
            return None
        return _inspect_via_cloud(image_dict, prompt, bridge_cfg)

    # 4. Auto Mode: try Local first; fallback to Cloud ONLY when cloud_enabled=True AND active backend is cloud.
    # Preserves strict local/offline boundaries when active model is local Ollama or cloud fallback is off.
    if mode == "auto":
        local_m = str(bridge_cfg.get("local_model", "default") or "default").strip()
        sys_cfg = _get_system_config()

        if local_m.lower() != "disabled":
            desc = _inspect_via_ollama(image_dict, prompt, {**bridge_cfg, "local_model": local_m})
            if desc:
                return desc

        allowed, reason = _is_cloud_vision_allowed(bridge_cfg, sys_cfg, require_cloud_backend=True)
        if not allowed:
            logger.warning(
                f"[VisionInspector] Auto mode: cloud fallback suppressed ({reason}). "
                "Local privacy boundary preserved."
            )
            return None

        # Cloud fallback (explicitly opted-in AND active chat backend is cloud)
        logger.info("[VisionInspector] Auto mode: falling back to cloud inspector.")
        return _inspect_via_cloud(image_dict, prompt, bridge_cfg)

    return None


def _inspect_via_active_model(image_dict: dict, prompt: str) -> Optional[str]:
    """Inspects image using the current active model configured in chat."""
    try:
        cfg = _get_system_config()
        btype, active_m = _resolve_effective_backend(cfg)
        logger.info(f"[VisionInspector] Inspecting via active chat model: '{active_m}' ({btype})")

        cloud_prefix = active_m.split("/", 1)[0].lower() if "/" in active_m else ""
        if btype == "cloud" or (btype != "ollama" and cloud_prefix in ("gemini", "openai", "anthropic", "groq")):
            if ((cfg or {}).get("llm") or {}).get("allow_cloud") is False:
                logger.warning("[VisionInspector] Active model cloud inspection blocked (llm.allow_cloud=False).")
                return None
            return _inspect_via_cloud(image_dict, prompt, {"cloud_model": active_m})
        return _inspect_via_ollama(image_dict, prompt, {"local_model": active_m})
    except Exception as e:
        logger.warning(f"[VisionInspector] Failed inspecting via active chat model: {e}")
        return None


def _inspect_via_cloud(image_dict: dict, prompt: str, bridge_cfg: dict) -> Optional[str]:
    """Inspects image using LiteLLM cloud model (e.g. gemini/gemini-2.5-flash)."""
    model_name = bridge_cfg.get("cloud_model", "gemini/gemini-2.5-flash")
    if model_name == "default":
        cfg = _get_system_config()
        model_name = (cfg.get("backend") or {}).get("cloud", {}).get("model") or "gemini/gemini-2.5-flash"

    provider = model_name.split("/")[0] if "/" in model_name else "gemini"

    try:
        from hecos.core.keys import get_key_manager
        km = get_key_manager()
        api_key = km.get_key(provider)
        if not api_key and provider != "gemini":
            api_key = km.get_key("openai")
        if not api_key:
            logger.debug(f"[VisionInspector] No API key for cloud inspector '{provider}' in KeyManager.")
            return None

        os.environ["LITELLM_LOG"] = "WARNING"
        import litellm
        from hecos.core.logging.logger import sync_litellm_loggers
        sync_litellm_loggers()

        b64 = image_dict["data_b64"]
        mime = image_dict.get("mime_type", "image/jpeg")

        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"}
                    }
                ]
            }
        ]

        try:
            timeout_sec = max(5, int(bridge_cfg.get("timeout_sec") or 35))
        except (TypeError, ValueError):
            timeout_sec = 35
        try:
            cloud_temp = max(0.0, min(1.5, float(bridge_cfg.get("temperature")))) if bridge_cfg.get("temperature") is not None else 0.2
        except (TypeError, ValueError):
            cloud_temp = 0.2
        completion_kwargs: Dict[str, Any] = {
            "model": model_name,
            "messages": messages,
            "api_key": api_key,
            "temperature": cloud_temp,
            "timeout": timeout_sec,
        }
        if bridge_cfg.get("num_predict"):
            try:
                completion_kwargs["max_tokens"] = max(32, int(bridge_cfg["num_predict"]))
            except (TypeError, ValueError):
                pass

        logger.info(f"[VisionInspector] Calling cloud vision inspector: model={model_name}")
        resp = litellm.completion(**completion_kwargs)

        choice = resp.choices[0] if getattr(resp, "choices", None) else None
        if choice:
            finish_reason = getattr(choice, "finish_reason", None)
            if finish_reason == "content_filter":
                logger.warning(
                    f"[VisionInspector] Cloud model '{model_name}' BLOCKED the image: "
                    f"finish_reason='content_filter'. (The image contains NSFW/nudity/content rejected by the cloud provider's safety filter)."
                )
                return None

            content = getattr(choice.message, "content", None)
            if content and len(content.strip()) > 10:
                logger.info(f"[VisionInspector] Cloud inspection succeeded ({len(content)} chars)")
                return content.strip()

    except Exception as e:
        logger.warning(f"[VisionInspector] Cloud inspection failed: {e}")

    return None



# ---------------------------------------------------------------------------
# Local Ollama Vision Inspection (delegates capability checks to VisionFactory)
# ---------------------------------------------------------------------------


def _is_ollama_model_vision_capable(model_name: str, ollama_url: str = "") -> bool:
    """Verify whether an Ollama model natively supports images via VisionFactory."""
    from hecos.core.llm.vision.factory import ollama_model_has_vision_capability
    return ollama_model_has_vision_capability(model_name, ollama_url=ollama_url)


def _inspect_via_ollama(image_dict: dict, prompt: str, bridge_cfg: dict) -> Optional[str]:
    """Inspects image using a local Ollama multimodal model."""
    from hecos.core.llm.vision.factory import (
        find_best_local_ollama_vision_model,
        resolve_ollama_base_url,
    )

    cfg = _get_system_config()
    ollama_url = resolve_ollama_base_url(cfg)
    now_mono = time.monotonic()
    if now_mono < _OLLAMA_OFFLINE_BACKOFF.get(ollama_url, 0.0):
        return None
    raw_model = str(bridge_cfg.get("local_model", "default") or "default").strip()
    if raw_model.lower().startswith("ollama/"):
        raw_model = raw_model[7:].strip()

    if raw_model.lower() in ("default", "none", "n/d", ""):
        preferred = ((cfg.get("backend") or {}).get("ollama") or {}).get("model") or ""
        model_name = find_best_local_ollama_vision_model(preferred_model=preferred, ollama_url=ollama_url)
        if not model_name:
            logger.warning(
                "[VisionInspector] No local Ollama model with verified vision weights/projector found. "
                "Install a multimodal Ollama model (e.g. gemma4, qwen3.5 vision, llava, moondream) "
                "or select 'cloud' in Multimodal Perception settings."
            )
            return None
    else:
        model_name = raw_model
        if not _is_ollama_model_vision_capable(model_name, ollama_url=ollama_url):
            logger.warning(
                f"[VisionInspector] Configured Ollama model '{model_name}' has no verified vision capability "
                f"(per /api/show projector/vision weights). Install a vision-capable model or set local_model='default'."
            )
            return None

    try:
        import requests
        chat_url = f"{ollama_url.rstrip('/')}/api/chat"
        ollama_cfg = (cfg.get("backend") or {}).get("ollama") or {}

        try:
            num_predict = max(32, int(bridge_cfg.get("num_predict") or 512))
        except (TypeError, ValueError):
            num_predict = 512
        try:
            timeout_sec = max(5, int(bridge_cfg.get("timeout_sec") or 60))
        except (TypeError, ValueError):
            timeout_sec = 60

        try:
            temp_val = max(0.0, min(1.5, float(bridge_cfg.get("temperature")))) if bridge_cfg.get("temperature") is not None else 0.15
        except (TypeError, ValueError):
            temp_val = 0.15
        options: Dict[str, Any] = {"temperature": temp_val, "num_predict": num_predict}
        if bridge_cfg.get("repeat_penalty") is not None:
            try:
                rp_val = max(0.8, min(1.6, float(bridge_cfg["repeat_penalty"])))
                if abs(rp_val - 1.0) > 1e-4:
                    options["repeat_penalty"] = rp_val
            except (TypeError, ValueError):
                pass
        # Optional dedicated num_ctx for fast low-VRAM vision calls (0 = inherit system.yaml num_ctx).
        # CRITICAL: If this exact model is ALREADY resident in Ollama VRAM (per /api/ps), reuse its
        # loaded `context_length` so Ollama does NOT unload & reload the entire model on every frame
        # (which causes severe VRAM thrashing and 35s read timeouts when chat uses a larger num_ctx).
        loaded_ctx = None
        try:
            ps_resp = requests.get(f"{ollama_url.rstrip('/')}/api/ps", timeout=1.5)
            if ps_resp.status_code == 200:
                ps_models = (ps_resp.json() or {}).get("models") or []
                norm_target = model_name.strip().lower()
                for m in ps_models:
                    m_name = str(m.get("name") or m.get("model") or "").strip().lower()
                    if m_name == norm_target or (
                        ":" not in norm_target and m_name == f"{norm_target}:latest"
                    ):
                        cl = m.get("context_length")
                        if cl and int(cl) > 0:
                            loaded_ctx = int(cl)
                        break
        except Exception:
            loaded_ctx = None

        override_ctx = bridge_cfg.get("num_ctx") or bridge_cfg.get("local_num_ctx")
        ctx_val = loaded_ctx
        if ctx_val is None and override_ctx not in (None, "", 0, "0"):
            try:
                if int(override_ctx) > 0:
                    ctx_val = int(override_ctx)
            except (TypeError, ValueError):
                ctx_val = None
        if ctx_val is None and ollama_cfg.get("num_ctx") is not None:
            try:
                if int(ollama_cfg["num_ctx"]) > 0:
                    ctx_val = int(ollama_cfg["num_ctx"])
            except (TypeError, ValueError):
                pass
        if ctx_val is not None:
            options["num_ctx"] = ctx_val
        if ollama_cfg.get("num_gpu") is not None:
            try:
                options["num_gpu"] = int(ollama_cfg["num_gpu"])
            except (TypeError, ValueError):
                pass

        payload: Dict[str, Any] = {
            "model": model_name,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [image_dict["data_b64"]],
                }
            ],
            "stream": False,
            "think": False,
            "options": options,
        }
        if ollama_cfg.get("keep_alive") not in (None, ""):
            payload["keep_alive"] = ollama_cfg["keep_alive"]

        logger.info(
            f"[VisionInspector] Calling local Ollama vision inspector: model={model_name} "
            f"url={chat_url} num_ctx={options.get('num_ctx', 'default')} num_predict={num_predict}"
        )
        resp = requests.post(chat_url, json=payload, timeout=timeout_sec)
        if resp.status_code == 400 and "think" in (resp.text or "").lower():
            payload.pop("think", None)
            resp = requests.post(chat_url, json=payload, timeout=timeout_sec)

        if resp.status_code == 200:
            _OLLAMA_OFFLINE_BACKOFF.pop(ollama_url, None)
            data = resp.json()
            msg = data.get("message") or {}
            response_text = (msg.get("content") or data.get("response") or "").strip()
            if response_text:
                logger.info(f"[VisionInspector] Local Ollama inspection succeeded ({len(response_text)} chars)")
                return response_text
            logger.warning(f"[VisionInspector] Local Ollama model '{model_name}' returned an empty response.")
        elif resp.status_code == 400:
            logger.warning(
                f"[VisionInspector] Ollama 400 for model '{model_name}' — "
                f"model rejected multimodal input. Raw: {resp.text[:200]}"
            )
        else:
            logger.warning(f"[VisionInspector] Ollama returned status {resp.status_code}: {resp.text[:200]}")
    except Exception as e:
        err_str = str(e)
        if "WinError 10061" in err_str or "ConnectionRefusedError" in err_str or "Failed to establish a new connection" in err_str:
            _OLLAMA_OFFLINE_BACKOFF[ollama_url] = time.monotonic() + 30.0
        logger.warning(f"[VisionInspector] Local Ollama inspection failed: {e}")

    return None
