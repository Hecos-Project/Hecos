"""
hecos/core/proactive/chat_bridge.py
Isolated bridge that persists Proactive Companion announcements (when the
`webui_chat` channel is enabled) into the active Hecos Chat session.

Privacy & Deduplication Guarantees:
  - Incognito sessions: RAM-only via `session_manager.add_ram_message` (zero disk writes).
  - Normal sessions: SQLite insert into the active user vault `history` table.
  - Never emits `chat_background_append` SSE events, because `ProactiveOutbox`
    already broadcasts the dedicated `companion_event` SSE payload (preventing
    duplicate bubbles in open Chat tabs while ensuring history persistence on
    page reload or when returning from Central Hub to Chat).
"""
from __future__ import annotations

import contextlib
import copy
import json
import sqlite3
from datetime import datetime
from typing import Any, Dict, Optional

from hecos.core.logging import logger


def _resolve_current_user_id() -> str:
    try:
        from flask_login import current_user
        if current_user and getattr(current_user, "is_authenticated", False):
            uname = getattr(current_user, "username", None)
            if uname:
                return str(uname)
    except Exception:
        pass
    return "admin"


def _resolve_active_session_id() -> Optional[str]:
    """Return the active chat session ID, falling back to the most recent open session."""
    try:
        from hecos.core.privacy import privacy_manager
        sid = privacy_manager.get_session_id()
        if sid:
            return str(sid)
    except Exception:
        pass

    try:
        from hecos.memory import session_manager
        sessions = session_manager.get_sessions(include_archived=False) or []
        if sessions:
            return str(sessions[0].get("id") or "") or None
    except Exception:
        pass

    return None


def _resolve_runtime_cfg(merged_config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Return runtime config ensuring backend/llm/ai/voice dicts exist for rich tooltip building."""
    cfg = copy.deepcopy(merged_config) if isinstance(merged_config, dict) else {}
    if not cfg.get("backend") or not cfg.get("llm") or not cfg.get("voice"):
        try:
            from hecos.core.llm.brain import load_config
            base = load_config() or {}
            for sec in ("backend", "llm", "ai", "voice"):
                if sec not in cfg and isinstance(base.get(sec), dict):
                    cfg[sec] = copy.deepcopy(base[sec])
        except Exception:
            pass
    return cfg


def build_proactive_model_info(
    *,
    event_id: str,
    event_type: str,
    severity: str = "info",
    source: str = "HECOS_CORE",
    preset_id: str = "",
    preset_name: str = "",
    persona_name: str = "",
    backend_used: str = "",
    style_used: str = "",
    failover_mode: str = "none",
    merged_config: Optional[Dict[str, Any]] = None,
    session_id: Optional[str] = None,
    audio_url: str = "",
    quiet_hours_muted: bool = False,
    quiet_hours_window: str = "",
) -> Dict[str, Any]:
    """
    Build rich `model_info` metadata matching normal chat messages & sidebar telemetry
    (Model, Backend, Preset, Soul, Temp/Top P/Rep Pen, Ctx/Predict/GPU, TTS Engine/Voice).
    """
    persona_label = (persona_name or preset_name or preset_id or "Hecos_System_Soul").strip()
    clean_soul = persona_label[:-5] if persona_label.endswith(".yaml") else persona_label
    preset_label = (preset_name or preset_id or persona_label).strip()
    is_template = (backend_used == "template") or str(style_used or "").startswith("template")

    cfg = _resolve_runtime_cfg(merged_config)
    info: Dict[str, Any] = {}
    try:
        from hecos.core.llm.history_manager import HistoryManager

        eff_b = str(backend_used or "").strip().lower()
        backends = cfg.get("backend") or {}
        if is_template or not eff_b or eff_b == "proactive":
            eff_b = str(backends.get("type") or "ollama").strip().lower()
        b_cfg = copy.deepcopy(backends.get(eff_b) or {})
        b_cfg.setdefault("backend_type", eff_b)
        built_str = HistoryManager._build_model_info(b_cfg, cfg.get("llm") or {}, cfg)
        if built_str:
            parsed = json.loads(built_str)
            if isinstance(parsed, dict):
                info.update(parsed)

        if is_template:
            info["model"] = "Static Template (Zero LLM)"
            info["backend"] = "template"
            info["backend_mode"] = "local"
            info["backend_label"] = f"Static Template · Proactive ({style_used or 'template_fast'})"
        else:
            base_lbl = str(info.get("backend_label") or eff_b or "Proactive")
            info["backend_label"] = f"{base_lbl} · Proactive ({style_used or 'auto'})"

        info["global_preset"] = preset_label
        info["persona"] = clean_soul
        _, enriched = HistoryManager.enrich_model_info(
            info,
            config=cfg,
            session_id=session_id,
            persona_name=clean_soul,
        )
        if isinstance(enriched, dict):
            info = enriched
    except Exception:
        info = {
            "model": backend_used or "companion",
            "backend": backend_used or "proactive",
            "backend_label": f"Proactive Companion ({style_used or 'auto'})",
            "global_preset": preset_label,
            "persona": clean_soul,
        }

    info["proactive"] = True
    info["event_id"] = event_id
    info["event_type"] = event_type
    info["severity"] = severity
    info["source"] = source
    info["style_used"] = style_used or "auto"
    info["failover_mode"] = failover_mode or "none"
    info["global_preset"] = preset_label
    info["persona"] = clean_soul
    info["persona_name"] = persona_label
    if audio_url:
        info["audio_url"] = str(audio_url)
    if quiet_hours_muted:
        info["quiet_hours_muted"] = True
        if quiet_hours_window:
            info["quiet_hours_window"] = str(quiet_hours_window)
    return info


def append_proactive_message_to_active_session(
    text: str,
    *,
    event_id: str,
    event_type: str,
    severity: str = "info",
    source: str = "HECOS_CORE",
    preset_id: str = "",
    preset_name: str = "",
    persona_name: str = "",
    backend_used: str = "",
    style_used: str = "",
    failover_mode: str = "none",
    merged_config: Optional[Dict[str, Any]] = None,
    model_info_override: Optional[Dict[str, Any]] = None,
    audio_url: str = "",
    quiet_hours_muted: bool = False,
    quiet_hours_window: str = "",
    session_id: Optional[str] = None,
) -> Optional[str]:
    """
    Persist a proactive `webui_chat` announcement into the active chat session.
    Returns the target `session_id` if stored, otherwise `None`.
    Never raises.
    """
    clean_text = (text or "").strip()
    if not clean_text:
        return None

    try:
        from hecos.core.privacy import privacy_manager
        from hecos.memory import session_manager
        from hecos.memory.brain_interface import _db_path, initialize_user_vault, is_memory_enabled

        target_sid = str(session_id or "").strip() or _resolve_active_session_id()
        session_id = target_sid
        if not session_id:
            logger.debug(
                f"[PROACTIVE:CHAT] No active chat session found for '{event_type}'; "
                f"delivering via live SSE only."
            )
            return None

        # Store the real Soul/Persona identifier (e.g. 'Urania_9800') so chat_renderer
        # resolves the exact character avatar via /api/persona/avatar on restore/reload.
        persona_label = (persona_name or preset_name or preset_id or "Hecos_System_Soul").strip()
        model_info_payload = (
            dict(model_info_override)
            if isinstance(model_info_override, dict)
            else build_proactive_model_info(
                event_id=event_id,
                event_type=event_type,
                severity=severity,
                source=source,
                preset_id=preset_id,
                preset_name=preset_name,
                persona_name=persona_name,
                backend_used=backend_used,
                style_used=style_used,
                failover_mode=failover_mode,
                merged_config=merged_config,
                session_id=session_id,
                audio_url=audio_url,
                quiet_hours_muted=quiet_hours_muted,
                quiet_hours_window=quiet_hours_window,
            )
        )
        model_info_str = json.dumps(model_info_payload, ensure_ascii=False)

        # 1. Incognito sessions -> strictly RAM-only (zero SQLite/disk writes)
        if privacy_manager.is_session_incognito(session_id):
            session_manager.add_ram_message(
                session_id,
                "assistant",
                clean_text,
                persona_name=persona_label,
                model_info=model_info_str,
            )
            logger.info(
                f"[PROACTIVE:CHAT] Stored '{event_type}' in Incognito RAM session '{session_id[:8]}' "
                f"(zero disk writes)."
            )
            return session_id

        # 2. Normal sessions -> respect memory toggle, write directly without duplicate SSE broadcast
        if not is_memory_enabled(None):
            logger.debug("[PROACTIVE:CHAT] Episodic memory disabled; skipping DB persist (live SSE only).")
            return None

        user_id = _resolve_current_user_id()
        initialize_user_vault(user_id)
        db_path = _db_path(user_id)
        ts_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        with contextlib.closing(sqlite3.connect(db_path, timeout=15)) as conn:
            conn.execute(
                "INSERT INTO history (timestamp, role, message, session_id, persona_name, model_info) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (ts_str, "assistant", clean_text, session_id, persona_label, model_info_str),
            )
            conn.commit()

        try:
            session_manager.auto_limit_history(user_id=user_id)
            session_manager.touch_session(session_id)
        except Exception:
            pass

        logger.info(
            f"[PROACTIVE:CHAT] Persisted '{event_type}' into chat session '{session_id[:8]}' "
            f"(user='{user_id}', persona='{persona_label}')."
        )
        return session_id

    except Exception as exc:
        logger.warning(f"[PROACTIVE:CHAT] Failed persisting proactive message to chat session: {exc}")
        return None
