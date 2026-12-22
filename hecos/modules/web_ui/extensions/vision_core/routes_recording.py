"""
hecos/modules/web_ui/extensions/vision_core/routes_recording.py
REST endpoints for:
- Live multi-camera MJPEG streaming (`GET /api/ext/vision_core/cameras/<camera_id>/mjpeg`)
- Server-side NVR Start / Stop / Status
- Browser WebRTC upload & FFmpeg MP4 faststart remuxing
- Recording library listing, HTTP Range video playback, deletion, and retention cleanup
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from flask import Response, jsonify, request, send_file, stream_with_context
from flask_login import login_required

from hecos.core.logging import logger
from hecos.core.vision_core.camera import capture_ephemeral_frame
from hecos.core.vision_core.config.store import is_incognito
from hecos.core.vision_core.recording import (
    build_clip_filename,
    clear_recordings,
    compute_file_sha256,
    delete_recording,
    enforce_retention,
    ensure_clip_thumbnail,
    list_recordings,
    probe_video_specs,
    remux_upload_to_mp4,
    resolve_recording_dir,
    resolve_safe_clip_path,
    write_clip_meta,
)


def init_vision_recording_routes(app) -> None:
    import hecos.modules.web_ui.extensions.vision_core.main as _vc_main

    @app.route("/api/ext/vision_core/cameras/<camera_id>/mjpeg", methods=["GET"])
    @login_required
    def api_vision_core_camera_mjpeg(camera_id):
        svc = _vc_main.get_vision_core()
        cfg_init = svc.get_config()
        if not cfg_init.enabled or not cfg_init.optical_privacy.shutter_open:
            return jsonify({"ok": False, "error": "Optical Privacy Shutter is closed or Vision disabled."}), 403
        if cfg_init.optical_privacy.pause_in_incognito and is_incognito():
            return jsonify({"ok": False, "error": "Camera stream disabled in Incognito mode."}), 403

        def _gen():
            last_seq = None
            last_relay_ts = 0.0
            logger.debug(f"[VISION:MJPEG] Stream opened for camera '{camera_id}'.")
            try:
                while True:
                    t0 = time.time()
                    cfg = svc.get_config()
                    if (
                        not cfg.enabled
                        or not cfg.optical_privacy.shutter_open
                        or (cfg.optical_privacy.pause_in_incognito and is_incognito())
                    ):
                        break
                    frame = capture_ephemeral_frame(
                        hub_cfg=cfg.camera_hub,
                        camera_id=camera_id,
                        jpeg_quality=int(getattr(cfg, "jpeg_quality", 85) or 85),
                        allow_backoff=False,
                        live_stream=True,
                        wait_after_seq=last_seq,
                    )
                    if frame is not None:
                        try:
                            if getattr(frame, "seq", None) is not None:
                                last_seq = frame.seq
                            elif frame.source_kind == "browser_relay" and frame.captured_at <= last_relay_ts:
                                time.sleep(0.08)
                                continue
                            elif frame.source_kind == "browser_relay":
                                last_relay_ts = frame.captured_at

                            jpg = frame.jpeg_bytes
                            if not jpg and frame.bgr is not None:
                                import cv2
                                ok_enc, enc = cv2.imencode(
                                    ".jpg",
                                    frame.bgr,
                                    [int(cv2.IMWRITE_JPEG_QUALITY), int(getattr(cfg, "jpeg_quality", 85) or 85)],
                                )
                                if ok_enc:
                                    jpg = enc.tobytes()
                            if jpg:
                                yield (
                                    b"--frame\r\n"
                                    b"Content-Type: image/jpeg\r\n"
                                    + f"Content-Length: {len(jpg)}\r\n\r\n".encode("ascii")
                                    + jpg
                                    + b"\r\n"
                                )
                        finally:
                            frame.wipe()
                    else:
                        time.sleep(0.08)
                        continue
                    if last_seq is None:
                        elapsed = time.time() - t0
                        time.sleep(max(0.02, 0.05 - elapsed))
            except GeneratorExit:
                logger.debug(f"[VISION:MJPEG] Client disconnected from camera '{camera_id}'.")
            except Exception as exc:
                logger.warning(f"[VISION:MJPEG] Stream error for camera '{camera_id}': {exc}")

        return Response(
            stream_with_context(_gen()),
            mimetype="multipart/x-mixed-replace; boundary=frame",
            headers={"Cache-Control": "no-cache, no-store, must-revalidate", "X-Accel-Buffering": "no"},
        )

    @app.route("/api/ext/vision_core/recordings", methods=["GET"])
    @login_required
    def api_vision_core_recordings_list():
        try:
            svc = _vc_main.get_vision_core()
            cfg = svc.get_config()
            cam = request.args.get("camera_id") or None
            date_filter = request.args.get("date_filter") or None
            query = request.args.get("query") or None
            only_vlogs = str(request.args.get("only_vlogs") or "").lower() in ("1", "true", "yes")
            limit = int(request.args.get("limit", 100) or 100)
            clips = list_recordings(
                cfg,
                camera_id=cam,
                limit=limit,
                date_filter=date_filter,
                query=query,
                only_vlogs=only_vlogs,
            )
            status = svc.recorder.get_status()
            return jsonify({
                "ok": True,
                "clips": clips,
                "status": status,
                "config": cfg.recording.model_dump(mode="json") if hasattr(cfg, "recording") else {},
            })
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/recordings/start", methods=["POST"])
    @login_required
    def api_vision_core_recordings_start():
        try:
            body = request.get_json(silent=True) or {}
            svc = _vc_main.get_vision_core()
            res = svc.recorder.start_recording(
                camera_id=str(body.get("camera_id") or "").strip(),
                trigger=str(body.get("trigger") or "manual").strip(),
                max_duration_sec=body.get("max_duration_sec"),
            )
            res["status"] = svc.recorder.get_status()
            return jsonify(res), (200 if res.get("ok") else 400)
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/recordings/stop", methods=["POST"])
    @login_required
    def api_vision_core_recordings_stop():
        try:
            body = request.get_json(silent=True) or {}
            svc = _vc_main.get_vision_core()
            cam = body.get("camera_id") or None
            res = svc.recorder.stop_recording(cam)
            res["status"] = svc.recorder.get_status()
            res["clips"] = list_recordings(svc.get_config(), limit=50)
            return jsonify(res)
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/recordings/upload", methods=["POST"])
    @login_required
    def api_vision_core_recordings_upload():
        try:
            svc = _vc_main.get_vision_core()
            cfg = svc.get_config()
            if not cfg.enabled or not cfg.optical_privacy.shutter_open:
                return jsonify({"ok": False, "error": "Recording rejected: Optical Shutter is closed or Vision disabled."}), 403
            if cfg.optical_privacy.pause_in_incognito and is_incognito():
                return jsonify({"ok": False, "error": "Recording upload rejected while Incognito mode is active."}), 403

            file_obj = request.files.get("video") or request.files.get("file")
            if file_obj is None:
                return jsonify({"ok": False, "error": "No video file uploaded."}), 400

            camera_id = str(request.form.get("camera_id") or "browser").strip()[:64]
            trigger = str(request.form.get("trigger") or "manual").strip()[:32]
            title = str(request.form.get("title") or "").strip()[:120]
            raw_tags = str(request.form.get("tags") or "").strip()
            tags_list = [t.strip().lower() for t in raw_tags.split(",") if t.strip()]
            is_vlog = trigger.lower() == "vlog" or "vlog" in tags_list
            if is_vlog and "vlog" not in tags_list:
                tags_list.insert(0, "vlog")
            has_audio = str(request.form.get("has_audio") or "").lower() in ("1", "true", "yes")
            audio_device = str(request.form.get("audio_device") or "").strip()[:120]
            osd_stamped = str(request.form.get("osd_stamped") or "").lower() in ("1", "true", "yes")
            duration_sec = float(request.form.get("duration_sec") or 0.0)
            width = int(request.form.get("width") or 0)
            height = int(request.form.get("height") or 0)
            started_iso = str(request.form.get("started_at") or "").strip()

            rec_dir = resolve_recording_dir(cfg)
            orig_ext = Path(file_obj.filename or "clip.webm").suffix.lower()
            if orig_ext not in {".webm", ".mp4", ".mkv", ".mov"}:
                orig_ext = ".webm"

            tmp_name = f".tmp_upload_{uuid.uuid4().hex[:10]}{orig_ext}"
            tmp_path = rec_dir / tmp_name
            file_obj.save(str(tmp_path))

            target_mp4 = rec_dir / build_clip_filename(camera_id=camera_id, trigger=trigger, ext=".mp4", title=title)
            final_path = remux_upload_to_mp4(tmp_path, target_mp4)
            probed = probe_video_specs(final_path)
            sha = compute_file_sha256(final_path)
            final_dur = round(float(probed.get("duration_sec") or duration_sec), 2)
            size_b = int(final_path.stat().st_size) if final_path.exists() else 0
            br_kbps = int(probed.get("bitrate_kbps") or (round((size_b * 8.0) / final_dur / 1000.0) if final_dur > 0 else 0))

            write_clip_meta(final_path, {
                "filename": final_path.name,
                "recorded_by": "HECOS - Helping Companion System",
                "camera_id": camera_id,
                "trigger": trigger,
                "title": title,
                "tags": tags_list,
                "is_vlog": is_vlog,
                "has_audio": has_audio,
                "audio_device": audio_device,
                "osd_stamped": osd_stamped,
                "duration_sec": final_dur,
                "width": int(probed.get("width") or width),
                "height": int(probed.get("height") or height),
                "fps": float(probed.get("fps") or 0.0),
                "frames": int(probed.get("frames") or 0),
                "codec": str(probed.get("codec") or ""),
                "container": str(probed.get("container") or final_path.suffix.lstrip(".").upper()),
                "bitrate_kbps": br_kbps,
                "sha256": sha,
                "timezone": time.tzname[0] if time.tzname else "LOCAL",
                "created_at": started_iso or datetime.now().isoformat(),
            })
            ensure_clip_thumbnail(final_path)

            rec_cfg = getattr(cfg, "recording", None)
            enforce_retention(
                rec_dir,
                retention_days=int(getattr(rec_cfg, "retention_days", 7) or 7),
                max_storage_gb=float(getattr(rec_cfg, "max_storage_gb", 10.0) or 10.0),
            )
            clips = list_recordings(cfg, limit=50)
            saved_clip = next((c for c in clips if c["filename"] == final_path.name), None)
            return jsonify({
                "ok": True,
                "clip": saved_clip or {"filename": final_path.name, "url": f"/api/ext/vision_core/recordings/file/{final_path.name}"},
                "clips": clips,
                "status": svc.recorder.get_status(),
            })
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] Recording upload error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/recordings/file/<path:filename>", methods=["GET"])
    @login_required
    def api_vision_core_recordings_file(filename):
        svc = _vc_main.get_vision_core()
        rec_dir = resolve_recording_dir(svc.get_config())
        target = resolve_safe_clip_path(rec_dir, filename)
        if target is None or not target.exists() or not target.is_file():
            return jsonify({"ok": False, "error": "Recording not found"}), 404
        dl = request.args.get("download") in ("1", "true")
        return send_file(str(target), conditional=True, as_attachment=dl)

    @app.route("/api/ext/vision_core/recordings/file/<path:filename>", methods=["DELETE"])
    @login_required
    def api_vision_core_recordings_delete(filename):
        try:
            svc = _vc_main.get_vision_core()
            cfg = svc.get_config()
            rec_dir = resolve_recording_dir(cfg)
            deleted = delete_recording(rec_dir, filename)
            return jsonify({
                "ok": deleted,
                "deleted": filename if deleted else None,
                "clips": list_recordings(cfg, limit=50),
                "status": svc.recorder.get_status(),
            }), (200 if deleted else 404)
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/recordings/thumb/<path:filename>", methods=["GET"])
    @login_required
    def api_vision_core_recordings_thumb(filename):
        svc = _vc_main.get_vision_core()
        rec_dir = resolve_recording_dir(svc.get_config())
        target = resolve_safe_clip_path(rec_dir, filename)
        if target is None or not target.exists() or not target.is_file():
            return jsonify({"ok": False, "error": "Recording not found"}), 404
        thumb_path = ensure_clip_thumbnail(target)
        if thumb_path is None or not thumb_path.exists():
            return jsonify({"ok": False, "error": "Thumbnail unavailable"}), 404
        resp = send_file(str(thumb_path), mimetype="image/jpeg", conditional=True)
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    @app.route("/api/ext/vision_core/recordings/open-folder", methods=["POST"])
    @login_required
    def api_vision_core_recordings_open_folder():
        try:
            svc = _vc_main.get_vision_core()
            rec_dir = str(resolve_recording_dir(svc.get_config()))
            os.makedirs(rec_dir, exist_ok=True)
            from hecos.core.system.os_adapter import OSAdapter
            details = OSAdapter.open_path_detailed(rec_dir)
            if details.get("ok"):
                return jsonify({"ok": True, "path": rec_dir, "details": details})
            return jsonify({"ok": False, "error": details.get("error") or "Failed opening recordings folder.", "details": details}), 500
        except Exception as exc:
            logger.error(f"[Ext:VisionCore] Open recordings folder error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/ext/vision_core/recordings/meta/<path:filename>", methods=["GET"])
    @login_required
    def api_vision_core_recordings_meta(filename):
        svc = _vc_main.get_vision_core()
        cfg = svc.get_config()
        rec_dir = resolve_recording_dir(cfg)
        target = resolve_safe_clip_path(rec_dir, filename)
        if target is None or not target.exists() or not target.is_file():
            return jsonify({"ok": False, "error": "Recording not found"}), 404
        clips = list_recordings(cfg, limit=250)
        clip = next((c for c in clips if c["filename"] == target.name), None)
        if clip is None:
            return jsonify({"ok": False, "error": "Metadata unavailable"}), 404
        if request.args.get("download") in ("1", "true"):
            payload = json.dumps(clip, indent=2, ensure_ascii=False)
            return Response(
                payload,
                mimetype="application/json",
                headers={"Content-Disposition": f'attachment; filename="{target.stem}_report.json"'},
            )
        return jsonify({"ok": True, "clip": clip})

    @app.route("/api/ext/vision_core/recordings/clear", methods=["POST"])
    @login_required
    def api_vision_core_recordings_clear():
        try:
            svc = _vc_main.get_vision_core()
            cfg = svc.get_config()
            svc.recorder.stop_recording(None)
            removed = clear_recordings(resolve_recording_dir(cfg))
            return jsonify({
                "ok": True,
                "removed": removed,
                "clips": [],
                "status": svc.recorder.get_status(),
            })
        except Exception as exc:
            return jsonify({"ok": False, "error": str(exc)}), 500
