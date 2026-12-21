"""
Hecos Setup - Environment Detection, Desktop Shortcuts & Launchers (100% Python stdlib)
Extracted from unified_installer.py for modular maintainability.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from typing import Any, Dict, Optional, Tuple

from .install_registry import (
    default_core_dir,
    default_tray_dir,
    find_tray_dir,
    is_valid_core_dir,
    read_registry,
)

CORE_REPO = ("Hecos-Project", "Hecos")
TRAY_REPO = ("Hecos-Project", "Hecos-Tray")

PBS_RELEASE = "20261110"
PBS_VERSION = "3.11.18"
PBS_BASE_URL = f"https://github.com/astral-sh/python-build-standalone/releases/download/{PBS_RELEASE}"

TRAY_SAFE_DEPS = [
    "pystray>=0.19,<1.0",
    "pillow>=10.0,<14.0",
    "tomli-w>=1.0,<2.0",
    "packaging>=23.0,<28.0",
    "psutil>=5.9,<8.0",
    "pyyaml>=6.0,<7.0",
    "customtkinter>=5.2,<7.0",
    "qrcode>=7.4,<9.0",
]
if os.name == "nt":
    TRAY_SAFE_DEPS.append("pywin32>=306")

# Paths preserved when updating an existing Core or Tray directory in place
CORE_PRESERVE_TOP = {
    "python_env",
    "venv",
    "bin",
    "logs",
    "data",
    "certs",
    "workspace",
    "temp",
    ".env",
    "hecos.db",
    "packages.db",
}
TRAY_PRESERVE_TOP = {"python_env", "venv", "logs"}


def _get_pbs_triple() -> Optional[str]:
    """Return the python-build-standalone platform triple for this host, or None."""
    sys_name = platform.system()
    mach = platform.machine().lower()
    if sys_name == "Windows":
        if mach in ("amd64", "x86_64", "x64"):
            return "x86_64-pc-windows-msvc"
    elif sys_name == "Linux":
        if mach in ("x86_64", "amd64"):
            return "x86_64-unknown-linux-gnu"
        if mach in ("aarch64", "arm64"):
            return "aarch64-unknown-linux-gnu"
    elif sys_name == "Darwin":
        if mach in ("arm64", "aarch64"):
            return "aarch64-apple-darwin"
        if mach in ("x86_64", "amd64"):
            return "x86_64-apple-darwin"
    return None


def get_free_disk_gb(path: str) -> Optional[float]:
    """Return free disk space in GB for the drive/mount containing `path`."""
    try:
        probe = os.path.abspath(path)
        while probe and not os.path.exists(probe):
            parent = os.path.dirname(probe)
            if parent == probe:
                break
            probe = parent
        if probe and os.path.exists(probe):
            usage = shutil.disk_usage(probe)
            return round(usage.free / (1024 ** 3), 1)
    except Exception:
        pass
    return None


def detect_environment_status(local_core_hint: Optional[str] = None) -> Dict[str, Any]:
    """Inspect existing Core, Tray, Registry, and Python on this machine."""
    reg = read_registry()

    # Locate Core
    core_dir: Optional[str] = None
    for cand in (
        local_core_hint,
        reg.get("core_path"),
        default_core_dir(),
        "/opt/hecos" if os.name != "nt" else None,
    ):
        if cand and is_valid_core_dir(cand):
            core_dir = os.path.normpath(os.path.abspath(cand))
            break

    core_ver: Optional[str] = None
    if core_dir:
        try:
            core_ver = open(
                os.path.join(core_dir, "hecos", "core", "version"), "r", encoding="utf-8"
            ).read().strip()
        except Exception:
            core_ver = "unknown"

    # Locate Tray
    tray_dir, tray_versioned = find_tray_dir(
        core_dir or default_core_dir(),
        override=os.environ.get("HECOS_TRAY_DIR"),
    )
    tray_ver: Optional[str] = None
    if tray_dir:
        try:
            tray_ver = open(
                os.path.join(tray_dir, "tray", "version"), "r", encoding="utf-8"
            ).read().strip()
        except Exception:
            tray_ver = "unknown"

    suggested_core = core_dir or default_core_dir()
    suggested_tray = tray_dir or default_tray_dir(suggested_core)

    return {
        "os": platform.system(),
        "arch": platform.machine(),
        "python_version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "core_installed": bool(core_dir),
        "core_path": core_dir or suggested_core,
        "core_version": core_ver,
        "tray_installed": bool(tray_dir),
        "tray_path": tray_dir or suggested_tray,
        "tray_version": tray_ver,
        "tray_versioned_folder": tray_versioned,
        "default_core_path": suggested_core,
        "default_tray_path": suggested_tray,
        "free_gb": get_free_disk_gb(suggested_core),
    }


def pick_folder_dialog(initial_dir: str = "") -> Optional[str]:
    """Open a native OS folder browser dialog and return the selected path or None."""
    try:
        if os.name == "nt":
            env = os.environ.copy()
            env["HECOS_INIT_DIR"] = initial_dir if os.path.isdir(initial_dir) else ""
            ps_script = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$f = New-Object System.Windows.Forms.FolderBrowserDialog; "
                "$f.Description = 'Select Hecos installation folder'; "
                "$f.ShowNewFolderButton = $true; "
                "if ($env:HECOS_INIT_DIR -and (Test-Path $env:HECOS_INIT_DIR)) { $f.SelectedPath = $env:HECOS_INIT_DIR }; "
                "$owner = New-Object System.Windows.Forms.Form; "
                "$owner.TopMost = $true; "
                "if ($f.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) { Write-Output $f.SelectedPath }"
            )
            res = subprocess.run(
                ["powershell", "-NoProfile", "-STA", "-Command", ps_script],
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            chosen = res.stdout.strip()
            return chosen or None
        elif sys.platform == "darwin":
            res = subprocess.run(
                ["osascript", "-e", 'POSIX path of (choose folder with prompt "Select Hecos folder")'],
                capture_output=True,
                text=True,
                timeout=120,
            )
            return res.stdout.strip().rstrip("/") or None
        else:
            if shutil.which("zenity"):
                cmd = ["zenity", "--file-selection", "--directory", "--title=Select Hecos Folder"]
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                return res.stdout.strip() or None
            if shutil.which("kdialog"):
                res = subprocess.run(
                    ["kdialog", "--getexistingdirectory", initial_dir or os.path.expanduser("~")],
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                return res.stdout.strip() or None
    except Exception:
        pass
    return None


def _write_tray_core_path(tray_dir: str, core_dir: str) -> None:
    """Ensure tray/tray_settings.toml records core_path cleanly using TOML literal strings."""
    settings_path = os.path.join(tray_dir, "tray", "tray_settings.toml")
    if not os.path.isdir(os.path.dirname(settings_path)):
        return
    norm_core = os.path.normpath(os.path.abspath(core_dir))
    line_val = (
        f"core_path = '{norm_core}'"
        if "'" not in norm_core
        else f'core_path = "{norm_core.replace(chr(92), chr(92) * 2)}"'
    )

    if os.path.isfile(settings_path):
        try:
            with open(settings_path, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()
            replaced = False
            new_lines = []
            for ln in lines:
                if ln.strip().startswith("core_path") and "=" in ln:
                    new_lines.append(line_val)
                    replaced = True
                else:
                    new_lines.append(ln)
            if not replaced:
                new_lines.append("")
                new_lines.append(line_val)
            with open(settings_path, "w", encoding="utf-8") as f:
                f.write("\n".join(new_lines) + "\n")
            return
        except Exception:
            pass
    try:
        with open(settings_path, "w", encoding="utf-8") as f:
            f.write(f"# Hecos Tray Settings\n{line_val}\n")
    except Exception:
        pass


def create_desktop_shortcut(core_dir: Optional[str], tray_dir: Optional[str]) -> Tuple[bool, str]:
    """Create a Desktop shortcut pointing to Tray (preferred) or Core Global Launcher."""
    if os.name == "nt":
        if tray_dir and os.path.isfile(os.path.join(tray_dir, "START_HECOS_TRAY_WIN.bat")):
            target = os.path.join(tray_dir, "START_HECOS_TRAY_WIN.bat")
            workdir = tray_dir
            icon = os.path.join(tray_dir, "assets", "Hecos_Logo_SQR_NBG_LogoOnly.ico")
            desc = "Launch Hecos (System Tray & Dashboard)"
            win_style = 7
        elif core_dir and os.path.isfile(os.path.join(core_dir, "HECOS GLOBAL LAUNCHER.bat")):
            target = os.path.join(core_dir, "HECOS GLOBAL LAUNCHER.bat")
            workdir = core_dir
            icon = os.path.join(core_dir, "hecos", "assets", "Hecos_Logo_SQR_NBG_LogoOnly.ico")
            desc = "Launch Hecos Core"
            win_style = 1
        else:
            return False, "No launcher found for Desktop shortcut."

        env = os.environ.copy()
        env["HECOS_SC_TARGET"] = target
        env["HECOS_SC_DIR"] = workdir
        env["HECOS_SC_ICON"] = icon if os.path.isfile(icon) else ""
        env["HECOS_SC_DESC"] = desc
        env["HECOS_SC_STYLE"] = str(win_style)
        ps = (
            "$ws = New-Object -ComObject WScript.Shell; "
            "$desk = [Environment]::GetFolderPath('Desktop'); "
            "$s = $ws.CreateShortcut((Join-Path $desk 'Hecos.lnk')); "
            "$s.TargetPath = $env:HECOS_SC_TARGET; "
            "$s.WorkingDirectory = $env:HECOS_SC_DIR; "
            "$s.WindowStyle = [int]$env:HECOS_SC_STYLE; "
            "if ($env:HECOS_SC_ICON) { $s.IconLocation = ($env:HECOS_SC_ICON + ',0') }; "
            "$s.Description = $env:HECOS_SC_DESC; "
            "$s.Save()"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            env=env,
            capture_output=True,
            text=True,
        )
        return (res.returncode == 0), (
            "Desktop shortcut created (Hecos.lnk)" if res.returncode == 0 else res.stderr.strip()
        )
    else:
        desktop_dir = os.path.expanduser("~/Desktop")
        if not os.path.isdir(desktop_dir):
            return False, "~/Desktop directory not found."
        if tray_dir and os.path.isfile(os.path.join(tray_dir, "START_HECOS_TRAY_LINUX.sh")):
            exec_cmd = f'bash "{os.path.join(tray_dir, "START_HECOS_TRAY_LINUX.sh")}"'
            workdir = tray_dir
            icon = os.path.join(tray_dir, "assets", "Hecos_Logo_SQR_NBG_LogoOnly.png")
            terminal = "false"
        elif core_dir and os.path.isfile(os.path.join(core_dir, "HECOS GLOBAL LAUNCHER.sh")):
            exec_cmd = f'bash "{os.path.join(core_dir, "HECOS GLOBAL LAUNCHER.sh")}"'
            workdir = core_dir
            icon = os.path.join(core_dir, "hecos", "assets", "Hecos_Core_Logo_NBG.png")
            terminal = "true"
        else:
            return False, "No launcher found for Desktop shortcut."

        fpath = os.path.join(desktop_dir, "Hecos.desktop")
        with open(fpath, "w", encoding="utf-8") as f:
            f.write(
                f"[Desktop Entry]\nType=Application\nName=Hecos\n"
                f"Comment=Helping Companion System\nExec={exec_cmd}\n"
                f"Path={workdir}\nIcon={icon}\nTerminal={terminal}\n"
            )
        os.chmod(fpath, 0o755)
        return True, f"Desktop shortcut created ({fpath})"


def launch_hecos_now(core_dir: Optional[str], tray_dir: Optional[str]) -> Tuple[bool, str]:
    """Launch Hecos Tray (preferred) or Core WebUI detached."""
    if tray_dir:
        if os.name == "nt":
            runner = os.path.join(tray_dir, "START_HECOS_TRAY_WIN.bat")
            if os.path.isfile(runner):
                subprocess.Popen(["cmd.exe", "/c", "start", "", runner, "--silent"], cwd=tray_dir)
                return True, f"Launched Hecos Tray ({runner})"
        else:
            runner = os.path.join(tray_dir, "START_HECOS_TRAY_LINUX.sh")
            if os.path.isfile(runner):
                subprocess.Popen(["bash", runner], cwd=tray_dir, start_new_session=True)
                return True, f"Launched Hecos Tray ({runner})"

    if core_dir:
        if os.name == "nt":
            runner = os.path.join(core_dir, "scripts", "windows", "run", "HECOS_WEBUI_RUN_WIN.bat")
            if os.path.isfile(runner):
                subprocess.Popen(["cmd.exe", "/c", "start", "", runner], cwd=core_dir)
                return True, f"Launched Hecos WebUI ({runner})"
        else:
            runner = os.path.join(core_dir, "scripts", "linux", "run", "HECOS_WEBUI_RUN_LINUX.sh")
            if os.path.isfile(runner):
                subprocess.Popen(["bash", runner], cwd=core_dir, start_new_session=True)
                return True, f"Launched Hecos WebUI ({runner})"

    return False, "Could not locate a Hecos launcher script."
