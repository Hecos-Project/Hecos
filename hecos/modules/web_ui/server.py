"""
WEB_UI Plugin — Server
Flask daemon thread that serves both the Config Panel and the native Chat UI.
"""
import sys
import os
import threading
import logging

# Native library & OpenCV thread-safety env vars (must precede cv2/torch/onnxruntime imports)
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("NUMEXPR_NUM_THREADS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("OPENCV_VIDEOIO_PRIORITY_OBSENSOR", "0")

_FAULTHANDLER_LOG_STREAM = None
try:
    import faulthandler
    _logs_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "logs")
    os.makedirs(_logs_dir, exist_ok=True)
    _FAULTHANDLER_LOG_STREAM = open(os.path.join(_logs_dir, "hecos_native_crash.log"), "a", encoding="utf-8")
    faulthandler.enable(file=_FAULTHANDLER_LOG_STREAM, all_threads=True)
except Exception:
    pass

if sys.platform == "win32":
    try:
        import ctypes
        # SEM_FAILCRITICALERRORS (0x0001) | SEM_NOGPFAULTERRORBOX (0x0002) | SEM_NOOPENFILEERRORBOX (0x8000)
        ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002 | 0x8000)
    except Exception:
        pass

log = logging.getLogger("HecosWebUIServer")

_server_lock = threading.Lock()

def set_state_manager(sm) -> None:
    """Inject the live StateManager so audio-toggle routes can use it."""
    # We use sys to share the state manager because this module is often double-imported
    # (once as __main__ and once as modules.web_ui.server).
    sys.hecos_state_manager = sm


def get_state_manager():
    """Returns current state_manager (may be None before injection)."""
    return getattr(sys, "hecos_state_manager", None)


class HecosWebUIServer:
    def __init__(self, config_manager, root_dir: str, port: int, logger=None):
        self.config_manager = config_manager
        if self.config_manager is None:
            class DummyConfig:
                config = {"plugins": {"WEB_UI": {"https_enabled": True, "port": 7070}}}
            self.config_manager = DummyConfig()
            
        self.root_dir = root_dir
        self.port = port
        self.logger = logger or logging.getLogger()
        self._thread = None
        self._lan_ip = "127.0.0.1"
        self._scheme = "http"
        from .boot_gate import BootGateWSGI
        self.boot_gate = BootGateWSGI(self.root_dir)

    def start_listener_early(self) -> None:
        """Bind port 7070 immediately with BootGateWSGI so browser/Tray connect while Core initializes."""
        if self._thread is not None and self._thread.is_alive():
            return

        debug_on = bool(self.config_manager.config.get("system", {}).get("flask_debug", False))

        # Quiet Werkzeug request logs right away so /api/boot/status polls don't spam the boot console
        try:
            wz_log = logging.getLogger("werkzeug")
            if not debug_on:
                wz_log.setLevel(logging.ERROR)
        except Exception:
            pass

        # Pre-import Werkzeug on the main thread to avoid a circular-import race
        # ("cannot import name 'wrap_file' from partially initialized module 'werkzeug.wsgi'")
        # when Flask/Werkzeug are imported concurrently by boot threads.
        from werkzeug.serving import run_simple

        def _run():
            try:
                webui_cfg = self.config_manager.config.get("plugins", {}).get("WEB_UI", {})

                try:
                    import socket
                    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    s.connect(('10.254.254.254', 1))
                    lan_ip = s.getsockname()[0]
                    s.close()
                except Exception:
                    lan_ip = "127.0.0.1"

                from .server_ssl import ensure_ssl_context
                ssl_context = ensure_ssl_context(webui_cfg, lan_ip, self.config_manager, self.logger)

                use_https = webui_cfg.get("https_enabled", False)
                scheme = "https" if use_https and ssl_context else "http"
                self._lan_ip = lan_ip
                self._scheme = scheme

                try:
                    from hecos.core.audio.tts.process_registry import init_local_control_token
                    init_local_control_token(port=self.port, scheme=scheme)
                except Exception as _tok_err:
                    self.logger.debug(f"[WebUI] Local TTS control token init notice: {_tok_err}")

                self.logger.info(
                    f"[WebUI] ⚡ Port {self.port} open ({scheme}://{lan_ip}:{self.port}) — streaming live boot console..."
                )

                run_simple(
                    hostname="0.0.0.0",
                    port=self.port,
                    application=self.boot_gate,
                    use_reloader=False,
                    use_debugger=debug_on,
                    threaded=True,
                    ssl_context=ssl_context if ssl_context else None,
                )
            except Exception as e:
                self.logger.error(f"[WebUI] HTTP listener exception: {e}")

        self._thread = threading.Thread(target=_run, daemon=True, name="HecosWebUIThread")
        self._thread.start()

    def finalize_flask_app(self, preload_tts: bool = True) -> None:
        """Build the full Flask app (routes, blueprints, extensions) and hot-swap it into BootGateWSGI."""
        if self.boot_gate.is_ready:
            return

        self.boot_gate.set_phase("Mounting WebUI routes & extensions...", 84)
        try:
            from .server_flask import create_flask_app
            app, debug_on = create_flask_app(
                self.config_manager,
                self.root_dir,
                self.logger,
                get_state_manager,
            )
        except Exception as e:
            import traceback
            print(f"[DEBUG BOOT] CRITICAL ERROR during flask creation: {e}", flush=True)
            print(traceback.format_exc(), flush=True)
            return

        # Promote real Flask app atomically — zero requests touched Flask during route setup
        self.boot_gate.promote(app)
        self.logger.info(
            f"[WebUI] 🚀 Server live (debug={debug_on}) → "
            f"{self._scheme}://{self._lan_ip}:{self.port}/chat  |  "
            f"{self._scheme}://{self._lan_ip}:{self.port}/hecos/config/ui"
        )

        # Start PTT Bus
        try:
            from hecos.core.audio import ptt_bus
            ptt_bus.start(state=get_state_manager())
            self.logger.info("[WebUI] PTT Bus started.")
        except Exception as e:
            self.logger.warning(f"[WebUI] PTT Bus could not start: {e}")

        # Start optional generic DDNS updater daemon (active only when ddns_enabled=True)
        try:
            from .remote_access import start_ddns_daemon_if_needed
            start_ddns_daemon_if_needed(self.config_manager, self.logger)
        except Exception as ddns_e:
            self.logger.debug(f"[WebUI] DDNS daemon skipped: {ddns_e}")

        if preload_tts:
            try:
                from hecos.core.audio.tts_manager import preload_active_engine
                preload_active_engine(delay=2.0)
            except Exception as _tts_e:
                self.logger.debug(f"[WebUI] TTS auto-startup skipped: {_tts_e}")

    def start(self) -> None:
        self.start_listener_early()
        self.finalize_flask_app(preload_tts=True)


def start_early_if_needed(config_manager, root_dir: str, port: int = 7070):
    """Open port 7070 immediately with the live Boot Splash before heavy plugin/route loading."""
    if not hasattr(sys, "_hecos_webui_lock"):
        sys._hecos_webui_lock = threading.Lock()

    with sys._hecos_webui_lock:
        b_log = logging.getLogger("HecosWebUI")
        srv = getattr(sys, "_hecos_webui_instance", None)
        alive = (srv is not None and srv._thread is not None and srv._thread.is_alive())
        if not alive:
            srv = HecosWebUIServer(config_manager, root_dir, port, logger=b_log)
            srv.start_listener_early()
            setattr(sys, "_hecos_webui_instance", srv)
        return srv


def start_if_needed(config_manager, root_dir: str, port: int = 7070, preload_tts: bool = True) -> None:
    """Singleton entry point — safe to call multiple times, even with two module instances."""
    if not hasattr(sys, "_hecos_webui_lock"):
        sys._hecos_webui_lock = threading.Lock()

    with sys._hecos_webui_lock:
        b_log = logging.getLogger("HecosWebUI")
        try:
            srv = getattr(sys, "_hecos_webui_instance", None)
            alive = (srv is not None and srv._thread is not None and srv._thread.is_alive())

            if not alive:
                b_log.info(f"[WebUI] Starting server on port {port}...")
                srv = HecosWebUIServer(config_manager, root_dir, port, logger=b_log)
                srv.start_listener_early()
                srv.finalize_flask_app(preload_tts=preload_tts)
                setattr(sys, "_hecos_webui_instance", srv)
            elif not srv.boot_gate.is_ready:
                srv.config_manager = config_manager or srv.config_manager
                srv.finalize_flask_app(preload_tts=preload_tts)
        except Exception as e:
            b_log.error(f"[WebUI] Startup error: {e}")


# ── Standalone (.bat launcher) ────────────────────────────────────────────────
if __name__ == "__main__":
    import sys
    from dotenv import load_dotenv
    load_dotenv()

    # Force UTF-8 output encoding on Windows (prevents UnicodeEncodeError with emojis/box-drawing)
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
            sys.stderr.reconfigure(encoding='utf-8', errors='replace')
        except AttributeError:
            pass
    
    # We are in hecos/plugins/web_ui/server.py -> need 3 levels up to reach root
    root = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    if root not in sys.path:
        sys.path.insert(0, root)
    os.chdir(root)

    from hecos.core.system import instance_lock
    from hecos.core.system.stdio_guard import ensure_safe_stdio_fds
    ensure_safe_stdio_fds(reconfigure_utf8=(sys.platform == "win32"))
    if not os.environ.get("HECOS_MONITORED_PROCESS"):
        if not instance_lock.acquire_lock("hecos_web"):
            print("\n[ERROR] Another instance of Hecos Web is already running.")
            sys.exit(1)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s"
    )
    from hecos.app.config import ConfigManager
    cfg = ConfigManager()
    sys.hecos_config_manager = cfg
    from hecos.core.i18n.translator import init_translator
    from hecos.core.logging import logger

    # Initialize basic logging (disable external windows for webui standalone)
    logger.init_logger(cfg.config, allow_external_windows=False)

    # Open port 7070 immediately with live Hecos Boot Splash so browser & Tray connect in parallel!
    _webui_port = int(cfg.config.get("plugins", {}).get("WEB_UI", {}).get("port", 7070) or 7070)
    _early_srv = start_early_if_needed(cfg, root, port=_webui_port)

    # Initialize translator with current config language
    _early_srv.boot_gate.set_phase("Loading localization & memory vault...", 20)
    init_translator(cfg.config.get("language", "en"))

    # Initialize memory vault (creates DB if not present)
    from hecos.memory.brain_interface import initialize_vault, maybe_clear_on_restart
    initialize_vault()
    maybe_clear_on_restart(cfg.config)

    # Initialize plugin registry (needed for plugin execution from WebUI process)
    _early_srv.boot_gate.set_phase("Scanning & loading Hecos modules...", 38)
    from hecos.core.system import module_loader
    module_loader.update_capability_registry(cfg.config)

    # Initialize MCP Bridge for Universal External Tools
    mcp_bridge = module_loader.get_plugin_module("MCP_BRIDGE", legacy=False)
    if mcp_bridge and hasattr(mcp_bridge, "on_load"):
        try:
            _early_srv.boot_gate.set_phase("Bootstrapping MCP Bridge...", 68)
            logger.info("[WebUI Standalone] Bootstrapping MCP Bridge...")
            mcp_bridge.on_load(cfg.config)
        except Exception as mcp_e:
            logger.error(f"[WebUI Standalone] MCP Bridge bootstrap error: {mcp_e}")

    # Initialize state manager with config_audio.json settings
    _early_srv.boot_gate.set_phase("Configuring audio & session state...", 76)
    from hecos.core.audio.audio_config import _load_audio_config
    from hecos.app.state_manager import StateManager
    acfg = _load_audio_config()

    sm = StateManager(
        initial_voice_status=acfg.get('voice_status', True),
        initial_listening_status=acfg.get('listening_status', True)
    )
    sm.push_to_talk    = acfg.get('push_to_talk', False)
    sm.ptt_hotkey      = acfg.get('ptt_hotkey', 'ctrl+shift')
    set_state_manager(sm)

    # Mount full Flask routes/extensions & promote live WebUI BEFORE background warmups!
    start_if_needed(cfg, root, port=_webui_port, preload_tts=False)

    # Pre-load configured TTS engines in background (Piper fallback + active engine if autostart enabled)
    try:
        from hecos.core.audio.tts_manager import preload_configured_engines
        preload_configured_engines(delay=2.0)
        logger.info("[WEB] Configured TTS engine pre-loading scheduled (2s delay).")
    except Exception as _pe:
        logger.debug(f"[WEB] TTS preload skipped: {_pe}")

    # Pre-download & pre-load local Whisper STT in background when whisper_local + autostart is active
    try:
        from hecos.core.audio.stt import preload_configured_stt
        preload_configured_stt(delay=3.0)
        logger.info("[WEB] Local Whisper STT bootstrap scheduled (3s delay).")
    except Exception as _se:
        logger.debug(f"[WEB] STT preload skipped: {_se}")

    # ── Ollama Lifecycle — Auto-start server & Model Warm-Up ──────────────────
    try:
        from hecos.core.llm.ollama_lifecycle import run_ollama_startup_sequence
        run_ollama_startup_sequence(cfg.config)
        logger.info("[WEB] Ollama startup sequence triggered.")
    except Exception as _oe:
        logger.warning(f"[WEB] Ollama startup sequence error: {_oe}")
    # ──────────────────────────────────────────────────────────────────────────

    # Start the listening thread (Whisper + PTT) in background after WebUI is already live
    from hecos.app.threads import AscoltoThread
    logger.info("[WEB] Starting standalone audio engine...")
    audio_th = AscoltoThread(sm)
    audio_th.start()

    def standalone_voice_poller():
        """Polls for detected voice commands in standalone mode and pushes them to WebUI clients."""
        while True:
            if sm and sm.detected_voice_command:
                cmd = sm.detected_voice_command
                sm.detected_voice_command = None
                
                # Check for duplication with recently processed chat message or voice command
                if hasattr(sm, 'is_recent_duplicate') and sm.is_recent_duplicate(cmd, window_seconds=6.0):
                    logger.info(f"[WEB] Suppressed duplicate standalone voice command (already handled): '{cmd}'")
                    continue

                logger.info(f"[WEB] Dispatched standalone voice command: '{cmd}'")
                if hasattr(sm, 'record_chat_message'):
                    sm.record_chat_message(cmd)
                sm.add_event("voice_detected", {"text": cmd, "standalone": True})
            import time
            time.sleep(0.2)

    import threading
    threading.Thread(target=standalone_voice_poller, daemon=True).start()

    def is_webui_already_open(root_dir):
        """Check if a WebUI tab is already active via heartbeat file."""
        import json, os, time, tempfile
        hb_file = os.path.join(tempfile.gettempdir(), "hecos_webui_heartbeat.json")
        if not os.path.exists(hb_file): 
            return False
        try:
            with open(hb_file, "r") as f:
                data = json.load(f)
                # If any page (chat or config) checked in last 30 seconds, assume open
                now = time.time()
                for ts in data.values():
                    if now - ts < 30: return True
        except: pass
        return False

    # Auto-open browser in standalone mode ONLY if not already open
    # [Removed] - Auto-open logic is now fully managed by tray_app.py or plugin wrappers 
    # to avoid race conditions and redundant browser tabs.

    # Register Windows console close handler so X button stops Ollama cleanly
    if sys.platform == "win32":
        try:
            import ctypes, ctypes.wintypes
            _HANDLER = ctypes.WINFUNCTYPE(ctypes.wintypes.BOOL, ctypes.wintypes.DWORD)
            @_HANDLER
            def _web_ctrl_handler(ctrl_type):
                if ctrl_type in (0, 1, 2, 5, 6):
                    try:
                        from hecos.core.audio.tts_manager import shutdown_all_tts
                        shutdown_all_tts()
                    except Exception:
                        pass
                    try:
                        from hecos.core.llm.ollama_lifecycle import OllamaLifecycleManager
                        OllamaLifecycleManager.get_instance().on_application_exit(cfg.config)
                    except Exception:
                        pass
                    try:
                        from hecos.modules.executor.process_registry import get_process_registry
                        get_process_registry().stop_all_runs(include_orphans=False)
                    except Exception:
                        pass
                return False
            ctypes.windll.kernel32.SetConsoleCtrlHandler(_web_ctrl_handler, True)
        except Exception:
            pass

    # Server already promoted above via start_if_needed()



    import time
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("Hecos WebUI server stopped.")
    finally:
        try:
            from hecos.core.llm.ollama_lifecycle import OllamaLifecycleManager
            OllamaLifecycleManager.get_instance().on_application_exit(cfg.config)
        except Exception:
            pass
        try:
            from hecos.core.audio.tts_manager import shutdown_all_tts
            shutdown_all_tts()
        except Exception:
            pass
        try:
            from hecos.core.audio import ptt_bus
            ptt_bus.stop()
        except:
            pass
        try:
            from hecos.modules.executor.process_registry import get_process_registry
            get_process_registry().stop_all_runs(include_orphans=False)
        except Exception:
            pass

