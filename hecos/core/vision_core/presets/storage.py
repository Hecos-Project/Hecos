"""
hecos/core/vision_core/presets/storage.py
Thread-safe JSON persistence for Vision Preset Packs inside hecos/config/data/vision_presets/.
"""
from __future__ import annotations

import json
import os
import threading
from typing import Dict, List, Optional

from hecos.core.constants import CONFIG_DATA_DIR
from hecos.core.logging import logger
from hecos.core.vision_core.presets.builtin_presets import build_builtin_vision_presets
from hecos.core.vision_core.presets.schema import VisionPresetPack, sanitize_preset_id

_LOCK = threading.RLock()


def get_vision_presets_dir() -> str:
    d = os.path.join(CONFIG_DATA_DIR, "vision_presets")
    os.makedirs(d, exist_ok=True)
    return d


def _preset_file_path(preset_id: str, presets_dir: Optional[str] = None) -> str:
    base = presets_dir or get_vision_presets_dir()
    return os.path.join(base, f"{sanitize_preset_id(preset_id)}.json")


def _atomic_write_json(path: str, data: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def ensure_builtin_vision_presets(presets_dir: Optional[str] = None) -> None:
    """Seed missing factory Vision Presets without overwriting user custom edits/presets."""
    base = presets_dir or get_vision_presets_dir()
    builtins = build_builtin_vision_presets()
    with _LOCK:
        for pid, pack in builtins.items():
            path = _preset_file_path(pid, base)
            if not os.path.isfile(path):
                try:
                    _atomic_write_json(path, pack.model_dump(mode="json"))
                except Exception as exc:
                    logger.warning(f"[VISION:PRESETS] Could not seed built-in '{pid}': {exc}")


def list_vision_presets(presets_dir: Optional[str] = None) -> List[VisionPresetPack]:
    base = presets_dir or get_vision_presets_dir()
    ensure_builtin_vision_presets(base)
    builtins = build_builtin_vision_presets()
    packs_by_id: Dict[str, VisionPresetPack] = {}
    with _LOCK:
        try:
            for fname in sorted(os.listdir(base)):
                if not fname.endswith(".json"):
                    continue
                fpath = os.path.join(base, fname)
                try:
                    with open(fpath, "r", encoding="utf-8") as fh:
                        raw = json.load(fh)
                    pack = VisionPresetPack.model_validate(raw)
                    if pack.id in builtins:
                        pack.is_builtin = True
                    packs_by_id[pack.id] = pack
                except Exception as exc:
                    logger.warning(f"[VISION:PRESETS] Skipped invalid preset '{fname}': {exc}")
        except OSError:
            pass
    for pid, pack in builtins.items():
        if pid not in packs_by_id:
            packs_by_id[pid] = pack
    builtin_order = list(builtins.keys())
    customs = sorted([p for p in packs_by_id.values() if not p.is_builtin], key=lambda p: p.name.lower())
    ordered_builtins = [packs_by_id[pid] for pid in builtin_order if pid in packs_by_id]
    return customs + ordered_builtins


def get_vision_preset(preset_id: str, presets_dir: Optional[str] = None) -> Optional[VisionPresetPack]:
    base = presets_dir or get_vision_presets_dir()
    ensure_builtin_vision_presets(base)
    pid = sanitize_preset_id(preset_id)
    fpath = _preset_file_path(pid, base)
    builtins = build_builtin_vision_presets()
    with _LOCK:
        if os.path.isfile(fpath):
            try:
                with open(fpath, "r", encoding="utf-8") as fh:
                    pack = VisionPresetPack.model_validate(json.load(fh))
                if pack.id in builtins:
                    pack.is_builtin = True
                return pack
            except Exception as exc:
                logger.warning(f"[VISION:PRESETS] Error reading '{pid}': {exc}")
    return builtins.get(pid)


def save_vision_preset(pack: VisionPresetPack, presets_dir: Optional[str] = None) -> VisionPresetPack:
    base = presets_dir or get_vision_presets_dir()
    builtins = build_builtin_vision_presets()
    validated = VisionPresetPack.model_validate(pack.model_dump(mode="json"))
    if validated.id in builtins:
        validated.is_builtin = True
    with _LOCK:
        _atomic_write_json(_preset_file_path(validated.id, base), validated.model_dump(mode="json"))
    return validated


def delete_vision_preset_file(preset_id: str, presets_dir: Optional[str] = None) -> bool:
    base = presets_dir or get_vision_presets_dir()
    pid = sanitize_preset_id(preset_id)
    if pid in build_builtin_vision_presets():
        raise ValueError("Built-in Vision presets cannot be deleted.")
    fpath = _preset_file_path(pid, base)
    with _LOCK:
        if os.path.isfile(fpath):
            os.remove(fpath)
            return True
    return False
