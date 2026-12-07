"""
runtime_assets.py
─────────────────────────────────────────────────────────────────────────────
Helpers to inspect whether optional HPM UI/runtime extension packages
(e.g. 'mermaid_diagrams') are installed, enabled, and have their shared
assets available on disk.
"""
from __future__ import annotations

import os
from typing import Optional


def _default_hecos_dir() -> str:
    # This file is at <repo>/hecos/core/package_manager/runtime_assets.py
    return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))


def is_package_enabled(pkg_id: str, hecos_dir: Optional[str] = None) -> bool:
    """Return True if *pkg_id* exists in packages.db with status == 'installed'."""
    base = hecos_dir or _default_hecos_dir()
    data_dir = os.path.join(base, "data")
    try:
        from .registry import PackageRegistry

        rec = PackageRegistry(data_dir).get(pkg_id)
        return bool(rec and rec.get("status") == "installed")
    except Exception:
        return False


def is_mermaid_enabled(hecos_dir: Optional[str] = None) -> bool:
    """
    Return True when the 'mermaid_diagrams' extension is active in packages.db
    AND its offline vendor assets exist under <hecos_dir>/assets/vendor/mermaid/.
    """
    base = hecos_dir or _default_hecos_dir()
    if not is_package_enabled("mermaid_diagrams", hecos_dir=base):
        return False
    vendor_dir = os.path.join(base, "assets", "vendor", "mermaid")
    return (
        os.path.isfile(os.path.join(vendor_dir, "mermaid.min.js"))
        and os.path.isfile(os.path.join(vendor_dir, "hecos_mermaid.js"))
        and os.path.isfile(os.path.join(vendor_dir, "hecos_mermaid.css"))
    )
