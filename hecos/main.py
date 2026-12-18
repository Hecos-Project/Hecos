#!/usr/bin/env python
"""
Main entry point for Hecos.
Starts the application and handles uncaught exceptions.
"""

import sys
import os
import atexit
from dotenv import load_dotenv

# Bootstrap path: ensure project root is in sys.path
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

# Load environment variables from .env file as soon as possible
load_dotenv()

# ── ONNX Runtime / HuggingFace thread safety (MUST be before any lib imports) ──
# On Windows, ONNX Runtime and Playwright (Chromium) can deadlock each other's
# native thread pools if ONNX is initialized lazily inside a Flask request thread.
# Setting these BEFORE any import ensures ONNX uses a single thread pool slot.
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("OPENCV_VIDEOIO_PRIORITY_OBSENSOR", "0")

_MAIN_FAULTHANDLER_STREAM = None
try:
    import faulthandler as _faulthandler
    _main_logs = os.path.join(_ROOT, "hecos", "logs")
    os.makedirs(_main_logs, exist_ok=True)
    _MAIN_FAULTHANDLER_STREAM = open(os.path.join(_main_logs, "hecos_native_crash.log"), "a", encoding="utf-8")
    _faulthandler.enable(file=_MAIN_FAULTHANDLER_STREAM, all_threads=True)
except Exception:
    pass

# ── Silence third-party console stderr spam (tqdm, HuggingFace Hub, LiteLLM) ──
# Keep LiteLLM's internal stderr StreamHandler at WARNING during import; file-based
# debug logging is controlled separately by hecos.core.logging.logger.init_logger().
os.environ["LITELLM_LOG"] = "WARNING"
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_VERBOSITY", "error")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
os.environ.setdefault("TRANSFORMERS_NO_ADVISORY_WARNINGS", "1")
if os.environ.get("HECOS_BOOT_MODE", "console").lower() != "webui":
    os.environ.setdefault("TQDM_DISABLE", "1")
# ────────────────────────────────────────────────────────────────────────────────

# Force UTF-8 output encoding on Windows (prevents UnicodeEncodeError with box-drawing characters)
if sys.platform == "win32":
    try:
        import ctypes
        # SEM_FAILCRITICALERRORS (0x0001) | SEM_NOGPFAULTERRORBOX (0x0002) | SEM_NOOPENFILEERRORBOX (0x8000)
        ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002 | 0x8000)
        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        ctypes.windll.kernel32.SetConsoleCP(65001)
    except Exception:
        pass
    try:
        from hecos.core.system.stdio_guard import ensure_safe_stdio_fds
        ensure_safe_stdio_fds(reconfigure_utf8=True)
    except Exception:
        pass

from hecos.app.application import HecosApplication
from hecos.core.logging import logger
from hecos.core.system import instance_lock

# Register the guaranteed cleanup hook
atexit.register(logger.close_all_consoles)

def main():
    """Starts the Hecos application."""
    app = HecosApplication()
    try:
        app.run()
    finally:
        # Restore terminal scroll region and cursor cleanly
        try:
            from hecos.ui.viewport import get_viewport
            get_viewport().teardown()
        except Exception:
            pass
        # Ensures all external log consoles are closed in any case
        logger.close_all_consoles()
        # Gracefully stop Ollama on normal application exit
        try:
            from hecos.core.llm.ollama_lifecycle import OllamaLifecycleManager
            _cfg = getattr(getattr(app, "config_manager", None), "config", {})
            OllamaLifecycleManager.get_instance().on_application_exit(_cfg)
        except Exception:
            pass

if __name__ == "__main__":
    if not os.environ.get("HECOS_MONITORED_PROCESS"):
        if not instance_lock.acquire_lock("hecos_console"):
            print("\n[ERROR] Another instance of Hecos Console is already running.")
            sys.exit(1)
        
    try:
        main()


    except KeyboardInterrupt:
        logger.info("[MAIN] Manual stop.")
    except Exception as e:
        import traceback
        logger.error(f"[CRITICAL FAILURE]: {e}\n{traceback.format_exc()}")
        sys.exit(1)
