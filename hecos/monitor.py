"""
MODULE: Simplified Resuscitation Monitor - Hecos
DESCRIPTION: Monitors config.json for restarts. Supports both main app and standalone web mode.
"""

import subprocess
import time
import os
import sys
import json
import argparse
import signal
from datetime import datetime

# Global reference to child process for signal handling
_current_child_process = None

def _kill_child_tree(proc):
    """Recursively terminates a child process and all its descendants (e.g. Fish Speech server) on Windows."""
    if not proc or proc.poll() is not None:
        return
    # 1. Primary: silent, in-memory process tree kill via psutil (no console windows)
    try:
        import psutil
        p = psutil.Process(proc.pid)
        for child in p.children(recursive=True):
            try:
                child.kill()
            except Exception:
                pass
        p.kill()
        return
    except Exception:
        pass

    # 2. Fallback
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW
            )
        else:
            proc.terminate()
            proc.wait(timeout=3)
    except Exception:
        try:
            proc.kill()
        except: pass

def _signal_handler(sig, frame):
    """Handle termination signals (SIGTERM, SIGINT) and kill the entire child process tree."""
    monitor_log(f"Received signal {sig}. Terminating child process tree...")
    if _current_child_process and _current_child_process.poll() is None:
        _kill_child_tree(_current_child_process)
    sys.exit(0)

# Register signal handlers
signal.signal(signal.SIGTERM, _signal_handler)
signal.signal(signal.SIGINT, _signal_handler)
if hasattr(signal, "SIGBREAK"):
    signal.signal(signal.SIGBREAK, _signal_handler)

# Force UTF-8 output encoding on Windows (prevents UnicodeEncodeError with emojis/box-drawing)

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except AttributeError:
        pass

try:
    from hecos.core.logging.hub import get_hub
except ImportError:
    get_hub = None

# Bootstrap path: ensure project root is in sys.path
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from hecos.core.system import instance_lock
from hecos.core.system.stdio_guard import ensure_safe_stdio_fds
ensure_safe_stdio_fds(reconfigure_utf8=(sys.platform == "win32"))

# Path configuration
DEFAULT_MAIN_SCRIPT = os.path.join("hecos", "main.py")
CONFIG_FILE = os.path.join("hecos", "config", "data", "system.yaml")

# Logging configuration
LOGS_DIR = os.path.join("hecos", "logs")
os.makedirs(LOGS_DIR, exist_ok=True)
MONITOR_LOG = os.path.join(LOGS_DIR, "hecos_monitor.log")

def monitor_log(msg):
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    formatted = f"{ts} [MONITOR] {msg}"
    # Removed print(formatted) as the user requested to keep the console completely clean
    try:
        with open(MONITOR_LOG, "a", encoding="utf-8") as f:
            f.write(formatted + "\n")
        if get_hub:
            hub = get_hub()
            if hub:
                hub.broadcast("INFO", msg, "MONITOR")
    except: pass

# Replace print calls with monitor_log
def print_trace(msg): monitor_log(msg)

def get_translator():
    language = "en"
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                # Semplice parsing per trovare la riga "language: xx" in YAML senza lib esterne pesanti
                for line in f:
                    if line.startswith("language:"):
                        language = line.split(":")[1].strip().strip('"\'')
                        break
        except: pass
    
    translations = {
        "it": {
            "critical_missing": "CRITICAL: {file} not found.",
            "starting": "Starting Hecos ({script})...",
            "config_changed": "system.yaml change detected. Terminating...",
            "reset_complete": "Reset complete. Restarting in 2 seconds...",
            "error": "Error: {error}"
        },
        "en": {
            "critical_missing": "CRITICAL: {file} not found.",
            "starting": "Starting Hecos ({script})...",
            "config_changed": "system.yaml change detected. Terminating...",
            "reset_complete": "Reset complete. Restarting in 2 seconds...",
            "error": "Error: {error}"
        }
    }
    return lambda key, **kwargs: translations.get(language, translations["en"]).get(key, key).format(**kwargs)

t = get_translator()

def get_file_timestamp(path):
    if os.path.exists(path):
        return os.path.getmtime(path)
    return 0

_MONITOR_IGNORED_DIRS_ANYWHERE = frozenset({"venv", ".venv", "__pycache__", ".git", "node_modules"})
_MONITOR_IGNORED_DIRS_TOP_LEVEL = frozenset({"media", "tmp", "logs", "memory", "data"})


def get_max_py_mtime(folder):
    """Return the newest .py mtime under folder, excluding runtime/user-data folders."""
    base_norm = os.path.normcase(os.path.abspath(folder))
    max_t = 0
    for root, dirs, files in os.walk(folder):
        at_top = os.path.normcase(os.path.abspath(root)) == base_norm
        dirs[:] = [
            d for d in dirs
            if d not in _MONITOR_IGNORED_DIRS_ANYWHERE
            and not (at_top and d in _MONITOR_IGNORED_DIRS_TOP_LEVEL)
        ]
        for f in files:
            if f.endswith(".py"):
                t = get_file_timestamp(os.path.join(root, f))
                if t > max_t:
                    max_t = t
    return max_t


def start_and_monitor(script_to_run):
    # For module-style runs (like hecos.modules.web_ui.server), we don't check file existence directly if it contains dots
    is_module = ("." in script_to_run and not script_to_run.endswith(".py"))
    if not is_module:
        if not os.path.exists(script_to_run):
            print(t("critical_missing", file=script_to_run))
            return False

    last_config_time = get_file_timestamp(CONFIG_FILE)
    monitor_log(t("starting", script=script_to_run))
    
    # Process startup: handle both direct scripts and module-style runs
    # Inietta la root nel PYTHONPATH del sottoprocesso per garantire la risoluzione di 'hecos'
    env = os.environ.copy()
    env["PYTHONPATH"] = _ROOT + os.pathsep + env.get("PYTHONPATH", "")

    # Monitor .py files in hecos/ folder (excluding runtime virtualenvs)
    hecos_folder = os.path.join(_ROOT, "hecos")
    hpm_run_dir = os.path.join(hecos_folder, "data", "run")
    hpm_installing_flag = os.path.join(hpm_run_dir, ".hpm_installing")
    hpm_code_flag = os.path.join(hpm_run_dir, ".hpm_code_updated_by_app")

    # Clear any stale HPM install lock left behind by an unclean previous shutdown
    try:
        if os.path.exists(hpm_installing_flag):
            os.remove(hpm_installing_flag)
    except Exception:
        pass

    last_code_time = get_max_py_mtime(hecos_folder)
    
    # Process startup
    global _current_child_process
    env = os.environ.copy()
    env["HECOS_MONITORED_PROCESS"] = "1"
    env["PYTHONPATH"] = _ROOT + os.pathsep + env.get("PYTHONPATH", "")

    if "PYTHONIOENCODING" not in env:
        env["PYTHONIOENCODING"] = "utf-8"

    exe = sys.executable
    if sys.platform == "win32":
        pass
        # try:
        #     from hecos.core.system.process_naming import get_named_executable
        #     exe_name = "hecos_main" if "main.py" in script_to_run else "hecos_web"
        #     exe = get_named_executable(exe_name)
        # except Exception:
        #     pass

    if is_module:
        # Isolated portable Python ignores PYTHONPATH if a ._pth file exists.
        # We bypass this by manually injecting _ROOT into sys.path before execution.
        injection = f"import sys; sys.path.insert(0, r'{_ROOT}'); import runpy; runpy.run_module('{script_to_run}', run_name='__main__')"
        process = subprocess.Popen([exe, "-c", injection], env=env)
    else:
        process = subprocess.Popen([exe, script_to_run], env=env)
    
    _current_child_process = process

    start_time = time.time()
    try:
        iterations = 0
        while process.poll() is None:
            time.sleep(2)  # Increased sleep for stability
            iterations += 1
            
            # Grace period logic: skip checks for the first 10 seconds to allow app stabilization
            uptime = time.time() - start_time
            if uptime < 10:
                # Still in grace period, but keep updating base timestamps to match current state
                last_config_time = get_file_timestamp(CONFIG_FILE)
                last_code_time = get_max_py_mtime(hecos_folder)
                continue
            
            # 1. system.yaml check (every 2 seconds)
            current_config_time = get_file_timestamp(CONFIG_FILE)
            
            # Use a slightly more precise threshold check
            if current_config_time > (last_config_time + 0.1):
                flag_path = os.path.join(_ROOT, ".config_saved_by_app")
                flag_mtime = get_file_timestamp(flag_path)
                
                # Safely attribute the config change to the app if the flag was updated roughly at the same time
                if flag_mtime > 0 and abs(current_config_time - flag_mtime) < 5.0:
                    monitor_log(f"Config save by app acknowledged (ignoring restart). Timestamp diff: {current_config_time - last_config_time:.3f}s")
                    last_config_time = current_config_time
                    continue

                
                # Unsanctioned change detected
                monitor_log(f"system.yaml change detected! DIFF: {current_config_time - last_config_time:.3f}s (Old: {last_config_time}, New: {current_config_time}). Terminating...")
                _kill_child_tree(process)
                _current_child_process = None
                return True


            # 2. Code files check (.py) - Every 10 seconds (5 * 2s)
            if iterations % 5 == 0:
                installing_ts = get_file_timestamp(hpm_installing_flag)
                if installing_ts > 0 and (time.time() - installing_ts) < 300:
                    continue

                current_code_time = get_max_py_mtime(hecos_folder)
                if current_code_time > last_code_time + 2:
                    hpm_flag_mtime = get_file_timestamp(hpm_code_flag)
                    if hpm_flag_mtime > 0 and hpm_flag_mtime >= (last_code_time - 2.0) and current_code_time <= (hpm_flag_mtime + 2.0):
                        monitor_log("HPM package operation acknowledged (ignoring watchdog restart).")
                        last_code_time = max(current_code_time, hpm_flag_mtime)
                        continue
                    monitor_log(f"Code change detected in hecos/ folder. Restarting...")
                    _kill_child_tree(process)
                    _current_child_process = None
                    return True
                
        # Natural exit:
        if process.returncode == 42:
            time.sleep(1)  # Safety pause before new incarnation
            return "restart_requested"
        if process.returncode in (0, 15):
            monitor_log(f"Process exited cleanly with code: {process.returncode}")
            return "clean_exit"
        rc = process.returncode
        hex_code = f"0x{(rc & 0xFFFFFFFF):08X}" if isinstance(rc, int) else str(rc)
        uptime_s = time.time() - start_time
        monitor_log(f"Process crashed with exit code: {rc} ({hex_code}) after {uptime_s:.1f}s")
        return ("crash", uptime_s)
                    
    except Exception as e:
        print(t("error", error=e))
        process.kill()
    
    return "clean_exit"

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Hecos Watchdog Monitor")
    parser.add_argument("--script", default=DEFAULT_MAIN_SCRIPT, help="Script or module to monitor (e.g. main.py or modules.web_ui.server)")
    args = parser.parse_args()

    print(f"\n{'-'*55}")
    print(f" [MONITOR] Hecos Watchdog Active")
    monitor_log(f"Target: {args.script}")
    print(f"{'-'*55}\n")
    
    # Determine lock name based on script
    lock_name = "hecos_console" if "main.py" in args.script else "hecos_web"
    
    if not instance_lock.acquire_lock(lock_name):
        print(f"\n[MONITOR] ERROR: Another instance of Hecos ({lock_name}) is already running.")
        print(f"[MONITOR] Please close the existing instance before starting a new one.")
        sys.exit(1)
    
    _CRASH_WINDOW_SEC = 180.0
    _MAX_RAPID_CRASHES = 5
    _STABLE_UPTIME_SEC = 60.0
    _recent_crashes = []

    try:
        while True:
            try:
                outcome = start_and_monitor(args.script)
                if outcome in ("clean_exit", False):
                    print("\n[MONITOR] Hecos shut down normally. Exiting watchdog.")
                    break

                if isinstance(outcome, tuple) and outcome[0] == "crash":
                    uptime_s = float(outcome[1] or 0.0)
                    now_ts = time.time()
                    if uptime_s >= _STABLE_UPTIME_SEC:
                        _recent_crashes.clear()
                    else:
                        _recent_crashes = [ts for ts in _recent_crashes if (now_ts - ts) <= _CRASH_WINDOW_SEC]
                    _recent_crashes.append(now_ts)

                    if len(_recent_crashes) > _MAX_RAPID_CRASHES:
                        monitor_log(
                            f"Too many rapid crashes ({len(_recent_crashes)} in {_CRASH_WINDOW_SEC:.0f}s) — stopping watchdog to avoid crash loop."
                        )
                        print("\n[MONITOR] Too many rapid crashes. Exiting watchdog.")
                        break

                    backoff_s = min(10, 2 * len(_recent_crashes))
                    monitor_log(f"Auto-restarting Hecos in {backoff_s}s after unexpected crash (attempt {len(_recent_crashes)}/{_MAX_RAPID_CRASHES})...")
                    print(f"\n[MONITOR] Crash detected — auto-restarting Hecos in {backoff_s}s...")
                    time.sleep(backoff_s)
                    continue

                # Requested restart (code 42 or file/config watcher)
                print("\n[MONITOR] Restarting Hecos in progress...")
                time.sleep(1)
            except KeyboardInterrupt:
                print("\n[MONITOR] Watchdog terminated by user.")
                break
            except Exception as e:
                print(f"\n[MONITOR] unexpected error in watchdog loop: {e}")
                time.sleep(5)  # Long pause before retry if something crashed
    finally:
        # Final safety kill for the child process and its entire tree before exiting
        if _current_child_process and _current_child_process.poll() is None:
            _kill_child_tree(_current_child_process)
        try:
            from hecos.core.audio.tts.process_registry import reap_orphan_tts_processes
            reap_orphan_tts_processes(force_all=True)
        except Exception:
            pass
        try:
            from hecos.core.llm.ollama_lifecycle import OllamaLifecycleManager
            _cfg = {}
            try:
                from hecos.app.config import ConfigManager
                _cfg = ConfigManager().config or {}
            except Exception:
                pass
            OllamaLifecycleManager.get_instance().on_application_exit(_cfg)
        except Exception:
            pass
        instance_lock.release_lock(lock_name)
