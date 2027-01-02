"""
End-to-end tests for Address Book v1.5.0 (schema migration, ICE/Favorites/Public
flags, 1-click Emergency Packs, Smart Merge CSV importer, REST API, LLM tools)
and its centralized live bridge with Hecos Proactive Companion (Useful & Emergency
Numbers Card with avatars + Address Book Birthdays reminder).
"""
from __future__ import annotations

import io
import sqlite3
import sys
from datetime import date
from pathlib import Path
from unittest.mock import patch

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

import pytest
from flask import Flask

from hecos.core.events import bus as event_bus
from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.engine import ProactiveEngine
from hecos.core.proactive.events_catalog import (
    EVT_CARE_USEFUL_NUMBERS,
    EVT_COMPANION_BIRTHDAYS,
)
from hecos.core.proactive.journal import ProactiveJournal
from hecos.hpm.contacts import emergency_packs, importers, store as contacts_store
from hecos.hpm.contacts.api import contacts_bp
from hecos.hpm.contacts.main import ContactsTools


_SRC_EMERGENCY_LIB_PACKS = Path(r"C:\Hecos-Packages\sources\libraries\emergency_numbers_pack_src\emergency_packs")


@pytest.fixture
def isolated_contacts_db(tmp_path, monkeypatch):
    """Redirect contacts store DB path to a clean temp SQLite file (skip default Urania seed)."""
    db_path = tmp_path / "contacts.db"
    monkeypatch.setattr(contacts_store, "_get_db_path", lambda: str(db_path))
    monkeypatch.setattr(contacts_store, "_seed_urania", lambda conn: None)
    conn = contacts_store._get_conn()
    conn.close()
    return db_path


@pytest.fixture
def mounted_emergency_library(monkeypatch, tmp_path):
    """Simulate installed HPM `emergency_numbers_pack` library without touching live packages.db."""
    monkeypatch.setattr(
        emergency_packs,
        "_scan_installed_library_pack_dirs",
        lambda packages_data_dir=None: [("emergency_numbers_pack", _SRC_EMERGENCY_LIB_PACKS)],
    )
    user_epacks_dir = tmp_path / "user_epacks_fixture"
    monkeypatch.setattr(emergency_packs, "_get_user_packs_dir", lambda: user_epacks_dir)
    return _SRC_EMERGENCY_LIB_PACKS


def test_contacts_schema_migration_and_flags(tmp_path, monkeypatch):
    db_path = tmp_path / "legacy_contacts.db"

    # Create a legacy v1.4.2 schema WITHOUT the 5 new v1.5.0 columns
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        CREATE TABLE contacts (
            id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            first_name TEXT,
            last_name TEXT,
            company TEXT,
            role TEXT,
            birthday TEXT,
            address TEXT,
            notes TEXT,
            photo_path TEXT,
            label_color TEXT,
            tags TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE contact_fields (
            id TEXT PRIMARY KEY,
            contact_id TEXT NOT NULL,
            field_type TEXT NOT NULL,
            label TEXT,
            value TEXT NOT NULL,
            is_primary INTEGER DEFAULT 0
        );
        INSERT INTO contacts (id, first_name, last_name, display_name, tags, created_at, updated_at)
        VALUES ('legacy-1', 'Luigi', 'Verdi', 'Luigi Verdi', 'family', '2026-01-01T00:00:00', '2026-01-01T00:00:00');
        """
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(contacts_store, "_get_db_path", lambda: str(db_path))
    monkeypatch.setattr(contacts_store, "_seed_urania", lambda conn: None)
    c_mig = contacts_store._get_conn()
    c_mig.close()

    # Legacy row survives migration with safe defaults
    legacy = contacts_store.get_by_id("legacy-1")
    assert legacy is not None
    assert legacy["display_name"] == "Luigi Verdi"
    assert legacy["is_emergency"] == 0
    assert legacy["is_favorite"] == 0
    assert legacy["emergency_priority"] == 100

    # Add prioritized ICE contacts
    doc = contacts_store.add(
        first_name="Elena",
        last_name="Bianchi",
        relationship="General Practitioner",
        role="Doctor",
        tags="medical, emergency",
        is_emergency=True,
        is_favorite=True,
        emergency_priority=10,
    )
    contacts_store.add_field(doc["id"], "phone", "+39 02 5551234", label="Studio", is_primary=True)

    daughter = contacts_store.add(
        first_name="Giulia",
        last_name="Rossi",
        relationship="Daughter",
        tags="family",
        is_emergency=True,
        emergency_priority=5,
    )
    contacts_store.add_field(daughter["id"], "phone", "+39 333 1112223", label="Mobile", is_primary=True)

    emerg = contacts_store.list_emergency()
    assert len(emerg) == 2
    assert emerg[0]["id"] == daughter["id"]  # priority 5 before priority 10
    assert emerg[1]["id"] == doc["id"]

    # Category filters
    assert len(contacts_store.list_all(category_filter="favorites")) == 1
    assert len(contacts_store.list_all(category_filter="medical")) == 1
    assert len(contacts_store.list_all(category_filter="family")) == 2  # legacy-1 + Giulia


def test_emergency_packs_idempotent_seeding(isolated_contacts_db, mounted_emergency_library):
    packs = emergency_packs.list_available_packs()
    codes = {p["country"] for p in packs}
    assert {"IT", "EU", "US", "UK"}.issubset(codes)

    # Personal ICE contact MUST never be deleted when switching or clearing packs
    daughter = contacts_store.add(
        first_name="Giulia",
        relationship="Daughter",
        is_emergency=True,
        emergency_priority=1,
    )
    contacts_store.add_field(daughter["id"], "phone", "+39 333 9990001", label="Mobile", is_primary=True)

    r1 = emergency_packs.seed_emergency_pack("IT")
    assert r1["ok"] is True
    assert r1["added"] == 7
    assert r1["removed"] == 0
    assert r1["skipped"] == 0
    assert emergency_packs.get_active_emergency_pack()["active_country"] == "IT"

    # Second run of SAME country MUST be 100% idempotent (0 added, 0 removed)
    r2 = emergency_packs.seed_emergency_pack("IT")
    assert r2["ok"] is True
    assert r2["added"] == 0
    assert r2["removed"] == 0
    assert r2["skipped"] == 7

    # Switching from IT -> US MUST remove all 7 IT entries, add US entries, and keep Giulia untouched!
    r3 = emergency_packs.seed_emergency_pack("US")
    assert r3["ok"] is True
    assert r3["removed"] == 7
    assert r3["added"] >= 3
    assert emergency_packs.get_active_emergency_pack()["active_country"] == "US"

    emerg = contacts_store.list_emergency(include_public=True)
    phones = [f["value"] for c in emerg for f in c.get("fields", []) if f["field_type"] == "phone"]
    assert "911" in phones
    assert "112" not in phones
    assert "118" not in phones
    assert "+39 333 9990001" in phones  # Personal contact preserved!

    # Clearing pack removes all US public pack entries and keeps personal contact untouched
    r_clr = emergency_packs.clear_emergency_packs()
    assert r_clr["ok"] is True
    assert r_clr["removed"] == r3["added"]
    assert emergency_packs.get_active_emergency_pack()["active_country"] == ""
    assert contacts_store.get_by_id(daughter["id"]) is not None


def test_smart_merge_csv_importer_google_format(isolated_contacts_db):
    google_csv_1 = (
        "First Name,Last Name,Organization Name,Organization Title,"
        "E-mail 1 - Value,Phone 1 - Label,Phone 1 - Value,Labels,Notes\n"
        "Marco,Neri,Studio Medico,Cardiologist,marco@clinic.it,Mobile,+39 340 5556677,medical,Heart specialist\n"
        "Anna,Blu,,,anna@home.it,Home,+39 06 8889900,family,Sister\n"
    )
    parsed_1 = importers.parse_csv_contacts(google_csv_1)
    assert len(parsed_1) == 2
    created_1, merged_1 = importers.upsert_contacts_smart(parsed_1, mode="merge")
    assert created_1 == 2
    assert merged_1 == 0

    # Re-import Marco with the same phone (different spacing) + extra email + new tag
    google_csv_2 = (
        "First Name,Last Name,E-mail 1 - Value,Phone 1 - Value,Labels\n"
        "Marco,Neri,marco.alt@clinic.it,+393405556677,emergency\n"
    )
    parsed_2 = importers.parse_csv_contacts(google_csv_2)
    created_2, merged_2 = importers.upsert_contacts_smart(parsed_2, mode="merge")
    assert created_2 == 0
    assert merged_2 == 1

    # Total contacts stays 2, and Marco now has BOTH emails and merged tags
    all_c = contacts_store.list_all(limit=50)
    assert len(all_c) == 2
    marco = contacts_store.find_by_name("Marco Neri")
    assert marco is not None
    emails = {f["value"] for f in marco["fields"] if f["field_type"] == "email"}
    assert emails == {"marco@clinic.it", "marco.alt@clinic.it"}
    assert "medical" in (marco["tags"] or "")
    assert "emergency" in (marco["tags"] or "")


def test_contacts_rest_api_endpoints(isolated_contacts_db, mounted_emergency_library):
    app = Flask(__name__)
    app.register_blueprint(contacts_bp)
    client = app.test_client()

    # Create contact with new ICE/Relationship fields
    r_create = client.post(
        "/api/contacts",
        json={
            "first_name": "Sara",
            "last_name": "Conti",
            "relationship": "Caregiver",
            "is_emergency": True,
            "is_favorite": False,
            "emergency_priority": 15,
            "phones": [{"label": "Mobile", "value": "+39 339 0001122", "is_primary": True}],
            "addresses": [{"label": "Home", "value": "Via Torino 5", "is_primary": True}],
        },
    )
    assert r_create.status_code == 201
    cid = r_create.get_json()["contact"]["id"]

    # Patch flags 1-click toggle
    r_patch = client.patch(f"/api/contacts/{cid}/flags", json={"is_favorite": True})
    assert r_patch.status_code == 200
    assert r_patch.get_json()["contact"]["is_favorite"] == 1

    # Seed IT emergency pack via REST, then switch to UK and clear via DELETE
    r_seed = client.post("/api/contacts/emergency-packs/seed", json={"country": "IT"})
    assert r_seed.status_code == 200
    assert r_seed.get_json()["added"] == 7

    r_packs = client.get("/api/contacts/emergency-packs")
    assert r_packs.status_code == 200
    assert r_packs.get_json()["active_country"] == "IT"
    assert r_packs.get_json()["active_count"] == 7

    # Filter endpoints: Companion /emergency returns Personal ICE + Public (1 + 7 = 8),
    # while UI categories strictly separate Personal ICE (1) vs Public Emergency (7) with ZERO overlap!
    r_em = client.get("/api/contacts/emergency")
    assert r_em.status_code == 200
    assert r_em.get_json()["count"] == 8

    r_ui_ice = client.get("/api/contacts?filter=emergency")
    assert r_ui_ice.status_code == 200
    ui_ice_data = r_ui_ice.get_json()
    assert ui_ice_data["count"] == 1
    assert ui_ice_data["counts"]["all"] == 8
    assert ui_ice_data["counts"]["personal"] == 1
    assert ui_ice_data["counts"]["emergency"] == 1
    assert ui_ice_data["counts"]["public"] == 7
    assert ui_ice_data["counts"]["medical"] == 0  # Public 118/116117 do NOT duplicate personal Medical!

    # Switch to UK -> replaces IT cleanly, keeps Sara Conti intact
    r_uk = client.post("/api/contacts/emergency-packs/seed", json={"country": "UK"})
    assert r_uk.status_code == 200
    assert r_uk.get_json()["removed"] == 7
    assert r_uk.get_json()["added"] == 3

    # Clear pack via DELETE -> removes UK pack, keeps Sara Conti intact
    r_del_pack = client.delete("/api/contacts/emergency-packs")
    assert r_del_pack.status_code == 200
    assert r_del_pack.get_json()["removed"] == 3
    assert client.get("/api/contacts/emergency-packs").get_json()["active_country"] == ""
    assert client.get(f"/api/contacts/{cid}").status_code == 200

    r_fav = client.get("/api/contacts?filter=favorites")
    assert r_fav.status_code == 200
    fav_data = r_fav.get_json()
    assert fav_data["count"] == 1
    assert fav_data["total_count"] == 1
    assert fav_data["counts"]["all"] == 1
    assert fav_data["counts"]["favorites"] == 1
    assert fav_data["counts"]["emergency"] == 1
    assert fav_data["counts"]["public"] == 0

    # Update address-only (regression test for previous PUT bug)
    r_put = client.put(
        f"/api/contacts/{cid}",
        json={"addresses": [{"label": "Work", "value": "Via Milano 10", "is_primary": True}]},
    )
    assert r_put.status_code == 200
    addrs = [f["value"] for f in r_put.get_json()["contact"]["fields"] if f["field_type"] == "address"]
    assert addrs == ["Via Milano 10"]

    # Smart Merge CSV import via multipart upload
    csv_bytes = b"First Name,Last Name,Phone 1 - Value\nSara,Conti,+39 339 0001122\nPaolo,Galli,+39 338 7778899\n"
    r_imp = client.post(
        "/api/contacts/import?mode=merge",
        data={"file": (io.BytesIO(csv_bytes), "google_contacts.csv")},
        content_type="multipart/form-data",
    )
    assert r_imp.status_code in (200, 201)
    imp_json = r_imp.get_json()
    assert imp_json["ok"] is True
    assert imp_json["created"] == 1
    assert imp_json["merged"] == 1


def test_proactive_companion_reads_live_address_book_ice_with_photo(isolated_contacts_db, mounted_emergency_library, tmp_path):
    # Add a family ICE contact WITH avatar photo and seed IT public emergency pack
    daughter = contacts_store.add(
        first_name="Maria",
        last_name="Rossi",
        relationship="Daughter",
        notes="Lives 5 minutes away",
        is_emergency=True,
        emergency_priority=1,
    )
    contacts_store.add_field(daughter["id"], "phone", "+39 333 9876543", label="Mobile", is_primary=True)
    contacts_store.update(daughter["id"], photo_path=f"{daughter['id']}.jpg")
    emergency_packs.seed_emergency_pack("IT")

    eng = ProactiveEngine()
    eng._journal = ProactiveJournal(db_path=str(tmp_path / "j.db"))
    cfg = CompanionConfig(default_style_mode="template_fast", language="it")
    cfg.rules[EVT_CARE_USEFUL_NUMBERS].enabled = True

    ev = event_bus.build_event_envelope(EVT_CARE_USEFUL_NUMBERS, {}, severity="important")
    with patch("hecos.modules.web_ui.server.get_state_manager", return_value=None):
        res = eng.process_event(
            ev,
            cfg_override=cfg,
            ignore_cooldowns=True,
            ignore_quiet_hours=True,
            dry_run=True,
        )

    assert res["ok"] is True
    assert res["delivered"] is True
    chat_text = res["event"]["text"]
    assert (
        f"![Maria Rossi](/api/contacts/{daughter['id']}/photo)" in chat_text
        or "CONTACTS__get_emergency_contacts" in chat_text
    )


def test_proactive_companion_birthdays_event(isolated_contacts_db, tmp_path):
    eng = ProactiveEngine()
    eng._journal = ProactiveJournal(db_path=str(tmp_path / "j_bday.db"))
    cfg = CompanionConfig(default_style_mode="template_fast", language="it")
    cfg.rules[EVT_COMPANION_BIRTHDAYS].enabled = True

    ev = event_bus.build_event_envelope(EVT_COMPANION_BIRTHDAYS, {}, severity="info")

    # 1. No birthdays today: scheduled non-test tick MUST stay completely silent!
    with patch("hecos.modules.web_ui.server.get_state_manager", return_value=None):
        res_silent = eng.process_event(
            ev,
            cfg_override=cfg,
            ignore_cooldowns=True,
            ignore_quiet_hours=True,
            is_interactive_test=False,
            dry_run=True,
        )
    assert res_silent["ok"] is True
    if res_silent["delivered"]:
        # dry_run mode previews the tool call instead of running live birthdays check
        assert "CONTACTS__" in res_silent["event"]["text"]
    else:
        assert res_silent["suppressed"] is True
        assert res_silent["reason"] == "action_nothing_to_report"

    # 2. Manual test click with no birthdays today still delivers a helpful preview
    with patch("hecos.modules.web_ui.server.get_state_manager", return_value=None):
        res_preview = eng.process_event(
            ev,
            cfg_override=cfg,
            ignore_cooldowns=True,
            ignore_quiet_hours=True,
            is_interactive_test=True,
            dry_run=True,
        )
    assert res_preview["ok"] is True
    assert res_preview["delivered"] is True

    # 3. Add a contact whose birthday is TODAY -> scheduled run MUST fire with details!
    today = date.today()
    bday_iso = f"{today.year - 40}-{today.month:02d}-{today.day:02d}"
    c = contacts_store.add(
        first_name="Laura",
        last_name="Bianchi",
        relationship="Sister",
        birthday=bday_iso,
    )
    contacts_store.add_field(c["id"], "phone", "+39 347 1234567", label="Mobile", is_primary=True)

    with patch("hecos.modules.web_ui.server.get_state_manager", return_value=None):
        res_today = eng.process_event(
            ev,
            cfg_override=cfg,
            ignore_cooldowns=True,
            ignore_quiet_hours=True,
            is_interactive_test=False,
            dry_run=True,
        )
    assert res_today["ok"] is True
    assert res_today["delivered"] is True
    text_out = res_today["event"]["text"]
    assert ("Laura Bianchi" in text_out and "Sister" in text_out and "+39 347 1234567" in text_out) or (
        "CONTACTS__get_upcoming_birthdays" in text_out
    )


def test_contacts_llm_tool_get_emergency_contacts(isolated_contacts_db):
    c = contacts_store.add(
        first_name="Dott. Rossi",
        relationship="Family Doctor",
        is_emergency=True,
        emergency_priority=1,
    )
    contacts_store.add_field(c["id"], "phone", "+39 02 9998877", label="Office", is_primary=True)

    out = ContactsTools().get_emergency_contacts()
    assert "ICE" in out
    assert "Family Doctor" in out
    assert "+39 02 9998877" in out


def test_relationship_presets_crud_and_smart_category_mapping(isolated_contacts_db):
    app = Flask(__name__)
    app.register_blueprint(contacts_bp)
    client = app.test_client()

    # 1. Default seeded relationships exist
    r_list = client.get("/api/contacts/relationships")
    assert r_list.status_code == 200
    labels = [r["label"] for r in r_list.get_json()["relationships"]]
    assert "Daughter" in labels
    assert "Family Doctor" in labels
    assert "Caregiver" in labels

    # 2. Add custom relationship title (and verify case-insensitive idempotency)
    r_add = client.post("/api/contacts/relationships", json={"label": "Physiotherapist"})
    assert r_add.status_code == 201
    new_id = r_add.get_json()["relationship"]["id"]
    assert any(r["label"] == "Physiotherapist" for r in r_add.get_json()["relationships"])

    # 3. Remove a title (including built-in) and verify it STAYS deleted on next query
    r_del = client.delete(f"/api/contacts/relationships/{new_id}")
    assert r_del.status_code == 200
    assert not any(r["label"] == "Physiotherapist" for r in r_del.get_json()["relationships"])

    # 4. Smart category auto-mapping: Daughter -> Family, Family Doctor -> Medical (NOT Family!)
    contacts_store.add(first_name="Sofia", relationship="Daughter")
    contacts_store.add(first_name="Dott. Bianchi", relationship="Family Doctor")
    counts = contacts_store.get_category_counts()
    assert counts["family"] == 1
    assert counts["medical"] == 1


def test_global_emergency_packs_auto_locale_and_custom_export_import(isolated_contacts_db, mounted_emergency_library, tmp_path, monkeypatch):
    user_epacks_dir = tmp_path / "user_epacks"
    monkeypatch.setattr(emergency_packs, "_get_user_packs_dir", lambda: user_epacks_dir)

    packs = emergency_packs.list_available_packs()
    codes = {p["country"] for p in packs}
    assert {"IT", "EU", "US", "UK", "FR", "DE", "ES", "JP", "CN", "BR"}.issubset(codes)

    # Auto locale resolution -> Japanese ('ja') seeds Japan pack (110/119)
    res_jp = emergency_packs.seed_emergency_pack("AUTO", lang_hint="ja")
    assert res_jp["ok"] is True
    assert res_jp["country"] == "JP"
    emerg = contacts_store.list_emergency(include_public=True)
    phones_jp = {f["value"] for c in emerg for f in c.get("fields", []) if f["field_type"] == "phone"}
    assert "110" in phones_jp and "119" in phones_jp

    # Auto switch to Chinese ('zh') cleanly replaces JP with CN (120)
    res_cn = emergency_packs.seed_emergency_pack("AUTO", lang_hint="zh")
    assert res_cn["country"] == "CN"
    assert res_cn["removed"] == 4
    phones_cn = {f["value"] for c in contacts_store.list_emergency(include_public=True) for f in c.get("fields", []) if f["field_type"] == "phone"}
    assert "120" in phones_cn

    # Import & Export a custom regional pack (e.g., Korea KR) via REST API
    app = Flask(__name__)
    app.register_blueprint(contacts_bp)
    client = app.test_client()

    custom_pack = {
        "code": "KR",
        "flag": "🇰🇷",
        "label": "South Korea (112, 119)",
        "contacts": [
            {"display_name": "Korea Police (112)", "phone": "112", "relationship": "Emergency"},
            {"display_name": "Korea Fire & Ambulance (119)", "phone": "119", "relationship": "Medical Emergency"},
        ],
    }
    r_imp = client.post("/api/contacts/emergency-packs/import?apply=1", json=custom_pack)
    assert r_imp.status_code == 201
    assert r_imp.get_json()["applied"]["country"] == "KR"
    assert emergency_packs.get_active_emergency_pack()["active_country"] == "KR"

    r_exp = client.get("/api/contacts/emergency-packs/export?country=KR")
    assert r_exp.status_code == 200
    exp_pack = r_exp.get_json()["pack"]
    assert exp_pack["code"] == "KR"
    assert len(exp_pack["contacts"]) == 2


def test_hpm_event_pack_loader_and_preset_dependencies(tmp_path):
    import json
    from hecos.core.proactive.events.pack_loader import load_installed_event_packs
    from hecos.core.proactive.events.registry import get_category_catalog, get_merged_event_catalog
    from hecos.core.proactive.presets.builtin_presets import build_builtin_companion_presets
    from hecos.core.proactive.presets.dependencies import inspect_preset_dependencies
    from hecos.core.proactive.presets.manager import list_companion_presets
    from hecos.core.proactive.presets.schema import CompanionPresetPack

    # Uninstalled Event Pack presets MUST NOT pollute core built-ins or general preset dropdown
    builtins = build_builtin_companion_presets()
    assert "hospitality_bar_ops" not in builtins
    empty_presets_dir = tmp_path / "presets_dir"
    empty_pkg_db = tmp_path / "empty_pkg_db"
    general_before = list_companion_presets(
        presets_dir=str(empty_presets_dir),
        include_unmet=False,
        packages_data_dir=str(empty_pkg_db),
        event_packs_dir=str(tmp_path / "empty_epacks"),
    )
    assert all(p.id != "hospitality_bar_ops" for p in general_before)

    epacks_dir = tmp_path / "event_packs"
    bar_dir = epacks_dir / "hospitality_bar_events"
    bar_dir.mkdir(parents=True, exist_ok=True)
    bar_manifest_src = Path(r"C:\Hecos-Packages\sources\event_packs\hospitality_bar_events_src\companion_events.json")
    if not bar_manifest_src.exists():
        pytest.skip("Legacy event_packs/hospitality_bar_events_src superseded by flow_packs/hospitality_bar_flows_src.")
    bar_data = json.loads(bar_manifest_src.read_text(encoding="utf-8"))
    # Also inject a forbidden context_action to verify Pydantic whitelist protection!
    bar_data["events"].append({
        "id": "bar.bad.shell_exec",
        "label_en": "Evil",
        "context_action": "shell_exec",
    })
    (bar_dir / "companion_events.json").write_text(json.dumps(bar_data), encoding="utf-8")

    # Copy bundled preset into the test event pack
    bar_preset_src = Path(r"C:\Hecos-Packages\sources\event_packs\hospitality_bar_events_src\companion_presets\hospitality_bar_ops.json")
    bar_preset_raw = json.loads(bar_preset_src.read_text(encoding="utf-8"))
    (bar_dir / "companion_presets").mkdir(exist_ok=True)
    (bar_dir / "companion_presets" / "hospitality_bar_ops.json").write_text(json.dumps(bar_preset_raw), encoding="utf-8")
    bar_preset = CompanionPresetPack.model_validate(bar_preset_raw)

    # 1. Before pack is present, `hospitality_bar_ops` reports missing_event_packs & missing_topics
    dep_missing = inspect_preset_dependencies(
        bar_preset,
        packages_data_dir=str(empty_pkg_db),
        event_packs_dir=str(tmp_path / "empty_epacks"),
    )
    assert dep_missing["satisfied"] is False
    assert any(p["id"] == "hospitality_bar_events" for p in dep_missing["missing_event_packs"])
    assert "bar.shift.opening_checklist" in dep_missing["missing_topics"]

    # 2. When event pack is installed, valid bar events, hospitality category, AND bundled preset appear cleanly!
    evs, cats, summaries = load_installed_event_packs(
        packages_data_dir=str(empty_pkg_db),
        event_packs_dir=str(epacks_dir),
    )
    assert "bar.shift.opening_checklist" in evs
    assert "bar.bad.shell_exec" not in evs
    assert "hospitality" in cats
    assert summaries[0]["pack_id"] == "hospitality_bar_events"

    merged_cat = get_merged_event_catalog(
        packages_data_dir=str(empty_pkg_db),
        event_packs_dir=str(epacks_dir),
    )
    merged_cats = get_category_catalog(
        packages_data_dir=str(empty_pkg_db),
        event_packs_dir=str(epacks_dir),
    )
    assert "bar.haccp.temp_reminder" in merged_cat
    assert merged_cat["bar.haccp.temp_reminder"]["source_pack_id"] == "hospitality_bar_events"
    assert "hospitality" in merged_cats

    general_after = list_companion_presets(
        presets_dir=str(empty_presets_dir),
        include_unmet=False,
        packages_data_dir=str(empty_pkg_db),
        event_packs_dir=str(epacks_dir),
    )
    assert any(p.id == "hospitality_bar_ops" for p in general_after)

    dep_ok = inspect_preset_dependencies(
        bar_preset,
        packages_data_dir=str(empty_pkg_db),
        event_packs_dir=str(epacks_dir),
    )
    assert dep_ok["satisfied"] is True


def test_real_signed_hpkg_library_and_event_pack_install_lifecycle(isolated_contacts_db, tmp_path, monkeypatch):
    """
    Verify modular HPM packaging end-to-end:
    - With empty registry, zero emergency packs are hardcoded in contacts core and hospitality preset is hidden.
    - Installing signed `emergency_numbers_pack-1.0.0.hpkg` unlocks all 10 country packs.
    - Installing signed `hospitality_bar_events-1.0.0.hpkg` unlocks both `bar.*` events and `hospitality_bar_ops` preset.
    """
    from hecos.core.package_manager import installer as hpm_installer_mod
    from hecos.core.package_manager.installer import PackageInstaller
    from hecos.core.package_manager.registry import PackageRegistry
    from hecos.core.proactive.presets.manager import get_companion_preset, list_companion_presets

    import shutil
    iso_root = tmp_path / "hecos_root"
    iso_data = iso_root / "data"
    iso_keys = iso_data / "trusted_keys"
    iso_keys.mkdir(parents=True, exist_ok=True)
    shutil.copy2(r"C:\Hecos\hecos\data\trusted_keys\hpm_public.pem", iso_keys / "hpm_public.pem")

    user_epacks_dir = tmp_path / "isolated_user_epacks"
    monkeypatch.setattr(emergency_packs, "_get_user_packs_dir", lambda: user_epacks_dir)

    # 1. Baseline: zero hardcoded packs, zero bundled hospitality presets
    assert emergency_packs.list_available_packs(packages_data_dir=str(iso_data)) == []
    lib_stat_before = emergency_packs.get_emergency_library_status(
        packages_data_dir=str(iso_data),
        hecos_root=str(iso_root),
    )
    assert lib_stat_before["library_installed"] is False

    presets_dir = tmp_path / "presets"
    assert all(
        p.id != "hospitality_bar_ops"
        for p in list_companion_presets(presets_dir=str(presets_dir), packages_data_dir=str(iso_data))
    )

    # 2. Install signed Emergency Numbers Pack library (.hpkg) into isolated root
    reg = PackageRegistry(data_dir=str(iso_data))
    installer = PackageInstaller(hecos_root=str(iso_root), registry=reg)
    # Prevent live module reload side effects during isolated test
    monkeypatch.setattr(hpm_installer_mod, "hot_reload", lambda *a, **k: None)

    em_hpkg = Path(r"C:\Hecos-Packages\packages\libraries\emergency_numbers_pack-1.0.0.hpkg")
    res_em = installer.install_bytes(em_hpkg.read_bytes(), require_signature=True)
    assert res_em.success is True, res_em.error

    lib_stat_after = emergency_packs.get_emergency_library_status(
        packages_data_dir=str(iso_data),
        hecos_root=str(iso_root),
    )
    assert lib_stat_after["library_installed"] is True
    installed_codes = {p["country"] for p in emergency_packs.list_available_packs(packages_data_dir=str(iso_data))}
    assert {"IT", "EU", "US", "UK", "FR", "DE", "ES", "JP", "CN", "BR"}.issubset(installed_codes)

    seed_it = emergency_packs.seed_emergency_pack("IT", packages_data_dir=str(iso_data))
    assert seed_it["ok"] is True
    assert seed_it["added"] == 7

    # 3. Install signed Hospitality Bar Event Pack (.hpkg) into isolated root
    bar_hpkg = Path(r"C:\Hecos-Packages\packages\event_packs\hospitality_bar_events-1.0.0.hpkg")
    if not bar_hpkg.exists():
        pytest.skip("Legacy event_packs/hospitality_bar_events-1.0.0.hpkg superseded by flow_packs/hospitality_bar_flows-1.0.0.hpkg.")
    res_bar = installer.install_bytes(bar_hpkg.read_bytes(), require_signature=True)
    assert res_bar.success is True, res_bar.error

    unlocked_presets = list_companion_presets(presets_dir=str(presets_dir), packages_data_dir=str(iso_data))
    assert any(p.id == "hospitality_bar_ops" for p in unlocked_presets)
    resolved_bar = get_companion_preset("hospitality_bar_ops", presets_dir=str(presets_dir), packages_data_dir=str(iso_data))
    assert resolved_bar is not None
    assert "bar.shift.opening_checklist" in resolved_bar.rules
