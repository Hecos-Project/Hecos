"""
hecos/core/audio/sources/registry.py
Thread-safe registry for local and remote audio input sources / satellites
(PC mics, USB/BT headsets, Phone/Browser Web Satellites, Smartwatch shortcuts, ESP32).
Persists configuration in `audio.yaml` under `audio_sources` (volatile presence stays in RAM).
"""
from __future__ import annotations

import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.audio.sources.discovery import list_local_microphones
from hecos.core.logging import logger

VALID_SOURCE_KINDS = ("local", "usb", "webcam", "bluetooth", "web_satellite", "webhook", "esp32", "smartwatch")
_SAFE_ID_RE = re.compile(r"[^a-zA-Z0-9:_-]+")
_ONLINE_WINDOW_SEC = 180.0


def _sanitize_source_id(raw: str) -> str:
    s = _SAFE_ID_RE.sub("_", str(raw or "").strip()).strip("_")
    return s[:64] or "remote_device"


def _load_audio_cfg(audio_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if isinstance(audio_cfg, dict):
        return audio_cfg
    try:
        from hecos.core.audio.device_manager import get_audio_config
        return dict(get_audio_config() or {})
    except Exception:
        return {}


def _save_sources_cfg(sources_cfg: Dict[str, Any]) -> bool:
    try:
        from hecos.core.audio.device_manager import get_audio_config, _save_audio_config
        cfg = dict(get_audio_config() or {})
        cfg["audio_sources"] = sources_cfg
        _save_audio_config(cfg)
        return True
    except Exception as exc:
        logger.error(f"[AUDIO:SOURCES] Failed saving audio_sources config: {exc}")
        return False


def get_sources_cfg(audio_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    ac = _load_audio_cfg(audio_cfg)
    raw = dict(ac.get("audio_sources") or {})
    raw.setdefault("active_local_device", "default")
    raw.setdefault("web_satellite_enabled", True)
    if not isinstance(raw.get("devices"), list):
        raw["devices"] = []
    return raw


class AudioSourcesRegistry:
    """Tracks configured/manual devices, dynamic local mics, and live satellite presence."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        # Volatile presence map: source_id -> {last_seen_ts, last_event_ts, event_count, name, kind}
        self._live: Dict[str, Dict[str, Any]] = {}

    def mark_seen(self, source_id: str, *, name: str = "", kind: str = "web_satellite", is_event: bool = False) -> None:
        sid = _sanitize_source_id(source_id)
        now = time.time()
        with self._lock:
            rec = self._live.setdefault(sid, {"last_seen_ts": 0.0, "last_event_ts": 0.0, "event_count": 0, "name": "", "kind": kind})
            rec["last_seen_ts"] = now
            if name:
                rec["name"] = str(name)[:64]
            if kind in VALID_SOURCE_KINDS:
                rec["kind"] = kind
            if is_event:
                rec["last_event_ts"] = now
                rec["event_count"] = int(rec.get("event_count") or 0) + 1

    def get_active_local_device_id(self, audio_cfg: Optional[Dict[str, Any]] = None) -> str:
        return str(get_sources_cfg(audio_cfg).get("active_local_device") or "default").strip() or "default"

    def set_active_local_device(self, device_id: str) -> Dict[str, Any]:
        clean = _sanitize_source_id(device_id) if str(device_id or "").strip() not in ("", "default") else "default"
        scfg = get_sources_cfg()
        scfg["active_local_device"] = clean
        _save_sources_cfg(scfg)
        logger.info(f"[AUDIO:SOURCES] Active local input device set to '{clean}'")
        return self.get_status()

    def resolve_active_local_device_index(self, audio_cfg: Optional[Dict[str, Any]] = None) -> Tuple[Optional[int], str, str]:
        """
        Return `(device_index_or_None, source_id, source_label)` for `sr.Microphone()`.
        Gracefully falls back to OS default (`None`) if the selected USB/BT mic is unplugged.
        """
        target_id = self.get_active_local_device_id(audio_cfg)
        if not target_id or target_id == "default":
            return None, "local:default", "System Default Mic"

        mics = list_local_microphones()
        for m in mics:
            if m.get("id") == target_id:
                return m.get("index"), str(m["id"]), str(m.get("name") or target_id)

        logger.warning(
            f"[AUDIO:SOURCES] Selected mic '{target_id}' not currently connected — falling back to OS default."
        )
        return None, "local:default", "System Default Mic (fallback)"

    def upsert_device(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Add or update a manual/remote satellite device entry."""
        raw_id = str(payload.get("id") or payload.get("name") or "").strip()
        if not raw_id:
            return {"ok": False, "error": "Device id or name is required."}
        sid = _sanitize_source_id(raw_id)
        name = str(payload.get("name") or sid).strip()[:64]
        kind = str(payload.get("kind") or "webhook").strip().lower()
        if kind not in VALID_SOURCE_KINDS:
            kind = "webhook"

        entry = {
            "id": sid,
            "name": name,
            "kind": kind,
            "enabled": bool(payload.get("enabled", True)),
            "allow_wake_word": bool(payload.get("allow_wake_word", True)),
            "allow_alerts": bool(payload.get("allow_alerts", True)),
            "share_with_vision": bool(payload.get("share_with_vision", True)),
            "token": str(payload.get("token") or "").strip()[:128],
        }

        scfg = get_sources_cfg()
        devices: List[Dict[str, Any]] = list(scfg.get("devices") or [])
        updated = False
        for i, d in enumerate(devices):
            if str(d.get("id") or "") == sid:
                # Preserve existing token if blank field wasn't meant to wipe it
                if "token" not in payload and d.get("token"):
                    entry["token"] = d["token"]
                devices[i] = entry
                updated = True
                break
        if not updated:
            devices.append(entry)
        scfg["devices"] = devices
        _save_sources_cfg(scfg)
        logger.info(f"[AUDIO:SOURCES] {'Updated' if updated else 'Added'} device '{sid}' ({kind}).")
        return {"ok": True, "device": self._public_device(entry), "status": self.get_status()}

    def delete_device(self, source_id: str) -> Dict[str, Any]:
        sid = _sanitize_source_id(source_id)
        scfg = get_sources_cfg()
        devices = [d for d in (scfg.get("devices") or []) if str(d.get("id") or "") != sid]
        scfg["devices"] = devices
        _save_sources_cfg(scfg)
        with self._lock:
            self._live.pop(sid, None)
        logger.info(f"[AUDIO:SOURCES] Deleted device '{sid}'.")
        return {"ok": True, "deleted": sid, "status": self.get_status()}

    def get_device_policy(self, source_id: str, audio_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Look up policy for a configured source; returns permissive defaults for auto-discovered web satellites."""
        sid = _sanitize_source_id(source_id)
        scfg = get_sources_cfg(audio_cfg)
        for d in scfg.get("devices") or []:
            if str(d.get("id") or "") == sid:
                return dict(d)
        return {
            "id": sid,
            "name": sid,
            "kind": "web_satellite" if sid.startswith("web") else "webhook",
            "enabled": bool(scfg.get("web_satellite_enabled", True)),
            "allow_wake_word": True,
            "allow_alerts": True,
            "share_with_vision": True,
            "token": "",
        }

    def _public_device(self, d: Dict[str, Any]) -> Dict[str, Any]:
        sid = str(d.get("id") or "")
        now = time.time()
        with self._lock:
            live = dict(self._live.get(sid) or {})
        last_seen = float(live.get("last_seen_ts") or 0.0)
        return {
            "id": sid,
            "name": str(d.get("name") or sid),
            "kind": str(d.get("kind") or "webhook"),
            "enabled": bool(d.get("enabled", True)),
            "allow_wake_word": bool(d.get("allow_wake_word", True)),
            "allow_alerts": bool(d.get("allow_alerts", True)),
            "share_with_vision": bool(d.get("share_with_vision", True)),
            "has_token": bool(d.get("token")),
            "online": (now - last_seen) < _ONLINE_WINDOW_SEC if last_seen > 0 else False,
            "last_seen_ts": last_seen,
            "event_count": int(live.get("event_count") or 0),
        }

    def get_status(self, audio_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        scfg = get_sources_cfg(audio_cfg)
        active_id = str(scfg.get("active_local_device") or "default")
        local_mics = list_local_microphones()
        configured = [self._public_device(d) for d in (scfg.get("devices") or [])]
        configured_ids = {d["id"] for d in configured}

        # Include ephemeral auto-seen web satellites not yet explicitly saved
        now = time.time()
        with self._lock:
            for sid, live in self._live.items():
                if sid in configured_ids or sid.startswith("local:"):
                    continue
                last_seen = float(live.get("last_seen_ts") or 0.0)
                configured.append({
                    "id": sid,
                    "name": str(live.get("name") or sid),
                    "kind": str(live.get("kind") or "web_satellite"),
                    "enabled": True,
                    "allow_wake_word": True,
                    "allow_alerts": True,
                    "share_with_vision": True,
                    "has_token": False,
                    "ephemeral": True,
                    "online": (now - last_seen) < _ONLINE_WINDOW_SEC if last_seen > 0 else False,
                    "last_seen_ts": last_seen,
                    "event_count": int(live.get("event_count") or 0),
                })

        return {
            "ok": True,
            "active_local_device": active_id,
            "web_satellite_enabled": bool(scfg.get("web_satellite_enabled", True)),
            "local_microphones": local_mics,
            "remote_devices": configured,
        }


_SINGLETON = AudioSourcesRegistry()


def get_sources_registry() -> AudioSourcesRegistry:
    return _SINGLETON
