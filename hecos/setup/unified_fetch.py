"""
Hecos Setup - GitHub Release Fetch, Portable Python & Tree Merge Helpers (100% stdlib)
Extracted from unified_installer.py for modular maintainability.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from typing import Callable, List, Optional, Tuple

from .unified_env import PBS_BASE_URL, PBS_RELEASE, PBS_VERSION, _get_pbs_triple

LogCallback = Callable[[str, str], None]


def fetch_github_zipball(owner: str, repo: str) -> Tuple[str, str]:
    """Resolve latest GitHub release zipball URL, with automatic fallback to `main` branch."""
    api_url = f"https://api.github.com/repos/{owner}/{repo}/releases/latest"
    headers = {"User-Agent": "HecosUnifiedInstaller/2.0", "Accept": "application/vnd.github+json"}
    try:
        req = urllib.request.Request(api_url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        zip_url = data.get("zipball_url")
        tag = data.get("tag_name") or "latest"
        if zip_url:
            return zip_url, tag
    except Exception:
        pass
    # Graceful fallback to main branch archive (if repo has no published release or API rate-limited)
    fallback_url = f"https://github.com/{owner}/{repo}/archive/refs/heads/main.zip"
    return fallback_url, "main"


def _stream_download(
    url: str,
    dest_path: str,
    on_progress: Optional[Callable[[int, int], None]] = None,
    timeout: int = 60,
) -> None:
    """Stream an HTTP(S) resource to `dest_path` with throttled byte progress callbacks."""
    req = urllib.request.Request(url, headers={"User-Agent": "HecosUnifiedInstaller/2.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        total = int(resp.info().get("Content-Length", "-1") or -1)
        done = 0
        last_report = 0.0
        with open(dest_path, "wb") as f:
            while True:
                chunk = resp.read(128 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                now = time.monotonic()
                if on_progress and (now - last_report >= 0.25 or (total > 0 and done >= total)):
                    last_report = now
                    on_progress(done, total)


def _merge_extracted_tree(
    source_dir: str,
    target_dir: str,
    preserve_top: set[str],
    preserve_subpaths: Optional[List[str]] = None,
) -> None:
    """Copy extracted repo files into target_dir while preserving user data & envs."""
    os.makedirs(target_dir, exist_ok=True)
    preserve_sub_norm = {
        os.path.normcase(os.path.normpath(p)) for p in (preserve_subpaths or [])
    }

    for root, dirs, files in os.walk(source_dir):
        rel_root = os.path.relpath(root, source_dir)
        rel_root = "" if rel_root == "." else rel_root

        # Skip preserved top-level folders if they already exist in target
        if rel_root == "":
            dirs[:] = [
                d for d in dirs
                if not (d in preserve_top and os.path.exists(os.path.join(target_dir, d)))
            ]
        else:
            norm_rel = os.path.normcase(os.path.normpath(rel_root))
            if norm_rel in preserve_sub_norm and os.path.exists(os.path.join(target_dir, rel_root)):
                dirs[:] = []
                continue

        dst_root = os.path.join(target_dir, rel_root) if rel_root else target_dir
        os.makedirs(dst_root, exist_ok=True)

        for fn in files:
            rel_file = os.path.join(rel_root, fn) if rel_root else fn
            dst_file = os.path.join(target_dir, rel_file)
            if (
                os.path.normcase(os.path.normpath(rel_file)) in preserve_sub_norm
                and os.path.exists(dst_file)
            ):
                continue
            if rel_root == "" and fn in preserve_top and os.path.exists(dst_file):
                continue
            src_file = os.path.join(root, fn)
            shutil.copy2(src_file, dst_file)
            if os.name != "nt" and fn.endswith(".sh"):
                try:
                    os.chmod(dst_file, 0o755)
                except OSError:
                    pass


def ensure_pbs_archive(log_fn: LogCallback, tmp_root: str) -> Optional[str]:
    """Download and SHA256-verify the shared standalone Python archive if needed."""
    triple = _get_pbs_triple()
    if not triple:
        log_fn(f"[WARN] Standalone Python not available for {platform.system()}/{platform.machine()}", "warn")
        return None

    asset = f"cpython-{PBS_VERSION}+{PBS_RELEASE}-{triple}-install_only.tar.gz"
    url = f"{PBS_BASE_URL}/cpython-{PBS_VERSION}%2B{PBS_RELEASE}-{triple}-install_only.tar.gz"
    sums_url = f"{PBS_BASE_URL}/SHA256SUMS"
    archive_path = os.path.join(tmp_root, asset)

    if os.path.isfile(archive_path):
        return archive_path

    log_fn(f"[ .. ] Downloading Portable Python {PBS_VERSION} ({triple}, ~47 MB)...", "info")

    def _on_dl(done: int, total: int):
        mb = done / (1024 * 1024)
        if total > 0:
            tot_mb = total / (1024 * 1024)
            pct = int(done * 100 / total)
            log_fn(f"       Python download: {mb:.1f} / {tot_mb:.1f} MB ({pct}%)", "info")

    try:
        _stream_download(url, archive_path, on_progress=_on_dl, timeout=120)
    except Exception as e:
        log_fn(f"[FAIL] Could not download Portable Python: {e}", "error")
        return None

    # Verify SHA256 against SHA256SUMS
    log_fn("[ .. ] Verifying SHA256 checksum...", "info")
    try:
        sums_req = urllib.request.Request(sums_url, headers={"User-Agent": "HecosUnifiedInstaller/2.0"})
        with urllib.request.urlopen(sums_req, timeout=20) as resp:
            sums_text = resp.read().decode("utf-8", errors="replace")
        expected = None
        for line in sums_text.splitlines():
            if asset in line:
                expected = line.split()[0].strip().lower()
                break
        if expected:
            h = hashlib.sha256()
            with open(archive_path, "rb") as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(chunk)
            actual = h.hexdigest().lower()
            if actual != expected:
                log_fn("[FAIL] SHA256 checksum MISMATCH! Deleting corrupt archive.", "error")
                os.remove(archive_path)
                return None
            log_fn("[ OK ] SHA256 checksum verified.", "ok")
        else:
            log_fn("[WARN] Asset hash not found in SHA256SUMS; continuing.", "warn")
    except Exception as e:
        log_fn(f"[WARN] Could not fetch SHA256SUMS ({e}); continuing.", "warn")

    return archive_path


def extract_pbs_into(log_fn: LogCallback, archive_path: str, target_py_dir: str) -> Optional[str]:
    """Extract the downloaded Portable Python archive into `target_py_dir` and return its executable."""
    log_fn(f"[ .. ] Extracting Portable Python into {target_py_dir} ...", "info")
    extract_tmp = tempfile.mkdtemp(prefix="hecos_py_ext_")
    try:
        with tarfile.open(archive_path, "r:gz") as tf:
            tf.extractall(extract_tmp)
        src_py = os.path.join(extract_tmp, "python")
        if not os.path.isdir(src_py):
            return None
        if os.path.isdir(target_py_dir):
            shutil.rmtree(target_py_dir, ignore_errors=True)
        shutil.move(src_py, target_py_dir)
    except Exception as e:
        log_fn(f"[FAIL] Python extraction error: {e}", "error")
        return None
    finally:
        shutil.rmtree(extract_tmp, ignore_errors=True)

    exe = os.path.join(target_py_dir, "python.exe" if os.name == "nt" else os.path.join("bin", "python3"))
    if os.path.isfile(exe):
        log_fn(f"[ OK ] Portable Python ready: {exe}", "ok")
        return exe
    return None


def download_repo_into(
    log_fn: LogCallback,
    owner: str,
    repo: str,
    target_dir: str,
    preserve_top: set[str],
    preserve_subpaths: Optional[List[str]] = None,
) -> bool:
    """Download a GitHub repository archive and merge it into `target_dir`."""
    zip_url, tag = fetch_github_zipball(owner, repo)
    log_fn(f"[ .. ] Downloading {owner}/{repo} ({tag})...", "info")
    dl_tmp = tempfile.mkdtemp(prefix=f"hecos_dl_{repo}_")
    zip_path = os.path.join(dl_tmp, f"{repo}.zip")
    extract_dir = os.path.join(dl_tmp, "extract")
    try:
        def _on_dl(done: int, total: int):
            mb = done / (1024 * 1024)
            if total > 0:
                log_fn(
                    f"       {repo}: {mb:.1f} / {total / (1024 * 1024):.1f} MB ({int(done * 100 / total)}%)",
                    "info",
                )
            else:
                log_fn(f"       {repo}: {mb:.1f} MB downloaded...", "info")

        _stream_download(zip_url, zip_path, on_progress=_on_dl, timeout=120)
        log_fn(f"[ .. ] Extracting {repo} into {target_dir} ...", "info")
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_dir)
        items = os.listdir(extract_dir)
        src_root = (
            os.path.join(extract_dir, items[0])
            if len(items) == 1 and os.path.isdir(os.path.join(extract_dir, items[0]))
            else extract_dir
        )
        _merge_extracted_tree(src_root, target_dir, preserve_top, preserve_subpaths)
        log_fn(f"[ OK ] {repo} files installed at {target_dir}", "ok")
        return True
    except Exception as e:
        log_fn(f"[FAIL] Failed to download/extract {repo}: {e}", "error")
        return False
    finally:
        shutil.rmtree(dl_tmp, ignore_errors=True)
