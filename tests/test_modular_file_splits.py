"""Regression tests verifying modular splits of >1000-line Core files."""

import pathlib
import re
import subprocess

from jinja2 import Environment, FileSystemLoader

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _css_brace_depth(text: str) -> tuple[int, bool]:
    """Return (brace_depth, in_comment) after scanning CSS tokens."""
    depth = 0
    in_comment = False
    i = 0
    n = len(text)
    while i < n:
        if in_comment:
            if text[i : i + 2] == "*/":
                in_comment = False
                i += 2
                continue
            i += 1
            continue
        if text[i : i + 2] == "/*":
            in_comment = True
            i += 2
            continue
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return depth, in_comment
        i += 1
    return depth, in_comment


def test_split_css_entrypoints_and_subfiles():
    entrypoints = [
        ROOT / "hecos/modules/web_ui/extensions/presenter/static/css/presenter.css",
        ROOT / "hecos/modules/web_ui/extensions/vision_core/static/css/vision_core.css",
        ROOT / "hecos/modules/web_ui/static/css/global_presets.css",
        ROOT / "hecos/assets/css/control_room_panel.css",
        ROOT / "hecos/assets/css/chat.css",
        ROOT / "hecos/assets/css/core/dashboard.css",
        ROOT / "hecos/modules/web_ui/static/css/chat_media_preview.css",
    ]
    import_re = re.compile(r'@import\s+url\(["\']([^"\'?]+)')
    for entry in entrypoints:
        assert entry.is_file(), f"Missing entrypoint {entry}"
        txt = entry.read_text(encoding="utf-8")
        assert len(txt.splitlines()) < 30
        imports = import_re.findall(txt)
        assert len(imports) >= 2, f"Expected modular @imports in {entry}"
        for rel in imports:
            target = (entry.parent / rel).resolve()
            assert target.is_file(), f"Missing CSS module {target} imported from {entry}"
            sub_txt = target.read_text(encoding="utf-8")
            assert len(sub_txt.splitlines()) < 600, f"Subfile too large: {target}"
            depth, in_comment = _css_brace_depth(sub_txt)
            assert depth == 0 and not in_comment, f"Unbalanced CSS in {target}: depth={depth}, comment={in_comment}"


def test_config_persona_template_split():
    tpl_dir = ROOT / "hecos/modules/web_ui/templates"
    tpl_path = tpl_dir / "modules/config_persona.html"
    txt = tpl_path.read_text(encoding="utf-8")
    assert len(txt.splitlines()) < 300
    assert '<style>' not in txt
    assert '/static/css/config_persona.css' in txt
    assert '/static/js/config_persona_media.js' in txt

    css_path = ROOT / "hecos/modules/web_ui/static/css/config_persona.css"
    js_path = ROOT / "hecos/modules/web_ui/static/js/config_persona_media.js"
    assert css_path.is_file() and js_path.is_file()
    assert len(css_path.read_text(encoding="utf-8").splitlines()) < 700
    assert len(js_path.read_text(encoding="utf-8").splitlines()) < 600
    depth, in_comment = _css_brace_depth(css_path.read_text(encoding="utf-8"))
    assert depth == 0 and not in_comment

    env = Environment(loader=FileSystemLoader(str(tpl_dir)))
    env.globals["t"] = lambda k, **kw: kw.get("default", k)
    env.globals["version"] = "test"
    tpl = env.get_template("modules/config_persona.html")
    rendered = tpl.render(zoptions={"models": ["a"], "personalities": ["Hecos_System_Soul"]})
    assert 'id="tab-ia"' in rendered
    assert 'id="soul-yaml-inspector-card"' in rendered
    assert 'id="pm-context-menu"' in rendered
    assert "/static/js/config_persona_media.js" in rendered


def test_medium_priority_js_splits_wired():
    pairs = [
        ("hecos/modules/web_ui/static/js/chat_ui_input.js", "hecos/modules/web_ui/static/js/chat_ui.js", "hecos/modules/web_ui/templates/chat.html"),
        ("hecos/modules/web_ui/static/js/chat_renderer_markdown.js", "hecos/modules/web_ui/static/js/chat_renderer.js", "hecos/modules/web_ui/templates/chat.html"),
        ("hecos/modules/web_ui/static/js/chat_renderer_markdown.js", "hecos/modules/web_ui/static/js/chat_renderer.js", "hecos/modules/web_ui/templates/action_plan_viewer.html"),
        ("hecos/modules/web_ui/static/js/action_plans_hub/aph_grouping.js", "hecos/modules/web_ui/static/js/action_plans_hub/aph_render.js", "hecos/modules/web_ui/templates/modules/config_action_plans.html"),
        ("hecos/modules/web_ui/static/js/packages_panel_install_ui.js", "hecos/modules/web_ui/static/js/packages_panel_install.js", "hecos/modules/web_ui/templates/modules/config_packages.html"),
        ("hecos/modules/web_ui/extensions/presenter/static/js/presenter_core.js", "hecos/modules/web_ui/extensions/presenter/static/js/presenter.js", "hecos/modules/web_ui/templates/chat.html"),
        ("hecos/modules/web_ui/extensions/presenter/static/js/presenter_core.js", "hecos/modules/web_ui/extensions/presenter/static/js/presenter.js", "hecos/modules/web_ui/templates/presenter_window.html"),
    ]
    for helper_rel, main_rel, tpl_rel in pairs:
        helper_p = ROOT / helper_rel
        main_p = ROOT / main_rel
        tpl_txt = (ROOT / tpl_rel).read_text(encoding="utf-8")
        assert helper_p.is_file() and main_p.is_file()
        assert len(helper_p.read_text(encoding="utf-8").splitlines()) <= 500
        assert len(main_p.read_text(encoding="utf-8").splitlines()) <= 500
        h_name = helper_p.name
        m_name = main_p.name
        assert h_name in tpl_txt and m_name in tpl_txt
        assert tpl_txt.index(h_name) < tpl_txt.index(m_name), f"{h_name} must load before {m_name} in {tpl_rel}"


def test_group2_html_inline_assets_extracted():
    cases = [
        ("hecos/modules/web_ui/templates/chat.html", ["hecos/modules/web_ui/static/css/chat_inline_theme.css", "hecos/modules/web_ui/static/js/chat_theme_init.js"]),
        ("hecos/modules/web_ui/templates/modules/chat_input_toolbar.html", ["hecos/modules/web_ui/static/css/chat_input_toolbar.css"]),
        ("hecos/modules/web_ui/templates/modules/config_memory.html", ["hecos/modules/web_ui/static/js/config_memory_panel.js"]),
        ("hecos/modules/web_ui/templates/modules/config_shortcuts.html", ["hecos/modules/web_ui/static/js/keyboard_shortcuts/hks_panel.js"]),
        ("hecos/modules/web_ui/templates/modules/key_manager.html", ["hecos/modules/web_ui/static/css/key_manager.css", "hecos/modules/web_ui/static/js/key_manager_panel.js"]),
        ("hecos/modules/web_ui/templates/modules/config_vision.html", ["hecos/modules/web_ui/extensions/vision_core/static/js/vision_hub_tabs_presets.js", "hecos/modules/web_ui/extensions/vision_core/static/js/vision_hub_panel.js"]),
        ("hecos/modules/web_ui/templates/modules/config_presenter.html", ["hecos/modules/web_ui/extensions/presenter/static/css/presenter_config_panel.css", "hecos/modules/web_ui/extensions/presenter/static/js/presenter_config_panel.js"]),
        ("hecos/modules/web_ui/extensions/awareness/templates/config_awareness.html", ["hecos/modules/web_ui/extensions/awareness/static/js/config_awareness_panel.js"]),
    ]
    for tpl_rel, assets in cases:
        tpl_txt = (ROOT / tpl_rel).read_text(encoding="utf-8")
        assert "<style>" not in tpl_txt, f"Unexpected <style> block left in {tpl_rel}"
        for asset_rel in assets:
            ap = ROOT / asset_rel
            assert ap.is_file(), f"Missing extracted asset {asset_rel}"
            assert ap.name in tpl_txt, f"{ap.name} not referenced in {tpl_rel}"
            if ap.suffix == ".css":
                depth, in_comment = _css_brace_depth(ap.read_text(encoding="utf-8"))
                assert depth == 0 and not in_comment, f"Unbalanced CSS in {asset_rel}"


def test_no_core_code_file_exceeds_700_lines():
    tracked = subprocess.check_output(["git", "ls-files", "hecos"], cwd=ROOT, text=True).splitlines()
    untracked = subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard", "hecos"],
        cwd=ROOT,
        text=True,
    ).splitlines()
    for rel in sorted(set(tracked + untracked)):
        p = ROOT / rel
        if not p.is_file() or p.suffix.lower() not in (".py", ".js", ".css", ".html"):
            continue
        if any(part in ("locales", "engines", "vendor", "libs", "node_modules", "__pycache__", "scratch") for part in p.parts):
            continue
        line_count = len(p.read_text(encoding="utf-8", errors="replace").splitlines())
        assert line_count <= 700, f"Core file > 700 lines: {rel} ({line_count})"
