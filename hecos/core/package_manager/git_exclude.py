"""
git_exclude.py
─────────────────────────────────────────────────────────────────────────────
Automatically keeps ``.git/info/exclude`` in sync with all files installed by
HPM packages in ``packages.db``.

Why: HPM packages can install assets into shared WebUI/i18n/assets folders
(e.g. split JS/CSS/HTML files). Recording them in ``.git/info/exclude`` on
install and uninstall prevents package files from polluting ``git status``
without bloating ``.gitignore`` with per-package blacklists.
"""
from __future__ import annotations

import os
from typing import Iterable, Optional

from hecos.core.logging import logger

_BEGIN_MARKER = "# BEGIN HECOS HPM MANAGED (auto-generated — do not edit manually)"
_END_MARKER = "# END HECOS HPM MANAGED"


def _find_git_repo_root(start_dir: str) -> Optional[str]:
    """Walk up from *start_dir* to locate the directory containing ``.git/``."""
    curr = os.path.abspath(start_dir)
    for _ in range(6):
        git_entry = os.path.join(curr, ".git")
        if os.path.isdir(git_entry):
            return curr
        parent = os.path.dirname(curr)
        if not parent or parent == curr:
            break
        curr = parent
    return None


def _to_repo_pattern(path: str, repo_root: str) -> Optional[str]:
    """Convert an absolute (or relative) path inside *repo_root* to a rooted gitignore pattern."""
    if not path:
        return None
    abs_path = os.path.abspath(path if os.path.isabs(path) else os.path.join(repo_root, path))
    try:
        if os.path.commonpath([repo_root, abs_path]) != repo_root:
            return None
    except ValueError:
        return None

    rel = os.path.relpath(abs_path, repo_root).replace("\\", "/").lstrip("/")
    if not rel or rel == "." or rel.startswith(".git"):
        return None
    # Escape leading '#' or '!' which have special meaning in gitignore/exclude files
    if rel.startswith(("#", "!")):
        rel = "\\" + rel
    if os.path.isdir(abs_path) and not rel.endswith("/"):
        rel += "/"
    return f"/{rel}"


def collect_hpm_exclude_patterns(repo_root: str, registry) -> list[str]:
    """Collect sorted, deduplicated git-exclude patterns for all registered HPM packages."""
    patterns: set[str] = set()
    for pkg in registry.list_all():
        pkg_id = pkg.get("id")
        if not pkg_id:
            continue
        install_path = pkg.get("install_path")
        if install_path:
            pat = _to_repo_pattern(install_path, repo_root)
            if pat:
                patterns.add(pat)
        for fp in registry.get_installed_files(pkg_id):
            pat = _to_repo_pattern(fp, repo_root)
            if pat:
                patterns.add(pat)
    return sorted(patterns)


def _merge_managed_block(existing_text: str, patterns: Iterable[str]) -> str:
    """Replace or append the managed block in *.git/info/exclude* preserving user lines."""
    lines = existing_text.splitlines()
    out_lines: list[str] = []
    in_block = False
    for line in lines:
        stripped = line.strip()
        if stripped == _BEGIN_MARKER:
            in_block = True
            continue
        if stripped == _END_MARKER:
            in_block = False
            continue
        if not in_block:
            out_lines.append(line)

    # Trim trailing blank lines before appending/ending
    while out_lines and out_lines[-1] == "":
        out_lines.pop()

    pat_list = list(patterns)
    if pat_list:
        if out_lines:
            out_lines.append("")
        out_lines.append(_BEGIN_MARKER)
        out_lines.extend(pat_list)
        out_lines.append(_END_MARKER)

    return ("\n".join(out_lines) + "\n") if out_lines else ""


def sync_hpm_git_excludes(hecos_root: str, registry) -> bool:
    """
    Sync ``.git/info/exclude`` with the files currently registered in *registry*.
    Returns True if the exclude file was inspected/updated, False if no ``.git`` repo exists.
    """
    try:
        repo_root = _find_git_repo_root(hecos_root)
        if not repo_root:
            return False

        info_dir = os.path.join(repo_root, ".git", "info")
        exclude_path = os.path.join(info_dir, "exclude")
        os.makedirs(info_dir, exist_ok=True)

        existing = ""
        if os.path.isfile(exclude_path):
            with open(exclude_path, "r", encoding="utf-8") as f:
                existing = f.read()

        patterns = collect_hpm_exclude_patterns(repo_root, registry)
        updated = _merge_managed_block(existing, patterns)

        if updated != existing:
            with open(exclude_path, "w", encoding="utf-8") as f:
                f.write(updated)
            logger.debug(f"[HPM:GitExclude] Synced {len(patterns)} managed exclude pattern(s).")
        return True
    except Exception as exc:
        logger.debug(f"[HPM:GitExclude] Skipped sync: {exc}")
        return False
