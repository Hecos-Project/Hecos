"""
hecos/core/vision_core/recording/recorder_service.py
Thread-safe NVR VideoRecorderManager supporting:
- Server-side recording of USB / RTSP / HTTP / Browser Relay cameras via FFmpeg H.264 pipe (OpenCV fallback)
- RAM pre-roll ring buffer (immediately wiped on Optical Shutter close or Incognito lock)
- Automatic event-triggered recording (motion / unknown visitor) with configurable post-roll window
- Automatic segment rotation & retention enforcement
"""
from __future__ import annotations

import shutil
import subprocess
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Deque, Dict, Optional

from hecos.core.events import bus as event_bus
from hecos.core.logging import logger
from hecos.core.vision_core.camera import capture_ephemeral_frame
from hecos.core.vision_core.config.store import is_incognito
from hecos.core.vision_core.monitor import get_vision_monitor
from hecos.core.vision_core.recording.storage import (
    build_clip_filename,
    compute_file_sha256,
    enforce_retention,
    ensure_clip_thumbnail,
    ffmpeg_available,
    list_recordings,
    probe_video_specs,
    resolve_recording_dir,
    write_clip_meta,
)

EVT_VISION_RECORDING_STARTED = "vision.recording.started"
EVT_VISION_RECORDING_STOPPED = "vision.recording.stopped"


def _stamp_osd_frame(
    bgr: Any,
    *,
    camera_id: str,
    trigger: str,
    ts: Optional[float] = None,
    position: str = "top_left",
) -> Any:
    """Burn crisp security-NVR timestamp & camera OSD onto `bgr` copy (default top_left so video controls never cover it)."""
    if bgr is None:
        return bgr
    try:
        import cv2
        img = bgr.copy()
        h, w = img.shape[:2]
        if w < 120 or h < 60:
            return img
        dt_str = datetime.fromtimestamp(ts or time.time()).strftime("%Y-%m-%d %H:%M:%S")
        tz = time.tzname[0] if time.tzname else ""
        label = f"HECOS Helping Companion System | {camera_id} | {dt_str} {tz} | {str(trigger or 'manual').upper()}"
        font = cv2.FONT_HERSHEY_SIMPLEX
        scale = max(0.32, min(0.62, w / 2100.0))
        thick = 1 if scale < 0.55 else 2
        (tw, th), _ = cv2.getTextSize(label, font, scale, thick)
        pad_x, pad_y = 8, 5
        box_w = tw + pad_x * 2
        box_h = th + pad_y * 2
        pos = str(position or "top_left").strip().lower()
        is_right = pos in ("top_right", "bottom_right")
        is_bottom = pos in ("bottom_left", "bottom_right")
        x0 = max(6, w - box_w - 6) if is_right else 6
        y0 = max(4, h - box_h - 6) if is_bottom else 6
        x1 = min(w - 6, x0 + box_w)
        y1 = min(h - 4, y0 + box_h)
        overlay = img[y0:y1, x0:x1].copy()
        cv2.rectangle(img, (x0, y0), (x1, y1), (10, 14, 24), -1)
        if overlay.size > 0:
            cv2.addWeighted(img[y0:y1, x0:x1], 0.65, overlay, 0.35, 0, img[y0:y1, x0:x1])
        cv2.putText(img, label, (x0 + pad_x, y1 - pad_y - 1), font, scale, (235, 245, 255), thick, cv2.LINE_AA)
        return img
    except Exception:
        return bgr


class _EncoderPipe:
    """Writes raw BGR numpy frames to FFmpeg libx264 pipe, falling back cleanly to cv2.VideoWriter."""

    def __init__(self, out_path: Path, width: int, height: int, fps: int) -> None:
        self.out_path = out_path
        self.width = int(width)
        self.height = int(height)
        self.fps = max(1, int(fps))
        self._proc: Optional[subprocess.Popen] = None
        self._cv_writer: Any = None
        self.frame_count = 0

        ff = shutil.which("ffmpeg")
        if ff:
            try:
                cmd = [
                    ff,
                    "-y",
                    "-f",
                    "rawvideo",
                    "-vcodec",
                    "rawvideo",
                    "-pix_fmt",
                    "bgr24",
                    "-s",
                    f"{self.width}x{self.height}",
                    "-r",
                    str(self.fps),
                    "-i",
                    "-",
                    "-an",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "23",
                    "-pix_fmt",
                    "yuv420p",
                    "-metadata",
                    "comment=Recorded by HECOS - Helping Companion System",
                    "-metadata",
                    "artist=HECOS - Helping Companion System",
                    "-movflags",
                    "+faststart",
                    str(self.out_path),
                ]
                self._proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return
            except Exception as exc:
                logger.debug(f"[VISION:REC] FFmpeg pipe fallback to OpenCV VideoWriter: {exc}")
                self._proc = None

        import cv2
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        self._cv_writer = cv2.VideoWriter(str(self.out_path), fourcc, float(self.fps), (self.width, self.height))

    def write(self, bgr: Any) -> bool:
        if bgr is None:
            return False
        import cv2
        if bgr.shape[1] != self.width or bgr.shape[0] != self.height:
            bgr = cv2.resize(bgr, (self.width, self.height), interpolation=cv2.INTER_AREA)

        if self._proc is not None and self._proc.stdin is not None:
            try:
                self._proc.stdin.write(bgr.tobytes())
                self.frame_count += 1
                return True
            except Exception:
                self.close()
                return False
        if self._cv_writer is not None:
            try:
                self._cv_writer.write(bgr)
                self.frame_count += 1
                return True
            except Exception:
                return False
        return False

    def close(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
            except Exception:
                pass
            try:
                self._proc.wait(timeout=10)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None
        if self._cv_writer is not None:
            try:
                self._cv_writer.release()
            except Exception:
                pass
            self._cv_writer = None


class _CameraRecordingSession:
    def __init__(
        self,
        *,
        camera_id: str,
        trigger: str,
        get_cfg_fn: Callable[[], Any],
        preroll_frames: list,
        auto_stop_at: Optional[float],
        on_finish: Callable[[str], None],
    ) -> None:
        self.camera_id = str(camera_id or "browser")
        self.trigger = str(trigger or "manual")
        self._get_cfg = get_cfg_fn
        self._preroll = list(preroll_frames or [])
        self.auto_stop_at = auto_stop_at
        self._on_finish = on_finish
        self.started_at = time.time()
        self.stop_ev = threading.Event()
        self.thread: Optional[threading.Thread] = None
        self.current_filename: str = ""
        self.segments_written: list[str] = []
        self._last_fps: int = 15
        self._osd_enabled: bool = True
        self._lock = threading.RLock()

    def extend_auto_stop(self, new_stop_at: float) -> None:
        with self._lock:
            if self.auto_stop_at is not None:
                self.auto_stop_at = max(self.auto_stop_at, float(new_stop_at))

    def start(self) -> None:
        self.thread = threading.Thread(
            target=self._run,
            name=f"VisionRecorder_{self.camera_id}",
            daemon=True,
        )
        self.thread.start()

    def stop(self, timeout: float = 8.0) -> None:
        self.stop_ev.set()
        if self.thread and self.thread.is_alive() and self.thread is not threading.current_thread():
            self.thread.join(timeout=timeout)

    def _run(self) -> None:
        pipe: Optional[_EncoderPipe] = None
        seg_start_ts = time.time()
        seg_part = 1
        current_path: Optional[Path] = None
        try:
            cfg = self._get_cfg()
            rec_cfg = getattr(cfg, "recording", None)
            fps = int(getattr(rec_cfg, "fps", 15) or 15)
            self._last_fps = fps
            self._osd_enabled = bool(getattr(rec_cfg, "burn_in_timestamp", True))
            max_seg_sec = max(60.0, float(getattr(rec_cfg, "max_segment_minutes", 15) or 15) * 60.0)
            rec_dir = resolve_recording_dir(cfg)
            interval = 1.0 / max(1, fps)

            # Flush any pre-roll RAM frames first
            preroll = self._preroll
            self._preroll = []
            for p_bgr in preroll:
                if self.stop_ev.is_set():
                    break
                if pipe is None and p_bgr is not None and getattr(p_bgr, "ndim", 0) >= 2:
                    h, w = int(p_bgr.shape[0]), int(p_bgr.shape[1])
                    fname = build_clip_filename(self.camera_id, self.trigger, part=seg_part, ext=".mp4")
                    current_path = rec_dir / fname
                    self.current_filename = fname
                    pipe = _EncoderPipe(current_path, w, h, fps)
                    seg_start_ts = time.time()
                if pipe is not None:
                    pipe.write(p_bgr)
                del p_bgr

            while not self.stop_ev.is_set():
                tick_t0 = time.time()
                cfg = self._get_cfg()
                if (
                    not cfg.enabled
                    or not cfg.optical_privacy.shutter_open
                    or (cfg.optical_privacy.pause_in_incognito and is_incognito())
                ):
                    break

                with self._lock:
                    if self.auto_stop_at is not None and tick_t0 >= self.auto_stop_at:
                        break

                frame = capture_ephemeral_frame(
                    hub_cfg=cfg.camera_hub,
                    camera_id=self.camera_id,
                    jpeg_quality=int(getattr(cfg, "jpeg_quality", 85) or 85),
                    allow_backoff=False,
                    live_stream=True,
                )
                if frame is not None and frame.bgr is not None:
                    try:
                        # Rotate segment cleanly if needed
                        if pipe is not None and (tick_t0 - seg_start_ts) >= max_seg_sec and current_path is not None:
                            self._finalize_segment(pipe, current_path, tick_t0 - seg_start_ts)
                            pipe = None
                            seg_part += 1

                        if pipe is None:
                            fh, fw = int(frame.bgr.shape[0]), int(frame.bgr.shape[1])
                            fname = build_clip_filename(self.camera_id, self.trigger, part=seg_part, ext=".mp4")
                            current_path = rec_dir / fname
                            self.current_filename = fname
                            pipe = _EncoderPipe(current_path, fw, fh, fps)
                            seg_start_ts = time.time()

                        frame_bgr = frame.bgr
                        if bool(getattr(rec_cfg, "burn_in_timestamp", True)):
                            self._osd_enabled = True
                            frame_bgr = _stamp_osd_frame(frame_bgr, camera_id=self.camera_id, trigger=self.trigger, ts=tick_t0)
                        pipe.write(frame_bgr)
                    finally:
                        frame.wipe()

                elapsed = time.time() - tick_t0
                wait_s = max(0.01, interval - elapsed)
                self.stop_ev.wait(wait_s)
        except Exception as exc:
            logger.error(f"[VISION:REC] Recorder loop error for '{self.camera_id}': {exc}")
        finally:
            self._preroll = []
            if pipe is not None and current_path is not None:
                self._finalize_segment(pipe, current_path, time.time() - seg_start_ts)
            try:
                cfg_end = self._get_cfg()
                rec_cfg = getattr(cfg_end, "recording", None)
                enforce_retention(
                    resolve_recording_dir(cfg_end),
                    retention_days=int(getattr(rec_cfg, "retention_days", 7) or 7),
                    max_storage_gb=float(getattr(rec_cfg, "max_storage_gb", 10.0) or 10.0),
                )
            except Exception:
                pass
            self._on_finish(self.camera_id)

    def _finalize_segment(self, pipe: _EncoderPipe, out_path: Path, dur_sec: float) -> None:
        frames = int(pipe.frame_count)
        w, h = pipe.width, pipe.height
        used_ffmpeg = bool(pipe._proc is not None)
        pipe.close()
        if out_path.exists() and out_path.stat().st_size > 256 and frames > 0:
            self.segments_written.append(out_path.name)
            probed = probe_video_specs(out_path)
            sha = compute_file_sha256(out_path)
            final_dur = round(max(0.1, float(probed.get("duration_sec") or dur_sec)), 2)
            size_b = int(out_path.stat().st_size)
            br_kbps = int(probed.get("bitrate_kbps") or (round((size_b * 8.0) / final_dur / 1000.0) if final_dur > 0 else 0))
            write_clip_meta(out_path, {
                "filename": out_path.name,
                "recorded_by": "HECOS - Helping Companion System",
                "camera_id": self.camera_id,
                "trigger": self.trigger,
                "has_audio": False,
                "osd_stamped": bool(getattr(self, "_osd_enabled", True)),
                "duration_sec": final_dur,
                "frames": frames,
                "fps": float(probed.get("fps") or self._last_fps),
                "width": int(probed.get("width") or w),
                "height": int(probed.get("height") or h),
                "codec": str(probed.get("codec") or ("H.264" if used_ffmpeg else "MP4V")),
                "container": str(probed.get("container") or "MP4"),
                "bitrate_kbps": br_kbps,
                "sha256": sha,
                "timezone": time.tzname[0] if time.tzname else "LOCAL",
                "created_at": datetime.fromtimestamp(self.started_at).isoformat(),
            })
            ensure_clip_thumbnail(out_path)
        elif out_path.exists():
            try:
                out_path.unlink()
            except Exception:
                pass


class VideoRecorderManager:
    """Central NVR controller coordinating manual + event-triggered recordings and RAM pre-roll."""

    def __init__(self, get_cfg_fn: Callable[[], Any]) -> None:
        self._get_cfg = get_cfg_fn
        self._lock = threading.RLock()
        self._sessions: Dict[str, _CameraRecordingSession] = {}
        self._preroll_buffers: Dict[str, Deque[Any]] = {}

    def push_preroll_frame(self, camera_id: str, bgr: Any) -> None:
        if bgr is None:
            return
        cfg = self._get_cfg()
        rec_cfg = getattr(cfg, "recording", None)
        if not rec_cfg:
            return
        if not cfg.enabled or not cfg.optical_privacy.shutter_open or (cfg.optical_privacy.pause_in_incognito and is_incognito()):
            self.wipe_preroll_buffers()
            return
        if not (rec_cfg.auto_record_on_motion or rec_cfg.auto_record_on_unknown_face):
            return
        sec = int(getattr(rec_cfg, "pre_roll_seconds", 4) or 0)
        if sec <= 0:
            return
        maxlen = max(1, min(150, sec * 4))
        cam = str(camera_id or "browser")
        with self._lock:
            buf = self._preroll_buffers.get(cam)
            if buf is None or buf.maxlen != maxlen:
                buf = deque(buf or [], maxlen=maxlen)
                self._preroll_buffers[cam] = buf
            buf.append(bgr.copy())

    def wipe_preroll_buffers(self) -> None:
        with self._lock:
            self._preroll_buffers.clear()

    def start_recording(
        self,
        camera_id: str = "",
        *,
        trigger: str = "manual",
        max_duration_sec: Optional[float] = None,
    ) -> Dict[str, Any]:
        cfg = self._get_cfg()
        if not cfg.enabled:
            return {"ok": False, "error": "Visual Perception is disabled."}
        if not cfg.optical_privacy.shutter_open:
            return {"ok": False, "error": "Optical Privacy Shutter is CLOSED."}
        if cfg.optical_privacy.pause_in_incognito and is_incognito():
            return {"ok": False, "error": "Recording blocked while Incognito mode is active."}
        rec_cfg = getattr(cfg, "recording", None)
        if rec_cfg and not bool(rec_cfg.enabled) and trigger == "manual":
            return {"ok": False, "error": "Video Recording is disabled in config."}

        cam = str(camera_id or getattr(cfg.camera_hub, "active_camera_id", "usb_0") or "usb_0").strip()
        auto_stop = (time.time() + float(max_duration_sec)) if max_duration_sec else None

        with self._lock:
            existing = self._sessions.get(cam)
            if existing is not None:
                if auto_stop:
                    existing.extend_auto_stop(auto_stop)
                return {
                    "ok": True,
                    "already_active": True,
                    "camera_id": cam,
                    "filename": existing.current_filename,
                }
            preroll = list(self._preroll_buffers.pop(cam, []))
            sess = _CameraRecordingSession(
                camera_id=cam,
                trigger=trigger,
                get_cfg_fn=self._get_cfg,
                preroll_frames=preroll,
                auto_stop_at=auto_stop,
                on_finish=self._on_session_finished,
            )
            self._sessions[cam] = sess
            sess.start()

        get_vision_monitor().push_system_notice(
            kind="REC",
            severity="info",
            title=f"Recording started ({trigger})",
            detail=f"Camera: {cam}",
            camera_id=cam,
        )
        try:
            event_bus.emit(EVT_VISION_RECORDING_STARTED, {"camera_id": cam, "trigger": trigger})
        except Exception:
            pass
        return {"ok": True, "camera_id": cam, "trigger": trigger, "started_at": sess.started_at}

    def _on_session_finished(self, camera_id: str) -> None:
        with self._lock:
            sess = self._sessions.pop(camera_id, None)
        if sess is not None:
            get_vision_monitor().push_system_notice(
                kind="REC",
                severity="info",
                title="Recording saved",
                detail=f"Camera: {camera_id} ({len(sess.segments_written)} segment(s))",
                camera_id=camera_id,
            )
            try:
                event_bus.emit(
                    EVT_VISION_RECORDING_STOPPED,
                    {"camera_id": camera_id, "segments": list(sess.segments_written)},
                )
            except Exception:
                pass

    def stop_recording(self, camera_id: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            if camera_id:
                targets = [self._sessions.get(str(camera_id))]
                targets = [t for t in targets if t is not None]
            else:
                targets = list(self._sessions.values())
        stopped = []
        for sess in targets:
            sess.stop()
            stopped.extend(sess.segments_written or ([sess.current_filename] if sess.current_filename else []))
        return {"ok": True, "stopped": [s for s in stopped if s]}

    def stop_all_for_privacy(self, reason: str = "privacy_lock") -> None:
        self.wipe_preroll_buffers()
        has_active = bool(self._sessions)
        if has_active:
            self.stop_recording(None)
            get_vision_monitor().push_system_notice(
                kind="PRIVACY",
                severity="warning",
                title="Recordings stopped by Privacy Guard",
                detail=reason,
            )
        try:
            event_bus.emit(EVT_VISION_RECORDING_STOPPED, {"camera_id": "*", "reason": reason})
        except Exception:
            pass

    def notify_event_trigger(self, trigger_kind: str, *, camera_id: str = "") -> Optional[Dict[str, Any]]:
        cfg = self._get_cfg()
        rec_cfg = getattr(cfg, "recording", None)
        if not rec_cfg or not cfg.enabled or not cfg.optical_privacy.shutter_open:
            return None
        if cfg.optical_privacy.pause_in_incognito and is_incognito():
            return None
        if trigger_kind == "motion" and not rec_cfg.auto_record_on_motion:
            return None
        if trigger_kind == "unknown_face" and not rec_cfg.auto_record_on_unknown_face:
            return None
        post_sec = float(getattr(rec_cfg, "post_roll_seconds", 10) or 10)
        return self.start_recording(camera_id=camera_id, trigger=trigger_kind, max_duration_sec=post_sec)

    def get_status(self) -> Dict[str, Any]:
        cfg = self._get_cfg()
        rec_dir = resolve_recording_dir(cfg)
        clips = list_recordings(cfg, limit=200)
        with self._lock:
            active = [
                {
                    "camera_id": cid,
                    "trigger": s.trigger,
                    "filename": s.current_filename,
                    "started_at": s.started_at,
                    "elapsed_sec": round(max(0.0, time.time() - s.started_at), 1),
                }
                for cid, s in self._sessions.items()
            ]
        return {
            "active_recordings": active,
            "is_recording": len(active) > 0,
            "output_dir": str(rec_dir),
            "total_clips": len(clips),
            "total_bytes": sum(int(c.get("size_bytes") or 0) for c in clips),
            "ffmpeg_ready": ffmpeg_available(),
        }
