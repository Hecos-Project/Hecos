"""
Hecos Setup - Unified Installer Orchestrator (100% Python stdlib)
Manages end-to-end installation of:
  - Hecos Core + Hecos Tray (Full System)
  - Hecos Core only
  - Hecos Tray only

Works both when launched from inside an existing Hecos folder AND when launched
standalone on a completely empty PC via INSTALL_HECOS_WINDOWS.bat / INSTALL_HECOS_LINUX.sh.
Streams structured progress and live logs to the Web App-Mode Wizard via SSE.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from .install_registry import (
    default_core_dir,
    default_tray_dir,
    is_valid_core_dir,
    is_valid_tray_dir,
    update_registry,
    validate_install_path,
)
from .unified_env import (
    CORE_PRESERVE_TOP,
    CORE_REPO,
    PBS_BASE_URL,
    PBS_RELEASE,
    PBS_VERSION,
    TRAY_PRESERVE_TOP,
    TRAY_REPO,
    TRAY_SAFE_DEPS,
    _get_pbs_triple,
    _write_tray_core_path,
    create_desktop_shortcut,
    detect_environment_status,
    get_free_disk_gb,
    launch_hecos_now,
    pick_folder_dialog,
)
from .unified_fetch import (
    _merge_extracted_tree,
    _stream_download,
    download_repo_into,
    ensure_pbs_archive,
    extract_pbs_into,
    fetch_github_zipball,
)

__all__ = [
    "CORE_PRESERVE_TOP",
    "CORE_REPO",
    "InstallJob",
    "PBS_BASE_URL",
    "PBS_RELEASE",
    "PBS_VERSION",
    "TRAY_PRESERVE_TOP",
    "TRAY_REPO",
    "TRAY_SAFE_DEPS",
    "_get_pbs_triple",
    "_merge_extracted_tree",
    "_stream_download",
    "_write_tray_core_path",
    "create_desktop_shortcut",
    "detect_environment_status",
    "fetch_github_zipball",
    "get_free_disk_gb",
    "launch_hecos_now",
    "pick_folder_dialog",
]


class InstallJob:
    """Thread-safe background installation job with replayable SSE event stream."""

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.events: List[Dict[str, Any]] = []
        self._cond = threading.Condition()
        self.finished = False
        self.result: Dict[str, Any] = {}
        self._thread: Optional[threading.Thread] = None

    def emit(self, event_type: str, **payload: Any) -> None:
        ev = {"type": event_type, "ts": time.time(), **payload}
        with self._cond:
            self.events.append(ev)
            self._cond.notify_all()

    def log(self, message: str, level: str = "info") -> None:
        self.emit("log", message=message, level=level)

    def progress(self, percent: int, phase: str, detail: str = "") -> None:
        self.emit("progress", percent=max(0, min(100, int(percent))), phase=phase, detail=detail)

    def step_state(self, step_id: str, status: str, detail: str = "") -> None:
        self.emit("step", id=step_id, status=status, detail=detail)

    def stream_events(self, start_index: int = 0):
        idx = start_index
        while True:
            with self._cond:
                while idx >= len(self.events) and not self.finished:
                    self._cond.wait(timeout=1.0)
                    if idx >= len(self.events) and not self.finished:
                        yield {"type": "ping"}
                batch = self.events[idx:]
                idx = len(self.events)
                is_done = self.finished
            for ev in batch:
                yield ev
            if is_done and idx >= len(self.events):
                break

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    # ── Subprocess & fetch delegations ───────────────────────────────────────

    def _run_cmd_stream(
        self,
        cmd: List[str],
        cwd: Optional[str] = None,
        env: Optional[Dict[str, str]] = None,
    ) -> int:
        run_env = os.environ.copy()
        run_env["PYTHONUNBUFFERED"] = "1"
        run_env["PYTHONIOENCODING"] = "utf-8"
        if env:
            run_env.update(env)
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=run_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=creationflags,
        )
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.rstrip()
            if line:
                lvl = "info"
                low = line.lower()
                if "[fail]" in low or "error:" in low or "traceback" in low:
                    lvl = "error"
                elif "[warn]" in low or "warning:" in low:
                    lvl = "warn"
                elif "[ ok ]" in low or "successfully installed" in low:
                    lvl = "ok"
                self.log(line, lvl)
        return proc.wait()

    def _ensure_pbs_archive(self, tmp_root: str) -> Optional[str]:
        return ensure_pbs_archive(self.log, tmp_root)

    def _extract_pbs_into(self, archive_path: str, target_py_dir: str) -> Optional[str]:
        return extract_pbs_into(self.log, archive_path, target_py_dir)

    def _download_repo_into(
        self,
        owner: str,
        repo: str,
        target_dir: str,
        preserve_top: set[str],
        preserve_subpaths: Optional[List[str]] = None,
    ) -> bool:
        return download_repo_into(self.log, owner, repo, target_dir, preserve_top, preserve_subpaths)

    # ── Installation phases ──────────────────────────────────────────────────

    def _validate_target_paths(
        self, want_core: bool, want_tray: bool, core_dir: str, tray_dir: str
    ) -> None:
        self.progress(5, "Validating paths", "Checking destination folders...")
        self.step_state("paths", "active")
        if want_core:
            ok, errs, warns = validate_install_path(core_dir)
            if not ok:
                raise RuntimeError(f"Unsafe Core path ({core_dir}): {'; '.join(errs)}")
            for w in warns:
                self.log(f"[WARN] Core path: {w}", "warn")
        if want_tray:
            ok, errs, warns = validate_install_path(tray_dir)
            if not ok:
                raise RuntimeError(f"Unsafe Tray path ({tray_dir}): {'; '.join(errs)}")
            for w in warns:
                self.log(f"[WARN] Tray path: {w}", "warn")
        self.step_state("paths", "ok", "Paths validated")

    def _download_components(
        self,
        want_core: bool,
        want_tray: bool,
        core_dir: str,
        tray_dir: str,
        redownload: bool,
        errors: List[str],
        warnings: List[str],
    ) -> Tuple[bool, bool]:
        self.progress(12, "Downloading components", "Checking Core & Tray files...")
        self.step_state("download", "active")

        core_files_ok = False
        if want_core:
            if is_valid_core_dir(core_dir) and not redownload:
                self.log(f"[ OK ] Hecos Core already present at {core_dir} (keeping local files).", "ok")
                core_files_ok = True
            else:
                core_files_ok = self._download_repo_into(
                    CORE_REPO[0],
                    CORE_REPO[1],
                    core_dir,
                    preserve_top=CORE_PRESERVE_TOP,
                    preserve_subpaths=["hecos/config/data", "hecos/data"],
                )
                if not core_files_ok:
                    errors.append("Failed to download Hecos Core from GitHub.")

        tray_files_ok = False
        if want_tray:
            if is_valid_tray_dir(tray_dir) and not redownload:
                self.log(f"[ OK ] Hecos Tray already present at {tray_dir} (keeping local files).", "ok")
                tray_files_ok = True
            else:
                tray_files_ok = self._download_repo_into(
                    TRAY_REPO[0],
                    TRAY_REPO[1],
                    tray_dir,
                    preserve_top=TRAY_PRESERVE_TOP,
                    preserve_subpaths=["tray/tray_settings.toml", "tray/update_sources.toml"],
                )
                if not tray_files_ok:
                    warnings.append("Failed to download Hecos Tray from GitHub.")

        self.step_state(
            "download",
            "fail" if (want_core and not core_files_ok) else ("warn" if (want_tray and not tray_files_ok) else "ok"),
        )
        return core_files_ok, tray_files_ok

    def _provision_python_runtimes(
        self,
        want_core: bool,
        want_tray: bool,
        core_files_ok: bool,
        tray_files_ok: bool,
        core_dir: str,
        tray_dir: str,
        shared_tmp: str,
        errors: List[str],
        warnings: List[str],
    ) -> Tuple[Optional[str], Optional[str]]:
        self.progress(30, "Python runtime", "Preparing isolated Python environments...")
        self.step_state("python", "active")

        pbs_archive: Optional[str] = None
        core_py: Optional[str] = None
        tray_py: Optional[str] = None

        if want_core and core_files_ok:
            cand_py = os.path.join(
                core_dir, "python_env", "python.exe" if os.name == "nt" else os.path.join("bin", "python3")
            )
            cand_venv = os.path.join(
                core_dir,
                "venv",
                "Scripts" if os.name == "nt" else "bin",
                "python.exe" if os.name == "nt" else "python3",
            )
            if os.path.isfile(cand_py):
                core_py = cand_py
                self.log(f"[ OK ] Core Python found: {core_py}", "ok")
            elif os.path.isfile(cand_venv):
                core_py = cand_venv
                self.log(f"[ OK ] Core venv Python found: {core_py}", "ok")
            else:
                pbs_archive = self._ensure_pbs_archive(shared_tmp)
                if pbs_archive:
                    core_py = self._extract_pbs_into(pbs_archive, os.path.join(core_dir, "python_env"))
                if not core_py:
                    errors.append("Failed to provision Core Python environment.")

        if want_tray and tray_files_ok:
            cand_tray_py = os.path.join(
                tray_dir, "python_env", "python.exe" if os.name == "nt" else os.path.join("bin", "python3")
            )
            if os.path.isfile(cand_tray_py):
                chk = subprocess.run([cand_tray_py, "-c", "import tkinter"], capture_output=True)
                if chk.returncode == 0:
                    tray_py = cand_tray_py
                    self.log(f"[ OK ] Tray Python (with tkinter) found: {tray_py}", "ok")
            if not tray_py:
                if not pbs_archive:
                    pbs_archive = self._ensure_pbs_archive(shared_tmp)
                if pbs_archive:
                    tray_py = self._extract_pbs_into(pbs_archive, os.path.join(tray_dir, "python_env"))
                if not tray_py:
                    chk = subprocess.run([sys.executable, "-c", "import tkinter"], capture_output=True)
                    if chk.returncode == 0:
                        tray_py = sys.executable
                        self.log(f"[WARN] Using current Python for Tray: {tray_py}", "warn")
                    else:
                        warnings.append("Could not provision a Python runtime with tkinter for Tray.")

        self.step_state(
            "python",
            "fail" if (want_core and not core_py) else ("warn" if (want_tray and not tray_py) else "ok"),
        )
        return core_py, tray_py

    def _setup_core(
        self,
        core_dir: str,
        core_py: Optional[str],
        core_files_ok: bool,
        force_deps: bool,
        system_lang: str,
        install_piper: bool,
        components: Dict[str, Dict[str, Any]],
        errors: List[str],
    ) -> None:
        self.progress(50, "Installing Hecos Core", "Syncing Python packages & Piper TTS...")
        self.step_state("core", "active")
        if core_files_ok and core_py:
            deps_cmd = [core_py, os.path.join(core_dir, "hecos", "setup_wizard.py"), "--install-deps"]
            if force_deps:
                deps_cmd.append("--force")
            rc = self._run_cmd_stream(deps_cmd, cwd=core_dir)
            if rc != 0:
                errors.append("Core essential Python dependencies failed to install.")
                components["core"] = {"status": "fail", "detail": "Dependency install failed"}
                self.step_state("core", "fail")
                return

            self.progress(68, "Configuring Hecos Core", "Applying language & audio setup...")
            post_code = (
                "import sys; sys.path.insert(0, sys.argv[1]); "
                "from hecos.setup.setup_env import set_system_language, auto_fix_piper_path; "
                "from hecos.setup.setup_piper import download_piper_engine; "
                "set_system_language(sys.argv[2]); "
                "(download_piper_engine() if sys.argv[3]=='1' else print('[ .. ] Skipping Piper TTS')); "
                "auto_fix_piper_path()"
            )
            self._run_cmd_stream(
                [core_py, "-c", post_code, core_dir, system_lang, "1" if install_piper else "0"],
                cwd=core_dir,
            )
            components["core"] = {"status": "ok", "detail": f"Ready at {core_dir}"}
            self.step_state("core", "ok", "Core ready")
        else:
            components["core"] = {"status": "fail", "detail": "Core files or Python missing"}
            self.step_state("core", "fail")

    def _setup_tray(
        self,
        core_dir: str,
        tray_dir: str,
        tray_py: Optional[str],
        tray_files_ok: bool,
        force_deps: bool,
        components: Dict[str, Dict[str, Any]],
        warnings: List[str],
    ) -> None:
        self.progress(78, "Installing Hecos Tray", "Checking Tray GUI dependencies...")
        self.step_state("tray", "active")
        if tray_files_ok and tray_py:
            chk = subprocess.run(
                [tray_py, "-c", "import tomli_w, pystray, PIL, customtkinter, qrcode, yaml, psutil, packaging"],
                capture_output=True,
            )
            if chk.returncode == 0 and not force_deps:
                self.log("[ OK ] All Tray dependencies already satisfied (skipping pip).", "ok")
                tray_deps_ok = True
            else:
                self.log("[ .. ] Installing Tray dependencies...")
                rc = self._run_cmd_stream(
                    [tray_py, "-m", "pip", "install", "--quiet"] + TRAY_SAFE_DEPS,
                    cwd=tray_dir,
                )
                tray_deps_ok = rc == 0

            if tray_deps_ok:
                if is_valid_core_dir(core_dir):
                    _write_tray_core_path(tray_dir, core_dir)
                components["tray"] = {"status": "ok", "detail": f"Ready at {tray_dir}"}
                self.step_state("tray", "ok", "Tray ready")
            else:
                warnings.append("Tray dependencies failed to install (Core is unaffected).")
                components["tray"] = {"status": "warn", "detail": "Tray pip install failed"}
                self.step_state("tray", "warn", "Tray warning")
        else:
            components["tray"] = {"status": "warn", "detail": "Tray files or Python unavailable"}
            self.step_state("tray", "warn")

    def _finalize_install(
        self,
        core_dir: str,
        tray_dir: str,
        core_py: Optional[str],
        tray_py: Optional[str],
        enable_autostart: bool,
        create_shortcut: bool,
        warnings: List[str],
    ) -> List[Dict[str, str]]:
        self.progress(90, "Finalizing", "Updating install registry, autostart & diagnostics...")
        self.step_state("finalize", "active")

        reg_fields: Dict[str, Optional[str]] = {}
        if is_valid_core_dir(core_dir):
            reg_fields["core_path"] = core_dir
        if core_py:
            reg_fields["core_python"] = core_py
        if is_valid_tray_dir(tray_dir):
            reg_fields["tray_path"] = tray_dir
        if tray_py:
            pyw = os.path.join(os.path.dirname(tray_py), "pythonw.exe")
            reg_fields["tray_python"] = pyw if os.path.isfile(pyw) else tray_py
        if reg_fields:
            reg_path = update_registry(**reg_fields)
            self.log(f"[ OK ] Shared registry updated: {reg_path}", "ok")

        if enable_autostart and is_valid_core_dir(core_dir) and is_valid_tray_dir(tray_dir):
            if os.name == "nt":
                auto_script = os.path.join(core_dir, "scripts", "windows", "setup", "ENABLE_TRAY_AUTOSTART.bat")
                if os.path.isfile(auto_script):
                    rc = self._run_cmd_stream(
                        ["cmd.exe", "/c", auto_script, "--silent"],
                        cwd=core_dir,
                        env={"HECOS_TRAY_DIR": tray_dir},
                    )
                    if rc != 0:
                        warnings.append("Autostart shortcut could not be configured.")
            else:
                auto_script = os.path.join(core_dir, "scripts", "linux", "setup", "ENABLE_TRAY_AUTOSTART.sh")
                if os.path.isfile(auto_script):
                    rc = self._run_cmd_stream(
                        ["bash", auto_script, "--silent"],
                        cwd=core_dir,
                        env={"HECOS_TRAY_DIR": tray_dir},
                    )
                    if rc != 0:
                        warnings.append("Linux autostart entry could not be configured.")

        if create_shortcut:
            sc_ok, sc_msg = create_desktop_shortcut(
                core_dir if is_valid_core_dir(core_dir) else None,
                tray_dir if is_valid_tray_dir(tray_dir) else None,
            )
            self.log(f"[{' OK ' if sc_ok else 'WARN'}] {sc_msg}", "ok" if sc_ok else "warn")

        doctor_checks: List[Dict[str, str]] = []
        if core_py and is_valid_core_dir(core_dir):
            try:
                out = subprocess.check_output(
                    [
                        core_py,
                        "-c",
                        "import json, sys; sys.path.insert(0, sys.argv[1]); "
                        "from hecos.setup.setup_env import run_doctor; print(json.dumps(run_doctor()))",
                        core_dir,
                    ],
                    cwd=core_dir,
                    env={**os.environ, "HECOS_TRAY_DIR": tray_dir if is_valid_tray_dir(tray_dir) else ""},
                    text=True,
                    timeout=30,
                )
                doctor_checks = json.loads(out.strip()).get("checks", [])
            except Exception as e:
                self.log(f"[WARN] Could not run final doctor check: {e}", "warn")

        self.step_state("finalize", "warn" if warnings else "ok")
        self.progress(100, "Complete", "Installation finished")
        return doctor_checks

    # ── Main unified installation flow ───────────────────────────────────────

    def _run(self) -> None:
        cfg = self.config
        mode = cfg.get("mode", "full")  # full | core | tray
        want_core = mode in ("full", "core")
        want_tray = mode in ("full", "tray")

        core_dir = os.path.normpath(os.path.abspath(cfg.get("core_path") or default_core_dir()))
        tray_dir = os.path.normpath(os.path.abspath(cfg.get("tray_path") or default_tray_dir(core_dir)))
        redownload = bool(cfg.get("redownload", False))
        system_lang = cfg.get("system_lang", "en")
        install_piper = bool(cfg.get("install_piper", True))
        enable_autostart = bool(cfg.get("enable_autostart", True))
        create_shortcut = bool(cfg.get("create_shortcut", True))
        force_deps = bool(cfg.get("force_deps", False))

        components: Dict[str, Dict[str, Any]] = {}
        warnings: List[str] = []
        errors: List[str] = []
        shared_tmp = tempfile.mkdtemp(prefix="hecos_unified_")

        try:
            self._validate_target_paths(want_core, want_tray, core_dir, tray_dir)

            core_files_ok, tray_files_ok = self._download_components(
                want_core, want_tray, core_dir, tray_dir, redownload, errors, warnings
            )
            core_py, tray_py = self._provision_python_runtimes(
                want_core,
                want_tray,
                core_files_ok,
                tray_files_ok,
                core_dir,
                tray_dir,
                shared_tmp,
                errors,
                warnings,
            )

            if want_core:
                self._setup_core(
                    core_dir,
                    core_py,
                    core_files_ok,
                    force_deps,
                    system_lang,
                    install_piper,
                    components,
                    errors,
                )
            else:
                self.step_state("core", "skip", "Not selected")

            if want_tray:
                self._setup_tray(
                    core_dir, tray_dir, tray_py, tray_files_ok, force_deps, components, warnings
                )
            else:
                self.step_state("tray", "skip", "Not selected")

            doctor_checks = self._finalize_install(
                core_dir, tray_dir, core_py, tray_py, enable_autostart, create_shortcut, warnings
            )

            self.result = {
                "ok": len(errors) == 0,
                "mode": mode,
                "core_path": core_dir if is_valid_core_dir(core_dir) else None,
                "tray_path": tray_dir if is_valid_tray_dir(tray_dir) else None,
                "components": components,
                "warnings": warnings,
                "errors": errors,
                "doctor": doctor_checks,
            }
            self.emit("done", **self.result)

        except Exception as exc:
            self.log(f"[FAIL] {exc}", "error")
            self.result = {
                "ok": False,
                "mode": mode,
                "core_path": core_dir if is_valid_core_dir(core_dir) else None,
                "tray_path": tray_dir if is_valid_tray_dir(tray_dir) else None,
                "components": components,
                "warnings": warnings,
                "errors": errors + [str(exc)],
                "doctor": [],
            }
            self.emit("done", **self.result)
        finally:
            shutil.rmtree(shared_tmp, ignore_errors=True)
            with self._cond:
                self.finished = True
                self._cond.notify_all()
