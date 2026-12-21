"""
hecos/core/vision_core/identity/presence_tracker.py
Lightweight background viewer presence & identity monitor.
- Strictly gated by Optical Privacy Shutter & Incognito mode.
- Emits standardized Event Bus events:
    vision.identity.recognized
    vision.identity.changed
    vision.identity.unknown_person
    vision.presence.left
- Generates the live prompt block so Chat LLM knows who is actually sitting in front of the PC.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from hecos.core.events import bus as event_bus
from hecos.core.logging import logger
from hecos.core.vision_core.config.store import is_incognito

EVT_VISION_RECOGNIZED = "vision.identity.recognized"
EVT_VISION_CHANGED = "vision.identity.changed"
EVT_VISION_UNKNOWN = "vision.identity.unknown_person"
EVT_VISION_LEFT = "vision.presence.left"


class PresenceTracker:
    """Tracks who is currently sitting in front of the configured camera."""

    def __init__(self, poll_callback: Callable[[], Dict[str, Any]], get_cfg_fn: Callable[[], Any]):
        self._poll_cb = poll_callback
        self._get_cfg = get_cfg_fn
        self._lock = threading.RLock()
        self._stop_ev = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._state: Dict[str, Any] = {
            "present": False,
            "status": "shutter_closed",
            "primary_person": None,
            "all_faces": [],
            "face_count": 0,
            "source_id": "",
            "checked_at": "",
            "checked_ts": 0.0,
            "last_seen_ts": 0.0,
        }
        self._last_identity_key: str = ""  # "", "unknown", or person_key
        self._last_known_person: Optional[Dict[str, Any]] = None
        self._last_known_ts: float = 0.0
        self._unknown_streak: int = 0

    def get_continuity_anchor(self, window_sec: float = 120.0) -> Optional[str]:
        """Return recent confirmed person_key within window_sec to stabilize full-body distance matching."""
        now = time.time()
        with self._lock:
            if (
                self._last_known_person
                and self._last_known_ts > 0
                and (now - self._last_known_ts) <= max(5.0, float(window_sec))
            ):
                return self._last_known_person.get("person_key") or None
            return None

    def is_running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def get_state(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_ev.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name="VisionPresenceTracker",
                daemon=True,
            )
            self._thread.start()
            logger.info("[VISION:PRESENCE] Background presence tracker started.")

    def stop(self) -> None:
        self._stop_ev.set()
        with self._lock:
            th = self._thread
            self._thread = None
        if th is not None and th.is_alive():
            th.join(timeout=2.0)
        logger.info("[VISION:PRESENCE] Background presence tracker stopped.")

    def record_observation(
        self,
        obs: Dict[str, Any],
        *,
        emit_events: bool = True,
        allow_hysteresis: bool = False,
    ) -> Dict[str, Any]:
        """Update cached ViewerState from an identification pass and emit Bus transitions."""
        now = time.time()
        cfg = self._get_cfg()
        face_cfg = getattr(cfg, "face_identity", None)
        absence_timeout = float(getattr(face_cfg, "absence_timeout_sec", 45.0))
        confirm_misses = max(1, int(getattr(face_cfg, "confirm_unknown_misses", 3)))
        if bool(getattr(face_cfg, "solo_home_desk_mode", False)):
            confirm_misses = max(confirm_misses, 4)
        suppress_changed_on_unknown = bool(getattr(face_cfg, "suppress_changed_on_unknown", True))
        allow_emit = emit_events and bool(getattr(face_cfg, "emit_bus_events", True))

        face_count = int(obs.get("face_count") or 0)
        primary = obs.get("primary_person")
        status = str(obs.get("status") or ("absent" if face_count == 0 else "unknown"))
        inconclusive = bool(obs.get("inconclusive", False))

        to_emit: List[tuple] = []

        with self._lock:
            prev_key = self._last_identity_key
            prev_present = bool(self._state.get("present"))
            last_seen = float(self._state.get("last_seen_ts") or 0.0)

            if face_count > 0:
                if primary:
                    self._unknown_streak = 0
                    self._last_known_person = dict(primary)
                    self._last_known_ts = now
                elif allow_hysteresis:
                    # Low-res / distant noisy frame or first unconfirmed miss: hold steady before claiming Unknown
                    held_known = prev_present and bool(prev_key and prev_key != "unknown") and last_seen > 0 and (now - last_seen) < absence_timeout
                    if inconclusive:
                        self._state["checked_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
                        self._state["checked_ts"] = now
                        if held_known:
                            self._state["last_seen_ts"] = now
                        return dict(self._state)
                    self._unknown_streak += 1
                    # Require confirm_misses consecutive non-inconclusive frames BOTH when holding a known person
                    # AND when coming from absent/startup, so a single stray frame never triggers Unknown Alert.
                    if self._unknown_streak < confirm_misses and prev_key != "unknown":
                        self._state["checked_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
                        self._state["checked_ts"] = now
                        if held_known:
                            self._state["last_seen_ts"] = now
                        return dict(self._state)

                new_key = primary["person_key"] if primary else "unknown"
                self._state.update({
                    "present": True,
                    "status": status,
                    "primary_person": primary,
                    "all_faces": obs.get("all_faces") or [],
                    "face_count": face_count,
                    "source_id": obs.get("source_id") or "",
                    "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "checked_ts": now,
                    "last_seen_ts": now,
                })

                if allow_emit:
                    if new_key != prev_key:
                        if prev_present and prev_key and not (new_key == "unknown" and suppress_changed_on_unknown):
                            to_emit.append((EVT_VISION_CHANGED, {
                                "previous_person_key": prev_key,
                                "current_person_key": new_key,
                                "primary_person": primary,
                                "face_count": face_count,
                            }, "important"))
                        if new_key == "unknown":
                            logger.info(
                                f"[VISION:FACE] Confirmed unknown visitor transition "
                                f"(streak={self._unknown_streak}/{confirm_misses}, prev={prev_key or 'absent'})."
                            )
                            to_emit.append((EVT_VISION_UNKNOWN, {
                                "face_count": face_count,
                                "source_id": obs.get("source_id") or "",
                                "previous_person_key": prev_key,
                            }, "important"))
                        else:
                            to_emit.append((EVT_VISION_RECOGNIZED, {
                                "person_key": primary["person_key"],
                                "display_name": primary["display_name"],
                                "linked_username": primary.get("linked_username", ""),
                                "relation": primary.get("relation", "guest"),
                                "confidence": primary.get("confidence", 0.0),
                            }, "info"))
                self._last_identity_key = new_key
            else:
                # No face visible in current frame; apply absence hysteresis before emitting left
                self._unknown_streak = 0
                still_recent = prev_present and last_seen > 0 and (now - last_seen) < absence_timeout
                self._state["checked_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
                self._state["checked_ts"] = now
                self._state["source_id"] = obs.get("source_id") or self._state.get("source_id", "")
                if not still_recent:
                    was_present = prev_present
                    prev_person = self._state.get("primary_person") or self._last_known_person
                    self._state.update({
                        "present": False,
                        "status": "absent",
                        "primary_person": None,
                        "all_faces": [],
                        "face_count": 0,
                    })
                    self._last_identity_key = ""
                    self._last_known_person = None
                    self._last_known_ts = 0.0
                    if allow_emit and was_present:
                        to_emit.append((EVT_VISION_LEFT, {
                            "previous_person": prev_person,
                            "absence_sec": round(now - last_seen, 1) if last_seen else 0.0,
                        }, "info"))

            snapshot = dict(self._state)

        for etype, payload, sev in to_emit:
            try:
                event_bus.emit(etype, payload, source="VISION_CORE", severity=sev, offline_safe=True)
            except Exception as exc:
                logger.debug(f"[VISION:PRESENCE] Event emit error for {etype}: {exc}")

        return snapshot

    def format_prompt_viewer_block(self, logged_in_username: Optional[str] = None) -> str:
        """
        Build a concise system-prompt block informing Chat LLM who is physically sitting
        in front of the camera — highlighting mismatches with the logged-in user!
        """
        cfg = self._get_cfg()
        if not cfg.enabled or not cfg.optical_privacy.shutter_open:
            return ""
        if not cfg.face_identity.enabled or not cfg.face_identity.inject_viewer_in_chat:
            return ""
        if cfg.optical_privacy.pause_in_incognito and is_incognito():
            return ""

        st = self.get_state()
        checked_ts = float(st.get("checked_ts") or 0.0)
        # Do not inject stale presence observations older than 2x absence_timeout (min 120s)
        max_stale = max(120.0, float(cfg.face_identity.absence_timeout_sec) * 2.5)
        if checked_ts <= 0 or (time.time() - checked_ts) > max_stale:
            return ""

        if not st.get("present"):
            return ""

        uname = str(logged_in_username or "").strip().lower()
        primary = st.get("primary_person")
        face_count = int(st.get("face_count") or 0)
        extra_note = f" (total faces visible: {face_count})" if face_count > 1 else ""

        if primary:
            p_name = primary.get("display_name") or primary.get("person_key")
            p_user = str(primary.get("linked_username") or "").strip().lower()
            p_rel = primary.get("relation") or "guest"
            conf = primary.get("confidence", 0.0)
            p_notes = str(primary.get("notes") or "").strip()

            matches_account = bool(uname and p_user and p_user == uname)
            if matches_account:
                return (
                    "\n### OPTICAL VIEWER PRESENCE (LIVE CAMERA) ###\n"
                    f"  - Camera Identity Status: RECOGNIZED_LOGGED_IN_USER{extra_note}\n"
                    f"  - Verified Person In Front of Screen: {p_name} (relation={p_rel}, account='{p_user}', confidence={conf:.2f})\n"
                )
            mismatch_line = (
                f"  - Logged-In Account Mismatch: Active OS/WebUI session belongs to '{logged_in_username}', "
                f"NOT '{p_name}'.\n"
                if uname else ""
            )
            notes_line = f"  - Profile Note: {p_notes}\n" if p_notes else ""
            return (
                "\n### OPTICAL VIEWER PRESENCE (LIVE CAMERA) ###\n"
                f"  - Camera Identity Status: RECOGNIZED_DIFFERENT_PERSON{extra_note}\n"
                f"  - Person Currently In Front of Camera: {p_name} (relation={p_rel}, confidence={conf:.2f})\n"
                f"{mismatch_line}"
                f"{notes_line}"
                f"  - Directive: You are currently speaking with '{p_name}', NOT '{logged_in_username or 'the owner'}'. "
                f"Address them naturally as '{p_name}' and do NOT disclose private owner-only data.\n"
            )

        # Face visible, but NOT recognized in Face Vault
        return (
            "\n### OPTICAL VIEWER PRESENCE (LIVE CAMERA) ###\n"
            f"  - Camera Identity Status: UNKNOWN_PERSON{extra_note}\n"
            f"  - Logged-In Account Mismatch: Session is logged in as '{logged_in_username or 'owner'}', "
            "but the person currently visible on camera is NOT recognized.\n"
            "  - Directive: Do NOT assume you are speaking to the account owner. Be polite, "
            "optionally note you don't recognize them, and protect owner-private information.\n"
        )

    def _run_loop(self) -> None:
        while not self._stop_ev.is_set():
            cfg = self._get_cfg()
            interval = max(2.0, float(getattr(cfg.face_identity, "poll_interval_sec", 8.0)))
            try:
                can_poll = (
                    cfg.enabled
                    and cfg.optical_privacy.shutter_open
                    and cfg.face_identity.enabled
                    and cfg.face_identity.presence_tracking_enabled
                    and not (cfg.optical_privacy.pause_in_incognito and is_incognito())
                )
                if can_poll:
                    self._poll_cb()
                else:
                    with self._lock:
                        self._state["status"] = "shutter_closed" if not cfg.optical_privacy.shutter_open else "paused"
            except Exception as exc:
                logger.debug(f"[VISION:PRESENCE] Poll tick error: {exc}")
            self._stop_ev.wait(interval)
