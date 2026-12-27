"""
hecos/core/proactive/engine_dispatch.py
Event Bus fan-out, unified proactive processing pipeline (supporting
`before_context`, `after_append`, and `silent_only` execution modes),
and Night Mode action helper extracted from `hecos/core/proactive/engine.py`.
"""
from __future__ import annotations

import time
from contextlib import nullcontext
from typing import Any, Callable, Dict, List, Optional

from hecos.core.logging import logger
from hecos.core.proactive.composer import compose_announcement
from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.events_catalog import (
    EVT_NET_LOST,
    EVT_NET_RESTORED,
    is_proactive_topic,
)
from hecos.core.proactive.failover import set_network_offline
from hecos.core.proactive.policy import resolve_effective_companion_config


def collect_bus_dispatch_events(
    event: Dict[str, Any],
    eff_cfg: CompanionConfig,
) -> List[Dict[str, Any]]:
    """Return all envelopes to dispatch for an incoming bus event.

    Includes the original event if it is a proactive topic, plus cloned envelopes
    for any custom `bus_event` rule bound via `trigger_config.source_topic`.
    """
    event_type = str(event.get("type") or "")
    derived_events: List[Dict[str, Any]] = []
    for cid, cdef in (getattr(eff_cfg, "custom_events", None) or {}).items():
        if getattr(cdef, "trigger_type", "") == "bus_event":
            src_topic = str((getattr(cdef, "trigger_config", None) or {}).get("source_topic") or "").strip()
            if src_topic and src_topic == event_type and cid != event_type:
                cloned = dict(event)
                cloned["type"] = cid
                derived_events.append(cloned)

    if event_type == EVT_NET_LOST:
        set_network_offline(True)
    elif event_type == EVT_NET_RESTORED:
        set_network_offline(False)

    dispatch_list: List[Dict[str, Any]] = []
    if is_proactive_topic(event_type, custom_events=eff_cfg.custom_events):
        dispatch_list.append(event)
    dispatch_list.extend(derived_events)
    return dispatch_list


def _rollback_suppressed_vision_comment(event: Dict[str, Any]) -> None:
    try:
        pl_sup = event.get("payload") or {}
        pre_sup = str(pl_sup.get("precomposed_text") or "").strip()
        if pre_sup:
            from hecos.core.vision_core import get_vision_core
            get_vision_core().live_watcher.rollback_suppressed_comment(
                str(pl_sup.get("camera_id") or "default"),
                pre_sup,
            )
    except Exception:
        pass


def _record_live_vision_spoken(event: Dict[str, Any], composed: Any) -> None:
    try:
        from hecos.core.vision_core import get_vision_core
        pl = event.get("payload") or {}
        get_vision_core().live_watcher.record_spoken_line(
            str(pl.get("camera_id") or "default"),
            str(composed.spoken_text or composed.text),
            category=str(pl.get("category") or ""),
        )
    except Exception:
        pass


def _invoke_execution_action(
    event_type: str,
    decision: Any,
    event: Dict[str, Any],
    *,
    allow_console_actions: bool,
    dry_run: bool,
    slash_exec_fn: Any = None,
    tool_exec_fn: Any = None,
    shell_exec_fn: Any = None,
    flow_run_fn: Any = None,
) -> Optional[Dict[str, Any]]:
    exec_act = str(getattr(decision, "execution_action", "none") or "none").strip().lower()
    if not exec_act or exec_act == "none":
        return None
    # Guard against Flow -> COMPANION__announce -> trigger_flow self-recursion
    if exec_act == "trigger_flow":
        target_fid = str((getattr(decision, "execution_params", None) or {}).get("flow_id") or "").strip()
        ev_source = str(event.get("source") or "")
        ev_flow_id = str((event.get("payload") or {}).get("flow_id") or "").strip()
        if target_fid and (ev_source == f"FLOW:{target_fid}" or ev_flow_id == target_fid):
            logger.warning(
                f"[PROACTIVE] Blocked self-recursive trigger_flow '{target_fid}' from source '{ev_source}'."
            )
            return {"ok": True, "skipped": True, "reason": "self_recursion_blocked", "summary": ""}
    try:
        from hecos.core.proactive.actions.executor import run_execution_action
        exec_res = run_execution_action(
            exec_act,
            getattr(decision, "execution_params", None) or {},
            event.get("payload") or {},
            user_label=decision.effective_address_user_as or "Admin",
            dry_run=dry_run,
            allow_console_actions=allow_console_actions,
            slash_exec_fn=slash_exec_fn,
            tool_exec_fn=tool_exec_fn,
            shell_exec_fn=shell_exec_fn,
            flow_run_fn=flow_run_fn,
        )
        logger.info(f"[PROACTIVE] Execution action '{exec_act}' ok={exec_res.get('ok')} for '{event_type}'")
        return exec_res
    except Exception as exc:
        logger.warning(f"[PROACTIVE] Execution action '{exec_act}' error for '{event_type}': {exc}")
        return {"ok": False, "action": exec_act, "error": str(exc), "markdown": f"⚠️ Action `{exec_act}` failed: {exc}"}


def _arm_rule_timer_if_configured(event_type: str, decision: Any, *, dry_run: bool) -> None:
    """Optional non-blocking rearm/auto-off countdown synced with Flows timer registry."""
    if dry_run:
        return
    rule = getattr(decision, "rule", None)
    timer_sec = float(getattr(rule, "timer_sec", 0) or 0) if rule is not None else 0.0
    if timer_sec <= 0:
        return
    try:
        from hecos.modules.flows.core_logic.engine.temporal_handlers import handle_timer
        handle_timer(
            {
                "id": f"cmp_timer_{event_type}",
                "params": {
                    "timer_id": f"cmp_rule:{event_type}",
                    "seconds": timer_sec,
                    "mode": "restart",
                    "event_topic": "companion.rule.timer_expired",
                },
            },
            {"_flow_id": f"companion:{event_type}"},
            f"cmp_{event_type}",
            lambda *a, **kw: None,
        )
        logger.debug(f"[PROACTIVE] Armed rule timer cmp_rule:{event_type} for {timer_sec}s.")
    except Exception as exc:
        logger.debug(f"[PROACTIVE] Could not arm rule timer for '{event_type}': {exc}")


def _get_live_tracker():
    try:
        from hecos.core.proactive.live_activity import get_live_activity_tracker
        return get_live_activity_tracker()
    except Exception:
        return None


def _resolve_event_label_and_group(event_type: str, cfg: Optional[CompanionConfig]) -> tuple:
    label = event_type
    group = "companion"
    try:
        if cfg and getattr(cfg, "custom_events", None) and event_type in cfg.custom_events:
            ev_def = cfg.custom_events[event_type]
            label = str(getattr(ev_def, "label_en", None) or getattr(ev_def, "label_it", None) or event_type)
            group = str(getattr(ev_def, "category", None) or "other")
            return label, group
        from hecos.core.proactive.events.builtin_catalog import BUILTIN_EVENT_CATALOG
        meta = BUILTIN_EVENT_CATALOG.get(event_type)
        if meta:
            label = str(meta.get("label_en") or meta.get("label_it") or event_type)
            group = str(meta.get("category") or "other")
            return label, group
    except Exception:
        pass
    if "." in event_type:
        group = event_type.split(".", 1)[0]
    return label, group


def execute_event_pipeline(
    engine: Any,
    event: Dict[str, Any],
    *,
    cfg_override: Optional[CompanionConfig] = None,
    active_preset_override: Optional[Dict[str, Any]] = None,
    ignore_cooldowns: bool = False,
    ignore_rule_disabled: bool = False,
    ignore_quiet_hours: bool = False,
    is_interactive_test: bool = False,
    dry_run: bool = False,
    force_offline: Optional[bool] = None,
    llm_generate_fn: Any = None,
    ollama_probe_fn: Any = None,
    search_fn: Any = None,
    slash_exec_fn: Any = None,
    tool_exec_fn: Any = None,
    shell_exec_fn: Any = None,
    flow_run_fn: Any = None,
) -> Dict[str, Any]:
    """Synchronously evaluate, run pre/post/silent actions, compose, and deliver one event."""
    from hecos.core.proactive.config.store import load_companion_config

    t0 = time.perf_counter()
    event_type = str(event.get("type") or "")
    tracker = _get_live_tracker() if not dry_run else None
    ev_label, ev_group = event_type, "other"
    cooldown_sec = 0.0
    logger.info(
        f"[PROACTIVE] Event received: type='{event_type}', source='{event.get('source', 'HECOS_CORE')}', "
        f"severity='{event.get('severity', 'info')}', test={is_interactive_test}, force_offline={force_offline}"
    )
    logger.debug(f"[PROACTIVE] Event payload for '{event_type}': {event.get('payload')}")
    with engine._lock:
        engine._stats["received"] += 1

    try:
        raw_cfg = cfg_override or load_companion_config()
        cfg, _resolved_pack_id = resolve_effective_companion_config(
            raw_cfg,
            active_preset_override=active_preset_override,
        )
        allow_console = bool(getattr(cfg, "allow_console_actions", False))
        ev_label, ev_group = _resolve_event_label_and_group(event_type, cfg)
        rule_obj = (cfg.rules or {}).get(event_type)
        if rule_obj is not None:
            cooldown_sec = float(getattr(rule_obj, "cooldown_sec", 0) or 0)
        if tracker is not None:
            tracker.record_start(
                kind="companion",
                topic=event_type,
                label=ev_label,
                group=ev_group,
                severity=str(event.get("severity") or (getattr(rule_obj, "severity", "info") if rule_obj else "info")),
                summary=str((event.get("payload") or {}).get("text") or (event.get("payload") or {}).get("label") or ""),
            )

        if event_type == EVT_NET_LOST:
            set_network_offline(True)
        elif event_type == EVT_NET_RESTORED:
            set_network_offline(False)
            if not dry_run:
                engine._outbox.flush_offline_queue()

        decision = engine._policy.evaluate(
            event,
            cfg,
            active_preset_override=active_preset_override,
            ignore_cooldowns=ignore_cooldowns,
            ignore_rule_disabled=ignore_rule_disabled,
            ignore_quiet_hours=ignore_quiet_hours,
        )
        exec_act = str(getattr(decision, "execution_action", "none") or "none").strip().lower()
        exec_mode = str(getattr(decision, "execution_mode", "after_append") or "after_append").strip().lower()
        suppress_empty = bool(getattr(decision, "suppress_if_empty", False))
        logger.info(
            f"[PROACTIVE] Policy decision for '{event_type}': allowed={decision.allowed}, "
            f"reason='{decision.reason}', profile='{decision.autonomy_profile}', "
            f"style='{decision.effective_style_mode}', exec='{exec_act}/{exec_mode}', channels={decision.effective_channels}"
        )

        if not decision.allowed:
            with engine._lock:
                engine._stats["suppressed"] += 1
            if event_type.startswith("vision.live.") and not dry_run:
                _rollback_suppressed_vision_comment(event)
            engine._journal.record(
                event_id=str(event.get("id") or ""),
                event_type=event_type,
                source=str(event.get("source") or "HECOS_CORE"),
                severity=decision.severity,
                payload=dict(event.get("payload") or {}),
                delivered_text="",
                channels=[],
                status="suppressed",
                reason=decision.reason,
            )
            res = {"ok": True, "delivered": False, "suppressed": True, "reason": decision.reason, "event_type": event_type}
            if tracker is not None:
                tracker.record_end(
                    kind="companion", topic=event_type, label=ev_label, group=ev_group,
                    severity=decision.severity, outcome="suppressed", reason=decision.reason,
                    duration_ms=int((time.perf_counter() - t0) * 1000),
                )
            with engine._lock:
                engine._last_result = res
            return res

        # MODE 1: `silent_only` — pure Flows-style automation with no notification/chat announcement
        if exec_mode == "silent_only" and exec_act != "none":
            exec_res = _invoke_execution_action(
                event_type, decision, event,
                allow_console_actions=allow_console, dry_run=dry_run,
                slash_exec_fn=slash_exec_fn, tool_exec_fn=tool_exec_fn,
                shell_exec_fn=shell_exec_fn, flow_run_fn=flow_run_fn,
            ) or {}
            status_lbl = "delivered" if exec_res.get("ok", True) else "error"
            engine._journal.record(
                event_id=str(event.get("id") or ""),
                event_type=event_type,
                source=str(event.get("source") or "HECOS_CORE"),
                severity=decision.severity,
                payload=dict(event.get("payload") or {}),
                delivered_text=str(exec_res.get("summary") or f"[silent:{exec_act}]"),
                channels=["silent_action"],
                status=status_lbl,
                reason=str(exec_res.get("error") or "silent_only"),
            )
            with engine._lock:
                engine._stats["delivered"] += 1
            if tracker is not None:
                tracker.record_end(
                    kind="companion", topic=event_type, label=ev_label, group=ev_group,
                    severity=decision.severity, outcome=status_lbl,
                    reason=str(exec_res.get("error") or "silent_only"),
                    summary=str(exec_res.get("summary") or f"[silent:{exec_act}]"),
                    duration_ms=int((time.perf_counter() - t0) * 1000),
                    cooldown_sec=cooldown_sec if status_lbl == "delivered" else 0.0,
                )
            if status_lbl == "delivered":
                _arm_rule_timer_if_configured(event_type, decision, dry_run=dry_run)
            res = {
                "ok": bool(exec_res.get("ok", True)),
                "delivered": True,
                "silent_only": True,
                "event_type": event_type,
                "action_result": exec_res,
            }
            with engine._lock:
                engine._last_result = res
            return res

        # MODE 2: `before_context` — fetch output FIRST to enrich `{action_output}` & `{action_summary}`
        working_event = dict(event)
        working_payload = dict(event.get("payload") or {})
        pre_exec_res: Optional[Dict[str, Any]] = None
        if exec_mode == "before_context" and exec_act != "none":
            pre_exec_res = _invoke_execution_action(
                event_type, decision, event,
                allow_console_actions=allow_console, dry_run=dry_run,
                slash_exec_fn=slash_exec_fn, tool_exec_fn=tool_exec_fn,
                shell_exec_fn=shell_exec_fn, flow_run_fn=flow_run_fn,
            ) or {}
            raw_md = str(pre_exec_res.get("raw_output") if pre_exec_res.get("raw_output") is not None else pre_exec_res.get("markdown") or "").strip()
            if suppress_empty and not is_interactive_test and (not pre_exec_res.get("ok", True) or not raw_md):
                with engine._lock:
                    engine._stats["suppressed"] += 1
                if tracker is not None:
                    tracker.record_end(
                        kind="companion", topic=event_type, label=ev_label, group=ev_group,
                        severity=decision.severity, outcome="suppressed", reason="action_empty_result",
                        duration_ms=int((time.perf_counter() - t0) * 1000),
                    )
                res = {
                    "ok": True,
                    "delivered": False,
                    "suppressed": True,
                    "reason": "action_empty_result",
                    "event_type": event_type,
                }
                with engine._lock:
                    engine._last_result = res
                return res
            if raw_md:
                working_payload["action_output"] = raw_md
                working_payload.setdefault("action_summary", raw_md[:420])
                working_payload.setdefault("contacts_card", raw_md)
                if pre_exec_res.get("show_output", True) and pre_exec_res.get("markdown"):
                    working_payload.setdefault("append_markdown_to_chat", str(pre_exec_res.get("markdown")))
            working_event["payload"] = working_payload

        guard_cm = nullcontext()
        if event_type.startswith("vision.live.") and not dry_run:
            try:
                from hecos.core.vision_core.scene.live_runtime_guard import track_live_commentary
                guard_cm = track_live_commentary()
            except Exception:
                pass
        with guard_cm:
            composed = compose_announcement(
                working_event,
                decision,
                cfg,
                force_offline=force_offline,
                dry_run=dry_run,
                is_interactive_test=is_interactive_test,
                llm_generate_fn=llm_generate_fn,
                ollama_probe_fn=ollama_probe_fn,
                search_fn=search_fn,
            )
        if (
            event_type.startswith("vision.live.")
            and not dry_run
            and not composed.suppress_delivery
            and composed.style_used != "single_pass_vlm"
            and (composed.spoken_text or composed.text)
        ):
            _record_live_vision_spoken(working_event, composed)

        if composed.suppress_delivery:
            with engine._lock:
                engine._stats["suppressed"] += 1
            if tracker is not None:
                tracker.record_end(
                    kind="companion", topic=event_type, label=ev_label, group=ev_group,
                    severity=decision.severity, outcome="suppressed",
                    reason=composed.suppress_reason or "action_nothing_to_report",
                    duration_ms=int((time.perf_counter() - t0) * 1000),
                )
            res = {
                "ok": True,
                "delivered": False,
                "suppressed": True,
                "reason": composed.suppress_reason or "action_nothing_to_report",
                "event_type": event_type,
            }
            with engine._lock:
                engine._last_result = res
            return res

        # MODE 3: `after_append` — run action after composition and append output to chat
        if exec_mode == "after_append" and exec_act != "none":
            post_res = _invoke_execution_action(
                event_type, decision, working_event,
                allow_console_actions=allow_console, dry_run=dry_run,
                slash_exec_fn=slash_exec_fn, tool_exec_fn=tool_exec_fn,
                shell_exec_fn=shell_exec_fn, flow_run_fn=flow_run_fn,
            ) or {}
            md_out = str(post_res.get("markdown") or "").strip() if post_res.get("show_output", True) else ""
            if md_out:
                composed.text = f"{composed.text}\n\n{md_out}" if composed.text else md_out

        afk_sensor = engine._sensors.get("afk_monitor")
        user_is_afk = bool(
            not is_interactive_test
            and not dry_run
            and event_type != "companion.afk.welcome_back"
            and afk_sensor is not None
            and hasattr(afk_sensor, "is_user_afk")
            and afk_sensor.is_user_afk()
        )
        res = engine._outbox.dispatch(
            working_event,
            decision,
            composed,
            voice_output=cfg.voice_output,
            is_interactive_test=is_interactive_test,
            dry_run=dry_run,
            afk_seen=not user_is_afk,
        )
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        ev_out = res.get("event") or {}
        logger.info(
            f"[PROACTIVE] Pipeline complete for '{event_type}' in {elapsed_ms}ms | "
            f"lang='{ev_out.get('language')}', style='{ev_out.get('style_used')}', "
            f"preset='{ev_out.get('preset_name') or ev_out.get('preset_id')}', "
            f"failover='{ev_out.get('failover_mode')}', audio='{ev_out.get('audio_url') or 'none'}'"
        )
        with engine._lock:
            engine._stats["delivered"] += 1
            engine._last_result = res
        _arm_rule_timer_if_configured(event_type, decision, dry_run=dry_run)
        if tracker is not None:
            tracker.record_end(
                kind="companion", topic=event_type, label=ev_label, group=ev_group,
                severity=decision.severity, outcome="delivered",
                summary=str(ev_out.get("text") or composed.text or "")[:180],
                duration_ms=elapsed_ms,
                cooldown_sec=cooldown_sec,
            )
        return res

    except Exception as exc:
        with engine._lock:
            engine._stats["errors"] += 1
        if tracker is not None:
            tracker.record_end(
                kind="companion", topic=event_type, label=ev_label, group=ev_group,
                severity=str(event.get("severity") or "info"), outcome="error",
                reason=str(exc), duration_ms=int((time.perf_counter() - t0) * 1000),
            )
        logger.error(f"[PROACTIVE] Failed processing event '{event_type}': {exc}")
        return {"ok": False, "delivered": False, "error": str(exc), "event_type": event_type}


def apply_night_mode_action_impl(
    engine_getter: Callable[[], Any],
    action: str = "status",
    duration_minutes: Optional[int] = None,
) -> str:
    """Shared handler for temporary Night Mode (Quiet Hours) controls via command or LLM tool."""
    act = str(action or "status").strip().lower()
    alias_map = {
        "off": "off", "disable": "off", "disabled": "off", "false": "off", "0": "off",
        "disattiva": "off", "spegni": "off",
        "on": "on", "enable": "on", "enabled": "on", "true": "on", "1": "on",
        "attiva": "on", "accendi": "on",
        "reset": "reset", "auto": "reset", "default": "reset", "restore": "reset", "ripristina": "reset",
        "status": "status", "stato": "status",
    }
    norm = alias_map.get(act, act)
    eng = engine_getter()

    if norm == "off":
        eng.set_night_mode_temporary(False, duration_minutes=duration_minutes)
        dur_txt = f" for {int(duration_minutes)}m" if duration_minutes else " for this session"
        return f"🌞 Night Mode temporarily **OFF**{dur_txt} (config untouched; non-critical voice alerts allowed)."
    if norm == "on":
        eng.set_night_mode_temporary(True, duration_minutes=duration_minutes)
        dur_txt = f" for {int(duration_minutes)}m" if duration_minutes else " for this session"
        return f"🌙 Night Mode temporarily **ON**{dur_txt} (config untouched; non-critical proactive TTS muted)."
    if norm == "reset":
        status = eng.set_night_mode_temporary(None)
        state_lbl = "ACTIVE" if status.get("quiet_hours_active") else "INACTIVE"
        win = status.get("quiet_hours_window") or "disabled"
        return f"🔄 Night Mode temporary override cleared — following config ({win}, currently **{state_lbl}**)."
    if norm == "status":
        status = eng.get_status()
        ov = status.get("quiet_hours_override")
        win = status.get("quiet_hours_window") or "not configured"
        active_lbl = "ACTIVE (voice muted)" if status.get("quiet_hours_active") else "INACTIVE (voice active)"
        ov_txt = f" | Temporary override: **{ov.upper()}**" if ov else " | Mode: Schedule (config)"
        return f"🌙 Night Mode status: **{active_lbl}** · Window: `{win}`{ov_txt}."

    return "❌ Unknown Night Mode action. Use: `off [minutes]`, `on [minutes]`, `reset`, or `status`."
