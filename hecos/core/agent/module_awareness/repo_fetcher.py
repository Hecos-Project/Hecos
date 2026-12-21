"""
hecos/core/agent/module_awareness/repo_fetcher.py
Remote/local catalog cache, HTTP fetch, SemVer comparison, and manifest parsing helpers.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger

DEFAULT_CATALOG_URL = "https://hecos-project.github.io/store/index.json"
_FETCH_TIMEOUT_SECONDS = 12


def get_hecos_pkg_dir() -> str:
    """Return absolute path to the `hecos/` package root directory."""
    import sys
    explicit = getattr(sys, "_hecos_src_dir", None)
    if explicit and os.path.isdir(explicit):
        return os.path.abspath(explicit)
    # __file__ is hecos/core/agent/module_awareness/repo_aggregator.py -> ../../../ is hecos/
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))


def _cache_file_for_repo(hecos_dir: str, repo_url: str) -> str:
    """Return store cache JSON path matching WebUI routes_packages_store conventions."""
    clean = (repo_url or "").strip().rstrip("/")
    if not clean or clean == DEFAULT_CATALOG_URL:
        return os.path.join(hecos_dir, "data", "store_cache.json")
    digest = hashlib.sha256(clean.encode("utf-8")).hexdigest()[:12]
    return os.path.join(hecos_dir, "data", f"store_cache_{digest}.json")


def _load_disk_cache(cache_path: str, max_age_sec: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Load cached catalog JSON from disk; if max_age_sec is None, accepts stale offline cache."""
    try:
        if not os.path.isfile(cache_path):
            return None
        with open(cache_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return None
        if max_age_sec is not None:
            cached_at = float(data.get("cached_at") or 0)
            if (time.time() - cached_at) > max_age_sec:
                return None
        return data
    except Exception:
        return None


def _save_disk_cache(cache_path: str, catalog: Dict[str, Any]) -> None:
    """Persist fetched catalog JSON to disk with timestamp."""
    try:
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        payload = dict(catalog)
        payload["cached_at"] = time.time()
        with open(cache_path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
    except Exception as exc:
        logger.debug(f"[Awareness:Repo] Could not write catalog cache '{cache_path}': {exc}")


def resolve_catalog_candidates(url: str) -> Tuple[bool, List[str]]:
    """
    Resolve a repository URL or local path into `(is_local, candidate_targets)`.
    Supports GitHub repo URLs, direct JSON URLs, and local directories/files.
    """
    cleaned = (url or "").strip()
    if not cleaned.startswith(("http://", "https://")):
        local_path = cleaned
        if local_path.lower().startswith("file:///"):
            local_path = local_path[8:]
        elif local_path.lower().startswith("file://"):
            local_path = local_path[7:]
        if len(local_path) > 2 and local_path[0] == "/" and local_path[2] == ":":
            local_path = local_path[1:]
        local_path = os.path.normpath(local_path)

        if os.path.isdir(local_path):
            candidates = [
                os.path.join(local_path, "store", "index.json"),
                os.path.join(local_path, "packages", "index.json"),
                os.path.join(local_path, "index.json"),
            ]
            existing = [c for c in candidates if os.path.isfile(c)]
            return True, existing or candidates
        return True, [local_path]

    gh_match = re.match(
        r"^https?://github\.com/([^/]+)/([^/#?]+?)(?:\.git)?/?$",
        cleaned,
        re.IGNORECASE,
    )
    if gh_match:
        owner, repo = gh_match.group(1), gh_match.group(2)
        return False, [
            f"https://raw.githubusercontent.com/{owner}/{repo}/main/store/index.json",
            f"https://raw.githubusercontent.com/{owner}/{repo}/main/packages/index.json",
            f"https://raw.githubusercontent.com/{owner}/{repo}/main/index.json",
            f"https://raw.githubusercontent.com/{owner}/{repo}/master/store/index.json",
            f"https://raw.githubusercontent.com/{owner}/{repo}/master/packages/index.json",
            f"https://{owner}.github.io/{repo}/store/index.json",
            f"https://{owner}.github.io/{repo}/index.json",
            cleaned,
        ]

    urls = [cleaned]
    if cleaned.rstrip("/") == DEFAULT_CATALOG_URL.rstrip("/"):
        urls.append("https://raw.githubusercontent.com/Hecos-Project/Hecos-Packages/main/store/index.json")
    else:
        pages_match = re.match(
            r"^https?://([^./]+)\.github\.io/([^/#?]+)(/[^#?]*)?$",
            cleaned,
            re.IGNORECASE,
        )
        if pages_match:
            owner = pages_match.group(1)
            repo = pages_match.group(2)
            subpath = (pages_match.group(3) or "").strip()
            if subpath and subpath != "/":
                for branch in ("main", "master"):
                    cand = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}{subpath}"
                    if cand not in urls:
                        urls.append(cand)
            for branch in ("main", "master"):
                for rel in ("/store/index.json", "/packages/index.json", "/index.json"):
                    cand = f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}{rel}"
                    if cand not in urls:
                        urls.append(cand)
    return False, urls


def fetch_single_repository_catalog(
    repo_url: str,
    *,
    force_refresh: bool = False,
    ttl_seconds: int = 3600,
) -> Tuple[Dict[str, Any], bool, Optional[str]]:
    """
    Fetch or read cached catalog for a single repository URL/path.
    Returns `(catalog_dict, from_offline_cache, error_str)`.
    """
    hecos_dir = get_hecos_pkg_dir()
    cache_path = _cache_file_for_repo(hecos_dir, repo_url)

    if not force_refresh:
        fresh = _load_disk_cache(cache_path, max_age_sec=ttl_seconds)
        if fresh is not None:
            return fresh, False, None

    is_local, candidates = resolve_catalog_candidates(repo_url)
    if is_local:
        last_err: Optional[Exception] = None
        for cand in candidates:
            if os.path.isfile(cand):
                try:
                    with open(cand, "r", encoding="utf-8") as fh:
                        cat = json.load(fh)
                    if isinstance(cat, dict) and isinstance(cat.get("packages"), list):
                        cand_dir = os.path.dirname(os.path.abspath(cand))
                        norm_pkgs = []
                        for p in cat["packages"]:
                            p_copy = dict(p)
                            dl = p_copy.get("download_url")
                            if dl and not str(dl).startswith(("http://", "https://", "file://")):
                                p_copy["download_url"] = os.path.normpath(os.path.join(cand_dir, str(dl)))
                            norm_pkgs.append(p_copy)
                        cat = {**cat, "packages": norm_pkgs}
                    _save_disk_cache(cache_path, cat)
                    return cat, False, None
                except Exception as exc:
                    last_err = exc
        stale = _load_disk_cache(cache_path, max_age_sec=None)
        if stale is not None:
            return stale, True, f"Local catalog unreachable ({last_err}); using cached copy."
        return {"packages": []}, True, f"Local catalog not found at '{repo_url}' ({last_err or 'missing index.json'})."

    try:
        ctx = ssl.create_default_context()
    except Exception:
        ctx = ssl._create_unverified_context()

    from hecos.core.package_manager.repo_auth import resolve_token_for_url, build_auth_header

    headers_base = {
        "User-Agent": "Hecos-HPM-Awareness/2.0",
        "Accept": "application/json, text/plain, */*",
    }

    last_remote_err: Optional[Exception] = None
    for attempt_url in candidates:
        try:
            headers = dict(headers_base)
            tok = resolve_token_for_url(attempt_url, repo_url=repo_url)
            if tok:
                headers.update(build_auth_header(attempt_url, tok))
            req = urllib.request.Request(attempt_url, headers=headers)
            with urllib.request.urlopen(req, timeout=_FETCH_TIMEOUT_SECONDS, context=ctx) as resp:
                raw = resp.read().decode("utf-8")
                cat = json.loads(raw)
            if isinstance(cat, dict) and isinstance(cat.get("packages"), list):
                norm_pkgs = []
                for p in cat["packages"]:
                    p_copy = dict(p)
                    dl = p_copy.get("download_url")
                    if dl and not str(dl).startswith(("http://", "https://", "file://")):
                        p_copy["download_url"] = urllib.parse.urljoin(attempt_url, str(dl))
                    norm_pkgs.append(p_copy)
                cat = {**cat, "packages": norm_pkgs}
            _save_disk_cache(cache_path, cat)
            return cat, False, None
        except Exception as exc:
            last_remote_err = exc
            continue

    stale = _load_disk_cache(cache_path, max_age_sec=None)
    if stale is not None:
        logger.debug(f"[Awareness:Repo] Remote fetch failed for '{repo_url}' ({last_remote_err}); using offline cache.")
        return stale, True, str(last_remote_err)

    return {"packages": []}, True, f"Unreachable repository '{repo_url}': {last_remote_err}"


def is_newer_version(remote_ver: Optional[str], local_ver: Optional[str]) -> bool:
    """Compare two version strings using SemVer (with numeric tuple fallback)."""
    if not remote_ver or not local_ver:
        return False
    r_str = str(remote_ver).strip()
    l_str = str(local_ver).strip()
    if not r_str or not l_str or r_str == l_str or l_str.lower() in ("built-in", "unknown"):
        return False
    try:
        from packaging.version import Version
        return Version(r_str.lstrip("vV")) > Version(l_str.lstrip("vV"))
    except Exception:
        try:
            r_parts = [int(x) for x in re.findall(r"\d+", r_str)]
            l_parts = [int(x) for x in re.findall(r"\d+", l_str)]
            return r_parts > l_parts
        except Exception:
            return False


def _is_repo_trusted(repo_name: str, repo_url: str, trusted_list: List[str]) -> bool:
    """Check whether a repository matches the configured trusted_repositories list."""
    r_name = (repo_name or "").strip().lower()
    r_url = (repo_url or "").strip().lower().rstrip("/")
    for item in trusted_list or []:
        tok = str(item or "").strip().lower().rstrip("/")
        if not tok:
            continue
        if tok == r_name or tok == r_url:
            return True
        if tok in r_name or (tok.startswith("http") and tok in r_url):
            return True
    return False


def _extract_manifest_dict(raw_snap: Any) -> Dict[str, Any]:
    if isinstance(raw_snap, dict):
        return raw_snap
    if isinstance(raw_snap, str) and raw_snap.strip():
        try:
            parsed = json.loads(raw_snap)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}
