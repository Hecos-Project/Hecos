"""
routes_packages_store_refs.py
─────────────────────────────────────────────────────────────────────────────
Hecos Package Manager — Git Tag / Snapshot Reference Helpers for Remote Store

Provides:
  - Strict Git ref sanitization (prevents traversal, injection, bad chars)
  - GitHub owner/repo detection for official and third-party GitHub repos
  - Resilient GitHub Tags fetching with local disk cache & offline fallback
  - Per-ref catalog cache path isolation (never poisons the default `main` cache)
  - Raw URL rewriting (`/main/` or `/master/` -> `/<ref>/`) for snapshot downloads
─────────────────────────────────────────────────────────────────────────────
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
from typing import Any

from hecos.core.logging import logger
from hecos.core.package_manager.repo_auth import build_auth_header, resolve_token_for_url

OFFICIAL_GITHUB_OWNER = "Hecos-Project"
OFFICIAL_GITHUB_REPO = "Hecos-Packages"
OFFICIAL_CATALOG_URL = "https://hecos-project.github.io/store/index.json"

TAGS_CACHE_TTL_SECONDS = 900  # 15 minutes
TAGS_FETCH_TIMEOUT_SECONDS = 5
TAG_CATALOG_TIMEOUT_SECONDS = 8
MAX_TAGS_FETCHED = 30
MAX_REF_LENGTH = 128

_REF_ALLOWED_RE = re.compile(r"^[A-Za-z0-9._/\-]+$")
_GITHUB_HOST_PATTERNS = (
    re.compile(r"^https?://(?:www\.)?github\.com/([^/]+)/([^/#?]+?)(?:\.git)?(?:/.*)?$", re.IGNORECASE),
    re.compile(r"^https?://raw\.githubusercontent\.com/([^/]+)/([^/#?]+)(?:/.*)?$", re.IGNORECASE),
    re.compile(r"^https?://api\.github\.com/repos/([^/]+)/([^/#?]+)(?:/.*)?$", re.IGNORECASE),
)
_GITHUB_PAGES_RE = re.compile(
    r"^https?://([^./]+)\.github\.io/([^/#?]+)(/[^#?]*)?$",
    re.IGNORECASE,
)


def sanitize_git_ref(raw_ref: str | None) -> tuple[str, str | None]:
    """
    Validate and normalize a Git tag/branch reference.

    Returns:
      (clean_ref, None) on success — empty/None/"main"/"latest" normalize to "main".
      ("", error_message) on invalid input.
    """
    if raw_ref is None:
        return "main", None
    cleaned = str(raw_ref).strip()
    if not cleaned or cleaned.lower() in ("main", "latest"):
        return "main", None

    if len(cleaned) > MAX_REF_LENGTH:
        return "", f"Tag/ref is too long (max {MAX_REF_LENGTH} characters)."
    if "://" in cleaned or any(ch.isspace() for ch in cleaned):
        return "", "Tag/ref cannot contain spaces or URL schemes."
    if not _REF_ALLOWED_RE.match(cleaned):
        return "", "Tag/ref contains unsupported characters (allowed: letters, numbers, '.', '_', '-', '/')."
    if (
        cleaned.startswith(("-", "/", "."))
        or cleaned.endswith(("/", ".", ".lock"))
        or ".." in cleaned
        or "//" in cleaned
        or "/." in cleaned
        or "./" in cleaned
        or "@{" in cleaned
    ):
        return "", f"Invalid Git tag/ref syntax: '{cleaned}'."
    return cleaned, None


def extract_github_owner_repo(repo_url: str | None) -> tuple[str, str] | None:
    """
    Return (owner, repo) if `repo_url` maps to a GitHub repository, else None.
    Local paths and non-GitHub URLs cleanly return None.
    """
    cleaned = (repo_url or "").strip().rstrip("/")
    if not cleaned:
        return OFFICIAL_GITHUB_OWNER, OFFICIAL_GITHUB_REPO
    if not cleaned.lower().startswith(("http://", "https://")):
        return None
    if cleaned.lower() == OFFICIAL_CATALOG_URL.lower():
        return OFFICIAL_GITHUB_OWNER, OFFICIAL_GITHUB_REPO

    for pat in _GITHUB_HOST_PATTERNS:
        m = pat.match(cleaned)
        if m:
            owner = m.group(1).strip()
            repo = m.group(2).strip()
            if repo.lower().endswith(".git"):
                repo = repo[:-4]
            if owner and repo:
                return owner, repo

    pm = _GITHUB_PAGES_RE.match(cleaned)
    if pm:
        owner = pm.group(1).strip()
        seg = pm.group(2).strip()
        sub = (pm.group(3) or "").strip()
        if seg.lower() in ("store", "packages", "index.json") or not sub:
            if owner.lower() == OFFICIAL_GITHUB_OWNER.lower():
                return OFFICIAL_GITHUB_OWNER, OFFICIAL_GITHUB_REPO
            return None
        return owner, seg

    return None


def _tags_cache_path(hecos_src: str, owner: str, repo: str) -> str:
    key = f"{owner.lower()}/{repo.lower()}"
    h = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    return os.path.join(hecos_src, "data", f"store_tags_{h}.json")


def ref_cache_path(hecos_src: str, repo_url: str, ref: str) -> str:
    """Return an isolated disk cache path for a specific `(repo_url, ref)` pair."""
    clean_url = (repo_url or OFFICIAL_CATALOG_URL).strip().rstrip("/")
    key = f"{clean_url}@@{ref}"
    h = hashlib.sha256(key.encode("utf-8")).hexdigest()[:14]
    return os.path.join(hecos_src, "data", f"store_cache_ref_{h}.json")


def _read_json_file(path: str) -> dict[str, Any] | None:
    try:
        if not os.path.isfile(path):
            return None
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _write_json_file(path: str, payload: dict[str, Any]) -> None:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
    except Exception as exc:
        logger.debug(f"[HPM:StoreRefs] Could not write cache {path}: {exc}")


def _ssl_context() -> ssl.SSLContext:
    try:
        return ssl.create_default_context()
    except Exception:
        return ssl._create_unverified_context()


def fetch_repo_tags(hecos_src: str, repo_url: str | None, force: bool = False) -> dict[str, Any]:
    """
    Fetch Git tags for a GitHub-backed store repository.
    Always returns a resilient JSON-serializable dict (never raises).
    """
    gh = extract_github_owner_repo(repo_url)
    if gh is None:
        return {
            "ok": True,
            "supported": False,
            "default_ref": "main",
            "tags": [],
            "cached": False,
            "offline": False,
        }

    owner, repo = gh
    cache_file = _tags_cache_path(hecos_src, owner, repo)
    cached_data = _read_json_file(cache_file)
    now = time.time()

    if (
        not force
        and cached_data
        and isinstance(cached_data.get("tags"), list)
        and (now - float(cached_data.get("cached_at", 0))) < TAGS_CACHE_TTL_SECONDS
    ):
        return {
            "ok": True,
            "supported": True,
            "owner": owner,
            "repo": repo,
            "default_ref": "main",
            "tags": cached_data["tags"],
            "cached": True,
            "offline": False,
        }

    api_url = f"https://api.github.com/repos/{owner}/{repo}/tags?per_page={MAX_TAGS_FETCHED}"
    headers = {
        "User-Agent": "Hecos-HPM/1.0",
        "Accept": "application/vnd.github+json",
    }
    tok = resolve_token_for_url(api_url, repo_url=repo_url or None)
    if tok:
        headers.update(build_auth_header(api_url, tok))

    try:
        req = urllib.request.Request(api_url, headers=headers)
        with urllib.request.urlopen(req, timeout=TAGS_FETCH_TIMEOUT_SECONDS, context=_ssl_context()) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        tags: list[str] = []
        if isinstance(raw, list):
            for entry in raw:
                if not isinstance(entry, dict):
                    continue
                name = str(entry.get("name") or "").strip()
                clean_name, err = sanitize_git_ref(name)
                if clean_name and not err and clean_name not in tags and clean_name.lower() != "main":
                    tags.append(clean_name)
        _write_json_file(cache_file, {"owner": owner, "repo": repo, "tags": tags, "cached_at": now})
        return {
            "ok": True,
            "supported": True,
            "owner": owner,
            "repo": repo,
            "default_ref": "main",
            "tags": tags,
            "cached": False,
            "offline": False,
        }
    except urllib.error.HTTPError as he:
        warning = (
            "GitHub API rate limit reached — showing cached tags."
            if he.code in (403, 429)
            else f"Could not refresh tags (HTTP {he.code})."
        )
        logger.debug(f"[HPM:StoreRefs] HTTP {he.code} fetching tags for {owner}/{repo}: {he.reason}")
    except Exception as exc:
        warning = "Could not reach GitHub to load tags — using cached list if available."
        logger.debug(f"[HPM:StoreRefs] Error fetching tags for {owner}/{repo}: {exc}")

    fallback_tags = list(cached_data.get("tags", [])) if cached_data else []
    return {
        "ok": True,
        "supported": True,
        "owner": owner,
        "repo": repo,
        "default_ref": "main",
        "tags": fallback_tags,
        "cached": bool(cached_data),
        "offline": True,
        "warning": warning,
    }


def build_ref_catalog_candidates(owner: str, repo: str, ref: str) -> list[str]:
    """Return raw.githubusercontent.com index.json candidates for a specific Git tag/branch."""
    enc_ref = urllib.parse.quote(ref, safe="/")
    return [
        f"https://raw.githubusercontent.com/{owner}/{repo}/{enc_ref}/store/index.json",
        f"https://raw.githubusercontent.com/{owner}/{repo}/{enc_ref}/packages/index.json",
        f"https://raw.githubusercontent.com/{owner}/{repo}/{enc_ref}/index.json",
    ]


def _rewrite_single_url(val: Any, raw_pattern: re.Pattern[str], gh_raw_pattern: re.Pattern[str], owner: str, repo: str, enc_ref: str) -> Any:
    if not isinstance(val, str) or not val:
        return val
    target_raw = f"https://raw.githubusercontent.com/{owner}/{repo}/{enc_ref}/"
    if raw_pattern.search(val):
        return raw_pattern.sub(target_raw, val)
    if gh_raw_pattern.search(val):
        return gh_raw_pattern.sub(target_raw, val)
    return val


def rewrite_catalog_urls_for_ref(catalog: dict[str, Any], owner: str, repo: str, ref: str) -> dict[str, Any]:
    """
    Rewrite GitHub raw URLs inside a catalog snapshot from `/main/` (or `/master/`)
    to `/<ref>/` so downloads, screenshots, icons, and READMEs stay pinned to that tag.
    Returns a new dict without mutating the input.
    """
    if not isinstance(catalog, dict) or not ref or ref == "main":
        return catalog

    enc_ref = urllib.parse.quote(ref, safe="/")
    esc_owner = re.escape(owner)
    esc_repo = re.escape(repo)
    raw_pattern = re.compile(
        rf"https?://raw\.githubusercontent\.com/{esc_owner}/{esc_repo}/(?:main|master)/",
        re.IGNORECASE,
    )
    gh_raw_pattern = re.compile(
        rf"https?://(?:www\.)?github\.com/{esc_owner}/{esc_repo}/raw/(?:main|master)/",
        re.IGNORECASE,
    )

    packages = catalog.get("packages")
    if not isinstance(packages, list):
        return dict(catalog)

    new_packages = []
    for pkg in packages:
        if not isinstance(pkg, dict):
            new_packages.append(pkg)
            continue
        p = dict(pkg)
        for key in ("download_url", "icon_url", "readme_url"):
            if key in p:
                p[key] = _rewrite_single_url(p[key], raw_pattern, gh_raw_pattern, owner, repo, enc_ref)
        shots = p.get("screenshots")
        if isinstance(shots, list):
            p["screenshots"] = [
                _rewrite_single_url(s, raw_pattern, gh_raw_pattern, owner, repo, enc_ref)
                for s in shots
            ]
        new_packages.append(p)

    return {**catalog, "packages": new_packages}
