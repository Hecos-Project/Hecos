"""Tests for Soul YAML Inspector backend APIs, resolver security, and UI template."""
from __future__ import annotations

import logging
import os
import sys
from html.parser import HTMLParser
from pathlib import Path

from flask import Flask
from jinja2 import Environment

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from hecos.modules.drive.routes import _get_quick_links
from hecos.modules.web_ui.routes_system_persona import (
    init_system_persona_routes,
    resolve_persona_yaml_path,
)


def _make_app(tmp_root: Path):
    app = Flask(__name__)
    init_system_persona_routes(app, str(tmp_root), logging.getLogger("test_soul_yaml"))
    return app


def test_resolve_persona_yaml_path_and_traversal_guard(tmp_path: Path):
    pdir = tmp_path / "hecos" / "personas"
    (pdir / "Urania_9800").mkdir(parents=True)
    u_yaml = pdir / "Urania_9800" / "persona.yaml"
    u_yaml.write_text("name: Urania 9800\nsystem_prompt: Hi\n", encoding="utf-8")

    (pdir / "antonio_meloni").mkdir(parents=True)
    a_yaml = pdir / "antonio_meloni" / "Antonio_Meloni.yaml"
    a_yaml.write_text("name: Antonio Meloni\n", encoding="utf-8")

    # Standard folder + case-insensitive + .yaml suffix
    y, d = resolve_persona_yaml_path(str(pdir), "Urania_9800.yaml")
    assert Path(y) == u_yaml.resolve()
    assert Path(d) == (pdir / "Urania_9800").resolve()

    y2, _ = resolve_persona_yaml_path(str(pdir), "urania_9800")
    assert Path(y2) == u_yaml.resolve()

    # Custom single-YAML folder resolved by folder name OR file stem
    y3, d3 = resolve_persona_yaml_path(str(pdir), "antonio_meloni")
    assert Path(y3) == a_yaml.resolve()
    assert Path(d3) == (pdir / "antonio_meloni").resolve()

    y4, _ = resolve_persona_yaml_path(str(pdir), "Antonio_Meloni.yaml")
    assert Path(y4) == a_yaml.resolve()

    # Path traversal and invalid names must be rejected
    for bad in ("", "..", "../system.yaml", "Urania_9800/../secret", "a\\b", "missing_soul"):
        assert resolve_persona_yaml_path(str(pdir), bad) == (None, None)


def test_persona_yaml_get_and_structured_save(tmp_path: Path):
    pdir = tmp_path / "hecos" / "personas" / "Urania_9800"
    pdir.mkdir(parents=True)
    yaml_file = pdir / "persona.yaml"
    yaml_file.write_text(
        "name: Urania 9800\n"
        "version: '1.0'\n"
        "system_prompt: |\n"
        "  Line one.\n"
        "  Line two.\n"
        "traits:\n"
        "  sarcasm: 7\n"
        "  empathy: 6\n"
        "rules:\n"
        "  generic:\n"
        "    - Always stay in character.\n",
        encoding="utf-8",
    )

    client = _make_app(tmp_path).test_client()

    # GET
    r = client.get("/api/persona/yaml?persona=Urania_9800.yaml")
    assert r.status_code == 200
    body = r.get_json()
    assert body["ok"] is True
    assert body["filename"] == "persona.yaml"
    assert body["section_order"] == ["name", "version", "system_prompt", "traits", "rules"]
    assert body["parsed"]["traits"]["sarcasm"] == 7
    assert body["dir_path"].endswith("Urania_9800")

    # Structured POST save
    updated = body["parsed"]
    updated["traits"]["sarcasm"] = 9
    updated["system_prompt"] = "Nuova identità.\nSeconda riga con accenti: è à ò."
    updated["rules"]["generic"].append("Sii sintetica.")

    r2 = client.post(
        "/api/persona/yaml/save",
        json={"persona": "Urania_9800", "mode": "structured", "data": updated},
    )
    assert r2.status_code == 200
    b2 = r2.get_json()
    assert b2["ok"] is True
    assert b2["parsed"]["traits"]["sarcasm"] == 9
    assert "Nuova identità." in b2["raw"]
    assert "system_prompt: |" in b2["raw"]
    # .bak backup created
    assert (pdir / "persona.yaml.bak").is_file()


def test_persona_yaml_raw_save_preserves_comments_and_rejects_invalid(tmp_path: Path):
    pdir = tmp_path / "hecos" / "personas" / "antonio_meloni"
    pdir.mkdir(parents=True)
    yaml_file = pdir / "Antonio_Meloni.yaml"
    yaml_file.write_text("name: Antonio\n", encoding="utf-8")

    client = _make_app(tmp_path).test_client()

    # Invalid YAML must fail with 400 and leave disk untouched
    r_bad = client.post(
        "/api/persona/yaml/save",
        json={"persona": "Antonio_Meloni", "mode": "raw", "raw": "name: [unclosed\n"},
    )
    assert r_bad.status_code == 400
    assert "Invalid YAML" in r_bad.get_json()["error"]
    assert yaml_file.read_text(encoding="utf-8") == "name: Antonio\n"

    # Valid raw YAML preserves comments and custom schema (list of dicts)
    raw_custom = (
        "# Custom comment preserved\n"
        "name: Antonio Meloni\n"
        "relations:\n"
        "  - name: Rowena\n"
        "    type: Partner\n"
        "  - name: Priscilla\n"
        "    type: Gatto\n"
    )
    r_ok = client.post(
        "/api/persona/yaml/save",
        json={"persona": "Antonio_Meloni", "mode": "raw", "raw": raw_custom},
    )
    assert r_ok.status_code == 200
    assert "# Custom comment preserved" in yaml_file.read_text(encoding="utf-8")
    assert len(r_ok.get_json()["parsed"]["relations"]) == 2


def test_config_persona_template_and_drive_quick_link():
    tpl_path = Path(r"C:\Hecos\hecos\modules\web_ui\templates\modules\config_persona.html")
    raw = tpl_path.read_text(encoding="utf-8")
    env = Environment(autoescape=True)
    env.parse(raw)

    panel_html = env.from_string(raw.split("<style>")[0]).render(t=lambda k, default="": default or k)

    class Checker(HTMLParser):
        def __init__(self):
            super().__init__()
            self.depth = 0
            self.min_depth = 0
            self.ids = set()

        def handle_starttag(self, tag, attrs):
            if tag == "div":
                self.depth += 1
            ad = dict(attrs)
            if "id" in ad:
                self.ids.add(ad["id"])

        def handle_endtag(self, tag):
            if tag == "div":
                self.depth -= 1
                self.min_depth = min(self.min_depth, self.depth)

    c = Checker()
    c.feed(panel_html)
    assert c.depth == 0 and c.min_depth == 0
    for req_id in (
        "soul-yaml-inspector-card",
        "syi-visual-container",
        "syi-raw-textarea",
        "syi-save-btn",
        "syi-open-drive-btn",
        "syi-open-monaco-btn",
        "pm-open-drive-btn",
    ):
        assert req_id in c.ids, f"Missing DOM id {req_id}"

    # Verify Drive Quick Links now point to hecos/personas (not legacy hecos/personality)
    links = _get_quick_links(r"C:\Hecos")
    souls_group = next((g for g in links if g.get("id") == "souls"), None)
    assert souls_group is not None
    assert len(souls_group["items"]) >= 1
    assert any("hecos/personas" in it["path"] for it in souls_group["items"])


def test_format_traits_block_calibration_and_zero_off():
    from hecos.core.llm.prompting.persona_context import format_traits_block

    # All-zero (e.g. dummy_null) produces empty block
    assert format_traits_block({"sarcasm": 0, "empathy": 0, "flirtatiousness": 0}) == ""

    # Mixed values: 0 omitted, low (1-3) and high (8-10) get behavioral anchors, mid (4-7) stays clean
    block = format_traits_block({
        "sarcasm": 9,
        "empathy": 2,
        "humor": 5,
        "flirtatiousness": 0,
        "formality": 10,
        "emotional_volatility": 1,
    })
    assert "Flirtatiousness" not in block
    assert "Sarcasm: 9/10 (razor-sharp, biting irony)" in block
    assert "Empathy: 2/10 (detached, objective, matter-of-fact)" in block
    assert "Humor: 5/10\n" in (block + "\n")
    assert "Formality: 10/10 (refined, formal, polished)" in block
    assert "Emotional Volatility: 1/10 (stoic, unflappable, emotionally steady)" in block

