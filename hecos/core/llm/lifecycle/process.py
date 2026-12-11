"""
MODULE: hecos/core/llm/lifecycle/process.py
PURPOSE: Ollama process detection, orphan GPU runner reaping, health probes,
         executable lookup, and start/stop OS primitives.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.request
from typing import Callable, Optional

from hecos.core.logging import logger

OLLAMA_HEALTH_URL = "/api/tags"
DEFAULT_TIMEOUT = 5
RETRY_INTERVAL = 0.5
SERVER_READY_TRIES = 60


def normalize_ollama_base(ollama_url: str) -> str:
    """Return base URL using 127.0.0.1 instead of localhost to avoid IPv6 ::1 delays on Windows."""
    base = (ollama_url or "http://127.0.0.1:11434").rstrip("/")
    if "localhost" in base:
        return base.replace("localhost", "127.0.0.1")
    return base


def normalize_model_tags(model: str) -> tuple[str, str]:
    """Return (clean_name, explicit_tag_name) for matching against /api/ps entries."""
    m_clean = (model or "").replace("ollama/", "", 1).strip()
    m_latest = f"{m_clean}:latest" if m_clean and ":" not in m_clean else m_clean
    return m_clean, m_latest


def is_ollama_process(proc) -> bool:
    """
    Return True if a psutil.Process belongs to Ollama (server, GUI app, or GPU runner).
    Verifies 'ollama' in exe/cmdline for 'llama-server' so standalone llama.cpp is untouched.
    """
    try:
        pname = (proc.info.get("name") if hasattr(proc, "info") and proc.info else proc.name()) or ""
        pname_l = pname.lower()
        if pname_l in {"ollama.exe", "ollama_llama_server.exe", "ollama app.exe", "ollama"}:
            return True
        if pname_l in {"llama-server.exe", "llama-server"}:
            exe_l = ""
            cmd_l = ""
            try:
                exe_l = (proc.exe() or "").lower()
            except Exception:
                pass
            try:
                cmd_l = " ".join(proc.cmdline() or []).lower()
            except Exception:
                pass
            if "ollama" in exe_l or ".ollama" in cmd_l:
                return True
    except Exception:
        pass
    return False


def reap_orphan_ollama_runners() -> int:
    """
    Terminate orphaned Ollama GPU runner processes whose parent 'ollama.exe' no longer exists.
    Returns count of reaped processes.
    """
    reaped = 0
    try:
        import psutil
        for p in psutil.process_iter(["pid", "ppid", "name"]):
            try:
                pname_l = (p.info.get("name") or "").lower()
                if pname_l not in {"ollama_llama_server.exe", "llama-server.exe", "llama-server"}:
                    continue
                if not is_ollama_process(p):
                    continue
                ppid = p.info.get("ppid") or 0
                parent_alive = False
                if ppid > 0:
                    try:
                        parent = psutil.Process(ppid)
                        parent_name = (parent.name() or "").lower()
                        if parent.is_running() and "ollama" in parent_name:
                            parent_alive = True
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        parent_alive = False
                if not parent_alive:
                    logger.warning(
                        f"[OllamaLifecycle] Reaping orphaned Ollama GPU runner "
                        f"'{p.info.get('name')}' (PID {p.info['pid']}, dead PPID {ppid})..."
                    )
                    p.kill()
                    reaped += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
    except Exception as e:
        logger.debug(f"[OllamaLifecycle] reap_orphan_ollama_runners skipped: {e}")
    return reaped


def get_loaded_model_status(ollama_url: str, model: str, timeout: float = 2.0) -> Optional[dict]:
    """Check Ollama /api/ps to verify whether `model` is currently resident in memory."""
    if not model:
        return None
    try:
        base_4 = normalize_ollama_base(ollama_url)
        req = urllib.request.Request(f"{base_4}/api/ps", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        m_clean, m_with_latest = normalize_model_tags(model)
        for pm in data.get("models", []):
            pm_name = (pm.get("name") or pm.get("model") or "").strip()
            if pm_name in (m_clean, m_with_latest):
                return pm
    except Exception:
        pass
    return None


def is_ollama_running(ollama_url: str, timeout: float = DEFAULT_TIMEOUT) -> bool:
    """Return True if the Ollama API is reachable and responding."""
    try:
        base = normalize_ollama_base(ollama_url)
        req = urllib.request.Request(f"{base}{OLLAMA_HEALTH_URL}", method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def find_ollama_executable(preferred_path: Optional[str] = None) -> Optional[str]:
    """Locate the ollama binary or GUI app. Returns full path or None."""
    if preferred_path and preferred_path.strip():
        p = preferred_path.strip().strip('"').strip("'")
        if os.path.isfile(p):
            return p
        if os.path.isdir(p):
            for candidate in ("ollama app.exe", "ollama.exe"):
                sub = os.path.join(p, candidate)
                if os.path.isfile(sub):
                    logger.info(f"[OllamaLifecycle] Found Ollama in directory: {sub}")
                    return sub
            logger.warning(
                f"[OllamaLifecycle] ⚠️  binary_path '{p}' is a directory but contains no ollama.exe. "
                f"Please set the FULL PATH to the executable (e.g. C:\\Users\\...\\AppData\\Local\\Programs\\Ollama\\ollama.exe). "
                f"Falling back to auto-detection."
            )
        elif p:
            logger.warning(
                f"[OllamaLifecycle] ⚠️  binary_path '{p}' does not exist. "
                f"Falling back to auto-detection."
            )

    found = shutil.which("ollama")
    if found:
        return found

    local_app_data = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        os.path.join(local_app_data, "Programs", "Ollama", "ollama.exe"),
        os.path.join(local_app_data, "Programs", "Ollama", "ollama app.exe"),
        r"C:\Program Files\Ollama\ollama.exe",
        r"C:\Program Files\Ollama\ollama app.exe",
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            logger.info(f"[OllamaLifecycle] Auto-detected Ollama at: {c}")
            return c

    for c in ("/usr/local/bin/ollama", "/usr/bin/ollama", "/opt/homebrew/bin/ollama"):
        if os.path.isfile(c):
            return c
    return None


def start_server_process(exe: str, ollama_url: str, on_spawned: Optional[Callable[[subprocess.Popen], None]] = None) -> None:
    """Spawn Ollama (daemon or GUI app) and poll until `/api/tags` responds."""
    try:
        reap_orphan_ollama_runners()
        is_gui_app = "ollama app.exe" in exe.lower()
        cmd = [exe] if is_gui_app else [exe, "serve"]

        kwargs: dict = dict(
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
        if os.name == "nt":
            CREATE_NEW_PROCESS_GROUP = 0x00000200
            CREATE_NO_WINDOW = 0x08000000
            kwargs["creationflags"] = (
                CREATE_NEW_PROCESS_GROUP if is_gui_app else (CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW)
            )
        else:
            kwargs["close_fds"] = True

        proc = subprocess.Popen(cmd, **kwargs)
        if on_spawned:
            on_spawned(proc)
        logger.info(f"[OllamaLifecycle] 'ollama serve' spawned (PID {proc.pid}).")

        for attempt in range(SERVER_READY_TRIES):
            time.sleep(RETRY_INTERVAL)
            if is_ollama_running(ollama_url, timeout=2):
                logger.info(f"[OllamaLifecycle] ✅ Ollama server ready after {(attempt + 1) * RETRY_INTERVAL:.1f}s.")
                return
        logger.warning("[OllamaLifecycle] Ollama did not become ready within expected time.")
    except Exception as e:
        logger.error(f"[OllamaLifecycle] Failed to auto-start Ollama: {e}")


def stop_server_processes(server_proc: Optional[subprocess.Popen]) -> None:
    """Terminate all Ollama server/runner processes cleanly across psutil and OS fallbacks."""
    try:
        killed_psutil = 0
        try:
            import psutil
            procs_to_wait = []
            for p in psutil.process_iter(["pid", "name"]):
                try:
                    if is_ollama_process(p):
                        p.kill()
                        procs_to_wait.append(p)
                        killed_psutil += 1
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            if procs_to_wait:
                psutil.wait_procs(procs_to_wait, timeout=3)
            if killed_psutil > 0:
                logger.info(f"[OllamaLifecycle] ✅ Terminated {killed_psutil} Ollama process(es) silently via psutil.")
        except ImportError:
            pass

        if os.name == "nt":
            creationflags = subprocess.CREATE_NO_WINDOW
            for exe_name in ("ollama.exe", "ollama_llama_server.exe", "ollama app.exe"):
                try:
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/IM", exe_name],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=5,
                        creationflags=creationflags,
                    )
                except Exception:
                    pass
            logger.info("[OllamaLifecycle] ✅ Ollama cleanup confirmed.")
        else:
            if server_proc and server_proc.poll() is None:
                server_proc.terminate()
                try:
                    server_proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server_proc.kill()
                logger.info("[OllamaLifecycle] ✅ Ollama process terminated (POSIX).")
            else:
                logger.info("[OllamaLifecycle] Ollama process already gone or was not started by us.")
    except Exception as e:
        logger.warning(f"[OllamaLifecycle] stop_server error (non-fatal): {e}")
