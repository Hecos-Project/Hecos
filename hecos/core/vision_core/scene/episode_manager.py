"""
hecos/core/vision_core/scene/episode_manager.py
Unified Episode / Watch Mode state manager running DIRECTLY on top of the native
high-resolution LiveVisionWatcher pipeline (same native resolution, same category_rules,
same persona/temperature/real-time voice — zero quality degradation, zero duplicate loops).

What Watch Mode adds on top of normal Live Vision:
  1. Continuous frame-by-frame scanning (bypasses slow poll/motion gates & TTS-only pauses).
  2. Extended 40-beat chronological timeline injected into the normal Live Vision prompt
     so Hecos remembers how the scene started and notices when it finishes.
  3. Final full-episode summary delivered on close (`chat_message` default, `proactive_companion`, or `both`)
     with instant SSE `chat_background_append` rendering.
  4. Optional opt-in NVR MP4 recording on `alert`/high-risk episodes.
"""
from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from hecos.core.events import bus as event_bus
from hecos.core.logging import logger
from hecos.core.vision_core.config.store import is_incognito
from hecos.core.vision_core.monitor import get_vision_monitor
from hecos.core.vision_core.scene.episode_frames import (
    build_frames_drawer_html,
    cleanup_old_episode_dirs,
    save_episode_frame,
)

EVT_VISION_EPISODE_STARTED = "vision.episode.started"
EVT_VISION_EPISODE_ENDED = "vision.episode.ended"

MAX_EPISODE_BEATS = 40


def _resolve_active_persona_name() -> str:
    try:
        from hecos.core.vision_core.scene.live_persona_context import resolve_live_persona_context
        ctx = resolve_live_persona_context() or {}
        return str(ctx.get("persona_name") or "").strip()
    except Exception:
        return ""


def _broadcast_chat_bubble(session_id: Optional[str], message: str, persona_name: str) -> None:
    """Push `chat_background_append` SSE so open Chat tabs render the final summary immediately."""
    try:
        from hecos.modules.web_ui.server import get_state_manager
        sm = get_state_manager()
        if sm is not None:
            sm.add_event("chat_background_append", {
                "session_id": session_id or "",
                "role": "assistant",
                "message": message,
                "persona_name": persona_name,
            })
    except Exception as exc:
        logger.debug(f"[VISION:EPISODE] SSE chat_background_append skipped: {exc}")


class EpisodeManager:
    """Thread-safe Watch / Episode Mode state manager integrated directly into LiveVisionWatcher."""

    def __init__(
        self,
        *,
        get_cfg_fn: Callable[[], Any],
        recorder: Any = None,
        emit_event_fn: Optional[Callable[..., Any]] = None,
        enable_live_fn: Optional[Callable[[bool], Any]] = None,
    ) -> None:
        self._get_cfg = get_cfg_fn
        self._recorder = recorder
        self._emit_fn = emit_event_fn or event_bus.emit
        self._enable_live_fn = enable_live_fn
        self._lock = threading.RLock()
        self._active: Optional[Dict[str, Any]] = None
        self._last_completed: Optional[Dict[str, Any]] = None

    def is_watching(self) -> bool:
        with self._lock:
            return self._active is not None

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            ep = dict(self._active) if self._active else None
            if ep:
                ep["elapsed_sec"] = round(max(0.0, time.monotonic() - float(ep.get("_start_mono", 0.0))), 1)
                ep["beat_count"] = len(ep.get("timeline") or [])
                for k in ("_start_mono", "_last_active_mono", "_temp_live_enabled"):
                    ep.pop(k, None)
            last_done = dict(self._last_completed) if self._last_completed else None
            return {
                "watching": ep is not None,
                "state": "watching" if ep is not None else "idle",
                "active_episode": ep,
                "last_completed": last_done,
            }

    def start_episode(
        self,
        *,
        trigger: str = "manual",
        topic: str = "",
        camera_id: str = "",
        temp_live_enabled: bool = False,
        risk_level: str = "none",
    ) -> Dict[str, Any]:
        now_m = time.monotonic()
        now_w = datetime.now().astimezone()
        with self._lock:
            if self._active is not None:
                if topic and not self._active.get("topic"):
                    self._active["topic"] = str(topic).strip()[:120]
                return self.get_status()

            ep_id = f"ep_{uuid.uuid4().hex[:8]}"
            self._active = {
                "id": ep_id,
                "trigger": str(trigger or "manual"),
                "topic": str(topic or "").strip()[:120],
                "camera_id": str(camera_id or ""),
                "started_at": now_w.isoformat(timespec="seconds"),
                "started_time": now_w.strftime("%H:%M:%S"),
                "risk_level": str(risk_level or "none"),
                "recording_started": False,
                "timeline": [],
                "frames": [],
                "frames_read": 0,
                "_start_mono": now_m,
                "_last_active_mono": now_m,
                "_temp_live_enabled": bool(temp_live_enabled),
            }
            ep_snapshot = self.get_status()

        cleanup_old_episode_dirs(max_keep=30)
        cfg = self._get_cfg()
        ep_cfg = getattr(cfg, "episodes", None)
        if (
            self._recorder is not None
            and ep_cfg is not None
            and bool(getattr(ep_cfg, "auto_record_on_alert", False))
            and (str(risk_level).lower() == "high" or str(trigger).lower() == "auto_alert")
            and not is_incognito()
        ):
            self._try_start_nvr_recording(camera_id or "usb_0")

        get_vision_monitor().push_system_notice(
            phase="watching",
            kind="EPISODE",
            severity="ok",
            title="Watch Mode ACTIVE (Full-Res Frame-by-Frame)",
            detail=topic or f"trigger={trigger}",
            camera_id=camera_id,
        )
        if str(trigger).lower() != "manual":
            try:
                self._emit_fn(
                    EVT_VISION_EPISODE_STARTED,
                    {
                        "episode_id": ep_id,
                        "trigger": trigger,
                        "topic": topic,
                        "camera_id": camera_id,
                    },
                    source="VISION_EPISODE",
                    severity="important" if risk_level == "high" else "info",
                )
            except Exception:
                pass
        logger.info(f"[VISION:EPISODE] Started {ep_id} (trigger={trigger}, topic={topic!r})")
        return ep_snapshot

    def _try_start_nvr_recording(self, camera_id: str) -> None:
        if not self._recorder:
            return
        try:
            res = self._recorder.start_recording(camera_id=camera_id, trigger="episode_alert", duration_sec=180.0)
            if isinstance(res, dict) and res.get("ok"):
                with self._lock:
                    if self._active:
                        self._active["recording_started"] = True
                logger.info(f"[VISION:EPISODE] Opt-in NVR auto-recording started on '{camera_id}'.")
        except Exception as exc:
            logger.debug(f"[VISION:EPISODE] Opt-in auto-record skipped: {exc}")

    def should_auto_escalate(self, *, category: str, urgency: str) -> bool:
        cfg = self._get_cfg()
        ep_cfg = getattr(cfg, "episodes", None)
        if not ep_cfg or not bool(getattr(ep_cfg, "enabled", True)) or not bool(getattr(ep_cfg, "auto_escalate", True)):
            return False
        if self.is_watching():
            return False
        return str(urgency or "").lower() == "critical" or str(category or "").lower() == "alert"

    def format_prompt_context_block(self) -> str:
        """
        Build a compact `[ACTIVE EPISODE WATCH]` context block injected directly into the
        normal full-resolution Live Vision prompt (preserves all category_rules, appearance/nudity
        directives, custom_focus_prompt, persona voice, and native resolution).
        """
        with self._lock:
            ep = self._active
            if not ep:
                return ""
            elapsed = max(0.0, time.monotonic() - float(ep["_start_mono"]))
            mm, ss = divmod(int(round(elapsed)), 60)
            topic = str(ep.get("topic") or "").strip()
            tl = list(ep.get("timeline") or [])
            frames_read = int(ep.get("frames_read") or 0)

        lines = [
            f"ACTIVE EPISODE WATCH MODE (elapsed {mm:02d}:{ss:02d}, frames analyzed so far: {frames_read}):",
        ]
        if topic:
            lines.append(f"- User focus for this episode: {topic}")
        if tl:
            lines.append("- Continuous chronological sequence observed so far:")
            # Show opening 2 beats + latest 8 beats so both start and immediate progression stay in memory
            shown = (tl[:2] + tl[-8:]) if len(tl) > 10 else tl
            for b in shown:
                lines.append(f"  * [{b.get('rel_time', '00:00')}] ({b.get('category', 'scene')}) {b.get('beat', '')}")
        else:
            lines.append("- (Opening frame of this episode — describe everything visible directly and factually.)")
        lines.append(
            "- Track how the scene progresses from frame to frame (e.g., if a task/action/interaction started, "
            "escalated, changed, or finished) and react naturally in real time."
        )
        return "\n".join(lines)

    def record_live_observation(
        self,
        *,
        camera_id: str,
        category: str,
        subject: str,
        action: str,
        summary: str,
        notable_change: str = "",
        urgency: str = "info",
        comment_text: str = "",
        motion_score: float = 0.0,
        frame_jpeg: Optional[bytes] = None,
    ) -> Optional[Dict[str, Any]]:
        """Append a full-resolution Live Vision observation (and optional JPEG frame) to the active episode."""
        cfg = self._get_cfg()
        ep_cfg = getattr(cfg, "episodes", None)
        idle_limit = float(getattr(ep_cfg, "auto_end_idle_sec", 90.0) or 90.0)
        now_m = time.monotonic()
        start_rec_cam = ""
        should_end_reason = ""
        ep_id_for_frame = ""
        frame_idx_for_save = 0
        rel_time_str = "00:00"

        with self._lock:
            ep = self._active
            if not ep:
                return None
            ep["frames_read"] = int(ep.get("frames_read") or 0) + 1
            elapsed = max(0.0, now_m - float(ep["_start_mono"]))
            mm, ss = divmod(int(round(elapsed)), 60)
            rel_time_str = f"{mm:02d}:{ss:02d}"
            ep_id_for_frame = str(ep["id"])
            frame_idx_for_save = int(ep["frames_read"])

            beat_txt = str(summary or notable_change or action or "").strip()[:280]
            is_high = str(urgency).lower() == "critical" or str(category).lower() == "alert"
            if is_high:
                ep["risk_level"] = "high"
                if (
                    ep_cfg is not None
                    and bool(getattr(ep_cfg, "auto_record_on_alert", False))
                    and not ep.get("recording_started")
                    and not is_incognito()
                ):
                    start_rec_cam = camera_id or ep.get("camera_id") or "usb_0"

            if beat_txt:
                tl = ep["timeline"]
                tl.append({
                    "rel_time": rel_time_str,
                    "category": str(category or "scene"),
                    "subject": str(subject or "")[:64],
                    "action": str(action or "")[:120],
                    "beat": beat_txt,
                    "comment": str(comment_text or "")[:200],
                })
                if len(tl) > MAX_EPISODE_BEATS:
                    ep["timeline"] = tl[:5] + tl[-(MAX_EPISODE_BEATS - 5):]

            if motion_score >= 0.008 or (notable_change and notable_change.lower() != "none") or ep["frames_read"] <= 2:
                ep["_last_active_mono"] = now_m

            idle_elapsed = now_m - float(ep.get("_last_active_mono", now_m))
            if idle_elapsed >= idle_limit and elapsed >= idle_limit:
                should_end_reason = "idle_timeout"

        # Save JPEG frame outside lock (never persisted in Incognito)
        if frame_jpeg and not is_incognito():
            saved = save_episode_frame(ep_id_for_frame, frame_idx_for_save, rel_time_str, frame_jpeg)
            if saved:
                saved["caption"] = beat_txt[:140]
                with self._lock:
                    if self._active and self._active.get("id") == ep_id_for_frame:
                        self._active.setdefault("frames", []).append(saved)

        if start_rec_cam:
            self._try_start_nvr_recording(start_rec_cam)

        if should_end_reason:
            return self.stop_episode(reason=should_end_reason)
        return self.get_status()

    def stop_episode(self, *, reason: str = "manual_stop", override_summary: str = "") -> Dict[str, Any]:
        with self._lock:
            ep = self._active
            if not ep:
                return {"ok": False, "watching": False, "error": "no_active_episode"}
            self._active = None

            elapsed = max(0.0, time.monotonic() - float(ep.get("_start_mono", 0.0)))
            mm, ss = divmod(int(round(elapsed)), 60)
            dur_str = f"{mm:02d}:{ss:02d}"
            timeline = list(ep.get("timeline") or [])
            saved_frames = list(ep.get("frames") or [])
            frames_read = int(ep.get("frames_read") or len(timeline))
            summary = str(override_summary or "").strip()
            if not summary:
                summary = self._synthesize_summary(timeline, topic=ep.get("topic") or "")

            temp_live = bool(ep.get("_temp_live_enabled", False))
            rec_started = bool(ep.get("recording_started", False))
            cam_id = str(ep.get("camera_id") or "usb_0")
            completed = {
                "id": ep["id"],
                "trigger": ep["trigger"],
                "topic": ep.get("topic") or "",
                "camera_id": cam_id,
                "started_at": ep.get("started_at"),
                "ended_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "duration_sec": round(elapsed, 1),
                "duration_str": dur_str,
                "reason": str(reason or "manual_stop"),
                "risk_level": ep.get("risk_level", "none"),
                "frames_read": frames_read,
                "beat_count": len(timeline),
                "timeline": timeline,
                "frames": saved_frames,
                "summary": summary,
                "recording_started": rec_started,
            }
            self._last_completed = completed

        if rec_started and self._recorder is not None:
            try:
                self._recorder.stop_recording(camera_id=cam_id)
            except Exception:
                pass

        if temp_live and callable(self._enable_live_fn):
            try:
                self._enable_live_fn(False)
            except Exception:
                pass

        cfg = self._get_cfg()
        ep_cfg = getattr(cfg, "episodes", None)
        delivery_mode = str(getattr(ep_cfg, "delivery_mode", "chat_message") or "chat_message").strip().lower()
        if delivery_mode not in ("chat_message", "proactive_companion", "both"):
            delivery_mode = "chat_message"

        formatted = self._format_final_message(completed)
        try:
            from hecos.core.audio.perception import get_audio_perception
            audio_ctx = get_audio_perception().format_context_for_vision()
            if audio_ctx:
                formatted = f"{formatted}\n\n🎙️ **{audio_ctx}**"
        except Exception:
            pass
        self._deliver_summary(completed, formatted, delivery_mode)

        get_vision_monitor().push_system_notice(
            phase="standby",
            kind="EPISODE",
            severity="warning" if completed["risk_level"] == "high" else "ok",
            title=f"Episode ENDED ({dur_str} · {frames_read} frames)",
            detail=summary[:160],
            camera_id=cam_id,
        )
        logger.info(
            f"[VISION:EPISODE] Ended {completed['id']} ({dur_str}, {frames_read} frames, "
            f"{completed['beat_count']} beats, reason={reason}, delivery={delivery_mode})"
        )
        return {"ok": True, "watching": False, "episode": completed, "formatted_message": formatted, "delivery_mode": delivery_mode}

    @staticmethod
    def _synthesize_summary(timeline: List[Dict[str, Any]], *, topic: str = "") -> str:
        if not timeline:
            return "Watch session closed before any frame observation completed."
        if len(timeline) == 1:
            return timeline[0].get("beat", "")
        first = timeline[0]
        last = timeline[-1]
        cats = list(dict.fromkeys(b.get("category", "") for b in timeline if b.get("category") and b.get("category") != "none"))
        cat_part = f" (categories: {', '.join(cats[:5])})" if cats else ""
        if len(timeline) == 2:
            return f"Started with: {first.get('beat', '')} → Ended with: {last.get('beat', '')}{cat_part}."
        mid = timeline[len(timeline) // 2]
        return (
            f"Sequence across {len(timeline)} full-res frames{cat_part}:\n"
            f"- Start [{first.get('rel_time')}]: {first.get('beat', '')}\n"
            f"- Mid [{mid.get('rel_time')}]: {mid.get('beat', '')}\n"
            f"- End [{last.get('rel_time')}]: {last.get('beat', '')}"
        )

    @staticmethod
    def _format_final_message(ep: Dict[str, Any]) -> str:
        topic_lbl = f" · *{ep['topic']}*" if ep.get("topic") else ""
        rec_tag = " · 🔴 NVR Saved" if ep.get("recording_started") else ""
        header = f"🎬 **Scene Episode Summary**{topic_lbl} (`{ep['duration_str']}` · {ep.get('frames_read', ep['beat_count'])} frames{rec_tag})"
        lines = [header, "", ep["summary"]]
        drawer_html = build_frames_drawer_html(str(ep.get("id") or ""), list(ep.get("frames") or []))
        if drawer_html:
            lines.append("")
            lines.append(drawer_html)
        tl = ep.get("timeline") or []
        if tl:
            lines.append("")
            lines.append("**Full Frame Timeline:**")
            for b in tl[-12:]:
                cat = b.get("category", "")
                cat_badge = f" `[{cat}]`" if cat and cat != "none" else ""
                lines.append(f"- `{b.get('rel_time', '00:00')}`{cat_badge} {b.get('beat', '')}")
        return "\n".join(lines)

    def _deliver_summary(self, ep: Dict[str, Any], formatted: str, delivery_mode: str) -> None:
        persona = _resolve_active_persona_name() or "Hecos_System_Soul"
        if delivery_mode in ("chat_message", "both"):
            try:
                from hecos.core.proactive.chat_bridge import append_proactive_message_to_active_session
                sid = append_proactive_message_to_active_session(
                    text=formatted,
                    event_id=ep["id"],
                    event_type=EVT_VISION_EPISODE_ENDED,
                    severity="important" if ep["risk_level"] == "high" else "info",
                    source="VISION_EPISODE",
                    persona_name=persona,
                    style_used="episode_summary",
                )
                _broadcast_chat_bubble(sid, formatted, persona)
            except Exception as exc:
                logger.debug(f"[VISION:EPISODE] Chat summary persist skipped: {exc}")

        if delivery_mode in ("proactive_companion", "both"):
            try:
                self._emit_fn(
                    EVT_VISION_EPISODE_ENDED,
                    {
                        "episode_id": ep["id"],
                        "topic": ep.get("topic") or "",
                        "duration_str": ep["duration_str"],
                        "beat_count": ep["beat_count"],
                        "risk_level": ep["risk_level"],
                        "scene_summary": ep["summary"],
                        "precomposed_text": ep["summary"] if delivery_mode == "both" else formatted,
                    },
                    source="VISION_EPISODE",
                    severity="critical" if ep["risk_level"] == "high" else "important",
                    offline_safe=True,
                )
            except Exception as exc:
                logger.debug(f"[VISION:EPISODE] Event emit failed: {exc}")
