"""
hecos/core/package_manager/repo_auth.py
─────────────────────────────────────────────────────────────────────────────
Per-repository authentication token store & matcher for Hecos Package Manager.

Security guarantees:
  - Tokens are stored ONLY in the local git-ignored file `hecos/data/hpm_auth.json`,
    NEVER inside `system.yaml`.
  - Each token is strictly scoped to its owning repository (matched by canonical
    GitHub `owner/repo` scope or normalized URL/origin prefix) so a token for
    Repo A is NEVER sent to Repo B or third-party repositories.
  - Seamlessly migrates the legacy global `{"github_token": "..."}` format to
    `{"repo_tokens": {"<repo_url>": "..."}}` on first load when a matching private
    GitHub repository is configured.
"""
from __future__ import annotations

import json
import os
import re
import urllib.parse
from typing import Any, Dict, Iterable, Optional

from hecos.core.logging import logger

_GITHUB_URL_PATTERNS = (
    # https://github.com/owner/repo(.git)?(/...)
    re.compile(r"^https?://(?:www\.)?github\.com/([^/]+)/([^/#?]+?)(?:\.git)?(?:/.*)?$", re.IGNORECASE),
    # https://raw.githubusercontent.com/owner/repo/...
    re.compile(r"^https?://raw\.githubusercontent\.com/([^/]+)/([^/#?]+)(?:/.*)?$", re.IGNORECASE),
    # https://api.github.com/repos/owner/repo/...
    re.compile(r"^https?://api\.github\.com/repos/([^/]+)/([^/#?]+)(?:/.*)?$", re.IGNORECASE),
)

_GITHUB_PAGES_PATTERN = re.compile(
    r"^https?://([^./]+)\.github\.io/([^/#?]+)(/[^#?]*)?$",
    re.IGNORECASE,
)

# Public official catalog endpoints that should never inherit a legacy private token
_PUBLIC_OFFICIAL_SCOPES = {
    "github:hecos-project/hecos-packages",
    "url:https://hecos-project.github.io/store/index.json",
}


def get_hecos_root_dir() -> str:
    """Return the `hecos/` package directory (parent of `data/hpm_auth.json`)."""
    return os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))


def get_hpm_auth_file(hecos_src: Optional[str] = None) -> str:
    base = hecos_src or get_hecos_root_dir()
    return os.path.join(base, "data", "hpm_auth.json")


def normalize_repo_url(url: str) -> str:
    return (url or "").strip().rstrip("/")


def is_local_repo_url(url: str) -> bool:
    u = (url or "").strip()
    if not u:
        return False
    return not u.lower().startswith(("http://", "https://"))


def extract_repo_scope(url: str) -> str:
    """
    Derive a canonical matching scope for a repository or asset URL:
      - GitHub URLs (github.com, raw.githubusercontent.com, api.github.com,
        or project GitHub Pages `owner.github.io/repo/...`) -> `github:<owner>/<repo>`
      - Other HTTP(S) URLs -> `url:<normalized_url_lower>`
      - Local paths -> `` (no HTTP token applicable)
    """
    cleaned = normalize_repo_url(url)
    if not cleaned or is_local_repo_url(cleaned):
        return ""

    for pat in _GITHUB_URL_PATTERNS:
        m = pat.match(cleaned)
        if m:
            owner = m.group(1).strip().lower()
            repo = m.group(2).strip().lower()
            if repo.endswith(".git"):
                repo = repo[:-4]
            if owner and repo:
                return f"github:{owner}/{repo}"

    pm = _GITHUB_PAGES_PATTERN.match(cleaned)
    if pm:
        owner = pm.group(1).strip().lower()
        seg = pm.group(2).strip().lower()
        sub = (pm.group(3) or "").strip()
        # Distinguish project pages (owner.github.io/RepoName/store/index.json)
        # from org/user root pages (owner.github.io/store/index.json)
        if seg and seg not in ("store", "packages", "index.json") and sub:
            return f"github:{owner}/{seg}"

    return f"url:{cleaned.lower()}"


def _is_official_public_url(url: str) -> bool:
    scope = extract_repo_scope(url)
    low = normalize_repo_url(url).lower()
    if scope in _PUBLIC_OFFICIAL_SCOPES:
        return True
    if low == "https://hecos-project.github.io/store/index.json":
        return True
    return False


def _is_github_like_url(url: str) -> bool:
    return extract_repo_scope(url).startswith("github:")


def _read_raw_auth_file(hecos_src: Optional[str] = None) -> Dict[str, Any]:
    auth_file = get_hpm_auth_file(hecos_src)
    if not os.path.isfile(auth_file):
        return {}
    try:
        with open(auth_file, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        logger.debug(f"[HPM:Auth] Could not read {auth_file}: {exc}")
        return {}


def _write_raw_auth_file(data: Dict[str, Any], hecos_src: Optional[str] = None) -> None:
    auth_file = get_hpm_auth_file(hecos_src)
    os.makedirs(os.path.dirname(auth_file), exist_ok=True)
    with open(auth_file, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)


def _iter_repo_urls(repositories: Optional[Iterable[Any]]) -> list[str]:
    urls: list[str] = []
    if not repositories:
        return urls
    for entry in repositories:
        u = ""
        if isinstance(entry, dict):
            u = str(entry.get("url") or "").strip()
        elif hasattr(entry, "url"):
            u = str(getattr(entry, "url", "") or "").strip()
        elif isinstance(entry, str):
            raw = entry.strip()
            if "|" in raw:
                parts = [p.strip() for p in raw.split("|", 1)]
                u = parts[0] if parts[0].startswith(("http://", "https://", "file://")) else parts[1]
            else:
                u = raw
        if u and u not in urls:
            urls.append(u)
    return urls


def load_repo_tokens(
    repositories: Optional[Iterable[Any]] = None,
    hecos_src: Optional[str] = None,
    auto_migrate: bool = True,
) -> Dict[str, str]:
    """
    Return the per-repository token map `{normalized_repo_url: token}`.

    If the auth file still holds only the legacy global `github_token` key and
    `repositories` is provided (or can be discovered), automatically migrates
    that token onto the matching non-official GitHub repository (e.g. Hecos-Elite)
    so existing users keep working seamlessly without losing credentials.
    """
    raw = _read_raw_auth_file(hecos_src)
    repo_tokens_raw = raw.get("repo_tokens")
    tokens: Dict[str, str] = {}

    if isinstance(repo_tokens_raw, dict):
        for k, v in repo_tokens_raw.items():
            ck = normalize_repo_url(str(k))
            cv = str(v or "").strip()
            if ck and cv:
                tokens[ck] = cv

    legacy_tok = str(raw.get("github_token") or "").strip()
    if legacy_tok and not tokens and auto_migrate:
        repo_urls = _iter_repo_urls(repositories)
        if not repo_urls:
            # Best-effort discovery from live ConfigManager or system.yaml
            try:
                import sys
                cfg_mgr = getattr(sys, "hecos_config_manager", None) or getattr(sys, "_hecos_cfg_mgr", None)
                if cfg_mgr is not None:
                    hpm_cfg = cfg_mgr.get("hpm") or {}
                    repo_urls = _iter_repo_urls(hpm_cfg.get("repositories") if isinstance(hpm_cfg, dict) else getattr(hpm_cfg, "repositories", []))
            except Exception:
                pass
        if not repo_urls:
            try:
                import yaml
                sys_yaml = os.path.join(hecos_src or get_hecos_root_dir(), "config", "data", "system.yaml")
                if os.path.isfile(sys_yaml):
                    with open(sys_yaml, "r", encoding="utf-8") as fh:
                        ydata = yaml.safe_load(fh) or {}
                    repo_urls = _iter_repo_urls((ydata.get("hpm") or {}).get("repositories"))
            except Exception:
                pass

        # Prefer non-official GitHub repositories (e.g. Hecos-Elite)
        gh_candidates = [
            u for u in repo_urls
            if _is_github_like_url(u) and not _is_official_public_url(u)
        ]
        # Prefer Hecos-Elite if multiple candidates exist, otherwise assign to candidates
        elite = [u for u in gh_candidates if "hecos-elite" in u.lower()]
        targets = elite if elite else gh_candidates
        if targets:
            for t in targets:
                tokens[normalize_repo_url(t)] = legacy_tok
            try:
                _write_raw_auth_file({"repo_tokens": tokens}, hecos_src=hecos_src)
                logger.info(f"[HPM:Auth] Migrated legacy global GitHub token to per-repo token for: {targets}")
            except Exception as exc:
                logger.debug(f"[HPM:Auth] Could not persist migrated repo_tokens: {exc}")

    return tokens


def save_repo_tokens(
    repo_tokens: Dict[str, str],
    hecos_src: Optional[str] = None,
) -> Dict[str, str]:
    """
    Persist the per-repository token map to `hecos/data/hpm_auth.json`.
    Empty token entries are omitted. The legacy global `github_token` key is removed
    so tokens are strictly per-repository.
    """
    cleaned: Dict[str, str] = {}
    for url, tok in (repo_tokens or {}).items():
        cu = normalize_repo_url(str(url))
        ct = str(tok or "").strip()
        if cu and ct and not is_local_repo_url(cu):
            cleaned[cu] = ct
    _write_raw_auth_file({"repo_tokens": cleaned}, hecos_src=hecos_src)
    return cleaned


def get_token_for_repo_entry(
    repo_url: str,
    repo_tokens: Optional[Dict[str, str]] = None,
    hecos_src: Optional[str] = None,
) -> str:
    """Look up the exact token saved for a configured repository entry (for UI display)."""
    cu = normalize_repo_url(repo_url)
    if not cu or is_local_repo_url(cu):
        return ""
    tokens = repo_tokens if repo_tokens is not None else load_repo_tokens(hecos_src=hecos_src)
    if cu in tokens:
        return tokens[cu]
    # Also match case-insensitively or by canonical GitHub owner/repo scope
    target_scope = extract_repo_scope(cu)
    for saved_url, tok in tokens.items():
        if saved_url.lower() == cu.lower():
            return tok
        if target_scope and target_scope == extract_repo_scope(saved_url):
            return tok
    return ""


def _same_origin_and_prefix(target_url: str, saved_url: str) -> bool:
    """Match non-GitHub private HTTP repos (e.g. self-hosted server catalog + .hpkg under same base path)."""
    try:
        t = urllib.parse.urlparse(target_url)
        s = urllib.parse.urlparse(saved_url)
        if not t.scheme or not s.scheme:
            return False
        if t.scheme.lower() != s.scheme.lower() or t.netloc.lower() != s.netloc.lower():
            return False
        s_dir = s.path.rsplit("/", 1)[0] if "." in s.path.rsplit("/", 1)[-1] else s.path.rstrip("/")
        if not s_dir:
            return True
        return t.path == s.path or t.path.startswith(s_dir + "/")
    except Exception:
        return False


def resolve_token_for_url(
    target_url: str,
    repo_url: Optional[str] = None,
    hecos_src: Optional[str] = None,
) -> str:
    """
    Resolve the exact authentication token for `target_url` (catalog URL, resolved raw URL,
    or `.hpkg` download URL).

    STRICT ISOLATION:
      - Never leaks Repo A's token to Repo B or to public repos.
      - Matches by exact normalized URL, then canonical GitHub `owner/repo` scope,
        then same-origin path prefix for non-GitHub custom hosts.
      - Falls back to legacy `github_token` / `GITHUB_TOKEN` env var ONLY if no
        `repo_tokens` exist at all (fresh legacy setup) and target is a non-official GitHub URL.
    """
    t_clean = normalize_repo_url(target_url)
    if not t_clean or is_local_repo_url(t_clean):
        return ""
    if _is_official_public_url(t_clean):
        return ""

    raw = _read_raw_auth_file(hecos_src)
    tokens = load_repo_tokens(hecos_src=hecos_src, auto_migrate=True)

    # 1. Match against saved per-repo tokens using target_url first
    t_scope = extract_repo_scope(t_clean)
    if t_clean in tokens:
        return tokens[t_clean]

    for saved_url, tok in tokens.items():
        if saved_url.lower() == t_clean.lower():
            return tok
        s_scope = extract_repo_scope(saved_url)
        if t_scope and s_scope and t_scope == s_scope:
            return tok

    # 2. For non-GitHub custom HTTP servers, allow same-origin + base path match
    if not t_scope.startswith("github:"):
        for saved_url, tok in tokens.items():
            if not extract_repo_scope(saved_url).startswith("github:") and _same_origin_and_prefix(t_clean, saved_url):
                return tok

    # 3. If caller supplied the originating configured repo_url, allow match ONLY if
    #    same host/scope (never leak across unrelated hosts!)
    if repo_url:
        r_clean = normalize_repo_url(repo_url)
        r_scope = extract_repo_scope(r_clean)
        if r_clean and (
            (t_scope and r_scope and t_scope == r_scope)
            or _same_origin_and_prefix(t_clean, r_clean)
        ):
            tok = get_token_for_repo_entry(r_clean, repo_tokens=tokens, hecos_src=hecos_src)
            if tok:
                return tok

    # 4. Fallback to legacy un-migrated token or env var ONLY when no per-repo map matched
    #    and the target is a non-official GitHub URL.
    if _is_github_like_url(t_clean) and not tokens:
        legacy_tok = str(raw.get("github_token") or "").strip()
        if legacy_tok:
            return legacy_tok
        env_tok = (os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or "").strip()
        if env_tok:
            return env_tok

    return ""


def build_auth_header(target_url: str, token: str) -> Dict[str, str]:
    """Return the appropriate HTTP Authorization header for `target_url` and `token`."""
    tok = (token or "").strip()
    if not tok or is_local_repo_url(target_url):
        return {}
    low = target_url.lower()
    if "github.com" in low or "githubusercontent.com" in low:
        return {"Authorization": f"token {tok}"}
    # Support custom private HTTP servers with Bearer auth (unless user already passed scheme)
    if " " in tok:
        return {"Authorization": tok}
    return {"Authorization": f"Bearer {tok}"}


def strip_repo_secrets(hpm_dict: Dict[str, Any]) -> None:
    """In-place strip of any secret token keys from an `hpm` config dictionary before saving to YAML."""
    if not isinstance(hpm_dict, dict):
        return
    hpm_dict.pop("github_token", None)
    hpm_dict.pop("repo_tokens", None)
    repos = hpm_dict.get("repositories")
    if isinstance(repos, list):
        for item in repos:
            if isinstance(item, dict):
                item.pop("token", None)
                item.pop("github_token", None)
                item.pop("has_token", None)
