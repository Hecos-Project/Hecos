"""
hecos/core/llm/payload_tracker.py
Tracks payload telemetry, token estimates, tool schemas cost, and active model state.
"""

import os
import json
import datetime
from typing import Any, Dict, Optional

from hecos.core.logging.logger import debug as zlog_debug, info as zlog_info

# Global variable to store last payload metadata for WebUI inspection
LAST_PAYLOAD_INFO: Dict[str, Any] = {
    "model": "None",
    "provider": "None",
    "backend_mode": "",
    "backend_provider": "",
    "backend_label": "",
    "system_chars": 0,
    "user_chars": 0,
    "tools_chars": 0,
    "total_chars": 0,
    "approx_tokens": 0,
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "messages_count": 0,
    "messages_preview": [],
    "plugins_cost": {},
    "model_info": None,
    "payload_control": {
        "send_tools": True,
        "tools_count": 0,
        "send_personality": True,
        "send_memory": True,
    },
}

_LOCAL_BACKENDS = frozenset({"ollama", "kobold", "koboldcpp", "llama_cpp", "llamacpp", "local"})
_CLOUD_PROVIDERS = frozenset({
    "gemini", "openai", "anthropic", "groq", "openrouter", "deepseek",
    "xai", "mistral", "cohere", "together_ai", "together", "fireworks_ai",
    "fireworks", "perplexity", "azure", "bedrock", "vertex_ai",
    "huggingface", "replicate", "dashscope", "cerebras", "sambanova", "novita",
})
_CLOUD_MODEL_PREFIXES = (
    ("gemini-", "gemini"),
    ("gpt-", "openai"),
    ("o1-", "openai"),
    ("o3-", "openai"),
    ("o4-", "openai"),
    ("claude-", "anthropic"),
    ("grok-", "xai"),
    ("deepseek-", "deepseek"),
)


def classify_backend_metadata(
    backend_type: Optional[str],
    model_name: Optional[str] = "",
    provider: Optional[str] = "",
) -> Dict[str, str]:
    """Classify backend inference mode ('local' vs 'cloud') and engine/provider label."""
    raw_bt = str(backend_type or "").strip().lower()
    raw_prov = str(provider or "").strip().lower()
    raw_model = str(model_name or "").strip()
    model_lower = raw_model.lower()
    model_prefix = model_lower.split("/", 1)[0].strip() if "/" in model_lower else ""

    if raw_bt in _LOCAL_BACKENDS:
        mode = "local"
        eff_prov = raw_prov if raw_prov and raw_prov not in ("local", "unknown", "none") else (
            "" if raw_bt == "local" else raw_bt
        )
    elif raw_bt in ("cloud", "api") or raw_bt in _CLOUD_PROVIDERS:
        mode = "cloud"
        if raw_prov and raw_prov not in ("cloud", "api", "unknown", "none"):
            eff_prov = raw_prov
        elif raw_bt in _CLOUD_PROVIDERS:
            eff_prov = raw_bt
        elif model_prefix:
            eff_prov = model_prefix
        else:
            eff_prov = next((p for pref, p in _CLOUD_MODEL_PREFIXES if model_lower.startswith(pref)), "")
    else:
        if raw_prov in _LOCAL_BACKENDS:
            mode = "local"
            eff_prov = "" if raw_prov == "local" else raw_prov
        elif raw_prov in _CLOUD_PROVIDERS or raw_prov in ("cloud", "api"):
            mode = "cloud"
            eff_prov = "" if raw_prov in ("cloud", "api") else raw_prov
        elif model_prefix in _CLOUD_PROVIDERS:
            mode = "cloud"
            eff_prov = model_prefix
        elif model_lower.endswith(".gguf"):
            mode = "local"
            eff_prov = "llama_cpp"
        else:
            inferred_cloud = next((p for pref, p in _CLOUD_MODEL_PREFIXES if model_lower.startswith(pref)), "")
            if inferred_cloud:
                mode = "cloud"
                eff_prov = inferred_cloud
            else:
                mode = ""
                eff_prov = "" if raw_bt in ("", "unknown", "none", "auto", "hybrid") else raw_bt

    if mode == "local":
        label = f"Local ({eff_prov})" if eff_prov else "Local"
    elif mode == "cloud":
        label = f"Cloud ({eff_prov})" if eff_prov else "Cloud"
    else:
        label = eff_prov or (raw_bt if raw_bt and raw_bt not in ("unknown", "none") else "Unknown")

    return {
        "backend_mode": mode,
        "provider": eff_prov,
        "backend_label": label,
    }


_LOCAL_TTS_ENGINES = frozenset({"piper", "kokoro", "xtts", "xtts2", "pyttsx3", "bark", "local"})
_CLOUD_TTS_ENGINES = frozenset({"elevenlabs", "openai", "openai_tts", "edge_tts", "edge", "google", "gtts", "azure_tts", "cloud"})
_LOCAL_STT_ENGINES = frozenset({"whisper_local", "whisper", "faster_whisper", "transformers", "local"})
_CLOUD_STT_ENGINES = frozenset({"google", "openai", "openai_stt", "deepgram", "azure", "cloud", "groq"})


def _is_local_url(url: str) -> bool:
    u = str(url or "").strip().lower()
    if not u:
        return True
    return any(host in u for host in ("127.0.0.1", "localhost", "0.0.0.0", "[::1]"))


def classify_audio_backend_metadata(
    audio_cfg: Optional[dict] = None,
    tts_engine: Optional[str] = None,
    tts_voice: Optional[str] = None,
    stt_engine: Optional[str] = None,
    stt_model: Optional[str] = None,
) -> Dict[str, str]:
    """Classify audio TTS/STT mode ('local' vs 'cloud'), engine, and active model."""
    import os

    ac = audio_cfg if isinstance(audio_cfg, dict) else {}

    # 1. TTS classification
    raw_tts = str(tts_engine or ac.get("active_engine") or "").strip().lower()
    if raw_tts == "xtts":
        raw_tts = "xtts2"
    elif raw_tts == "fish":
        raw_tts = "fish_speech"

    tts_mode = ""
    tts_model = ""
    eff_voice = str(tts_voice or "").strip()

    if raw_tts == "piper":
        tts_mode = "local"
        if eff_voice and eff_voice.lower() not in ("default", "unknown", "none"):
            tts_model = os.path.splitext(os.path.basename(eff_voice))[0]
            eff_voice = tts_model
        else:
            onnx_raw = str(ac.get("onnx_model") or "").strip()
            if onnx_raw:
                tts_model = os.path.splitext(os.path.basename(onnx_raw))[0]
                if not eff_voice:
                    eff_voice = tts_model
    elif raw_tts == "kokoro":
        tts_mode = "local"
        k_cfg = ac.get("kokoro") if isinstance(ac.get("kokoro"), dict) else {}
        tts_model = "Kokoro-82M"
        if not eff_voice:
            eff_voice = str(k_cfg.get("voice") or "").strip()
    elif raw_tts == "xtts2":
        tts_mode = "local"
        x_cfg = ac.get("xtts") if isinstance(ac.get("xtts"), dict) else {}
        tts_model = "XTTSv2"
        if not eff_voice:
            eff_voice = str(x_cfg.get("speaker") or "").strip()
    elif raw_tts == "fish_speech":
        f_cfg = ac.get("fish_speech") if isinstance(ac.get("fish_speech"), dict) else {}
        api_url = str(f_cfg.get("api_url") or "").strip()
        tts_mode = "local" if _is_local_url(api_url) else "cloud"
        tts_model = str(f_cfg.get("model_checkpoint") or ("fish-api" if tts_mode == "cloud" else "s2-pro")).strip()
        if not eff_voice:
            eff_voice = str(f_cfg.get("reference_audio") or f_cfg.get("reference_id") or "default").strip()
    elif raw_tts in _CLOUD_TTS_ENGINES:
        tts_mode = "cloud"
        tts_model = eff_voice
    elif raw_tts in _LOCAL_TTS_ENGINES:
        tts_mode = "local"
        tts_model = eff_voice

    tts_model_display = tts_model or eff_voice
    if tts_mode == "local":
        inner = f"{raw_tts} · {tts_model_display}" if (raw_tts and tts_model_display) else (raw_tts or tts_model_display)
        tts_label = f"Local ({inner})" if inner else "Local"
    elif tts_mode == "cloud":
        inner = f"{raw_tts} · {tts_model_display}" if (raw_tts and tts_model_display) else (raw_tts or tts_model_display)
        tts_label = f"Cloud ({inner})" if inner else "Cloud"
    elif raw_tts:
        tts_label = f"{raw_tts} · {tts_model_display}" if tts_model_display else raw_tts
    else:
        tts_label = ""

    # 2. STT classification
    raw_stt = str(stt_engine or ac.get("stt_engine") or "").strip().lower()
    w_cfg = ac.get("stt_whisper") if isinstance(ac.get("stt_whisper"), dict) else {}
    eff_stt_model = str(stt_model or "").strip()
    stt_mode = ""

    if raw_stt in _LOCAL_STT_ENGINES:
        stt_mode = "local"
        if not eff_stt_model:
            eff_stt_model = str(w_cfg.get("model_size") or "small").strip()
    elif raw_stt in _CLOUD_STT_ENGINES:
        stt_mode = "cloud"
        if not eff_stt_model and raw_stt == "google":
            eff_stt_model = "Web Speech"

    if stt_mode == "local":
        inner = f"{raw_stt} · {eff_stt_model}" if (raw_stt and eff_stt_model) else (raw_stt or eff_stt_model)
        stt_label = f"Local ({inner})" if inner else "Local"
    elif stt_mode == "cloud":
        inner = f"{raw_stt} · {eff_stt_model}" if (raw_stt and eff_stt_model) else (raw_stt or eff_stt_model)
        stt_label = f"Cloud ({inner})" if inner else "Cloud"
    elif raw_stt:
        stt_label = f"{raw_stt} · {eff_stt_model}" if eff_stt_model else raw_stt
    else:
        stt_label = ""

    # 3. Combined Audio Backend label & mode
    if tts_label and stt_label:
        audio_label = f"TTS: {tts_label} · STT: {stt_label}"
        if tts_mode == stt_mode:
            audio_mode = tts_mode
        elif tts_mode and stt_mode:
            audio_mode = "hybrid"
        else:
            audio_mode = tts_mode or stt_mode
    elif tts_label:
        audio_label = tts_label
        audio_mode = tts_mode
    else:
        audio_label = stt_label
        audio_mode = stt_mode

    return {
        "tts_engine": raw_tts,
        "tts_voice": eff_voice,
        "tts_mode": tts_mode,
        "tts_model": tts_model_display,
        "tts_label": tts_label,
        "stt_engine": raw_stt,
        "stt_model": eff_stt_model,
        "stt_mode": stt_mode,
        "stt_label": stt_label,
        "audio_backend_mode": audio_mode,
        "audio_backend_label": audio_label,
    }


def get_active_model(cfg: Optional[dict] = None) -> str:
    """Returns the name of the last actively used model, falling back to config."""
    if LAST_PAYLOAD_INFO.get("model") != "None":
        return str(LAST_PAYLOAD_INFO["model"])
    if cfg:
        btype = cfg.get("backend", {}).get("type", "ollama")
        if btype == "hybrid":
            cloud_m = cfg.get("backend", {}).get("cloud", {}).get("model", "")
            if cloud_m:
                return str(cloud_m)
            btype = "ollama"
        return str(cfg.get("backend", {}).get(btype, {}).get("model", "?"))
    return "?"


def analyze_and_record_payload(
    params: Dict[str, Any],
    model_name: str,
    backend_type: str,
    specific_config: Dict[str, Any],
) -> None:
    """Calculates characters, token approximations, and tool schemas overhead."""
    try:
        messages = params.get("messages", [])
        tools = params.get("tools", [])

        sys_chars = sum(len(str(m.get('content', ''))) for m in messages if m.get('role') == 'system')
        usr_chars = sum(len(str(m.get('content', ''))) for m in messages if m.get('role') != 'system')
        tls_chars = len(json.dumps(tools)) if tools else 0
        tot_chars = sys_chars + usr_chars + tls_chars

        plugins_cost: Dict[str, int] = {}
        for tool in tools:
            try:
                name = tool.get("function", {}).get("name", "")
                tag = name.split("__")[0] if "__" in name else "CORE_TOOLS"
                tool_size = len(json.dumps(tool))
                plugins_cost[tag] = plugins_cost.get(tag, 0) + tool_size
            except Exception:
                pass

        preview_msgs = []
        for pm in messages[-2:]:
            pm_cnt = str(pm.get("content") or "")
            if len(pm_cnt) > 600:
                pm_cnt = pm_cnt[:600] + " ... [TRUNCATED]"
            preview_msgs.append({"role": pm.get("role", "unknown"), "content": pm_cnt})

        pctrl = specific_config.get("payload_control") or {}
        tools_on = bool(tools)
        tools_cnt = len(tools)

        _b_meta = classify_backend_metadata(backend_type, model_name, specific_config.get("provider", ""))
        LAST_PAYLOAD_INFO.update({
            "model": model_name,
            "provider": backend_type,
            "backend_mode": _b_meta["backend_mode"],
            "backend_provider": _b_meta["provider"],
            "backend_label": _b_meta["backend_label"],
            "model_info": None,
            "system_chars": sys_chars,
            "user_chars": usr_chars,
            "tools_chars": tls_chars,
            "total_chars": tot_chars,
            "approx_tokens": tot_chars // 3,  # Approximate 1 token ~ 3-4 chars
            "prompt_tokens": 0,               # Reset prior counters
            "completion_tokens": 0,
            "messages_count": len(messages),
            "messages_preview": preview_msgs,
            "plugins_cost": plugins_cost,
            "payload_control": {
                "send_tools": tools_on,
                "tools_count": tools_cnt,
                "send_personality": pctrl.get("send_personality", True),
                "send_memory": pctrl.get("send_memory", True),
                "include_thinking": pctrl.get("include_thinking_in_history", False),
            },
        })

        t_label = f"ON ({tools_cnt} tools, {tls_chars:,} chars)" if tools_on else "OFF (0 chars)"
        approx_t = tot_chars // 3
        zlog_info(
            "LiteLLM",
            f"[PAYLOAD CONTROL] Tools: {t_label} | System: {sys_chars:,} chars | "
            f"User: {usr_chars:,} chars | Prompt: ~{approx_t:,} tokens",
        )
    except Exception as e:
        zlog_debug("LiteLLM", f"Payload analysis skipped: {e}")


def update_usage_telemetry(usage: Any) -> None:
    """Updates real token counts from provider usage metadata."""
    if not usage:
        return
    try:
        if isinstance(usage, dict):
            pt = usage.get("prompt_tokens", 0)
            ct = usage.get("completion_tokens", 0)
            tt = usage.get("total_tokens", LAST_PAYLOAD_INFO["approx_tokens"])
        else:
            pt = getattr(usage, "prompt_tokens", 0)
            ct = getattr(usage, "completion_tokens", 0)
            tt = getattr(usage, "total_tokens", LAST_PAYLOAD_INFO["approx_tokens"])

        LAST_PAYLOAD_INFO["prompt_tokens"] = pt
        LAST_PAYLOAD_INFO["completion_tokens"] = ct
        LAST_PAYLOAD_INFO["approx_tokens"] = tt
    except Exception:
        pass


def dump_debug_payload(params: Dict[str, Any], model_name: str) -> None:
    """Dumps request parameters and payload structure to rotated logs/payloads.log."""
    try:
        from hecos.core.constants import LOGS_DIR
        from hecos.core.logging.logger import get_log_rotation_policy
        from hecos.core.logging.rotation import append_rotated_text
        payload_log_path = os.path.join(LOGS_DIR, "payloads.log")
        max_bytes, retention = get_log_rotation_policy()
        dump_data = {
            "timestamp": datetime.datetime.now().isoformat(),
            "model": model_name,
            "messages": params.get("messages", []),
            "tools": params.get("tools", []),
            "ollama_options": params.get("extra_body", {}).get("options", {}),
            "think_param": params.get("extra_body", {}).get("think", "<not set>"),
        }
        chunk = (
            "\n" + "=" * 80 + "\n"
            f"=== PAYLOAD START | {dump_data['timestamp']} | model: {model_name} ===\n"
            + "=" * 80 + "\n\n"
            + json.dumps(dump_data, indent=2)
            + "\n\n" + "=" * 80 + "\n"
            f"=== PAYLOAD END | {dump_data['timestamp']} ===\n"
            + "=" * 80 + "\n"
        )
        append_rotated_text(payload_log_path, chunk, max_bytes=max_bytes, retention=retention)
    except Exception as e:
        zlog_debug("LiteLLM", f"Could not dump payload to log: {e}")

