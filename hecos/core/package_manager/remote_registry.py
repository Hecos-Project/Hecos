"""
remote_registry.py
─────────────────────────────────────────────────────────────────────────────
Hecos Package Manager — Multi-Repository Registry Client

Thin Core facade delegating to `hecos.core.agent.module_awareness.repo_aggregator`
so all callers (including `/api/packages/remote/search`, CLI, and plugins) share
the unified multi-repository store catalog, disk cache, and GitHub token support.
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import urllib.request
from typing import Any, Dict, List, Optional

from hecos.core.logging import logger
from hecos.core.agent.module_awareness.repo_aggregator import (
    DEFAULT_CATALOG_URL,
    get_ecosystem_snapshot,
    read_local_github_token,
)
from hecos.core.agent.module_awareness.capability_matcher import (
    find_package_by_id_or_tag,
    search_ecosystem_packages,
)

REMOTE_REGISTRY_URL = DEFAULT_CATALOG_URL


class RemoteRegistryClient:
    """Client facade for configured Hecos Package Store repositories."""

    def __init__(self, base_url: str = REMOTE_REGISTRY_URL, api_key: str = ""):
        self._base_url = base_url
        self._api_key = api_key

    def search(self, query: str = "", category: str = "", repo_filter: str = "") -> List[Dict[str, Any]]:
        """Search across all configured HPM repositories (and local cache if offline)."""
        try:
            snap = get_ecosystem_snapshot()
            return search_ecosystem_packages(
                snap,
                query=query,
                include_core_builtins=False,
                repo_filter=repo_filter,
                type_filter=category,
                limit=50,
            )
        except Exception as exc:
            logger.warning(f"[HPM:Remote] Search failed: {exc}")
            return []

    def get_package_info(self, package_id: str, repo_filter: str = "") -> Optional[Dict[str, Any]]:
        """Fetch enriched metadata for a specific package across configured repositories."""
        try:
            snap = get_ecosystem_snapshot()
            return find_package_by_id_or_tag(snap, package_id, repo_filter=repo_filter)
        except Exception as exc:
            logger.warning(f"[HPM:Remote] get_package_info('{package_id}') failed: {exc}")
            return None

    def download(self, package_id: str, version: str = "latest") -> Optional[bytes]:
        """Download raw .hpkg bytes for a package from its resolved repository."""
        pkg = self.get_package_info(package_id)
        if not pkg or not pkg.get("download_url"):
            return None
        dl_url = str(pkg["download_url"])
        try:
            if not dl_url.startswith(("http://", "https://")):
                with open(dl_url, "rb") as fh:
                    return fh.read()
            from hecos.core.package_manager.repo_auth import build_auth_header
            headers = {"User-Agent": "Hecos-HPM/2.0"}
            tok = self._api_key or read_local_github_token(dl_url)
            if tok:
                headers.update(build_auth_header(dl_url, tok))
            req = urllib.request.Request(dl_url, headers=headers)
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.read()
        except Exception as exc:
            logger.error(f"[HPM:Remote] Download failed for '{package_id}': {exc}")
            return None

    @property
    def is_available(self) -> bool:
        """Returns True if at least one repository catalog is reachable or cached."""
        try:
            snap = get_ecosystem_snapshot(allow_network=False)
            return bool(snap.get("repositories"))
        except Exception:
            return False
