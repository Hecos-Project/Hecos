"""
routes_packages_store.py
─────────────────────────────────────────────────────────────────────────────
Hecos Package Manager — Remote Store API

Endpoints:
  GET  /api/hpm/store/catalog         Fetch & cache the remote package catalog
  GET  /api/hpm/store/tags            List available Git tags for a GitHub store repo
  GET  /api/hpm/store/search?q=term   Filter catalog by search term
  GET  /api/hpm/store/check-updates   Compare installed versions vs catalog
  POST /api/hpm/store/install         Download a .hpkg from URL and install it

Catalog source: https://hecos-project.github.io/store/index.json
Cache TTL:      3600 seconds (1 hour), stored in hecos/data/store_cache.json
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import os
import json
import time
import tempfile
import threading
import queue
import urllib.request
import urllib.error
import urllib.parse
from flask import jsonify, request, Response, stream_with_context
from flask_login import login_required

from hecos.core.logging import logger
from hecos.modules.web_ui.routes_packages_helpers import (
    _get_hpm_components,
    _hpm_event_broadcast,
    _refresh_jinja_loader,
    add_to_pending_restart,
    _PENDING_RESTART_TYPES,
)
from hecos.modules.web_ui.routes_packages_store_refs import (
    TAG_CATALOG_TIMEOUT_SECONDS,
    build_ref_catalog_candidates,
    extract_github_owner_repo,
    fetch_repo_tags,
    ref_cache_path,
    rewrite_catalog_urls_for_ref,
    sanitize_git_ref,
)


class _RefNotFoundError(RuntimeError):
    """Raised when a requested Git tag/branch does not exist or has no catalog JSON."""

# ── Configuration ────────────────────────────────────────────────────────────

CATALOG_URL = "https://hecos-project.github.io/store/index.json"
CACHE_TTL_SECONDS = 3600  # 1 hour
DOWNLOAD_TIMEOUT_SECONDS = 60

# ── Internal helpers ─────────────────────────────────────────────────────────

def _cache_path(hecos_src: str, repo_url: str | None = None) -> str:
    """Return the path of the local store cache file for a specific repo URL."""
    if not repo_url or repo_url == CATALOG_URL:
        return os.path.join(hecos_src, "data", "store_cache.json")
    import hashlib
    clean_url = repo_url.strip().rstrip("/")
    h = hashlib.sha256(clean_url.encode("utf-8")).hexdigest()[:12]
    return os.path.join(hecos_src, "data", f"store_cache_{h}.json")


def _load_cache(cache_file: str, allow_stale: bool = False) -> dict | None:
    """Load the cached catalog if it exists (and has not expired unless allow_stale=True)."""
    try:
        if not os.path.isfile(cache_file):
            return None
        with open(cache_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        if allow_stale or (time.time() - data.get("cached_at", 0) < CACHE_TTL_SECONDS):
            return data
        return None
    except Exception:
        return None


def _save_cache(cache_file: str, catalog: dict) -> None:
    """Persist the catalog to disk with a timestamp."""
    try:
        os.makedirs(os.path.dirname(cache_file), exist_ok=True)
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump({**catalog, "cached_at": time.time()}, f, indent=2)
    except Exception as e:
        logger.warning(f"[HPM:Store] Could not write cache: {e}")


def _resolve_catalog_candidates(url: str) -> tuple[bool, list[str]]:
    """
    Given a user input URL or local path, determine if it is local or remote,
    and return candidate paths/URLs to attempt.
    Supports:
      - GitHub repo URLs (e.g. https://github.com/owner/repo)
      - Direct JSON URLs (e.g. https://raw.githubusercontent.com/.../index.json)
      - Local directory paths (e.g. C:\\Hecos-Elite)
      - Local file paths (e.g. C:\\Hecos-Elite\\store\\index.json)
    """
    cleaned = url.strip()
    if not cleaned.startswith(("http://", "https://")):
        local_path = cleaned
        if local_path.startswith("file:///"):
            local_path = local_path[8:]
        elif local_path.startswith("file://"):
            local_path = local_path[7:]
        if len(local_path) > 2 and local_path[0] == '/' and local_path[2] == ':':
            local_path = local_path[1:]
        
        if os.path.isdir(local_path):
            candidates = [
                os.path.join(local_path, "store", "index.json"),
                os.path.join(local_path, "packages", "index.json"),
                os.path.join(local_path, "index.json"),
            ]
            valid_cands = [c for c in candidates if os.path.isfile(c)]
            if valid_cands:
                return True, valid_cands
            return True, candidates
        return True, [local_path]

    import re
    gh_match = re.match(r"^https?://github\.com/([^/]+)/([^/#?]+?)(?:\.git)?/?$", cleaned, re.IGNORECASE)
    if gh_match:
        owner = gh_match.group(1)
        repo = gh_match.group(2)
        urls = [
            f"https://raw.githubusercontent.com/{owner}/{repo}/main/store/index.json",
            f"https://raw.githubusercontent.com/{owner}/{repo}/main/packages/index.json",
            f"https://raw.githubusercontent.com/{owner}/{repo}/main/index.json",
            f"https://raw.githubusercontent.com/{owner}/{repo}/master/store/index.json",
            f"https://raw.githubusercontent.com/{owner}/{repo}/master/packages/index.json",
            f"https://{owner}.github.io/{repo}/store/index.json",
            f"https://{owner}.github.io/{repo}/index.json",
            cleaned,
        ]
        return False, urls

    urls = [cleaned]
    if cleaned == CATALOG_URL:
        urls.append("https://raw.githubusercontent.com/Hecos-Project/Hecos-Packages/main/store/index.json")
    else:
        # Fallback for private GitHub repos pasted in *.github.io/<repo>/... format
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


def _read_local_github_token(target_url: str | None = None, repo_url: str | None = None) -> str:
    """Resolve the per-repository token strictly scoped to `target_url` / `repo_url`."""
    from hecos.core.package_manager.repo_auth import resolve_token_for_url
    return resolve_token_for_url(target_url or repo_url or "", repo_url=repo_url)


def _fetch_remote_catalog(cfg_mgr, custom_url: str | None = None) -> dict:
    """Download the catalog JSON from the configured store URL or custom URL."""
    url = (custom_url or (cfg_mgr.get("hpm.store_catalog_url") if cfg_mgr else None) or CATALOG_URL).strip()
    logger.info(f"[HPM:Store] Attempting to fetch remote catalog from: {url}")
    
    is_local, candidates = _resolve_catalog_candidates(url)

    if is_local:
        last_err = None
        for cand in candidates:
            if os.path.isfile(cand):
                try:
                    with open(cand, "r", encoding="utf-8") as f:
                        cat = json.load(f)
                    # Resolve relative download_urls to absolute local file paths
                    if isinstance(cat, dict) and "packages" in cat and isinstance(cat["packages"], list):
                        cand_dir = os.path.dirname(os.path.abspath(cand))
                        for pkg in cat["packages"]:
                            dl = pkg.get("download_url")
                            if dl and not dl.startswith(("http://", "https://", "file://")):
                                pkg["download_url"] = os.path.normpath(os.path.join(cand_dir, dl))
                    return cat
                except Exception as e:
                    last_err = e
                    continue
        logger.error(f"[HPM:Store] Could not read local catalog at {url}: {last_err or 'File not found'}")
        raise FileNotFoundError(f"Could not read local catalog at '{url}'. Attempted candidates: {candidates}. Error: {last_err}")

    # Prepare robust SSL context (useful on some Windows setups or proxies)
    import ssl
    try:
        ctx = ssl.create_default_context()
    except Exception:
        ctx = ssl._create_unverified_context()

    from hecos.core.package_manager.repo_auth import resolve_token_for_url, build_auth_header

    base_headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*"
    }

    last_error = None
    for attempt_url in candidates:
        try:
            logger.debug(f"[HPM:Store] Probing catalog URL: {attempt_url}...")
            curr_headers = dict(base_headers)
            tok = resolve_token_for_url(attempt_url, repo_url=url)
            if tok:
                curr_headers.update(build_auth_header(attempt_url, tok))

            req = urllib.request.Request(
                attempt_url,
                headers=curr_headers,
            )
            with urllib.request.urlopen(req, timeout=12, context=ctx) as resp:
                status_code = resp.getcode()
                raw_data = resp.read()
                logger.info(f"[HPM:Store] Response {status_code} from {attempt_url}. Size: {len(raw_data)} bytes")
                
                try:
                    cat = json.loads(raw_data.decode("utf-8"))
                    # If packages have relative download_url, resolve them relative to attempt_url
                    if isinstance(cat, dict) and "packages" in cat and isinstance(cat["packages"], list):
                        for pkg in cat["packages"]:
                            dl = pkg.get("download_url")
                            if dl and not dl.startswith(("http://", "https://", "file://")):
                                pkg["download_url"] = urllib.parse.urljoin(attempt_url, dl)
                    return cat
                except json.JSONDecodeError as je:
                    logger.debug(f"[HPM:Store] JSON decode failed for {attempt_url}. Error: {je}")
                    last_error = je
                    continue

        except urllib.error.HTTPError as he:
            logger.debug(f"[HPM:Store] HTTP Error {he.code} fetching {attempt_url}: {he.reason}")
            last_error = he
        except urllib.error.URLError as ue:
            logger.debug(f"[HPM:Store] URL Error fetching {attempt_url}: {ue.reason}")
            last_error = ue
        except Exception as e:
            logger.debug(f"[HPM:Store] Unexpected error fetching {attempt_url}: {e}")
            last_error = e

    raise RuntimeError(f"All attempts to fetch catalog failed for {url}. Last error: {last_error}")


def _fetch_remote_catalog_for_ref(owner: str, repo: str, ref: str, repo_url: str) -> dict:
    """Fetch a catalog snapshot pinned to a Git tag/branch and rewrite asset URLs."""
    import ssl
    try:
        ctx = ssl.create_default_context()
    except Exception:
        ctx = ssl._create_unverified_context()

    from hecos.core.package_manager.repo_auth import resolve_token_for_url, build_auth_header

    base_headers = {
        "User-Agent": "Hecos-HPM/1.0",
        "Accept": "application/json, text/plain, */*",
    }
    candidates = build_ref_catalog_candidates(owner, repo, ref)
    saw_network_error = None
    saw_404 = False

    for attempt_url in candidates:
        try:
            curr_headers = dict(base_headers)
            tok = resolve_token_for_url(attempt_url, repo_url=repo_url)
            if tok:
                curr_headers.update(build_auth_header(attempt_url, tok))
            req = urllib.request.Request(attempt_url, headers=curr_headers)
            with urllib.request.urlopen(req, timeout=TAG_CATALOG_TIMEOUT_SECONDS, context=ctx) as resp:
                raw_data = resp.read()
                cat = json.loads(raw_data.decode("utf-8"))
                if isinstance(cat, dict) and "packages" in cat and isinstance(cat["packages"], list):
                    for pkg in cat["packages"]:
                        dl = pkg.get("download_url")
                        if dl and not dl.startswith(("http://", "https://", "file://")):
                            pkg["download_url"] = urllib.parse.urljoin(attempt_url, dl)
                return rewrite_catalog_urls_for_ref(cat, owner, repo, ref)
        except urllib.error.HTTPError as he:
            if he.code == 404:
                saw_404 = True
            else:
                saw_network_error = he
            logger.debug(f"[HPM:Store] HTTP {he.code} fetching ref '{ref}' at {attempt_url}: {he.reason}")
        except json.JSONDecodeError as je:
            saw_network_error = je
            logger.debug(f"[HPM:Store] Invalid JSON for ref '{ref}' at {attempt_url}: {je}")
        except Exception as exc:
            saw_network_error = exc
            logger.debug(f"[HPM:Store] Error fetching ref '{ref}' at {attempt_url}: {exc}")

    if saw_404 and saw_network_error is None:
        raise _RefNotFoundError(
            f"Tag or branch '{ref}' was not found on {owner}/{repo} (or has no store/index.json)."
        )
    raise RuntimeError(f"Could not fetch catalog for tag '{ref}' on {owner}/{repo}: {saw_network_error or 'not found'}")


def _resolve_catalog_request(hecos_src: str, cfg_mgr, log, repo_url: str, raw_ref: str | None, force: bool = False):
    """
    Validate `raw_ref`, load/cache the catalog (isolated per ref), and return either:
      (catalog, offline, active_ref, error_response_tuple_or_None)
    """
    active_ref, ref_err = sanitize_git_ref(raw_ref)
    if ref_err:
        return None, False, "main", (
            jsonify({
                "ok": False,
                "invalid_ref": True,
                "requested_ref": str(raw_ref or "").strip(),
                "fallback_ref": "main",
                "error": ref_err,
                "repo_url": repo_url,
            }),
            400,
        )

    is_snapshot = active_ref != "main"
    gh_info = None
    if is_snapshot:
        gh_info = extract_github_owner_repo(repo_url)
        if gh_info is None:
            return None, False, "main", (
                jsonify({
                    "ok": False,
                    "unsupported_ref": True,
                    "requested_ref": active_ref,
                    "fallback_ref": "main",
                    "error": "Tag selection is only available for GitHub repositories.",
                    "repo_url": repo_url,
                }),
                400,
            )
        cache_file = ref_cache_path(hecos_src, repo_url, active_ref)
    else:
        cache_file = _cache_path(hecos_src, repo_url)

    offline = False
    catalog = None if force else _load_cache(cache_file)

    if catalog is None:
        try:
            if is_snapshot and gh_info is not None:
                catalog = _fetch_remote_catalog_for_ref(gh_info[0], gh_info[1], active_ref, repo_url)
            else:
                catalog = _fetch_remote_catalog(cfg_mgr, custom_url=repo_url)
            _save_cache(cache_file, catalog)
        except _RefNotFoundError as rnf:
            log.info(f"[HPM:Store] Ref not found for {repo_url}@{active_ref}: {rnf}")
            return None, False, active_ref, (
                jsonify({
                    "ok": False,
                    "ref_not_found": True,
                    "requested_ref": active_ref,
                    "fallback_ref": "main",
                    "error": str(rnf),
                    "repo_url": repo_url,
                }),
                404,
            )
        except Exception as e:
            log.warning(f"[HPM:Store] Remote fetch failed for {repo_url}@{active_ref}: {e} — serving cache if available")
            catalog = _load_cache(cache_file, allow_stale=True)
            if catalog is None:
                return None, True, active_ref, (
                    jsonify({
                        "ok": False,
                        "offline": True,
                        "requested_ref": active_ref,
                        "fallback_ref": "main",
                        "error": str(e),
                        "repo_url": repo_url,
                    }),
                    503,
                )
            offline = True

    return catalog, offline, active_ref, None


def _is_newer_version(remote_ver: str | None, local_ver: str | None) -> bool:
    """Return True if remote_ver is strictly newer than local_ver via SemVer comparison."""
    if not remote_ver or not local_ver:
        return False
    r_str = str(remote_ver).strip()
    l_str = str(local_ver).strip()
    if r_str == l_str or l_str.lower() in ("built-in", "unknown"):
        return False
    try:
        from packaging.version import Version
        return Version(r_str.lstrip("vV")) > Version(l_str.lstrip("vV"))
    except Exception:
        try:
            import re
            r_parts = [int(x) for x in re.findall(r"\d+", r_str)]
            l_parts = [int(x) for x in re.findall(r"\d+", l_str)]
            return r_parts > l_parts
        except Exception:
            return False


def _enrich_catalog(catalog: dict, registry) -> dict:
    """
    Enrich each catalog entry with local installation state:
      - installed: bool
      - installed_version: str | None
      - update_available: bool
    """
    installed_map: dict[str, str] = {}
    try:
        for pkg in registry.list_all():
            installed_map[pkg["id"]] = pkg.get("version", "")
    except Exception:
        pass

    enriched = []
    for pkg in catalog.get("packages", []):
        pid = pkg.get("id", "")
        inst_ver = installed_map.get(pid)
        pkg = dict(pkg)  # copy, don't mutate
        pkg["installed"] = inst_ver is not None
        pkg["installed_version"] = inst_ver
        pkg["update_available"] = (
            inst_ver is not None and _is_newer_version(pkg.get("version", ""), inst_ver)
        )
        enriched.append(pkg)

    return {**catalog, "packages": enriched}


def _download_hpkg(url: str, dest_dir: str, gh_token: str | None = None, on_progress=None) -> str:
    """
    Download a .hpkg file from a URL or copy from local path into dest_dir.
    Reports progress via on_progress(bytes_done, total_bytes).
    Returns the local file path.
    """
    filename = url.split("/")[-1].split("?")[0] or "package.hpkg"
    dest_path = os.path.join(dest_dir, filename)

    if not url.startswith("http"):
        local_path = url
        if local_path.startswith("file:///"):
            local_path = local_path[8:]
        elif local_path.startswith("file://"):
            local_path = local_path[7:]
        if len(local_path) > 2 and local_path[0] == '/' and local_path[2] == ':':
            local_path = local_path[1:]
        import shutil
        shutil.copy2(local_path, dest_path)
        if on_progress and os.path.exists(dest_path):
            sz = os.path.getsize(dest_path)
            on_progress(sz, sz)
        return dest_path

    from hecos.core.package_manager.repo_auth import build_auth_header
    headers = {"User-Agent": "Hecos-HPM/1.0"}
    if gh_token:
        headers.update(build_auth_header(url, gh_token))

    req = urllib.request.Request(
        url,
        headers=headers,
    )
    with urllib.request.urlopen(req, timeout=DOWNLOAD_TIMEOUT_SECONDS) as resp:
        content_length = resp.headers.get("Content-Length")
        total_size = int(content_length) if content_length and content_length.isdigit() else 0
        done_size = 0
        with open(dest_path, "wb") as out:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)
                done_size += len(chunk)
                if on_progress:
                    on_progress(done_size, total_size)

    return dest_path


# ── Route Registration ────────────────────────────────────────────────────────

def register_store_routes(app, _hecos_src: str, cfg_mgr, log):

    # ── GET /api/hpm/store/tags ───────────────────────────────────────────────
    @app.route("/api/hpm/store/tags", methods=["GET"])
    @login_required
    def api_hpm_store_tags():
        """List available Git tags for a GitHub-backed store repository."""
        force = request.args.get("refresh", "0") == "1"
        repo_url = request.args.get("repo_url") or request.args.get("url")
        if not repo_url and cfg_mgr:
            repo_url = cfg_mgr.get("hpm.store_catalog_url")
        repo_url = (repo_url or CATALOG_URL).strip()
        result = fetch_repo_tags(_hecos_src, repo_url, force=force)
        result["repo_url"] = repo_url
        return jsonify(result)

    # ── GET /api/hpm/store/catalog ────────────────────────────────────────────
    @app.route("/api/hpm/store/catalog", methods=["GET"])
    @login_required
    def api_hpm_store_catalog():
        """
        Return the enriched remote package catalog.
        Serves from local cache if fresh (< 1 hour old).
        Force-refresh by passing ?refresh=1.
        Select repository by passing ?repo_url=...
        Select Git tag/snapshot by passing ?ref=... (defaults to "main").
        """
        force = request.args.get("refresh", "0") == "1"
        raw_ref = request.args.get("ref")
        repo_url = request.args.get("repo_url") or request.args.get("url")
        if not repo_url and cfg_mgr:
            repo_url = cfg_mgr.get("hpm.store_catalog_url")
        repo_url = (repo_url or CATALOG_URL).strip()

        registry, _, _ = _get_hpm_components(_hecos_src)
        catalog, offline, active_ref, err_resp = _resolve_catalog_request(
            _hecos_src, cfg_mgr, log, repo_url, raw_ref, force=force
        )
        if err_resp is not None:
            return err_resp

        enriched = _enrich_catalog(catalog, registry)
        return jsonify({
            "ok": True,
            "offline": offline,
            "catalog": enriched,
            "repo_url": repo_url,
            "active_ref": active_ref,
            "is_snapshot": active_ref != "main",
        })

    # ── GET /api/hpm/store/search ─────────────────────────────────────────────
    @app.route("/api/hpm/store/search", methods=["GET"])
    @login_required
    def api_hpm_store_search():
        """
        Filter the catalog by a search query (name, description, tags, author).
        Query params:
          q         - search term
          type      - filter by module type (plugin, widget, app, persona, theme, ...)
          repo_url  - repository url
          ref       - optional Git tag/snapshot (defaults to "main")
        """
        query = request.args.get("q", "").strip().lower()
        type_filter = request.args.get("type", "").strip().lower()
        raw_ref = request.args.get("ref")
        repo_url = request.args.get("repo_url") or request.args.get("url")
        if not repo_url and cfg_mgr:
            repo_url = cfg_mgr.get("hpm.store_catalog_url")
        repo_url = (repo_url or CATALOG_URL).strip()

        registry, _, _ = _get_hpm_components(_hecos_src)
        catalog, _, active_ref, err_resp = _resolve_catalog_request(
            _hecos_src, cfg_mgr, log, repo_url, raw_ref, force=False
        )
        if err_resp is not None:
            return err_resp

        enriched = _enrich_catalog(catalog, registry)
        packages = enriched.get("packages", [])

        if type_filter:
            packages = [p for p in packages if p.get("type", "") == type_filter]

        if query:
            def _matches(pkg):
                haystack = " ".join([
                    pkg.get("name", ""),
                    pkg.get("description", ""),
                    pkg.get("author", ""),
                    " ".join(pkg.get("tags", [])),
                ]).lower()
                return query in haystack
            packages = [p for p in packages if _matches(p)]

        return jsonify({
            "ok": True,
            "packages": packages,
            "total": len(packages),
            "repo_url": repo_url,
            "active_ref": active_ref,
            "is_snapshot": active_ref != "main",
        })

    # ── GET /api/hpm/store/check-updates ──────────────────────────────────────
    @app.route("/api/hpm/store/check-updates", methods=["GET"])
    @login_required
    def api_hpm_store_check_updates():
        """
        Compare installed package versions against the remote catalog.
        Returns packages that have an update available.
        """
        raw_ref = request.args.get("ref")
        repo_url = request.args.get("repo_url") or request.args.get("url")
        if not repo_url and cfg_mgr:
            repo_url = cfg_mgr.get("hpm.store_catalog_url")
        repo_url = (repo_url or CATALOG_URL).strip()

        registry, _, _ = _get_hpm_components(_hecos_src)
        catalog, _, active_ref, err_resp = _resolve_catalog_request(
            _hecos_src, cfg_mgr, log, repo_url, raw_ref, force=False
        )
        if err_resp is not None:
            return err_resp

        enriched = _enrich_catalog(catalog, registry)
        updates = [p for p in enriched.get("packages", []) if p.get("update_available")]
        return jsonify({
            "ok": True,
            "updates": updates,
            "count": len(updates),
            "repo_url": repo_url,
            "active_ref": active_ref,
            "is_snapshot": active_ref != "main",
        })

    # ── POST /api/hpm/store/install ────────────────────────────────────────────
    @app.route("/api/hpm/store/install", methods=["POST"])
    @login_required
    def api_hpm_store_install():
        """
        Download a .hpkg from a remote URL and install it.
        Body JSON: { "id": "package_id", "download_url": "https://..." }
        Returns a streaming SSE response with progress events.
        """
        body = request.get_json(silent=True) or {}
        pkg_id = body.get("id", "").strip()
        download_url = body.get("download_url", "").strip()
        repo_url = (body.get("repo_url") or "").strip() or None

        if not pkg_id or not download_url:
            return jsonify({"ok": False, "error": "id and download_url are required"}), 400

        allow_unsigned = body.get("allow_unsigned", False)
        skip_dep_check = body.get("skip_dep_check", False)

        def _sse(event: str, data: dict) -> str:
            return f"event: {event}\ndata: {json.dumps(data)}\n\n"

        def generate():
            yield _sse("progress", {"step": "download", "message": f"Downloading {pkg_id}..."})

            try:
                with tempfile.TemporaryDirectory(prefix="hecos_hpm_store_") as tmpdir:
                    registry, installer, _ = _get_hpm_components(_hecos_src)
                    was_installed = registry.get(pkg_id) is not None
                    q = queue.Queue()

                    def _dl_progress(done, tot):
                        pct = round(done / tot * 100, 1) if tot > 0 else 0
                        scaled = round(pct * 0.35, 1)
                        msg = f"Downloading package ({done // 1024} KB" + (f" / {tot // 1024} KB - {pct:.0f}%)" if tot > 0 else ")")
                        q.put(("hpm:progress", {
                            "step": "download",
                            "bytes_done": done,
                            "bytes_total": tot,
                            "percent": scaled,
                            "message": msg
                        }))

                    original_cb = installer._event_callback
                    def _hpm_event_cb(evt_name, payload):
                        # Map installer phases to 35% - 95%
                        if evt_name == "hpm:progress" and isinstance(payload, dict):
                            step = payload.get("step")
                            if step == "validation": payload["percent"] = 40
                            elif step == "signature": payload["percent"] = 45
                            elif step == "dependencies": payload["percent"] = 55
                            elif step == "pip_progress":
                                pip_p = payload.get("percent", 0)
                                payload["percent"] = round(55 + (pip_p * 0.25), 1)
                            elif step == "extract": payload["percent"] = 80
                            elif step == "copy_code": payload["percent"] = 85
                            elif step == "register": payload["percent"] = 92
                            elif step == "hooks": payload["percent"] = 96
                        q.put((evt_name, payload))
                        if original_cb:
                            original_cb(evt_name, payload)

                    installer._event_callback = _hpm_event_cb

                    result_box = []
                    def _worker():
                        try:
                            gh_token = _read_local_github_token(download_url, repo_url=repo_url)
                            hpkg_path = _download_hpkg(download_url, tmpdir, gh_token=gh_token, on_progress=_dl_progress)
                            q.put(("hpm:progress", {"step": "install", "percent": 38, "message": "Extracting package files..."}))
                            res = installer.install_file(
                                hpkg_path=hpkg_path,
                                require_signature=not allow_unsigned,
                                skip_dep_check=skip_dep_check,
                            )
                            result_box.append(res)
                        except Exception as e:
                            result_box.append(e)
                        finally:
                            q.put(None)

                    t = threading.Thread(target=_worker)
                    t.start()

                    # Pump events from the queue and yield them to the frontend
                    while True:
                        msg = q.get()
                        if msg is None:
                            break
                        
                        evt_name, payload = msg
                        if evt_name == "hpm:progress":
                            yield _sse("progress", payload)
                        elif evt_name == "hpm:error":
                            yield _sse("error", payload)
                        else:
                            yield _sse(evt_name.replace("hpm:", ""), payload)

                    t.join()
                    
                    # Restore the original callback to not break the singleton
                    installer._event_callback = original_cb
                    
                    if not result_box:
                        yield _sse("error", {"message": "Installation thread crashed unexpectedly without a result."})
                        return
                        
                    result = result_box[0]
                    if isinstance(result, Exception):
                        yield _sse("error", {"message": f"Installation failed: {result}"})
                        return

                    if not result.success:
                        missing = result.dep_report.missing_packages if result.dep_report else []
                        yield _sse("error", {
                            "message": result.error or "Unknown error",
                            "missing_deps": missing,
                        })
                        return

                    _refresh_jinja_loader(app)
                    _hpm_event_broadcast("hpm:installed", {"id": pkg_id})
                    
                    pkg_meta = registry.get(pkg_id) or {}
                    snap = pkg_meta.get("manifest_snapshot", {})
                    if isinstance(snap, str):
                        try:
                            import json as _j
                            snap = _j.loads(snap)
                        except: snap = {}
                    panel_id = (snap.get("config_panel") or {}).get("tab_id") or pkg_id

                    pip_installed = result.dep_report.pip_installed if result.dep_report else []
                    pip_failures = result.dep_report.pip_failures if result.dep_report else []

                    # ── Determine if this package requires a restart ──────────────────
                    pkg_type = pkg_meta.get("type", "plugin")
                    has_api_routes = bool((snap.get("config_panel") or {}).get("api_routes_file"))
                    needs_restart = pkg_type in _PENDING_RESTART_TYPES or has_api_routes
                    if needs_restart:
                        add_to_pending_restart(pkg_id)
                    try:
                        from hecos.modules.web_ui.routes_config_core import clear_hpm_panel_cache
                        clear_hpm_panel_cache()
                    except Exception:
                        pass
                    try:
                        from hecos.modules.web_ui.routes_packages_install import _invalidate_all_caches
                        _invalidate_all_caches()
                    except Exception:
                        try:
                            from hecos.modules.web_ui.routes_packages_list import invalidate_packages_cache
                            invalidate_packages_cache()
                        except Exception:
                            pass
                    # ─────────────────────────────────────────────────────────────────

                    yield _sse("done", {
                        "message": "Installed successfully!", 
                        "id": pkg_id,
                        "name": pkg_meta.get("name", pkg_id),
                        "type": pkg_meta.get("type", ""),
                        "install_path": pkg_meta.get("install_path", ""),
                        "config_panel": panel_id if snap.get("config_panel") else "",
                        "pip_installed": pip_installed,
                        "pip_failures": pip_failures,
                        "requires_restart": needs_restart,
                        "is_update": was_installed,
                    })

            except Exception as e:
                log.error(f"[HPM:Store] Unexpected error during store install of '{pkg_id}': {e}")
                yield _sse("error", {"message": f"Unexpected error: {e}"})

        return Response(
            stream_with_context(generate()),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )
