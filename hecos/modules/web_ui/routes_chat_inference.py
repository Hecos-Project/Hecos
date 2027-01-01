"""
routes_chat_inference.py
────────────────────────────────────────────────────────────────────────────
Hecos WebUI — Chat Inference Engine
Provides:
  _run_inference()  → background thread that runs the AgentExecutor and pumps
                      tokens into the session SSE queue
  _sessions         → shared dict {sid: {queue, history, done, user_id}}
  _sessions_lock    → threading.Lock for safe session access
"""
import logging
import queue
import threading
import time

from hecos.core.logging import logger as _chat_log
from hecos.modules.web_ui.routes_chat_inference_phases import (
    _CAMERA_TOKEN,
    _WEBUI_INFERENCE_TIMEOUT,
    build_active_config_manager,
    emit_exchange_events,
    emit_turn_status_ack,
    extract_and_stream_response,
    handle_tts_delivery,
    is_session_incognito,
    mark_interrupted_on_error,
    persist_and_emit_trace_done,
    recover_config_manager,
    start_inference_watchdog,
)
from hecos.modules.web_ui.routes_chat_tts import _maybe_generate_tts, set_last_audio_path

_sessions = {}
_sessions_lock = threading.Lock()


def _run_inference(sess: dict, session_id: str, user_message: str, history: list, cfg_mgr, images=None, user_id="admin", user_role="admin", sender_tab_id=None, resume_checkpoint=None, turn_options=None):
    if not sess:
        return

    turn_id = sess.get("turn_id")
    cancel_event = sess.get("cancel_event")
    if not turn_id or cancel_event is None:
        from hecos.core.agent.turn_control import register_turn
        turn_id, cancel_event = register_turn(session_id)
        sess["turn_id"] = turn_id
        sess["cancel_event"] = cancel_event

    t_start = time.monotonic()
    _chat_log.info(f"[INFERENCE] ══ START sid={session_id[:8]} turn={turn_id} user={user_id} msg_len={len(user_message)} images={len(images) if images else 0}")

    try:
        from hecos.core.llm import brain  # noqa: F401 – ensure core is importable
    except Exception as e:
        _chat_log.error(f"[INFERENCE] Core import failed: {e}", exc_info=True)
        sess["queue"].put({"type": "error", "text": f"Core import failed: {e}"})
        sess["done"] = True
        return

    _timed_out = threading.Event()
    _last_activity = [time.monotonic()]
    start_inference_watchdog(sess, session_id, t_start, _timed_out, _last_activity, _WEBUI_INFERENCE_TIMEOUT)

    try:
        from hecos.core.agent.loop import AgentExecutor
        from hecos.modules.web_ui.server import get_state_manager

        sm = get_state_manager()
        if sm and user_message and hasattr(sm, "record_chat_message"):
            sm.record_chat_message(user_message)

        cfg_mgr = recover_config_manager(cfg_mgr, sm)
        active_cfg_mgr, eff_preset_id = build_active_config_manager(cfg_mgr, session_id, turn_options)

        def _session_trace(msg, level: str = "info"):
            _last_activity[0] = time.monotonic()
            if (cancel_event is not None and cancel_event.is_set()) or sess.get("done"):
                return
            if isinstance(msg, dict):
                if msg.get("type") == "heartbeat":
                    return
                sess["queue"].put(msg)
            else:
                sess["queue"].put({"type": "agent_trace", "level": level, "message": str(msg)})

        agent = AgentExecutor(
            config=active_cfg_mgr.config,
            config_manager=active_cfg_mgr,
            state_manager=sm,
            trace_callback=_session_trace,
            current_user_id=user_id,
            current_user_role=user_role,
            session_id=session_id,
            sender_tab_id=sender_tab_id,
            cancel_event=cancel_event,
            turn_id=turn_id,
        )

        # Allow browser to open the SSE stream BEFORE first tokens arrive.
        time.sleep(0.4)
        emit_turn_status_ack(sess, session_id, sender_tab_id, user_message, active_cfg_mgr.config, cancel_event)
        _scoped_meta = active_cfg_mgr.config.get("_turn_scoped_tools_meta") if isinstance(active_cfg_mgr.config, dict) else None
        if isinstance(_scoped_meta, dict) and _scoped_meta.get("active"):
            sess["queue"].put({"type": "tools_override_state", **_scoped_meta})

        _chat_log.info("[INFERENCE] Calling AgentExecutor.run_agentic_loop...")
        t_llm_start = time.monotonic()
        try:
            from hecos.core.events import emit
            emit("user_message_sent", {"session_id": session_id, "user_message": user_message})
        except Exception as e:
            _chat_log.warning(f"[INFERENCE] Could not emit user_message_sent: {e}")

        full_text, clean_voice = agent.run_agentic_loop(
            user_message, voice_status=True, images=images, resume_checkpoint=resume_checkpoint
        )
        t_llm_end = time.monotonic()
        _chat_log.info(f"[INFERENCE] AgentExecutor returned in {t_llm_end - t_llm_start:.2f}s | response_len={len(full_text or '')} chars")
        _timed_out.set()

        from hecos.core.agent.turn_control import is_turn_superseded
        if (cancel_event is not None and cancel_event.is_set()) or is_turn_superseded(session_id, turn_id):
            _chat_log.info(f"[INFERENCE] Turn '{turn_id}' cancelled/superseded — stopping output & TTS pipeline.")
            if not sess.get("done"):
                sess["queue"].put({"type": "error", "text": "⛔ Generation aborted."})
            return

        if sess.get("done"):
            _chat_log.warning(f"[INFERENCE] Watchdog already fired, late LLM response finished in {t_llm_end - t_llm_start:.1f}s.")
            sess["history"].append({"role": "user", "content": user_message})
            sess["history"].append({"role": "assistant", "content": full_text})
            emit_exchange_events(session_id, user_message, full_text)
            return

        full_text, camera_request_pending = extract_and_stream_response(sess, full_text)
        incognito = is_session_incognito(session_id)
        persist_and_emit_trace_done(sess, active_cfg_mgr, agent, session_id, user_id, incognito)

        if camera_request_pending:
            sess["queue"].put({"type": "camera_request"})

        sess["history"].append({"role": "user", "content": user_message})
        sess["history"].append({"role": "assistant", "content": full_text})

        if eff_preset_id and not incognito and not (cancel_event is not None and cancel_event.is_set()):
            try:
                from hecos.core.global_presets.usage_stats import record_preset_usage
                record_preset_usage(eff_preset_id, session_id=session_id)
            except Exception:
                pass

        if (cancel_event is not None and cancel_event.is_set()) or is_turn_superseded(session_id, turn_id):
            _chat_log.info(f"[INFERENCE] Turn '{turn_id}' cancelled/superseded before TTS.")
            if not sess.get("done"):
                sess["queue"].put({"type": "error", "text": "⛔ Generation aborted."})
            return

        emit_exchange_events(session_id, user_message, full_text)
        if not incognito and not (cancel_event is not None and cancel_event.is_set()):
            try:
                from hecos.core.chat_title import maybe_auto_rename_session_async
                maybe_auto_rename_session_async(session_id, user_message, full_text, active_cfg_mgr.config)
            except Exception as _at_err:
                _chat_log.debug(f"[INFERENCE] Auto-title skipped: {_at_err}")
        tts_completed = handle_tts_delivery(
            sess, session_id, sender_tab_id, full_text, clean_voice,
            active_cfg_mgr, incognito, _last_activity, _maybe_generate_tts,
            cancel_event=cancel_event,
        )
        if not tts_completed or (cancel_event is not None and cancel_event.is_set()) or is_turn_superseded(session_id, turn_id):
            _chat_log.info(f"[INFERENCE] Turn '{turn_id}' cancelled/superseded during TTS.")
            if not sess.get("done"):
                sess["queue"].put({"type": "error", "text": "⛔ Generation aborted."})
            return
        sess["queue"].put({"type": "done", "text": ""})

    except Exception as exc:
        _timed_out.set()
        mark_interrupted_on_error(session_id, turn_id, exc)
        _chat_log.error(f"[INFERENCE] ❌ Exception after {time.monotonic() - t_start:.2f}s: {exc}", exc_info=True)
        if not sess.get("done"):
            sess["queue"].put({"type": "error", "text": str(exc)})
    finally:
        _timed_out.set()
        try:
            if not sess.get("done") and active_cfg_mgr and isinstance(active_cfg_mgr.config, dict) and active_cfg_mgr.config.get("_turn_scoped_tools_meta"):
                sess["queue"].put({"type": "tools_override_state", "active": False})
        except Exception:
            pass
        try:
            from hecos.core.agent.turn_control import complete_turn
            complete_turn(turn_id)
        except Exception:
            pass
        sess["done"] = True
        _chat_log.info(f"[INFERENCE] ══ END sid={session_id[:8]} turn={turn_id} total={time.monotonic() - t_start:.2f}s")
