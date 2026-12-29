import logging
import os
import sys
import subprocess
from datetime import datetime
from hecos.core.constants import LOGS_DIR
from .hub import get_hub
from .rotation import (
    DEFAULT_LOG_RETENTION,
    DEFAULT_MAX_FILE_MB,
    DatedRotatingFileHandler,
    normalize_retention,
    prune_rotated_logs,
)

# Set verbose levels for internal libraries - default WARNING/ERROR to avoid chat pollution
logging.getLogger("requests").setLevel(logging.WARNING)
logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
logging.getLogger("transformers").setLevel(logging.ERROR)
logging.getLogger("sentence_transformers").setLevel(logging.WARNING)
# Suppress PIL/Pillow internal debug logs (PNG chunk spam: IHDR, IDAT, STREAM, orNT…)
logging.getLogger("PIL").setLevel(logging.WARNING)
logging.getLogger("PIL.PngImagePlugin").setLevel(logging.WARNING)
logging.getLogger("PIL.Image").setLevel(logging.WARNING)
_LITELLM_LOGGER_NAMES = ("LiteLLM", "LiteLLM Router", "LiteLLM Proxy")
litellm_log = logging.getLogger("LiteLLM")
litellm_log.setLevel(logging.WARNING)  # Default OFF; init_logger controls this
litellm_log.propagate = False  # Never leak to root logger
_debug_llm_enabled = False


# Use centralized logs directory
if not os.path.exists(LOGS_DIR):
    os.makedirs(LOGS_DIR)

# Fixed filenames for the active session (easier to find than dated ones)
info_filename = os.path.join(LOGS_DIR, "hecos_main.log")
debug_filename = os.path.join(LOGS_DIR, "hecos_debug.log")
backup_filename = os.path.join(LOGS_DIR, "hecos_backup.log")

# Global logger for Hecos (points to root for multi-library consistency)
logger = logging.getLogger() 
logger.setLevel(logging.DEBUG)

# File formatters
file_formatter = logging.Formatter('%(asctime)s [%(levelname)s] %(message)s')


_log_retention = DEFAULT_LOG_RETENTION
_log_max_file_mb = DEFAULT_MAX_FILE_MB


def get_log_rotation_policy():
    """Return active `(max_bytes, retention)` used by rotated log files."""
    return (_log_max_file_mb * 1024 * 1024, _log_retention)


# Handler for INFO/WARN/ERROR/DEBUG file (dated rollover, Windows-safe)
info_file_handler = DatedRotatingFileHandler(
    info_filename,
    max_bytes=_log_max_file_mb * 1024 * 1024,
    retention=_log_retention,
    encoding='utf-8',
)
info_file_handler.setLevel(logging.DEBUG)
info_file_handler.setFormatter(file_formatter)

# Handler for DEBUG-ONLY file
class LevelFilter(logging.Filter):
    def __init__(self, level):
        self.level = level
    def filter(self, record):
        return record.levelno == self.level

debug_file_handler = DatedRotatingFileHandler(
    debug_filename,
    max_bytes=_log_max_file_mb * 1024 * 1024,
    retention=_log_retention,
    encoding='utf-8',
)
debug_file_handler.setLevel(logging.DEBUG)
debug_file_handler.addFilter(LevelFilter(logging.DEBUG))
debug_file_handler.setFormatter(file_formatter)

# Handler for BACKUP-ONLY file
class BackupFilter(logging.Filter):
    def filter(self, record):
        try:
            return "[BACKUP]" in record.getMessage()
        except Exception:
            return False

backup_file_handler = DatedRotatingFileHandler(
    backup_filename,
    max_bytes=5 * 1024 * 1024,
    retention=_log_retention,
    encoding='utf-8',
)
backup_file_handler.setLevel(logging.DEBUG)
backup_file_handler.addFilter(BackupFilter())
backup_file_handler.setFormatter(file_formatter)

# Console Handler (the one that shows in the chat)
class ColorFormatter(logging.Formatter):
    COLORS = {
        logging.DEBUG: '\033[96m',    # Cyan
        logging.INFO: '\033[97m',     # White
        logging.WARNING: '\033[93m',  # Yellow
        logging.ERROR: '\033[91m',    # Red
        logging.CRITICAL: '\033[95m'  # Magenta
    }
    RESET = '\033[0m'

    def format(self, record):
        color = self.COLORS.get(record.levelno, self.RESET)
        message = super().format(record)
        return f"{color}{message}{self.RESET}"

class SafeStreamHandler(logging.StreamHandler):
    """StreamHandler resilient to Windows console charmap encoding errors."""
    def emit(self, record):
        try:
            super().emit(record)
        except UnicodeEncodeError:
            try:
                msg = self.format(record)
                enc = getattr(self.stream, 'encoding', 'utf-8') or 'utf-8'
                safe_msg = msg.encode(enc, errors='replace').decode(enc)
                self.stream.write(safe_msg + self.terminator)
                self.flush()
            except Exception:
                self.handleError(record)

console_handler = SafeStreamHandler()
console_handler.setLevel(logging.INFO)
console_formatter = ColorFormatter('%(asctime)s [%(levelname)s] %(message)s')
console_handler.setFormatter(console_formatter)

# Filter for Console output based on preference
class RejectAllFilter(logging.Filter):
    """Filter that rejects all records. Used to silence console output when external windows are active."""
    def filter(self, record):
        return False

class ConsoleTypeFilter(logging.Filter):
    """Filter for Console output types (info, debug, both)."""
    def __init__(self, message_types):
        super().__init__()
        self.message_types = message_types

    def filter(self, record):
        if self.message_types == 'info':
            return record.levelno >= logging.INFO
        elif self.message_types == 'debug':
            return record.levelno == logging.DEBUG
        else: # 'both'
            return True

# Scrolling TUI Handler (for hecos.ui.interface)
class ScrollingTUIHandler(logging.Handler):
    """Log handler that uses Hecos's TUI scrolling region to avoid prompt clobbering."""
    def emit(self, record):
        try:
            msg = self.format(record)
            # Try to import interface inline to avoid circular dependencies
            from hecos.ui import interface
            if hasattr(interface, 'print_scrolling'):
                interface.print_scrolling(msg)
            else:
                sys.stdout.write(msg + "\n")
                sys.stdout.flush()
        except:
            pass

scrolling_tui_handler = ScrollingTUIHandler()
scrolling_tui_handler.setLevel(logging.INFO)
scrolling_tui_handler.setFormatter(console_formatter)

# Hub Handler (for real-time WebUI stream)
class HubHandler(logging.Handler):
    def emit(self, record):
        try:
            msg = self.format(record)
            # Try to identify module if in format [MODULE] msg
            module = "SYSTEM"
            if msg.startswith("[") and "]" in msg:
                module = msg[1:msg.find("]")]
                msg = msg[msg.find("]")+1:].strip()
            get_hub().broadcast(record.levelname, msg, module)
        except:
            pass

hub_handler = HubHandler()
hub_handler.setLevel(logging.DEBUG)
# We use a simple formatter for the hub to avoid double-timestamps if possible
hub_handler.setFormatter(logging.Formatter('%(message)s'))
# Initial setup: just files for now, until init_logger is called
if not logger.hasHandlers():
    logger.addHandler(info_file_handler)
    logger.addHandler(debug_file_handler)
    logger.addHandler(backup_file_handler)
    # Check if we should use TUI scrolling or standard console
    # If running as a basic script, console_handler is fine.
    # But for the main app, init_logger will refine this.
    logger.addHandler(console_handler)

if not litellm_log.hasHandlers():
    litellm_log.addHandler(debug_file_handler)

_console_window_started = False


def sync_litellm_loggers(debug_llm=None):
    """
    Purges any stderr StreamHandlers attached by LiteLLM (`LiteLLM`, `LiteLLM Router`,
    `LiteLLM Proxy`) and routes LiteLLM logs strictly to `debug_file_handler` + `hub_handler`.
    """
    global _debug_llm_enabled
    if debug_llm is not None:
        _debug_llm_enabled = bool(debug_llm)
    else:
        cfg_mgr = getattr(sys, "hecos_config_manager", None)
        if cfg_mgr and isinstance(getattr(cfg_mgr, "config", None), dict):
            _debug_llm_enabled = bool(cfg_mgr.config.get("llm", {}).get("debug_llm", False))

    # CRITICAL: Never set LITELLM_LOG="DEBUG" in os.environ, otherwise lazy `import litellm`
    # spawns a LevelRoutingStreamHandler writing raw DEBUG lines to stderr during import!
    os.environ["LITELLM_LOG"] = "WARNING"

    for name in _LITELLM_LOGGER_NAMES:
        lg = logging.getLogger(name)
        lg.propagate = False
        for h in lg.handlers[:]:
            lg.removeHandler(h)
        if _debug_llm_enabled:
            lg.setLevel(logging.DEBUG)
            lg.addHandler(debug_file_handler)
            lg.addHandler(hub_handler)
        else:
            lg.setLevel(logging.WARNING)


def init_logger(config, allow_external_windows=True):
    """
    Initializes logging settings read from config.json.
    CLEANS ALL HANDLERS first to ensure strict isolation.
    """
    global _console_window_started, _log_retention, _log_max_file_mb

    logging_config = config.get('logging', {})
    destination = logging_config.get('destination', 'chat')
    message_types = logging_config.get('message_types', 'both')
    _log_retention = normalize_retention(logging_config.get('retention', DEFAULT_LOG_RETENTION))
    try:
        _log_max_file_mb = max(1, min(200, int(logging_config.get('max_file_mb', DEFAULT_MAX_FILE_MB) or DEFAULT_MAX_FILE_MB)))
    except Exception:
        _log_max_file_mb = DEFAULT_MAX_FILE_MB
    max_bytes = _log_max_file_mb * 1024 * 1024
    info_file_handler.set_policy(max_bytes=max_bytes, retention=_log_retention)
    debug_file_handler.set_policy(max_bytes=max_bytes, retention=_log_retention)
    backup_file_handler.set_policy(max_bytes=min(max_bytes, 5 * 1024 * 1024), retention=_log_retention)
    try:
        prune_rotated_logs(LOGS_DIR, retention=_log_retention)
    except Exception:
        pass
    
    # Toggle LiteLLM library debug verbosity dynamically based on config
    llm_cfg = config.get('llm', {})
    debug_llm = llm_cfg.get('debug_llm', False)
    
    # Also silence httpcore/httpx/requests/hf/transformers at WARNING/ERROR always
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("huggingface_hub").setLevel(logging.ERROR)
    logging.getLogger("transformers").setLevel(logging.ERROR)
    logging.getLogger("sentence_transformers").setLevel(logging.WARNING)

    sync_litellm_loggers(debug_llm=debug_llm)
        
    # PULIZIA TOTALE: rimuove ogni handler precedente (anche dalle librerie esterne)
    for h in logger.handlers[:]:
        logger.removeHandler(h)
    
    # RI-AGGIUNTA FILE HANDLERS (Sempre attivi)
    logger.addHandler(info_file_handler)
    logger.addHandler(debug_file_handler)
    logger.addHandler(backup_file_handler)
    logger.addHandler(hub_handler)

    # Remove all existing filters from console_handler before re-adding
    for f in console_handler.filters[:]:
        console_handler.removeFilter(f)

    # Re-add filters based on current config
    console_handler.addFilter(ConsoleTypeFilter(message_types))
    
    destination_lower = destination.lower().strip()
    
    if (destination_lower == 'console' or destination_lower == 'file_only'):
        console_handler.addFilter(RejectAllFilter())
        
    if destination_lower == 'console':
        # Skip external windows if requested
        if not allow_external_windows:
            logger.addHandler(console_handler) # fallback to terminal if external windows restricted
            return
            
        # NON aggiungiamo console_handler qui -> i log restano solo su file
        # che vengono poi letti dalle finestre PowerShell esterne
        
        # Chiudiamo le finestre orfane (per sicurezza)
        close_activity_log()
        close_debug_log()
            
        if message_types == 'info' or message_types == 'both':
            ps_script_info = (
                "$host.ui.RawUI.WindowTitle = 'Hecos - Activity Log'; "
                "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
                "Write-Host '=== ACTIVITY LOG CONSOLE ACTIVE ===' -ForegroundColor White; "
                f"Get-Content -Encoding utf8 -Path '{info_filename}' -Wait -Tail 20 | ForEach-Object {{ "
                "if ($_ -match '\\[ERROR\\]') { Write-Host $_ -ForegroundColor Red } "
                "elseif ($_ -match '\\[WARNING\\]') { Write-Host $_ -ForegroundColor Yellow } "
                "else { Write-Host $_ -ForegroundColor White } "
                "}"
            )
            # Usa /min per aprire la finestra minimizzata e non rubare il focus
            subprocess.Popen(f'start /min "" powershell -NoExit -Command "{ps_script_info}"', shell=True)
            
        if message_types == 'debug' or message_types == 'both':
            # Finestra Technical Debug
            open_debug_log()
            
        _console_window_started = True
        
    elif destination_lower == 'file_only':
        # Già fatto sopra (solo file handlers aggiunti)
        close_activity_log()
        close_debug_log()
        
    else:
        # Destinazione standard: CHAT (nel terminale principale)
        close_activity_log()
        close_debug_log()
        # [MODIFIED] The user requested NO background logs in the console chat
        # to preserve the prompt completely. All monitoring is written to files.
        # We NO LONGER add any console handler here.
        pass

def open_debug_log():
    """Opens a dedicated console for DEBUG logs (e.g., LiteLLM)."""
    close_debug_log()
    
    today = datetime.now().strftime("%Y-%m-%d")
    # For the dedicate window, we still track the main debug file
    debug_filename = os.path.join(LOGS_DIR, "hecos_debug.log")
    
    if not os.path.exists(debug_filename):
        with open(debug_filename, "a", encoding='utf-8') as f:
            f.write(f"{datetime.now()} [DEBUG] [SYSTEM] Debug Console Initialized.\n")

    ps_script_debug = (
        "$host.ui.RawUI.WindowTitle = 'Hecos - Technical Debug (LiteLLM)'; "
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
        "Write-Host '=== TECHNICAL DEBUG CONSOLE ACTIVE ===' -ForegroundColor Cyan; "
        f"Get-Content -Encoding utf8 -Path '{debug_filename}' -Wait -Tail 20 | ForEach-Object {{ "
        "if ($_ -match '\\[DEBUG\\]') { Write-Host $_ -ForegroundColor Cyan } "
        "else { Write-Host $_ -ForegroundColor Gray } "
        "}"
    )
    
    try:
        # Usa /min per aprire la finestra minimizzata e non rubare il focus
        subprocess.Popen(f'start /min "" powershell -NoExit -Command "{ps_script_debug}"', shell=True)
        return True
    except:
        return False

def close_debug_log():
    """Closes technical debug window via title search."""
    try:
        kwargs = {"shell": True, "capture_output": True}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        subprocess.run('taskkill /FI "WINDOWTITLE eq Hecos - Technical Debug (LiteLLM)*" /F', **kwargs)
    except:
        pass

def close_activity_log():
    """Closes activity log window via title search."""
    try:
        kwargs = {"shell": True, "capture_output": True}
        if sys.platform == "win32":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        # Match both old and new titles for safety during transition
        subprocess.run('taskkill /FI "WINDOWTITLE eq Hecos - Activity Log*" /F', **kwargs)
        subprocess.run('taskkill /FI "WINDOWTITLE eq Hecos - Log Attivit\u00e0*" /F', **kwargs)
    except:
        pass

def close_all_consoles():
    """Closes all external windows."""
    close_activity_log()
    close_debug_log()

def info(module, message=None, **kwargs):
    """Logs a standard info event."""
    if message is None:
        logger.info(module, **kwargs)
    else:
        logger.info(f"[{module}] {message}", **kwargs)

def error(module, message=None, **kwargs):
    """Logs a critical error."""
    if message is None:
        logger.error(module, **kwargs)
    else:
        logger.error(f"[{module}] {message}", **kwargs)

def debug(module, message=None, **kwargs):
    """Logs a debug message."""
    if message is None:
        logger.debug(module, **kwargs)
    else:
        logger.debug(f"[{module}] {message}", **kwargs)
    
def warning(module, message=None, **kwargs):
    """Logs a warning."""
    if message is None:
        logger.warning(module, **kwargs)
    else:
        logger.warning(f"[{module}] {message}", **kwargs)

def debug_ai(user_text, ai_response, tag_detected=None):
    """Logs full conversation flow and plugin activation."""
    info_tag = f" | TAG DETECTED: {tag_detected}" if tag_detected else ""
    logger.info(f"USER: {user_text} | AI: {ai_response}{info_tag}")

def read_logs(n=10, errors_only=False, debug_only=False):
    """Returns the last N lines of the specified log file (memory-safe tail read)."""
    try:
        target_file = os.path.join(LOGS_DIR, "hecos_main.log")
        if debug_only:
            target_file = os.path.join(LOGS_DIR, "hecos_debug.log")
            
        if not os.path.exists(target_file):
            return f"No logs found in {target_file} for today."

        # Read at most the last 256 KB so legacy oversized logs never stall RAM
        max_bytes = 256 * 1024
        with open(target_file, 'rb') as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            offset = max(0, size - max_bytes)
            f.seek(offset, os.SEEK_SET)
            raw = f.read()

        text = raw.decode('utf-8', errors='replace')
        lines = text.splitlines(keepends=True)
        if offset > 0 and lines:
            # Drop potentially partial first line from mid-file seek
            lines = lines[1:]
        if errors_only:
            lines = [r for r in lines if "[ERROR]" in r]

        last_lines = lines[-n:]
        return "".join(last_lines) if last_lines else "Log registry is empty."
    except Exception as e:
        return f"Error reading log file: {e}"
