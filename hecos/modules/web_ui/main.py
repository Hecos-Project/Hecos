"""
Plugin: WEB_UI
Serves the Hecos native chat interface and config panel on localhost:7070.
"""
import os
import sys
import logging
import threading
import webbrowser
import json
import time

try:
    from hecos.core.logging import logger
    from hecos.core.i18n import translator
    from app.config import ConfigManager
    _HAVE_CORE = True
except ImportError:
    _HAVE_CORE = False
    class _L:
        def info(self, *a, **k): print("[WEB_UI]", *a)
        def warning(self, *a, **k): print("[WEB_UI WARN]", *a)
        def debug(self, *a, **k): pass
        def error(self, *a, **k): print("[WEB_UI ERR]", *a)
    logger = _L()
    class _T:
        def t(self, k, **kw): return k
    translator = _T()

# Ensure the project root is importable
# Path: hecos/modules/web_ui/main.py -> 2 levels up to reach hecos root
_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
_PROJ_ROOT = os.path.dirname(_ROOT)
if _PROJ_ROOT not in sys.path:
    sys.path.insert(0, _PROJ_ROOT)

class WebUIPlugin:
    """
    Hecos-Home (Native Web UI Plugin).
    Starts the embedded Flask server that serves:
      - http://127.0.0.1:7070/home            → Hecos-Home (main window, /chat alias kept)
      - http://127.0.0.1:7070/control-room    → Control Room standalone (/room alias)
      - http://127.0.0.1:7070/hecos/config/ui → Config Panel (Central Hub)
    """

    def __init__(self):
        self.tag   = "WEB_UI"
        self.desc  = "Hecos-Home (Native Web Interface) — Main Window + Central Hub on localhost:7070"
        
        self.config_schema = {
            "port": {
                "type": "int",
                "default": 7070,
                "min": 1024,
                "max": 65535,
                "description": "HTTP port for the Web UI server"
            },
            "auto_open_browser": {
                "type": "bool",
                "default": False,
                "description": "Open the browser automatically on startup"
            }
        }

        self._cfg_mgr = None
        self._port = 7070
        self._auto_open = False
        self._server_started = False

    def _set_config_manager(self, cfg_mgr):
        """Injects the live ConfigManager from the main application."""
        self._cfg_mgr = cfg_mgr
        if cfg_mgr:
            self._port = cfg_mgr.config.get("plugins", {}).get("WEB_UI", {}).get("port", 7070)
            self._auto_open = cfg_mgr.config.get("plugins", {}).get("WEB_UI", {}).get("auto_open_browser", False)
            if os.environ.get("HECOS_HEADLESS") == "1":
                self._auto_open = False

    def _set_state_manager(self, sm):
        """Injects the live StateManager from the main application."""
        from .server import set_state_manager
        set_state_manager(sm)
        
        # Contacts (Migrated to plugins)
        pass
        
        # Input History (Migrated to server_flask.py)
        pass

    def _ensure_server(self):
        """Lazy starts the server only when the plugin is actually interacted with."""
        if not self._server_started and self._cfg_mgr is not None:
            try:
                from .server import start_if_needed
                start_if_needed(self._cfg_mgr, _PROJ_ROOT, port=self._port)
                
                scheme = self._get_scheme()
                url = f"{scheme}://127.0.0.1:{self._port}"
                logger.info(f"[WEB_UI] Server started → {url}/chat")
                self._server_started = True
                
                if self._auto_open:
                    if not self._is_ui_active():
                        threading.Timer(5.0, lambda: webbrowser.open(f"{url}/chat")).start()
                    else:
                        logger.info("[WEB_UI] Web interface already active. Skipping auto-open.")
            except Exception as e:
                logger.warning(f"[WEB_UI] Server startup error: {e}")

    def _get_scheme(self) -> str:
        """Dynamically gets the HTTP/HTTPS scheme based on current config."""
        if self._cfg_mgr and hasattr(self._cfg_mgr, 'config') and self._cfg_mgr.config:
            return "https" if self._cfg_mgr.config.get("plugins", {}).get("WEB_UI", {}).get("https_enabled", False) else "http"
        return "http"

    @property
    def _status(self) -> str:
        self._ensure_server()
        scheme = self._get_scheme()
        return f"Online → {scheme}://127.0.0.1:{self._port}/chat"

    def get_panel_url(self) -> str:
        """Returns the URL of the chat interface."""
        self._ensure_server()
        scheme = self._get_scheme()
        return f"{scheme}://127.0.0.1:{self._port}/chat"

    def open_browser(self, **kwargs) -> str:
        """Opens the Hecos web interface in the default browser if not already open."""
        self._ensure_server()
        scheme = self._get_scheme()
        url = f"{scheme}://127.0.0.1:{self._port}/chat"
        if self._is_ui_active():
            return "Web UI is already active in another tab."
        try:
            webbrowser.open(url)
            return f"Browser opened at {url}"
        except Exception as e:
            return f"Could not open browser: {e}"

    def _is_ui_active(self) -> bool:
        """Checks if there's a recent heartbeat from any UI page."""
        try:
            import tempfile
            h_file = os.path.join(tempfile.gettempdir(), "hecos_webui_heartbeat.json")
            if not os.path.exists(h_file):
                return False

            with open(h_file, "r", encoding="utf-8") as f:
                data = json.load(f)

            now = time.time()
            for page, last_time in data.items():
                if now - float(last_time) < 30:  # 30 seconds threshold
                    return True
            return False
        except Exception as exc:
            logger.debug(f"[WEB_UI] Heartbeat check skipped: {exc}")
            return False


# ── Public plugin instance ────────────────────────────────────────────────────
tools = WebUIPlugin()


def execute(comando: str) -> str:
    cmd = comando.lower().strip()
    if cmd in ("open", "apri", "browser"):
        return tools.open_browser()
    return tools.get_panel_url()


def info() -> dict:
    return {
        "tag":      "WEB_UI",
        "desc":     tools.desc,
        "comandi": {
            "open":   "Open web interface in default browser",
            "status": "Show interface URL"
        }
    }
