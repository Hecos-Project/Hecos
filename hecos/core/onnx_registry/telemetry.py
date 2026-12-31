"""
hecos/core/onnx_registry/telemetry.py
Centralized logging (Log Command Center), Presenter feed events, and runtime
Python dependency checks for Local ONNX Models & Sensors.
"""
from __future__ import annotations

import importlib.util
import sys
from typing import Any, Dict, List

try:
    from hecos.core.logging import logger
except Exception:
    class _NoopLogger:
        def debug(self, *a, **kw): pass
        def info(self, *a, **kw): pass
        def warning(self, *a, **kw): pass
        def error(self, *a, **kw): pass
    logger = _NoopLogger()

_REQUIRED_DEPS = (
    ("onnxruntime", "ONNX Runtime", "audio/vision"),
    ("numpy", "NumPy", "audio/vision"),
    ("cv2", "OpenCV", "vision"),
    ("PIL", "Pillow", "vision"),
    ("requests", "Requests", "download"),
    ("scipy", "SciPy", "audio"),
    ("sounddevice", "SoundDevice", "audio"),
    ("librosa", "Librosa", "audio"),
)


def log_onnx(level: str, message: str) -> None:
    """Emit a structured log line tagged `ONNX` to the centralized Log Command Center."""
    fn = getattr(logger, level, logger.info)
    try:
        fn("ONNX", message)
    except Exception:
        pass


def emit_presenter(event_type: str, text: str, *, persist: bool = True) -> None:
    """Publish a live status/progress entry to the Presenter feed (non-blocking)."""
    try:
        from hecos.modules.web_ui.extensions.presenter.feed import add_feed_entry
        add_feed_entry(event_type, text, session_id=None, persist=persist, force=True)
    except Exception:
        pass


def check_runtime_dependencies() -> Dict[str, Any]:
    """Inspect the active Python runtime for audio/vision ONNX dependencies."""
    items: List[Dict[str, Any]] = []
    missing: List[str] = []
    for mod_name, label, domain in _REQUIRED_DEPS:
        spec = None
        try:
            spec = importlib.util.find_spec(mod_name)
        except Exception:
            spec = None
        installed = spec is not None
        version = ""
        error = ""
        if installed:
            try:
                mod = __import__(mod_name)
                version = str(getattr(mod, "__version__", "installed"))
            except Exception as exc:
                installed = False
                error = str(exc)
        if not installed:
            missing.append(mod_name)
        items.append({
            "module": mod_name,
            "label": label,
            "domain": domain,
            "installed": installed,
            "version": version,
            "error": error,
        })

    return {
        "ok": len(missing) == 0,
        "python_executable": sys.executable.replace("\\", "/"),
        "python_version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "missing": missing,
        "items": items,
    }
