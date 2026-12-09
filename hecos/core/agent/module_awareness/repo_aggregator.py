"""
hecos/core/agent/module_awareness/repo_aggregator.py
Unified Multi-Repository & Local Ecosystem Catalog Aggregator.

Responsibilities:
  - Discover all configured HPM repositories from system.yaml (hpm.repositories + store_catalog_url)
  - Fetch & cache remote (HTTP/HTTPS, public & private GitHub with hpm_auth.json) and local directory catalogs
  - Merge with installed/disabled HPM packages (PackageRegistry) and active Core modules (registry.json)
  - Expose unified package records with installation status, SemVer update flags, trust state, and capabilities
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger
from .config import resolve_effective_awareness_config

DEFAULT_CATALOG_URL = "https://hecos-project.github.io/store/index.json"
DEFAULT_REPO_NAME = "Hecos Official"
_FETCH_TIMEOUT_SECONDS = 12

_MEM_LOCK = threading.RLock()
_SNAPSHOT_MEM_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None}
_MEM_CACHE_TTL_SEC = 15.0


def invalidate_awareness_cache() -> None:
    """Invalidate the short-lived in-memory ecosystem snapshot cache."""
    with _MEM_LOCK:
        _SNAPSHOT_MEM_CACHE["ts"] = 0.0
        _SNAPSHOT_MEM_CACHE["data"] = None


def get_hecos_pkg_dir() -> str:
    """Return absolute path to the `hecos/` package root directory."""
    import sys
    explicit = getattr(sys, "_hecos_src_dir", None)
    if explicit and os.path.isdir(explicit):
        return os.path.abspath(explicit)
    # __file__ is hecos/core/agent/module_awareness/repo_aggregator.py -> ../../../ is hecos/
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))


def _load_system_config_dict(config_override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Load current system configuration dict safely from override, sys singleton, or system.yaml."""
    if isinstance(config_override, dict) and config_override:
        return config_override
    try:
        import sys
        cfg_mgr = getattr(sys, "hecos_config_manager", None) or getattr(sys, "_hecos_cfg_mgr", None)
        if cfg_mgr and isinstance(getattr(cfg_mgr, "config", None), dict):
            return cfg_mgr.config
    except Exception:
        pass
    try:
        import yaml
        sys_yaml = os.path.join(get_hecos_pkg_dir(), "config", "data", "system.yaml")
        if os.path.isfile(sys_yaml):
            with open(sys_yaml, "r", encoding="utf-8") as fh:
                return yaml.safe_load(fh) or {}
    except Exception:
        pass
    return {}


def read_local_github_token(target_url: Optional[str] = None, repo_url: Optional[str] = None) -> str:
    """Resolve optional per-repository token strictly scoped to `target_url` / `repo_url`."""
    from hecos.core.package_manager.repo_auth import resolve_token_for_url
    return resolve_token_for_url(target_url or repo_url or "", repo_url=repo_url)


def _friendly_repo_name(url: str, index: int = 1) -> str:
    """Derive a clean human-readable repository name when none was explicitly provided."""
    clean = (url or "").strip().rstrip("/\\")
    if not clean:
        return f"Repository {index}"
    if "hecos-project.github.io" in clean.lower() or "hecos-packages" in clean.lower():
        return DEFAULT_REPO_NAME
    if "hecos-elite" in clean.lower():
        return "Hecos Elite"
    gh = re.match(r"^https?://github\.com/([^/]+)/([^/#?]+?)(?:\.git)?$", clean, re.IGNORECASE)
    if gh:
        return f"{gh.group(1)}/{gh.group(2)}"
    if not clean.startswith(("http://", "https://")):
        base = os.path.basename(clean)
        if base.lower() == "index.json":
            parent = os.path.basename(os.path.dirname(clean))
            if parent.lower() in ("store", "packages"):
                parent = os.path.basename(os.path.dirname(os.path.dirname(clean)))
            return parent or f"Local Repo {index}"
        return base or f"Local Repo {index}"
    parsed = urllib.parse.urlparse(clean)
    return parsed.netloc or f"Repository {index}"


def _normalize_repo_key(url: str) -> str:
    """Normalize a repository URL or path for deduplication."""
    clean = (url or "").strip().rstrip("/\\")
    if not clean.startswith(("http://", "https://")):
        if clean.lower().startswith("file:///"):
            clean = clean[8:]
        elif clean.lower().startswith("file://"):
            clean = clean[7:]
        if len(clean) > 2 and clean[0] == "/" and clean[2] == ":":
            clean = clean[1:]
        return os.path.normcase(os.path.normpath(clean))
    return clean.lower()


def get_configured_repositories(config: Optional[Dict[str, Any]] = None) -> List[Dict[str, str]]:
    """
    Return deduplicated list of configured repositories: [{"name": str, "url": str}, ...].
    Combines `hpm.repositories` and `hpm.store_catalog_url` from system.yaml, ensuring
    at least the official repository is present if none are configured.
    """
    cfg = _load_system_config_dict(config)
    hpm_cfg = (cfg.get("hpm") or {}) if isinstance(cfg, dict) else {}

    raw_repos = hpm_cfg.get("repositories") or []
    active_url = str(hpm_cfg.get("store_catalog_url") or "").strip()

    seen: set[str] = set()
    repos: List[Dict[str, str]] = []

    def _add(name: str, url: str) -> None:
        u = (url or "").strip()
        if not u:
            return
        key = _normalize_repo_key(u)
        if key in seen:
            return
        seen.add(key)
        final_name = (name or "").strip() or _friendly_repo_name(u, len(repos) + 1)
        repos.append({"name": final_name, "url": u})

    if isinstance(raw_repos, list):
        for idx, entry in enumerate(raw_repos, start=1):
            if isinstance(entry, str):
                if "|" in entry:
                    parts = entry.split("|", 1)
                    _add(parts[0].strip(), parts[1].strip())
                else:
                    _add(_friendly_repo_name(entry, idx), entry)
            elif isinstance(entry, dict):
                _add(str(entry.get("name") or ""), str(entry.get("url") or ""))
            elif hasattr(entry, "url"):
                _add(str(getattr(entry, "name", "") or ""), str(getattr(entry, "url", "") or ""))

    if active_url:
        _add(_friendly_repo_name(active_url, len(repos) + 1), active_url)

    if not repos:
        _add(DEFAULT_REPO_NAME, DEFAULT_CATALOG_URL)

    return repos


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


def get_ecosystem_snapshot(
    *,
    config: Optional[Dict[str, Any]] = None,
    force_refresh: bool = False,
    allow_network: bool = True,
) -> Dict[str, Any]:
    """
    Build a complete, unified view of the Hecos package ecosystem:
      - Installed & Active HPM packages
      - Installed & Disabled HPM packages
      - Available (uninstalled) packages across ALL configured HPM repositories
      - Active Core built-in modules
      - Repository health & update counts
    """
    now = time.monotonic()
    if not force_refresh and config is None:
        with _MEM_LOCK:
            cached_snap = _SNAPSHOT_MEM_CACHE.get("data")
            if cached_snap is not None and (now - float(_SNAPSHOT_MEM_CACHE.get("ts") or 0.0)) < _MEM_CACHE_TTL_SEC:
                return cached_snap

    sys_cfg = _load_system_config_dict(config)
    aw_cfg = resolve_effective_awareness_config(sys_cfg)
    ttl_sec = int(aw_cfg.catalog_sync_ttl_minutes or 60) * 60
    hecos_dir = get_hecos_pkg_dir()

    # 1. Read installed HPM packages from canonical PackageRegistry (hecos/data/packages.db)
    installed_records: Dict[str, Dict[str, Any]] = {}
    try:
        from hecos.core.package_manager.registry import PackageRegistry
        reg = PackageRegistry(os.path.join(hecos_dir, "data"))
        plugins_cfg = (sys_cfg.get("plugins") or {}) if isinstance(sys_cfg, dict) else {}

        for row in reg.list_all():
            pid = str(row.get("id") or "").strip().lower()
            if not pid:
                continue
            snap = _extract_manifest_dict(row.get("manifest_snapshot"))
            tag = str(snap.get("tag") or row.get("tag") or pid.upper()).upper()

            raw_status = str(row.get("status") or "installed").lower()
            # Respect plugins.yaml enabled=False override if present
            if tag in plugins_cfg and isinstance(plugins_cfg[tag], dict) and "enabled" in plugins_cfg[tag]:
                if not plugins_cfg[tag]["enabled"] and raw_status == "installed":
                    raw_status = "disabled"

            cap = snap.get("capabilities") if isinstance(snap.get("capabilities"), dict) else {}
            installed_records[pid] = {
                "id": pid,
                "name": str(row.get("name") or snap.get("name") or pid),
                "tag": tag,
                "type": str(row.get("type") or snap.get("type") or "plugin"),
                "version": str(row.get("version") or snap.get("version") or "0.0.0"),
                "author": str(row.get("author") or snap.get("author") or "Unknown"),
                "description": str(row.get("description") or snap.get("description") or ""),
                "status": "active" if raw_status == "installed" else ("installed_disabled" if raw_status == "disabled" else raw_status),
                "installed": True,
                "installed_version": str(row.get("version") or snap.get("version") or "0.0.0"),
                "store_version": None,
                "update_available": False,
                "install_path": str(row.get("install_path") or ""),
                "repo_name": "Local Installed",
                "repo_url": "",
                "available_in_repos": [],
                "is_trusted_repo": True,
                "signed": bool(snap.get("signature")),
                "download_url": "",
                "sha256": "",
                "size_bytes": 0,
                "tags": list(snap.get("tags") or []),
                "dependencies": list(snap.get("dependencies") or []),
                "pip_requirements": list(snap.get("pip_requirements") or []),
                "capabilities": {
                    "llm_tools": list(cap.get("llm_tools") or []),
                    "slash_commands": list(cap.get("slash_commands") or []),
                    "has_widget": bool(cap.get("has_widget", False)),
                    "has_config_panel": bool(cap.get("has_config_panel", bool(snap.get("config_panel")))),
                    "has_api_routes": bool(cap.get("has_api_routes", bool((snap.get("config_panel") or {}).get("api_routes_file")))),
                    "has_system_calls": bool(cap.get("has_system_calls", False)),
                    "notes": str(cap.get("notes") or ""),
                },
            }
    except Exception as exc:
        logger.warning(f"[Awareness:Repo] Failed reading PackageRegistry: {exc}")

    # 2. Read Core built-in active modules from core/registry.json (those not already in HPM)
    core_builtin_modules: List[Dict[str, Any]] = []
    try:
        reg_json_path = os.path.join(hecos_dir, "core", "registry.json")
        if os.path.isfile(reg_json_path):
            with open(reg_json_path, "r", encoding="utf-8") as fh:
                core_db = json.load(fh) or {}
            known_tags = {v["tag"].upper() for v in installed_records.values() if v.get("tag")}
            known_ids = set(installed_records.keys())
            for r_tag, r_info in core_db.items():
                t_up = str(r_tag).upper()
                t_low = t_up.lower()
                if t_up in known_tags or t_low in known_ids or f"hpm_{t_low}" in known_ids or not isinstance(r_info, dict):
                    continue
                cmds = r_info.get("commands") if isinstance(r_info.get("commands"), dict) else {}
                core_builtin_modules.append({
                    "id": t_up.lower(),
                    "name": t_up.replace("_", " ").title(),
                    "tag": t_up,
                    "type": "core_builtin",
                    "version": "built-in",
                    "author": "Hecos Core",
                    "description": str(r_info.get("description") or ""),
                    "status": "active",
                    "installed": True,
                    "installed_version": "built-in",
                    "store_version": None,
                    "update_available": False,
                    "repo_name": "Hecos Core",
                    "repo_url": "",
                    "available_in_repos": ["Hecos Core"],
                    "is_trusted_repo": True,
                    "signed": True,
                    "download_url": "",
                    "tags": ["core", "builtin"],
                    "dependencies": [],
                    "pip_requirements": [],
                    "capabilities": {
                        "llm_tools": list(cmds.keys()),
                        "slash_commands": [
                            sc.get("name") or (sc.get("aliases") or [""])[0]
                            for sc in (r_info.get("slash_commands") or [])
                            if isinstance(sc, dict)
                        ],
                        "has_widget": False,
                        "has_config_panel": False,
                        "has_api_routes": False,
                        "has_system_calls": True,
                        "notes": str(r_info.get("routing_instructions") or ""),
                    },
                })
    except Exception as exc:
        logger.debug(f"[Awareness:Repo] Could not read core/registry.json: {exc}")

    # 3. Fetch/load catalogs across ALL configured repositories
    repos = get_configured_repositories(sys_cfg)
    repo_summaries: List[Dict[str, Any]] = []
    merged_packages: Dict[str, Dict[str, Any]] = {k: dict(v) for k, v in installed_records.items()}

    for repo in repos:
        r_name = repo["name"]
        r_url = repo["url"]
        trusted = _is_repo_trusted(r_name, r_url, aw_cfg.trusted_repositories)

        if allow_network:
            cat, is_offline, err = fetch_single_repository_catalog(
                r_url, force_refresh=force_refresh, ttl_seconds=ttl_sec
            )
        else:
            cache_p = _cache_file_for_repo(hecos_dir, r_url)
            cached_only = _load_disk_cache(cache_p, max_age_sec=None)
            if cached_only is not None:
                cat, is_offline, err = cached_only, False, None
            else:
                # Local filesystem catalogs cost zero network — still load them!
                is_loc, _ = resolve_catalog_candidates(r_url)
                if is_loc:
                    cat, is_offline, err = fetch_single_repository_catalog(
                        r_url, force_refresh=False, ttl_seconds=ttl_sec
                    )
                else:
                    cat, is_offline, err = {"packages": []}, True, "Cache cold (network skipped)"

        cat_pkgs = cat.get("packages") if isinstance(cat, dict) and isinstance(cat.get("packages"), list) else []
        repo_summaries.append({
            "name": r_name,
            "url": r_url,
            "trusted": trusted,
            "offline_cached": is_offline,
            "error": err,
            "package_count": len(cat_pkgs),
            "generated_at": cat.get("generated_at", "") if isinstance(cat, dict) else "",
        })

        for spkg in cat_pkgs:
            if not isinstance(spkg, dict):
                continue
            pid = str(spkg.get("id") or "").strip().lower()
            if not pid:
                continue

            s_ver = str(spkg.get("version") or "0.0.0")
            s_cap = spkg.get("capabilities") if isinstance(spkg.get("capabilities"), dict) else {}

            if pid in merged_packages:
                entry = merged_packages[pid]
                if r_name not in entry["available_in_repos"]:
                    entry["available_in_repos"].append(r_name)

                # Prefer newest store version when a package exists in multiple repositories
                prev_store_ver = entry.get("store_version")
                if not prev_store_ver or is_newer_version(s_ver, prev_store_ver):
                    entry["store_version"] = s_ver
                    entry["repo_name"] = r_name
                    entry["repo_url"] = r_url
                    entry["is_trusted_repo"] = trusted
                    entry["download_url"] = str(spkg.get("download_url") or entry.get("download_url") or "")
                    entry["sha256"] = str(spkg.get("sha256") or entry.get("sha256") or "")
                    entry["size_bytes"] = int(spkg.get("size_bytes") or entry.get("size_bytes") or 0)
                    entry["signed"] = bool(entry.get("signed") or spkg.get("sha256") or spkg.get("signature"))

                if entry["installed"]:
                    entry["update_available"] = is_newer_version(
                        entry.get("store_version"), entry.get("installed_version")
                    )

                # Enrich missing capabilities/descriptions from store catalog if local snapshot had empty llm_tools
                if not entry["description"] and spkg.get("description"):
                    entry["description"] = str(spkg["description"])
                if not entry["capabilities"]["llm_tools"] and s_cap.get("llm_tools"):
                    entry["capabilities"]["llm_tools"] = list(s_cap["llm_tools"])
                if not entry["capabilities"]["slash_commands"] and s_cap.get("slash_commands"):
                    entry["capabilities"]["slash_commands"] = list(s_cap["slash_commands"])
                if not entry["capabilities"]["notes"] and s_cap.get("notes"):
                    entry["capabilities"]["notes"] = str(s_cap["notes"])
                if not entry["tags"] and spkg.get("tags"):
                    entry["tags"] = list(spkg["tags"])
            else:
                merged_packages[pid] = {
                    "id": pid,
                    "name": str(spkg.get("name") or pid),
                    "tag": str(spkg.get("tag") or pid.upper()).upper(),
                    "type": str(spkg.get("type") or "plugin"),
                    "version": s_ver,
                    "author": str(spkg.get("author") or "Unknown"),
                    "description": str(spkg.get("description") or ""),
                    "status": "available",
                    "installed": False,
                    "installed_version": None,
                    "store_version": s_ver,
                    "update_available": False,
                    "install_path": "",
                    "repo_name": r_name,
                    "repo_url": r_url,
                    "available_in_repos": [r_name],
                    "is_trusted_repo": trusted,
                    "signed": True,  # Official .hpkg store archives carry Ed25519 manifest signatures; verified at install time
                    "download_url": str(spkg.get("download_url") or ""),
                    "sha256": str(spkg.get("sha256") or ""),
                    "size_bytes": int(spkg.get("size_bytes") or 0),
                    "changelog": str(spkg.get("changelog") or ""),
                    "homepage": str(spkg.get("homepage") or ""),
                    "tags": list(spkg.get("tags") or []),
                    "dependencies": list(spkg.get("dependencies") or []),
                    "pip_requirements": list(spkg.get("pip_requirements") or []),
                    "capabilities": {
                        "llm_tools": list(s_cap.get("llm_tools") or []),
                        "slash_commands": list(s_cap.get("slash_commands") or []),
                        "has_widget": bool(s_cap.get("has_widget", False)),
                        "has_config_panel": bool(s_cap.get("has_config_panel", False)),
                        "has_api_routes": bool(s_cap.get("has_api_routes", False)),
                        "has_system_calls": bool(s_cap.get("has_system_calls", False)),
                        "notes": str(s_cap.get("notes") or ""),
                    },
                }

    all_hpm_list = sorted(merged_packages.values(), key=lambda x: str(x.get("name") or "").lower())

    counts = {
        "repositories": len(repo_summaries),
        "core_builtin": len(core_builtin_modules),
        "installed_active": sum(1 for p in all_hpm_list if p["status"] == "active"),
        "installed_disabled": sum(1 for p in all_hpm_list if p["status"] == "installed_disabled"),
        "available_uninstalled": sum(1 for p in all_hpm_list if p["status"] == "available"),
        "updates_available": sum(1 for p in all_hpm_list if p.get("update_available")),
        "total_hpm_known": len(all_hpm_list),
    }

    snapshot = {
        "generated_at": time.time(),
        "repositories": repo_summaries,
        "packages": all_hpm_list,
        "core_builtins": core_builtin_modules,
        "counts": counts,
    }

    if config is None:
        with _MEM_LOCK:
            _SNAPSHOT_MEM_CACHE["ts"] = time.monotonic()
            _SNAPSHOT_MEM_CACHE["data"] = snapshot

    return snapshot
