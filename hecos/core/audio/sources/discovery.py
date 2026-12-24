"""
hecos/core/audio/sources/discovery.py
Dynamic enumeration of local audio input devices (PC built-in, USB, Webcam, Bluetooth HFP).
Safely filters to input-capable devices and falls back gracefully if PyAudio is unavailable.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_WIN_RES_BT_RE = re.compile(r"Hands-Free\s+HF\s+Audio.*?\(([^)]+)\)", re.IGNORECASE)


def _prettify_device_name(raw_name: str) -> str:
    txt = str(raw_name or "").replace("\r", " ").replace("\n", " ").strip()
    m = _WIN_RES_BT_RE.search(txt)
    if m:
        return f"{m.group(1).strip()} (Bluetooth Hands-Free)"
    txt = re.sub(r"@System32\\[^;]*;?", "", txt, flags=re.IGNORECASE).strip()
    txt = re.sub(r"\s{2,}", " ", txt)
    return txt or str(raw_name or "").strip()


def _slugify(name: str) -> str:
    s = _SLUG_RE.sub("_", str(name or "").strip().lower()).strip("_")
    return s[:36] or "mic"


def _guess_device_hint(name: str) -> str:
    low = str(name or "").lower()
    if any(k in low for k in ("bluetooth", "hands-free", "hfp", "airpods", "buds", "headset", "bt ")):
        return "bluetooth"
    if any(k in low for k in ("webcam", "camera", "cam ", "c920", "brio")):
        return "webcam"
    if "usb" in low:
        return "usb"
    return "local"


def list_local_microphones() -> List[Dict[str, Any]]:
    """
    Enumerate currently connected local input microphones dynamically.
    Always includes a synthetic `local:default` entry first representing the OS default device.
    """
    devices: List[Dict[str, Any]] = [
        {
            "id": "default",
            "index": None,
            "name": "System Default Microphone (OS)",
            "kind": "local",
            "host_api": "os_default",
            "channels": 0,
            "is_default": True,
            "online": True,
        }
    ]

    try:
        import pyaudio  # type: ignore
    except Exception:
        # Fallback to SpeechRecognition's name-only list when PyAudio isn't directly importable
        try:
            import speech_recognition as sr  # type: ignore
            names = sr.Microphone.list_microphone_names() or []
            seen: set[str] = set()
            for idx, nm in enumerate(names):
                clean = str(nm or "").strip()
                if not clean:
                    continue
                low = clean.lower()
                if low in seen:
                    continue
                seen.add(low)
                devices.append({
                    "id": f"local:{_slugify(clean)}",
                    "index": int(idx),
                    "name": clean,
                    "kind": _guess_device_hint(clean),
                    "host_api": "sr",
                    "channels": 1,
                    "is_default": False,
                    "online": True,
                })
        except Exception:
            pass
        return devices

    pa = None
    try:
        pa = pyaudio.PyAudio()
        default_idx: Optional[int] = None
        try:
            default_info = pa.get_default_input_device_info()
            if isinstance(default_info, dict) and default_info.get("index") is not None:
                default_idx = int(default_info["index"])
        except Exception:
            default_idx = None

        # Prefer WASAPI / DirectSound / MME cleanly; WDM-KS frequently fails on Windows with Errno -9999
        by_name: Dict[str, Dict[str, Any]] = {}
        host_rank = {"Windows WASAPI": 3, "Windows DirectSound": 2, "MME": 1, "Windows WDM-KS": -1}

        for idx in range(int(pa.get_device_count() or 0)):
            try:
                info = pa.get_device_info_by_index(idx)
            except Exception:
                continue
            max_in = int(info.get("maxInputChannels") or 0)
            if max_in <= 0:
                continue
            raw_name = str(info.get("name") or "").strip()
            if not raw_name:
                continue
            # Skip generic OS pseudo-devices (EN + localized IT/ES/FR/DE)
            low_name = raw_name.lower()
            if any(skip in low_name for skip in (
                "sound mapper",
                "primary sound capture",
                "driver primario di acquisizione",
                "controlador primario de captura",
                "pilote de capture audio principal",
                "primärer soundaufnahmetreiber",
            )):
                continue
            pretty_name = _prettify_device_name(raw_name)
            if pretty_name.lower() in ("input ()", "input", "output ()"):
                continue

            api_name = ""
            try:
                api_idx = int(info.get("hostApi", -1))
                if api_idx >= 0:
                    api_info = pa.get_host_api_info_by_index(api_idx)
                    api_name = str(api_info.get("name") or "")
            except Exception:
                api_name = ""

            rank = host_rank.get(api_name, 0)
            if default_idx is not None and idx == default_idx:
                rank += 10

            key = pretty_name.lower()
            existing = by_name.get(key)
            if existing is None or rank > existing["_rank"]:
                by_name[key] = {
                    "id": f"local:{_slugify(pretty_name)}",
                    "index": int(idx),
                    "name": pretty_name,
                    "kind": _guess_device_hint(raw_name + " " + pretty_name),
                    "host_api": api_name or "unknown",
                    "channels": max_in,
                    "is_default": bool(default_idx is not None and idx == default_idx),
                    "online": True,
                    "likely_unavailable": (api_name == "Windows WDM-KS"),
                    "_rank": rank,
                }

        for item in sorted(by_name.values(), key=lambda d: (not d["is_default"], bool(d.get("likely_unavailable")), d["name"].lower())):
            item.pop("_rank", None)
            devices.append(item)
    except Exception:
        pass
    finally:
        if pa is not None:
            try:
                pa.terminate()
            except Exception:
                pass

    return devices
