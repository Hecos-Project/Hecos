"""
routes_chat_turn_handlers.py
────────────────────────────────────────────────────────────────────────────
Cohesive pre-inference turn helpers for routes_chat_api.py:
  - Flow input interception
  - Direct TTS slash commands (/speak, /tts, /say, /parla, /voce)
  - Playbook simulation slash commands (/pb, /playbook) & keyword trigger
  - Chat UI persona/avatar hydration helper
"""
import logging
import queue
import sqlite3
import threading
import time
import uuid

from hecos.config.session_config_manager import merge_session_config
from hecos.modules.web_ui.routes_chat_inference import _sessions, _sessions_lock
from hecos.modules.web_ui.routes_chat_inference_phases import MergedConfigManager

_chat_log = logging.getLogger("HecosChatRoutes")

DIRECT_TTS_COMMANDS = ("/speak", "/tts", "/say", "/parla", "/voce")


def resolve_chat_ui_context(cfg_mgr):
    """Resolve persona, avatar, preset name, agent config, and mermaid flag for chat.html."""
    active_persona = cfg_mgr.config.get("ai", {}).get("active_personality", "Hecos_System_Soul")
    active_preset_id = cfg_mgr.config.get("ai", {}).get("active_global_preset")
    active_preset_name = None
    if active_preset_id:
        try:
            from hecos.core.global_presets import get_soul
            active_soul = get_soul(active_preset_id)
            if active_soul:
                if active_soul.meta and active_soul.meta.name:
                    active_preset_name = active_soul.meta.name
                else:
                    active_preset_name = active_preset_id
                if active_soul.persona and active_soul.persona.soul_file:
                    active_persona = active_soul.persona.soul_file
        except Exception:
            pass
    if active_persona.endswith(".yaml"):
        active_persona = active_persona[:-5]

    active_avatar_url = "/assets/Hecos_Logo_SQR_NBG_LogoOnly.png"
    active_avatar_type = "image"
    try:
        from hecos.core.persona.persona_media import PersonaMediaManager
        av_info = PersonaMediaManager.resolve_avatar(active_persona)
        active_avatar_url = av_info.get("url", "/assets/Hecos_Logo_SQR_NBG_LogoOnly.png")
        active_avatar_type = av_info.get("type", "image")
    except Exception:
        pass

    zcfg_for_chat = dict(cfg_mgr.config)
    try:
        from hecos.core.agent.traces import get_agent_config
        zcfg_for_chat["agent"] = get_agent_config()
    except Exception:
        pass

    mermaid_enabled = False
    try:
        from hecos.core.package_manager import is_mermaid_enabled
        mermaid_enabled = is_mermaid_enabled()
    except Exception:
        pass

    return {
        "zcfg_for_chat": zcfg_for_chat,
        "active_persona": active_persona,
        "active_avatar_url": active_avatar_url,
        "active_avatar_type": active_avatar_type,
        "active_preset_name": active_preset_name,
        "mermaid_enabled": mermaid_enabled,
    }


def try_deliver_flow_input(user_msg: str) -> bool:
    """Route message to a waiting flow if one accepts chat input."""
    try:
        from hecos.modules.flows.engine import (
            deliver_user_input, _PENDING_INPUTS, _PENDING_INPUTS_LOCK
        )
        with _PENDING_INPUTS_LOCK:
            pending = list(_PENDING_INPUTS.items())
        if not pending:
            return False

        explicit_text = user_msg[6:].strip() if user_msg.lower().startswith("@flow ") else None
        delivered = False
        for run_id, entry in pending:
            if not entry.get("accept_chat", True):
                continue
            mode = entry.get("intercept_mode", "auto")
            priority = entry.get("multi_run_priority", "first")
            if mode == "api_only":
                continue
            if mode == "explicit":
                if explicit_text is None:
                    continue
                deliver_user_input(run_id, explicit_text)
                delivered = True
            else:
                deliver_user_input(run_id, user_msg)
                delivered = True
            if priority == "first":
                break
        return delivered
    except ImportError:
        return False
    except Exception as _ie:
        _chat_log.warning(f"[Chat] Flow intercept check failed: {_ie}")
        return False


def _save_direct_tts_audio(uid: str, sid: str, audio_id: str) -> None:
    try:
        from hecos.memory.brain_interface import _db_path
        db = _db_path(uid)
        with sqlite3.connect(db, timeout=10) as _conn:
            _conn.execute(
                "UPDATE history SET audio_file = ? WHERE id = ("
                "  SELECT MAX(id) FROM history WHERE session_id = ? AND role = 'assistant'"
                ")",
                (audio_id, sid),
            )
            _conn.commit()
    except Exception as _ae:
        _chat_log.warning(f"[Chat] Direct TTS could not save audio_id to DB: {_ae}")


def try_dispatch_direct_tts(data: dict, user_msg: str, history: list, uid: str, tab_id: str, cfg_mgr):
    """Handle /speak, /tts, /say, /parla, /voce directly without LLM inference; return sid or None."""
    raw_cmd = user_msg.strip()
    first_token = raw_cmd.split()[0].lower() if raw_cmd else ""
    if first_token not in DIRECT_TTS_COMMANDS:
        return None

    from hecos.core.privacy import privacy_manager
    parts = raw_cmd.split(maxsplit=1)
    text_to_speak = parts[1].strip() if len(parts) > 1 else ""
    sid = data.get("session_id") or privacy_manager.get_session_id() or str(uuid.uuid4())
    sess = {"queue": queue.Queue(), "history": list(history), "done": False, "user_id": uid}
    with _sessions_lock:
        _sessions[sid] = sess

    def _handle_direct_tts():
        try:
            if not text_to_speak:
                msg = (
                    "🗣️ **Direct TTS Command (LLM Bypass)**\n\n"
                    "Usage: `/speak <text to pronounce>` (or `/parla`, `/tts`)\n\n"
                    "*Example:*\n"
                    "`/speak Hello Tony, I am Urania. This is a direct voice test.`"
                )
                time.sleep(0.05)
                sess["queue"].put({"type": "token", "text": msg})
                sess["queue"].put({"type": "trace_done", "persona_name": "Direct TTS", "model_info": "Usage"})
                sess["history"].append({"role": "user", "content": user_msg})
                sess["history"].append({"role": "assistant", "content": msg})
                sess["queue"].put({"type": "done", "text": ""})
                sess["done"] = True
                return

            bubble_text = f"🗣️ {text_to_speak}"
            time.sleep(0.05)
            sess["queue"].put({"type": "token", "text": bubble_text})
            sess["queue"].put({"type": "trace_done", "persona_name": "Direct TTS", "model_info": "Bypass LLM"})

            from hecos.modules.web_ui.routes_chat_tts import _maybe_generate_tts
            merged_cfg = merge_session_config(cfg_mgr.config if cfg_mgr else {}, sid)
            active_cfg = MergedConfigManager(cfg_mgr, merged_cfg)

            _chat_log.info(f"[Chat] Direct TTS requested for '{text_to_speak[:50]}'...")
            audio_status, audio_id = _maybe_generate_tts(text_to_speak, active_cfg, on_chunk_ready=lambda *a: None)
            _chat_log.info(f"[Chat] Direct TTS finished: status={audio_status} audio_id={audio_id}")

            if audio_status == "web":
                sess["queue"].put({
                    "type": "audio_ready",
                    "text": "",
                    "audio_id": audio_id or "",
                    "session_id": sid,
                    "tab_id": tab_id,
                })
                if audio_id:
                    _save_direct_tts_audio(sess.get("user_id", "admin"), sid, audio_id)
            elif audio_status == "system":
                sess["queue"].put({
                    "type": "system_audio_playing",
                    "text": "",
                    "session_id": sid,
                    "tab_id": tab_id,
                })

            sess["history"].append({"role": "user", "content": user_msg})
            sess["history"].append({"role": "assistant", "content": bubble_text})
            sess["queue"].put({"type": "done", "text": ""})
            sess["done"] = True
        except Exception as _ex:
            _chat_log.error(f"[Chat] Direct TTS command error: {_ex}")
            sess["queue"].put({"type": "error", "text": f"Errore comando TTS: {_ex}"})
            sess["queue"].put({"type": "done", "text": ""})
            sess["done"] = True

    threading.Thread(target=_handle_direct_tts, daemon=True).start()
    return sid


def _execute_playbook_subcommand(subcmd: str, sid: str) -> str:
    from hecos.modules.playbooks.playbooks import storage as pb_storage
    from hecos.modules.web_ui.extensions.presenter.feed import add_feed_entry

    if subcmd in ("start", "run", "play"):
        state = pb_storage.start_simulation(sid)
        pb = pb_storage.get_playbook(state.get("playbook_id", "")) if state.get("playbook_id") else None
        if not pb:
            for p in pb_storage.list_playbooks():
                if p.get("meta", {}).get("enabled"):
                    pb = p
                    state = pb_storage.start_simulation(sid, pb["meta"]["id"])
                    break
        if not pb:
            return "⚠️ Nessun playbook attivo trovato. Attiva un playbook nel pannello Playbooks prima di avviare la simulazione."
        m = pb.get("mission", {})
        raw_u = m.get("user_role", "User")
        raw_c = m.get("chat_role", "Interlocutor")
        coach_role = m.get("coach_role", "Coach")
        is_swapped = state.get("swapped", False)
        u_role = raw_c if is_swapped else raw_u
        c_role = raw_u if is_swapped else raw_c
        swap_badge = " (⇄ Ruoli Invertiti)" if is_swapped else ""
        add_feed_entry("playbook_event", f"▶ Simulation STARTED{swap_badge} — User: {u_role} · Chat: {c_role} · Coach: {coach_role}", session_id=sid)
        return (
            f"🎮 **Simulazione Avviata!**\n\n"
            f"• **Playbook:** {pb.get('meta', {}).get('name', 'Playbook')}\n"
            f"• **Obiettivo:** {m.get('objective', 'Non specificato')}\n"
            f"• **Il tuo ruolo:** {u_role}\n"
            f"• **Ruolo Chat:** {c_role}\n"
            f"• **Coach (Presenter):** {coach_role}\n\n"
            f"*La simulazione è attiva. Invia il tuo primo messaggio per iniziare!*"
        )
    if subcmd in ("stop", "end", "quit"):
        pb_storage.stop_simulation(sid)
        add_feed_entry("playbook_event", "⏹ Simulation STOPPED — Playbook returned to idle knowledge mode.", session_id=sid)
        return "⏹ **Simulazione Terminata.** Il sistema è tornato alla modalità conversazionale standard."
    if subcmd in ("pause", "freeze"):
        pb_storage.pause_simulation(sid)
        add_feed_entry("playbook_event", "⏸ Simulation PAUSED.", session_id=sid)
        return "⏸ **Simulazione in Pausa.** Usa `/pb start` per riprenderla."
    if subcmd in ("swap", "invert"):
        state = pb_storage.swap_roles(sid)
        pb = pb_storage.get_playbook(state.get("playbook_id", "")) if state.get("playbook_id") else None
        m = pb.get("mission", {}) if pb else {}
        u_role = m.get("chat_role", "Chat") if state.get("swapped") else m.get("user_role", "User")
        c_role = m.get("user_role", "User") if state.get("swapped") else m.get("chat_role", "Chat")
        add_feed_entry("playbook_event", f"⇄ Roles SWAPPED — User: {u_role} · Chat: {c_role}", session_id=sid)
        return f"⇄ **Ruoli Invertiti!**\n\n• **Il tuo nuovo ruolo:** {u_role}\n• **Ruolo Chat:** {c_role}\n\nIl coach si adatta alla nuova prospettiva per guidarti."

    state = pb_storage.get_simulation_state(sid)
    pb = pb_storage.get_playbook(state.get("playbook_id", "")) if state.get("playbook_id") else None
    pb_name = pb.get("meta", {}).get("name", "Nessuno") if pb else "Nessuno"
    return (
        f"📊 **Stato Simulazione:** {state.get('status', 'idle').upper()}\n"
        f"• **Playbook:** {pb_name}\n"
        f"• **Turni eseguiti:** {state.get('turn_count', 0)}\n"
        f"• **Ruoli invertiti:** {'Sì' if state.get('swapped') else 'No'}\n"
        f"• **Violazioni registrate:** {len(state.get('violations', []))}\n\n"
        f"*Comandi disponibili:* `/pb start`, `/pb stop`, `/pb pause`, `/pb swap`, `/pb status`"
    )


def try_dispatch_playbook_cmd(data: dict, user_msg: str, history: list, uid: str):
    """Handle /pb and /playbook slash commands; return session_id or None."""
    pb_cmd = user_msg.strip().lower()
    if not (pb_cmd.startswith("/pb") or pb_cmd.startswith("/playbook")):
        return None

    from hecos.core.privacy import privacy_manager
    sid = data.get("session_id") or privacy_manager.get_session_id() or str(uuid.uuid4())
    sess = {"queue": queue.Queue(), "history": list(history), "done": False, "user_id": uid}
    with _sessions_lock:
        _sessions[sid] = sess

    def _handle_pb_command():
        try:
            parts = pb_cmd.split()
            subcmd = parts[1] if len(parts) > 1 else "status"
            reply_text = _execute_playbook_subcommand(subcmd, sid)
            time.sleep(0.1)
            sess["queue"].put({"type": "token", "text": reply_text})
            sess["queue"].put({"type": "trace_done", "persona_name": "System", "model_info": None})
            sess["history"].append({"role": "user", "content": user_msg})
            sess["history"].append({"role": "assistant", "content": reply_text})
            sess["queue"].put({"type": "done", "text": ""})
            sess["done"] = True
        except Exception as _pbe:
            _chat_log.error(f"[Chat] Playbook command error: {_pbe}")
            sess["queue"].put({"type": "error", "text": f"Errore comando playbook: {_pbe}"})
            sess["queue"].put({"type": "done", "text": ""})
            sess["done"] = True

    threading.Thread(target=_handle_pb_command, daemon=True).start()
    return sid


def maybe_autostart_playbook_keyword(sid: str, user_msg: str) -> None:
    """Start enabled idle playbook simulation when user_msg contains its start keyword."""
    try:
        from hecos.modules.playbooks.playbooks import storage as pb_storage
        from hecos.modules.web_ui.extensions.presenter.feed import add_feed_entry
        sim_state = pb_storage.get_simulation_state(sid)
        active_pbs = [p for p in pb_storage.list_playbooks() if p.get("meta", {}).get("enabled")]
        if active_pbs and sim_state.get("status") == "idle":
            active_pb = active_pbs[0]
            mission = active_pb.get("mission", {})
            kw = (mission.get("start_keyword") or "").strip().lower()
            if kw and kw in user_msg.lower():
                new_state = pb_storage.start_simulation(sid, active_pb.get("meta", {}).get("id"))
                raw_u = mission.get("user_role", "User")
                raw_c = mission.get("chat_role", "Interlocutor")
                coach_role = mission.get("coach_role", "Coach")
                is_swapped = new_state.get("swapped", False)
                u_role = raw_c if is_swapped else raw_u
                c_role = raw_u if is_swapped else raw_c
                swap_badge = " (⇄ Ruoli Invertiti)" if is_swapped else ""
                add_feed_entry("playbook_event", f"▶ Simulation STARTED via keyword '{kw}'{swap_badge} — User: {u_role} · Chat: {c_role} · Coach: {coach_role}", session_id=sid)
    except Exception:
        pass
