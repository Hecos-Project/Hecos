"""
hecos/core/vision_core/scene/episode_frames.py
Lightweight disk persistence + safe lookup + single-line collapsible HTML gallery
for Episode / Watch Mode captured frames (never writes when Incognito is active).
"""
from __future__ import annotations

import html
import os
import re
import shutil
from typing import Dict, List, Optional

from hecos.core.constants import DATA_DIR
from hecos.core.logging import logger

EPISODES_FRAMES_DIR = os.path.join(DATA_DIR, "vision_episodes")
_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{3,64}$")
_SAFE_FILE_RE = re.compile(r"^[a-zA-Z0-9._-]{3,80}\.jpg$")
MAX_SAVED_FRAMES_PER_EPISODE = 40


def _sanitize_episode_id(episode_id: str) -> str:
    ep = str(episode_id or "").strip()
    return ep if _SAFE_ID_RE.match(ep) else ""


def cleanup_old_episode_dirs(max_keep: int = 30) -> None:
    """Keep only the newest `max_keep` episode frame directories on disk."""
    try:
        if not os.path.isdir(EPISODES_FRAMES_DIR):
            return
        entries = []
        for name in os.listdir(EPISODES_FRAMES_DIR):
            full = os.path.join(EPISODES_FRAMES_DIR, name)
            if os.path.isdir(full) and _SAFE_ID_RE.match(name):
                try:
                    entries.append((os.path.getmtime(full), full))
                except OSError:
                    pass
        if len(entries) <= max_keep:
            return
        entries.sort(key=lambda t: t[0], reverse=True)
        for _, old_dir in entries[max_keep:]:
            shutil.rmtree(old_dir, ignore_errors=True)
    except Exception as exc:
        logger.debug(f"[VISION:EPISODE] Old frame cleanup skipped: {exc}")


def save_episode_frame(
    episode_id: str,
    frame_index: int,
    rel_time: str,
    jpeg_bytes: bytes,
) -> Optional[Dict[str, str]]:
    """Persist one Watch Mode JPEG frame and return its public API metadata."""
    safe_id = _sanitize_episode_id(episode_id)
    if not safe_id or not jpeg_bytes:
        return None
    if frame_index > MAX_SAVED_FRAMES_PER_EPISODE:
        return None

    clean_time = re.sub(r"[^0-9]", "-", str(rel_time or "00-00")).strip("-") or "00-00"
    fname = f"f_{int(frame_index):03d}_{clean_time}.jpg"
    ep_dir = os.path.join(EPISODES_FRAMES_DIR, safe_id)
    try:
        os.makedirs(ep_dir, exist_ok=True)
        fpath = os.path.join(ep_dir, fname)
        with open(fpath, "wb") as fh:
            fh.write(jpeg_bytes)
        return {
            "filename": fname,
            "rel_time": str(rel_time or "00:00"),
            "index": str(int(frame_index)),
            "url": f"/api/ext/vision_core/episodes/{safe_id}/frames/{fname}",
        }
    except Exception as exc:
        logger.debug(f"[VISION:EPISODE] Failed to save frame {fname}: {exc}")
        return None


def get_episode_frame_path(episode_id: str, filename: str) -> Optional[str]:
    """Safely resolve a stored episode JPEG path (blocks path traversal)."""
    safe_id = _sanitize_episode_id(episode_id)
    fname = os.path.basename(str(filename or "").strip())
    if not safe_id or not _SAFE_FILE_RE.match(fname):
        return None
    root_abs = os.path.abspath(EPISODES_FRAMES_DIR)
    full_abs = os.path.abspath(os.path.join(root_abs, safe_id, fname))
    try:
        if os.path.commonpath([root_abs, full_abs]) != root_abs:
            return None
    except ValueError:
        return None
    return full_abs if os.path.isfile(full_abs) else None


def build_frames_drawer_html(episode_id: str, frames: List[Dict[str, str]]) -> str:
    """
    Build a compact SINGLE-LINE collapsible `<details>` HTML block (zero newlines so
    `marked.parse(..., { breaks: true })` never inserts stray `<br>` tags inside the grid).
    Open/closed state is managed & persisted client-side via localStorage.
    """
    if not frames:
        return ""
    safe_id = html.escape(_sanitize_episode_id(episode_id) or "ep")
    count = len(frames)
    noun = "frame" if count == 1 else "frames"
    cards = []
    for i, f in enumerate(frames, start=1):
        url = html.escape(str(f.get("url") or ""), quote=True)
        rel_t = html.escape(str(f.get("rel_time") or "00:00"), quote=True)
        alt = html.escape(f"Frame {i} ({f.get('rel_time') or '00:00'})", quote=True)
        cap = html.escape(str(f.get("caption") or ""), quote=True)
        title_attr = f"{alt} — {cap}" if cap else alt
        cards.append(
            f'<div class="ep-frame-card" title="{title_attr}">'
            f'<img src="{url}" alt="{alt}" loading="lazy" onclick="if(window.openLightbox) window.openLightbox(this.src)">'
            f'<span class="ep-frame-time">{rel_t}</span>'
            f'</div>'
        )
    grid_html = "".join(cards)
    return (
        f'<details class="ep-frames-details" data-ep-id="{safe_id}">'
        f'<summary class="ep-frames-summary">'
        f'<span class="ep-frames-chevron" aria-hidden="true">▸</span>'
        f'<span class="ep-frames-label">🖼️ {count} captured {noun}</span>'
        f'<span class="ep-frames-hint">click to toggle</span>'
        f'</summary>'
        f'<div class="ep-frames-grid">{grid_html}</div>'
        f'</details>'
    )
