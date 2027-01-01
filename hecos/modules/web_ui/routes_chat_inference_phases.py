"""
routes_chat_inference_phases.py
────────────────────────────────────────────────────────────────────────────
Cohesive helper functions for WebUI chat inference execution phases:
watchdog, config/session merging, visual status ack, response streaming,
history metadata persistence, TTS delivery, and error recovery.
"""
import json as _json
import re as _re
import sqlite3
import sys as _sys
import threading
import time

from hecos.core.logging import logger as _chat_log

_CAMERA_TOKEN = "[CAMERA_SNAPSHOT_REQUEST]"
_WEBUI_INFERENCE_TIMEOUT = 900


class MergedConfigManager:
    """Per-session view over ConfigManager holding a merged config snapshot."""

    def __init__(self, base_mgr, merged_dict):
        self._base = base_mgr
        self.config = merged_dict

    def save_config(self):
        pass

    def __getattr__(self, name):
        return getattr(self._base, name)


def resolve_webui_timeout(default_timeout: int = _WEBUI_INFERENCE_TIMEOUT) -> int:
    try:
        import hecos.core.keys.key_manager as _km_mod
        return max(300, int(getattr(_km_mod, "_KM_WEBUI_INFERENCE_TIMEOUT", default_timeout)))
    except Exception:
        return max(300, int(default_timeout))


def start_inference_watchdog(sess: dict, session_id: str, t_start: float, timed_out: threading.Event, last_activity: list, default_timeout: int = _WEBUI_INFERENCE_TIMEOUT) -> None:
    """Start daemon thread aborting stalled SSE inference sessions."""
    webui_timeout = resolve_webui_timeout(default_timeout)
    max_turn_timeout = max(webui_timeout * 4, 3600)

    def _watchdog():
        while not timed_out.is_set():
            now = time.monotonic()
            inactivity = now - last_activity[0]
            elapsed = now - t_start
            if inactivity > webui_timeout or elapsed > max_turn_timeout:
                _chat_log.warning(
                    f"[INFERENCE] ⚠️ WATCHDOG TIMEOUT after {elapsed:.1f}s "
                    f"(inactivity={inactivity:.1f}s, limit={webui_timeout}s) sid={session_id[:8]}"
                )
                sess["queue"].put({
                    "type": "error",
                    "text": f"⏰ Timeout: no response from AI within {int(webui_timeout)}s. The provider might be slow or unreachable.",
                })
                sess["done"] = True
                return
            time.sleep(0.5)

    threading.Thread(target=_watchdog, daemon=True).start()
    _chat_log.info(f"[INFERENCE] Watchdog started (inactivity_limit={webui_timeout}s, hard_cap={max_turn_timeout}s)")


def recover_config_manager(cfg_mgr, sm):
    """Recover ConfigManager from StateManager or sys if timing gaps passed None."""
    if cfg_mgr is not None:
        return cfg_mgr
    _chat_log.warning("[INFERENCE] cfg_mgr is None — attempting recovery from StateManager/sys...")
    if sm and hasattr(sm, "config_manager") and sm.config_manager is not None:
        _chat_log.info("[INFERENCE] cfg_mgr recovered from StateManager.")
        return sm.config_manager
    if sm and hasattr(sm, "_cfg_mgr") and sm._cfg_mgr is not None:
        _chat_log.info("[INFERENCE] cfg_mgr recovered from StateManager._cfg_mgr.")
        return sm._cfg_mgr
    recovered = getattr(_sys, "hecos_config_manager", None)
    if recovered:
        _chat_log.info("[INFERENCE] cfg_mgr recovered from sys.hecos_config_manager.")
        return recovered
    raise RuntimeError("ConfigManager non disponibile. Riavviare Hecos.")


def build_active_config_manager(cfg_mgr, session_id: str, turn_options):
    """Merge per-session preset & turn flags into an ephemeral MergedConfigManager."""
    t_opts = turn_options if isinstance(turn_options, dict) else {}
    if t_opts.get("coder_preset_id"):
        try:
            from hecos.core.global_presets import activate_soul_for_session, resolve_coder_preset_id
            target_preset = resolve_coder_preset_id(t_opts["coder_preset_id"])
            activate_soul_for_session(target_preset, session_id)
        except Exception as _pe:
            _chat_log.warning(f"[INFERENCE] Could not activate coder preset '{t_opts.get('coder_preset_id')}': {_pe}")

    from hecos.config.session_config_manager import merge_session_config
    merged_config_dict = merge_session_config(cfg_mgr.config, session_id)

    from hecos.core.action_plans.events import activate_scoped_tools_for_turn
    if t_opts.get("plan_only"):
        merged_config_dict["_turn_plan_only"] = True
        activate_scoped_tools_for_turn(merged_config_dict, reason="plan_first", session_id=session_id)
    if t_opts.get("revise_plan_id"):
        merged_config_dict["_turn_plan_only"] = True
        merged_config_dict["_turn_revise_plan_id"] = str(t_opts["revise_plan_id"])
        rev_plan = None
        try:
            from hecos.core.action_plans import get_action_plan_manager
            rev_plan = get_action_plan_manager().resolve_plan(plan_id=str(t_opts["revise_plan_id"]), source_id=session_id or "")
        except Exception:
            rev_plan = None
        activate_scoped_tools_for_turn(merged_config_dict, reason="revise_plan", session_id=session_id, plan=rev_plan)
    if t_opts.get("execute_plan_id"):
        merged_config_dict["_turn_execute_plan"] = str(t_opts["execute_plan_id"])
        if int(t_opts.get("execute_step_index") or 0) > 0:
            merged_config_dict["_turn_single_step_index"] = int(t_opts["execute_step_index"])
        exec_plan = None
        try:
            from hecos.core.action_plans import get_action_plan_manager
            exec_plan = get_action_plan_manager().resolve_plan(plan_id=str(t_opts["execute_plan_id"]), source_id=session_id or "")
        except Exception:
            exec_plan = None
        activate_scoped_tools_for_turn(merged_config_dict, reason="execute_plan", session_id=session_id, plan=exec_plan)
    if t_opts.get("fast_code"):
        merged_config_dict["_turn_fast_code"] = True
        activate_scoped_tools_for_turn(merged_config_dict, reason="fast_code", session_id=session_id, module_name="EXECUTOR")

    if any(t_opts.get(k) for k in ("plan_only", "revise_plan_id", "execute_plan_id", "fast_code")):
        _chat_log.info(
            f"[INFERENCE] Turn flags sid={session_id[:8]}: "
            f"plan_only={bool(merged_config_dict.get('_turn_plan_only'))} "
            f"revise_plan_id={merged_config_dict.get('_turn_revise_plan_id', '')} "
            f"execute_plan_id={merged_config_dict.get('_turn_execute_plan', '')} "
            f"fast_code={bool(merged_config_dict.get('_turn_fast_code'))}"
        )

    eff_preset_id = None
    try:
        from hecos.core.global_presets.manager import get_active_soul_id
        eff_preset_id = get_active_soul_id(session_id)
    except Exception:
        eff_preset_id = None

    return MergedConfigManager(cfg_mgr, merged_config_dict), eff_preset_id


def emit_turn_status_ack(sess: dict, session_id: str, sender_tab_id, user_message: str, merged_config_dict: dict, cancel_event) -> None:
    """Emit immediate silent visual status banner for explicit Plan/Coder turns."""
    try:
        from hecos.core.i18n import translator as _tr_mod
        from hecos.core.action_plans import is_explicit_plan_request_text, wants_immediate_plan_execution
        _is_it = str(getattr(_tr_mod.get_translator(), "language", "en") or "en").lower().startswith("it")
        _um_low = (user_message or "").strip().lower()
        _is_plan_rev_cmd = _um_low.startswith(("/plan revise", "/plan edit", "/plan update", "/plan modify", "/piano modifica", "/piano aggiorna", "/piano revisiona"))
        _is_plan_mgmt_cmd = _um_low in ("/plan", "/piano") or _um_low.startswith(("/plan show", "/plan status", "/plan list", "/plan mode", "/plan clear", "/plan cancel", "/plan approve", "/code status", "/code help"))
        _is_plan_slash = (_um_low.startswith(("/plan ", "/piano ")) and not _is_plan_mgmt_cmd and not _is_plan_rev_cmd and not _um_low.startswith(("/plan run", "/plan execute", "/plan start", "/plan coder", "/plan esegui")))
        _is_nl_plan_req = is_explicit_plan_request_text(user_message) and not wants_immediate_plan_execution(user_message)
        _is_code_slash = (_um_low in ("/code", "/coder", "/sviluppa") or _um_low.startswith(("/code ", "/coder ", "/sviluppa ", "/plan run", "/plan execute", "/plan coder"))) and not _is_plan_mgmt_cmd

        _ack_visual = ""
        if merged_config_dict.get("_turn_revise_plan_id") or _is_plan_rev_cmd:
            _ack_visual = (
                "✏️ Modalità Revisione Piano attiva — Sto aggiornando il Piano di Implementazione con le tue modifiche (nessun file verrà toccato)..."
                if _is_it
                else "✏️ Plan Revision Mode active — Updating the Implementation Plan with your feedback (no files will be edited)..."
            )
        elif merged_config_dict.get("_turn_plan_only") or _is_plan_slash or _is_nl_plan_req:
            _ack_visual = (
                "📋 Modalità Plan First attiva — Sto progettando l'Action Plan strutturato (nessuna esecuzione in questo turno)..."
                if _is_it
                else "📋 Plan First Mode active — Designing the structured Action Plan (no execution in this turn)..."
            )
        elif merged_config_dict.get("_turn_execute_plan") or _is_code_slash:
            _single_step = int(merged_config_dict.get("_turn_single_step_index") or 0)
            if _single_step > 0:
                _ack_visual = (
                    f"⏭️ Esecuzione Step {_single_step} avviata — Eseguo solo questo step del piano..."
                    if _is_it
                    else f"⏭️ Step {_single_step} execution started — Running only this step of the plan..."
                )
            else:
                _ack_visual = (
                    "▶️ Esecuzione Piano avviata — Eseguo gli step in sequenza secondo il piano attivo..."
                    if _is_it
                    else "▶️ Plan Execution started — Running steps sequentially according to the active plan..."
                )

        if _ack_visual and not sess.get("done") and not (cancel_event is not None and cancel_event.is_set()):
            sess["queue"].put({
                "type": "status_ack",
                "text": _ack_visual,
                "session_id": session_id,
                "tab_id": sender_tab_id or "",
            })
    except Exception as _ack_err:
        _chat_log.debug(f"[INFERENCE] Status ack skipped: {_ack_err}")


def extract_and_stream_response(sess: dict, full_text: str):
    """Strip camera token, emit thinking SSE event, and chunk-stream response text."""
    camera_request_pending = _CAMERA_TOKEN in (full_text or "")
    if camera_request_pending:
        full_text = full_text.replace(_CAMERA_TOKEN, "").strip()

    _think_text = None
    _m1 = _re.search(r"<think>([\s\S]*?)</think>", full_text or "", _re.IGNORECASE)
    if _m1:
        _think_text = _m1.group(1).strip()
        full_text = _re.sub(r"<think>[\s\S]*?</think>", "", full_text, flags=_re.IGNORECASE).strip()
        full_text = _re.sub(r"<think>[\s\S]*$", "", full_text, flags=_re.IGNORECASE).strip()
    elif "</think>" in (full_text or ""):
        _parts = (full_text or "").split("</think>", 1)
        _think_text = _parts[0].strip()
        full_text = _parts[1].strip() if len(_parts) > 1 else ""
        _chat_log.debug("[INFERENCE] Detected bare </think> tag (no opening tag) — extracted thinking block")

    if _think_text:
        sess["queue"].put({"type": "think", "text": _think_text})
        _chat_log.debug(f"[INFERENCE] Extracted thinking block ({len(_think_text)} chars) → SSE 'think' event")

    _chat_log.info(f"[INFERENCE] Streaming {len(full_text)} chars to client...")
    _media_tail_m = _re.search(
        r"((?:\r?\n\s*(?:\[\[(?:IMG|HSEARCH|HMEDIA):[^\]]+\]\]|(?:HTML|PDF):\s*[^\r\n]+))+\s*)$",
        full_text or "",
    )
    if _media_tail_m:
        _prose_part = full_text[: _media_tail_m.start(1)]
        _media_tail = _media_tail_m.group(1)
    else:
        _prose_part = full_text or ""
        _media_tail = ""

    for i in range(0, len(_prose_part), 40):
        sess["queue"].put({"type": "token", "text": _prose_part[i : i + 40]})
        time.sleep(0.02)
    if _media_tail:
        sess["queue"].put({"type": "token", "text": _media_tail})
        time.sleep(0.02)

    return full_text, camera_request_pending


def _update_last_assistant_column(user_id: str, session_id: str, column: str, value: str) -> None:
    from hecos.memory.brain_interface import _db_path
    _allowed = {"model_info", "audio_file"}
    if column not in _allowed:
        return
    db = _db_path(user_id)
    with sqlite3.connect(db, timeout=10) as _conn:
        _conn.execute(
            f"UPDATE history SET {column} = ? WHERE id = ("
            "  SELECT MAX(id) FROM history WHERE session_id = ? AND role = 'assistant'"
            ")",
            (value, session_id),
        )
        _conn.commit()


def is_session_incognito(session_id: str) -> bool:
    try:
        from hecos.core.privacy import privacy_manager as _pm
        return bool(_pm.is_session_incognito(session_id))
    except Exception:
        return False


def persist_and_emit_trace_done(sess: dict, active_cfg_mgr, agent, session_id: str, user_id: str, incognito: bool) -> None:
    """Enrich model_info, persist assistant metadata, and emit trace_done SSE event."""
    current_persona = active_cfg_mgr.config.get("ai", {}).get("active_personality", "Hecos_System_Soul")
    if current_persona.endswith(".yaml"):
        current_persona = current_persona[:-5]

    _trace_summary = getattr(agent, "last_trace_summary", None)
    _trace_persist = bool(getattr(agent, "agent_config", {}).get("trace_persist_history", True))
    try:
        from hecos.core.llm.client import LAST_PAYLOAD_INFO
        from hecos.core.llm.history_manager import HistoryManager

        _raw_m_info = LAST_PAYLOAD_INFO.get("model_info")
        _persist_trace = _trace_summary if (_trace_summary and _trace_persist) else None
        _db_m_info, _base_dict = HistoryManager.enrich_model_info(
            _raw_m_info,
            config=active_cfg_mgr.config,
            session_id=session_id,
            persona_name=current_persona,
            trace_summary=_persist_trace,
        )
        if _trace_summary and not _trace_persist and isinstance(_base_dict, dict):
            _m_info = _json.dumps({**_base_dict, "agent_trace": _trace_summary})
        else:
            _m_info = _db_m_info
        if _db_m_info:
            if incognito:
                from hecos.memory import session_manager as _sm
                _sm.update_ram_last_assistant_meta(session_id, model_info=_db_m_info)
            else:
                _update_last_assistant_column(user_id, session_id, "model_info", _db_m_info)
    except Exception as e:
        _chat_log.error(f"Error enriching model_info: {e}")
        _m_info = None

    sess["queue"].put({
        "type": "trace_done",
        "persona_name": current_persona,
        "model_info": _m_info,
        "trace_summary": _trace_summary,
    })


def emit_exchange_events(session_id: str, user_message: str, full_text: str) -> None:
    try:
        from hecos.core.events import emit
        emit("message_exchange", {
            "session_id": session_id,
            "user_message": user_message,
            "assistant_message": full_text,
        })
        emit("assistant_response", {
            "session_id": session_id,
            "user_message": user_message,
            "assistant_message": full_text,
        })
    except Exception as e:
        _chat_log.warning(f"[INFERENCE] Could not emit message events: {e}")


def handle_tts_delivery(sess: dict, session_id: str, sender_tab_id, full_text: str, clean_voice, active_cfg_mgr, incognito: bool, last_activity: list, tts_fn, cancel_event=None) -> bool:
    """Run TTS synthesis if enabled and emit audio_ready / system_audio_playing. Returns False if cancelled."""
    if cancel_event is not None and cancel_event.is_set():
        return False

    from hecos.core.processing import filtri
    voice_text_target = clean_voice if (clean_voice and str(clean_voice).strip()) else (filtri.clean_for_voice(full_text) if full_text else "")

    def _on_chunk_ready(chunk_idx, total_chunks, *args):
        last_activity[0] = time.monotonic()
        if cancel_event is not None and cancel_event.is_set():
            try:
                from hecos.modules.web_ui.routes_chat_tts import stop_voice_generation
                stop_voice_generation()
            except Exception:
                pass

    t_tts_start = time.monotonic()
    audio_status, audio_id = tts_fn(voice_text_target, active_cfg_mgr, on_chunk_ready=_on_chunk_ready)
    _chat_log.info(f"[INFERENCE] TTS done in {time.monotonic() - t_tts_start:.2f}s | status={audio_status} id={audio_id}")

    if cancel_event is not None and cancel_event.is_set():
        return False

    if audio_status == "web":
        sess["queue"].put({
            "type": "audio_ready",
            "text": "",
            "audio_id": audio_id or "",
            "session_id": session_id,
            "tab_id": sender_tab_id or "",
        })
        if audio_id:
            # Mirror chat / direct-command (e.g. /status) TTS to any online satellite set to 'satellite' or 'both'
            # using the exact same synthesized WAV (/api/audio?id=...) — zero extra TTS synthesis!
            try:
                from hecos.core.audio.sources.output_router import (
                    emit_satellite_audio_event,
                    get_online_satellite_targets,
                )
                sat_targets = get_online_satellite_targets(("satellite", "both"))
                if sat_targets:
                    sat_url = f"/api/audio?id={audio_id}"
                    for sat_id in sat_targets:
                        emit_satellite_audio_event(
                            target_source_id=sat_id,
                            audio_url=sat_url,
                            clip_id=f"chat_{audio_id}",
                            text=voice_text_target[:240],
                            origin="chat",
                        )
            except Exception as _sre:
                _chat_log.debug(f"[INFERENCE] Satellite audio mirror skipped: {_sre}")
            try:
                if incognito:
                    from hecos.memory import session_manager as _sm
                    _sm.update_ram_last_assistant_meta(session_id, audio_file=audio_id)
                else:
                    uid = sess.get("user_id", "admin")
                    _update_last_assistant_column(uid, session_id, "audio_file", audio_id)
                    _chat_log.info(f"[INFERENCE] audio_file={audio_id} saved to history.")
            except Exception as _ae:
                _chat_log.warning(f"[INFERENCE] Could not save audio_id to DB: {_ae}")
    elif audio_status == "system":
        sess["queue"].put({
            "type": "system_audio_playing",
            "text": "",
            "session_id": session_id,
            "tab_id": sender_tab_id or "",
        })
    return True


def mark_interrupted_on_error(session_id: str, turn_id: str, exc: Exception) -> None:
    """Persist interrupted checkpoint/plan status on non-superseded exceptions."""
    try:
        from hecos.core.agent.turn_control import is_turn_superseded
        if not is_turn_superseded(session_id, turn_id):
            from hecos.core.agent.checkpointing import mark_checkpoint_status
            mark_checkpoint_status(session_id, "interrupted", reason=str(exc)[:180])
            from hecos.core.action_plans import get_action_plan_manager
            mgr = get_action_plan_manager()
            active_plan = mgr.resolve_plan(source_id=session_id)
            if active_plan and active_plan.get("status") == "running":
                mgr.complete_plan(plan_id=active_plan["plan_id"], status="interrupted", summary=str(exc)[:180])
    except Exception:
        pass
