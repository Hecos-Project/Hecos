"""
hecos/core/vision_core/recording/storage.py
Clip storage, sidecar metadata, FFmpeg browser WebM->MP4 remuxing, and FIFO retention enforcement.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from hecos.core.constants import HECOS_DIR, VIDEO_DIR
from hecos.core.logging import logger

_VIDEO_EXTS = {".mp4", ".webm", ".mkv", ".avi", ".mov"}
_SAFE_SEGMENT_RE = re.compile(r"[^a-zA-Z0-9_-]+")


def sanitize_token(raw: str, fallback: str = "cam") -> str:
    cleaned = _SAFE_SEGMENT_RE.sub("_", str(raw or "").strip()).strip("_")
    return cleaned[:48] or fallback


def resolve_recording_dir(cfg: Any = None) -> Path:
    rec_cfg = getattr(cfg, "recording", None) if cfg is not None else None
    raw_dir = str(getattr(rec_cfg, "output_dir", "") or "").strip()
    if raw_dir:
        p = Path(raw_dir)
        if not p.is_absolute():
            p = Path(HECOS_DIR) / p
    else:
        p = Path(VIDEO_DIR)
    p.mkdir(parents=True, exist_ok=True)
    return p


def build_clip_filename(
    camera_id: str,
    trigger: str = "manual",
    part: int = 1,
    ext: str = ".mp4",
    title: str = "",
) -> str:
    cam_tok = sanitize_token(camera_id or "browser", "cam")
    trig_tok = sanitize_token(trigger or "manual", "manual")
    title_tok = sanitize_token(title, "")[:28] if str(title or "").strip() else ""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    part_suffix = f"_p{int(part):02d}" if int(part) > 1 else ""
    clean_ext = ext if str(ext).startswith(".") else f".{ext}"
    if title_tok:
        return f"HECOS_Helping_Companion_System_REC_{cam_tok}_{trig_tok}_{title_tok}_{stamp}{part_suffix}{clean_ext}"
    return f"HECOS_Helping_Companion_System_REC_{cam_tok}_{trig_tok}_{stamp}{part_suffix}{clean_ext}"


def _matches_date_filter(dt: datetime, date_filter: str, now_dt: Optional[datetime] = None) -> bool:
    """Match a clip timestamp against natural date keywords (today/yesterday/7d/30d) or YYYY-MM-DD."""
    raw = str(date_filter or "").strip().lower()
    if not raw or raw in ("all", "any", "*"):
        return True
    ref = now_dt or datetime.now()
    clip_day = dt.date()
    ref_day = ref.date()

    if raw in ("today", "oggi", "hoy"):
        return clip_day == ref_day
    if raw in ("yesterday", "ieri", "ayer"):
        return clip_day == (ref_day - timedelta(days=1))
    if raw in ("7d", "week", "last_week", "last_7_days", "settimana", "ultima_settimana"):
        return (ref_day - timedelta(days=7)) <= clip_day <= ref_day
    if raw in ("30d", "month", "last_month", "last_30_days", "mese", "ultimo_mese"):
        return (ref_day - timedelta(days=30)) <= clip_day <= ref_day
    m_days = re.match(r"^(\d{1,3})d$", raw)
    if m_days:
        days = int(m_days.group(1))
        return (ref_day - timedelta(days=days)) <= clip_day <= ref_day
    # ISO date or YYYY-MM prefix (e.g. "2026-12-21" or "2026-12")
    return dt.strftime("%Y-%m-%d").startswith(raw)


def _normalize_tags_field(raw_tags: Any) -> List[str]:
    if isinstance(raw_tags, str):
        parts = [p.strip().lower() for p in raw_tags.split(",") if p.strip()]
    elif isinstance(raw_tags, (list, tuple, set)):
        parts = [str(p or "").strip().lower() for p in raw_tags if str(p or "").strip()]
    else:
        parts = []
    out: List[str] = []
    seen = set()
    for p in parts:
        slug = sanitize_token(p, "")[:32].lower()
        if slug and slug not in seen:
            seen.add(slug)
            out.append(slug)
    return out


def write_clip_meta(clip_path: Path, meta: Dict[str, Any]) -> None:
    try:
        sidecar = clip_path.with_suffix(".meta.json")
        sidecar.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    except Exception as exc:
        logger.debug(f"[VISION:REC] Failed writing sidecar meta for {clip_path.name}: {exc}")


def read_clip_meta(clip_path: Path) -> Dict[str, Any]:
    sidecar = clip_path.with_suffix(".meta.json")
    if sidecar.exists():
        try:
            data = json.loads(sidecar.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def get_clip_thumb_path(clip_path: Path) -> Path:
    return clip_path.with_suffix(".thumb.jpg")


def compute_file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            while True:
                chunk = f.read(65536)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ""


def probe_video_specs(clip_path: Path) -> Dict[str, Any]:
    """Extract technical specs (resolution, fps, codec, duration, bitrate) via OpenCV / FFprobe."""
    specs: Dict[str, Any] = {
        "container": clip_path.suffix.lstrip(".").upper() or "MP4",
        "codec": "",
        "width": 0,
        "height": 0,
        "fps": 0.0,
        "frames": 0,
        "duration_sec": 0.0,
        "bitrate_kbps": 0,
    }
    try:
        size_bytes = int(clip_path.stat().st_size)
    except Exception:
        size_bytes = 0

    ffp = shutil.which("ffprobe")
    if ffp:
        try:
            cmd = [
                ffp, "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=codec_name,width,height,r_frame_rate,nb_frames,duration:format=duration,bit_rate",
                "-of", "json",
                str(clip_path),
            ]
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=8, check=False)
            if out.returncode == 0 and out.stdout:
                parsed = json.loads(out.stdout)
                streams = parsed.get("streams") or []
                fmt = parsed.get("format") or {}
                if streams:
                    s0 = streams[0]
                    specs["codec"] = str(s0.get("codec_name") or "").upper()
                    specs["width"] = int(s0.get("width") or 0)
                    specs["height"] = int(s0.get("height") or 0)
                    rfr = str(s0.get("r_frame_rate") or "0/1")
                    if "/" in rfr:
                        num_s, den_s = rfr.split("/", 1)
                        den = float(den_s or 1)
                        if den > 0:
                            specs["fps"] = round(float(num_s or 0) / den, 2)
                    if s0.get("nb_frames"):
                        specs["frames"] = int(s0.get("nb_frames") or 0)
                dur = float(fmt.get("duration") or (streams[0].get("duration") if streams else 0) or 0)
                if dur > 0:
                    specs["duration_sec"] = round(dur, 2)
                br = float(fmt.get("bit_rate") or 0)
                if br > 0:
                    specs["bitrate_kbps"] = int(round(br / 1000.0))
        except Exception:
            pass

    if not specs["width"] or not specs["duration_sec"]:
        try:
            import cv2
            cap = cv2.VideoCapture(str(clip_path))
            if cap.isOpened():
                if not specs["width"]:
                    specs["width"] = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
                    specs["height"] = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
                if not specs["fps"]:
                    fps_v = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
                    if 0.1 < fps_v < 240.0:
                        specs["fps"] = round(fps_v, 2)
                if not specs["frames"]:
                    fc = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                    if fc > 0:
                        specs["frames"] = fc
                if not specs["duration_sec"] and specs["fps"] > 0 and specs["frames"] > 0:
                    specs["duration_sec"] = round(specs["frames"] / specs["fps"], 2)
                cap.release()
        except Exception:
            pass

    if not specs["bitrate_kbps"] and specs["duration_sec"] > 0 and size_bytes > 0:
        specs["bitrate_kbps"] = int(round((size_bytes * 8.0) / specs["duration_sec"] / 1000.0))
    if not specs["codec"]:
        specs["codec"] = "VP8/VP9" if specs["container"] == "WEBM" else "H.264"
    return specs


def ensure_clip_thumbnail(clip_path: Path) -> Optional[Path]:
    """Generate and cache a 320px-wide JPEG preview thumbnail for `clip_path` if missing."""
    if not clip_path.exists() or not clip_path.is_file():
        return None
    thumb_path = get_clip_thumb_path(clip_path)
    try:
        if thumb_path.exists() and thumb_path.stat().st_size > 128:
            return thumb_path
    except Exception:
        pass

    # 1. Fast OpenCV frame extraction
    try:
        import cv2
        cap = cv2.VideoCapture(str(clip_path))
        if cap.isOpened():
            ok, frame = cap.read()
            if ok and frame is not None and getattr(frame, "size", 0) > 0:
                h, w = frame.shape[:2]
                if w > 320 and w > 0:
                    nh = max(1, int(round(h * (320.0 / float(w)))))
                    frame = cv2.resize(frame, (320, nh), interpolation=cv2.INTER_AREA)
                cv2.imwrite(str(thumb_path), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
                cap.release()
                if thumb_path.exists() and thumb_path.stat().st_size > 128:
                    return thumb_path
            cap.release()
    except Exception:
        pass

    # 2. FFmpeg fallback (handles WebM / VP8 / VP9 cleanly)
    ff = shutil.which("ffmpeg")
    if ff:
        try:
            cmd = [
                ff,
                "-y",
                "-ss",
                "0.2",
                "-i",
                str(clip_path),
                "-vframes",
                "1",
                "-vf",
                "scale=320:-1",
                str(thumb_path),
            ]
            subprocess.run(cmd, capture_output=True, timeout=12, check=False)
            if thumb_path.exists() and thumb_path.stat().st_size > 128:
                return thumb_path
        except Exception:
            pass
    return None


def list_recordings(
    cfg: Any = None,
    *,
    camera_id: Optional[str] = None,
    limit: int = 100,
    date_filter: Optional[str] = None,
    query: Optional[str] = None,
    only_vlogs: bool = False,
) -> List[Dict[str, Any]]:
    rec_dir = resolve_recording_dir(cfg)
    if not rec_dir.exists():
        return []
    cam_filter = str(camera_id or "").strip().lower()
    q_filter = str(query or "").strip().lower()
    d_filter = str(date_filter or "").strip()
    now_dt = datetime.now()
    items: List[Dict[str, Any]] = []
    for p in rec_dir.iterdir():
        if not p.is_file() or p.suffix.lower() not in _VIDEO_EXTS:
            continue
        try:
            st = p.stat()
            meta = read_clip_meta(p)
            dirty_meta = False
            cid = str(meta.get("camera_id") or "")
            if not cid:
                stem = p.stem
                if stem.startswith("HECOS_Helping_Companion_System_REC_"):
                    rest = stem[len("HECOS_Helping_Companion_System_REC_"):]
                    parts = rest.split("_")
                    if len(parts) >= 3:
                        cid = parts[0]
                elif stem.startswith("rec_"):
                    parts = stem.split("_")
                    if len(parts) >= 4:
                        cid = parts[1]

            if cam_filter and cid.strip().lower() != cam_filter:
                continue

            if not meta.get("sha256") or not meta.get("width") or not meta.get("codec"):
                probed = probe_video_specs(p)
                for k, v in probed.items():
                    if not meta.get(k) and v:
                        meta[k] = v
                        dirty_meta = True
                if not meta.get("sha256"):
                    meta["sha256"] = compute_file_sha256(p)
                    dirty_meta = True
                if dirty_meta:
                    write_clip_meta(p, {**meta, "filename": p.name, "camera_id": cid or "unknown"})

            created_iso = str(meta.get("created_at") or datetime.fromtimestamp(st.st_mtime).isoformat())
            try:
                dt = datetime.fromisoformat(created_iso)
            except Exception:
                dt = datetime.fromtimestamp(st.st_mtime)

            w_val = int(meta.get("width") or 0)
            h_val = int(meta.get("height") or 0)
            dur_val = float(meta.get("duration_sec") or 0.0)
            br_val = int(meta.get("bitrate_kbps") or 0)
            if not br_val and dur_val > 0 and st.st_size > 0:
                br_val = int(round((st.st_size * 8.0) / dur_val / 1000.0))
            sha_full = str(meta.get("sha256") or "")
            trig_val = str(meta.get("trigger") or "manual")
            title_val = str(meta.get("title") or "").strip()
            tags_val = _normalize_tags_field(meta.get("tags"))
            is_vlog = bool(
                meta.get("is_vlog")
                or trig_val.strip().lower() == "vlog"
                or "vlog" in tags_val
                or "_vlog_" in p.name.lower()
            )
            if is_vlog and "vlog" not in tags_val:
                tags_val.insert(0, "vlog")

            if only_vlogs and not is_vlog:
                continue
            if d_filter and not _matches_date_filter(dt, d_filter, now_dt=now_dt):
                continue
            if q_filter:
                hay = " ".join([
                    p.name.lower(),
                    title_val.lower(),
                    " ".join(tags_val),
                    trig_val.lower(),
                    (cid or "").lower(),
                    dt.strftime("%Y-%m-%d"),
                ])
                if q_filter not in hay:
                    continue

            items.append({
                "filename": p.name,
                "recorded_by": str(meta.get("recorded_by") or "HECOS - Helping Companion System"),
                "camera_id": cid or "unknown",
                "trigger": trig_val,
                "title": title_val,
                "tags": tags_val,
                "is_vlog": is_vlog,
                "has_audio": bool(meta.get("has_audio", False)),
                "audio_device": str(meta.get("audio_device") or ""),
                "osd_stamped": bool(meta.get("osd_stamped", False)),
                "duration_sec": dur_val,
                "width": w_val,
                "height": h_val,
                "resolution": f"{w_val}x{h_val}" if (w_val and h_val) else "",
                "fps": float(meta.get("fps") or 0.0),
                "frames": int(meta.get("frames") or 0),
                "codec": str(meta.get("codec") or ("VP8/VP9" if p.suffix.lower() == ".webm" else "H.264")),
                "container": str(meta.get("container") or p.suffix.lstrip(".").upper()),
                "bitrate_kbps": br_val,
                "sha256": sha_full,
                "sha256_short": sha_full[:12] if sha_full else "",
                "timezone": str(meta.get("timezone") or (time.tzname[0] if time.tzname else "LOCAL")),
                "date_str": dt.strftime("%Y-%m-%d"),
                "time_str": dt.strftime("%H:%M:%S"),
                "size_bytes": int(st.st_size),
                "mtime": float(st.st_mtime),
                "created_at": created_iso,
                "url": f"/api/ext/vision_core/recordings/file/{p.name}",
                "thumb_url": f"/api/ext/vision_core/recordings/thumb/{p.name}",
                "meta_url": f"/api/ext/vision_core/recordings/meta/{p.name}",
                "abs_path": str(p.resolve()),
            })
        except Exception:
            continue
    items.sort(key=lambda x: float(x.get("mtime") or 0.0), reverse=True)
    return items[: max(1, int(limit))]


def resolve_safe_clip_path(rec_dir: Path, filename: str) -> Optional[Path]:
    clean_name = os.path.basename(str(filename or "").strip())
    if not clean_name or clean_name in {".", ".."}:
        return None
    candidate = (rec_dir / clean_name).resolve()
    try:
        if candidate.parent != rec_dir.resolve():
            return None
    except Exception:
        return None
    return candidate


def delete_recording(rec_dir: Path, filename: str) -> bool:
    target = resolve_safe_clip_path(rec_dir, filename)
    if target is None or not target.exists() or not target.is_file():
        return False
    try:
        target.unlink()
        for sidecar in (target.with_suffix(".meta.json"), target.with_suffix(".thumb.jpg")):
            if sidecar.exists() and sidecar.is_file():
                try:
                    sidecar.unlink()
                except Exception:
                    pass
        return True
    except Exception as exc:
        logger.warning(f"[VISION:REC] Delete failed for {filename}: {exc}")
        return False


def clear_recordings(rec_dir: Path) -> int:
    removed = 0
    if not rec_dir.exists():
        return 0
    for p in list(rec_dir.iterdir()):
        if p.is_file() and p.suffix.lower() in _VIDEO_EXTS:
            if delete_recording(rec_dir, p.name):
                removed += 1
    return removed


def enforce_retention(
    rec_dir: Path,
    *,
    retention_days: int = 7,
    max_storage_gb: float = 10.0,
    active_filenames: Optional[set] = None,
) -> Dict[str, Any]:
    """Delete clips older than `retention_days`, then FIFO oldest clips exceeding `max_storage_gb`."""
    protected = set(active_filenames or set())
    deleted_age = 0
    deleted_quota = 0
    now = time.time()

    clips = []
    for p in rec_dir.iterdir():
        if not p.is_file() or p.suffix.lower() not in _VIDEO_EXTS:
            continue
        if p.name in protected:
            continue
        try:
            st = p.stat()
            clips.append((float(st.st_mtime), int(st.st_size), p))
        except Exception:
            continue

    clips.sort(key=lambda t: t[0])  # oldest first

    if int(retention_days or 0) > 0:
        cutoff = now - (float(retention_days) * 86400.0)
        kept = []
        for mtime, sz, p in clips:
            if mtime < cutoff:
                if delete_recording(rec_dir, p.name):
                    deleted_age += 1
            else:
                kept.append((mtime, sz, p))
        clips = kept

    max_bytes = int(max(0.1, float(max_storage_gb or 10.0)) * (1024 ** 3))
    total_bytes = sum(sz for _, sz, _ in clips)
    while clips and total_bytes > max_bytes:
        _, sz, oldest = clips.pop(0)
        if delete_recording(rec_dir, oldest.name):
            deleted_quota += 1
            total_bytes = max(0, total_bytes - sz)

    return {
        "deleted_age": deleted_age,
        "deleted_quota": deleted_quota,
        "remaining_clips": len(clips),
        "total_bytes": total_bytes,
    }


def ffmpeg_available() -> bool:
    return bool(shutil.which("ffmpeg"))


def remux_upload_to_mp4(tmp_path: Path, dst_mp4_path: Path) -> Path:
    """
    Convert an uploaded browser WebM/MP4 recording to a clean H.264/AAC MP4 with `+faststart`.
    Falls back cleanly to preserving the original container if FFmpeg is unavailable or fails.
    """
    ff = shutil.which("ffmpeg")
    if ff:
        try:
            cmd = [
                ff,
                "-y",
                "-i",
                str(tmp_path),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                str(dst_mp4_path),
            ]
            res = subprocess.run(cmd, capture_output=True, timeout=180, check=False)
            if res.returncode == 0 and dst_mp4_path.exists() and dst_mp4_path.stat().st_size > 1024:
                try:
                    tmp_path.unlink(missing_ok=True)
                except Exception:
                    pass
                return dst_mp4_path
        except Exception as exc:
            logger.debug(f"[VISION:REC] FFmpeg remux fallback ({tmp_path.name}): {exc}")

    # Fallback: preserve original extension in destination folder
    fallback_path = dst_mp4_path.with_suffix(tmp_path.suffix or ".webm")
    shutil.move(str(tmp_path), str(fallback_path))
    return fallback_path
