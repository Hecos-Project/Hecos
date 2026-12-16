"""
Tests for HPM automatic .git/info/exclude sync and Core-whitelist .gitignore rules.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from hecos.core.package_manager.git_exclude import (
    _BEGIN_MARKER,
    _END_MARKER,
    sync_hpm_git_excludes,
)
from hecos.core.package_manager.registry import PackageRegistry


def test_sync_hpm_git_excludes_adds_and_removes_installed_files(tmp_path: Path):
    git_info = tmp_path / ".git" / "info"
    git_info.mkdir(parents=True)
    exclude_file = git_info / "exclude"
    exclude_file.write_text("# user custom ignore\n*.tmp\n", encoding="utf-8")

    hecos_root = tmp_path / "hecos"
    data_dir = hecos_root / "data"
    pkg_dir = hecos_root / "hpm" / "sample_pkg"
    js_file = hecos_root / "modules" / "web_ui" / "static" / "js" / "sample_split_part.js"
    tpl_file = hecos_root / "modules" / "web_ui" / "templates" / "modules" / "config_sample.html"

    pkg_dir.mkdir(parents=True)
    js_file.parent.mkdir(parents=True)
    tpl_file.parent.mkdir(parents=True)
    js_file.write_text("// split module\n", encoding="utf-8")
    tpl_file.write_text("<div>sample</div>\n", encoding="utf-8")

    reg = PackageRegistry(str(data_dir))
    reg.register(
        {"id": "sample_pkg", "name": "Sample", "version": "1.0.0", "type": "plugin"},
        str(pkg_dir),
        installed_files=[str(js_file), str(tpl_file)],
    )

    assert sync_hpm_git_excludes(str(hecos_root), reg) is True
    content = exclude_file.read_text(encoding="utf-8")
    assert "# user custom ignore" in content
    assert "*.tmp" in content
    assert _BEGIN_MARKER in content
    assert _END_MARKER in content
    assert "/hecos/hpm/sample_pkg/" in content
    assert "/hecos/modules/web_ui/static/js/sample_split_part.js" in content
    assert "/hecos/modules/web_ui/templates/modules/config_sample.html" in content

    # Unregister package and re-sync -> managed entries removed, user lines preserved
    reg.unregister("sample_pkg")
    assert sync_hpm_git_excludes(str(hecos_root), reg) is True
    cleaned = exclude_file.read_text(encoding="utf-8")
    assert "# user custom ignore" in cleaned
    assert "*.tmp" in cleaned
    assert "sample_split_part.js" not in cleaned
    assert _BEGIN_MARKER not in cleaned


def _git_is_ignored(rel_path: str) -> bool:
    proc = subprocess.run(
        ["git", "check-ignore", "--no-index", "-q", rel_path],
        cwd=str(_REPO_ROOT),
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0


def test_gitignore_whitelists_only_core_personas_modules_and_extensions():
    # Core personas MUST NOT be ignored
    assert not _git_is_ignored("hecos/personas/Hecos_System_Soul/persona.yaml")
    assert not _git_is_ignored("hecos/personas/Hecos_System_Soul/avatars/Hecos_Logo_SQR_NBG_LogoOnly.png")
    assert not _git_is_ignored("hecos/personas/Urania_9800/persona.yaml")
    assert not _git_is_ignored("hecos/personas/Urania_9800/avatars/Urania.png")

    # Package / non-core personas MUST be ignored
    for p in (
        "hecos/personas/Atlas_Man/persona.yaml",
        "hecos/personas/atlas_man/persona.yaml",
        "hecos/personas/Motoko_Kusanagi/persona.yaml",
        "hecos/personas/Sebastian_Pro/persona.yaml",
        "hecos/personas/Nova_X-01/persona.yaml",
        "hecos/personas/urania_teacher/persona.yaml",
        "hecos/personas/antonio_meloni/Antonio_Meloni.yaml",
        "hecos/personas/dummy_null/persona.yaml",
        "hecos/personas/any_future_persona/persona.yaml",
    ):
        assert _git_is_ignored(p), f"Expected ignored: {p}"

    # Core modules & extensions MUST NOT be ignored
    assert not _git_is_ignored("hecos/modules/executor/main.py")
    assert not _git_is_ignored("hecos/modules/web_ui/server_flask.py")
    assert not _git_is_ignored("hecos/modules/web_ui/extensions/companion/main.py")
    assert not _git_is_ignored("hecos/modules/web_ui/extensions/presenter/main.py")

    # Package modules, themes, hpm & non-core extensions MUST be ignored automatically
    for p in (
        "hecos/modules/coder/main.py",
        "hecos/modules/any_new_package/sub/split.py",
        "hecos/modules/web_ui/extensions/webcam_feed_pro/main.py",
        "hecos/modules/web_ui/extensions/web/main.py",
        "hecos/modules/web_ui/extensions/any_new_widget/main.py",
        "hecos/hpm/voice_forge/core/pipeline.py",
        "hecos/themes/cyber_neon/theme.css",
    ):
        assert _git_is_ignored(p), f"Expected ignored: {p}"

    # .env.example MUST NOT be ignored
    assert not _git_is_ignored(".env.example")
    assert not _git_is_ignored("hecos/.env.example")
