"""Regression & Playwright UI tests for Simple Maps v1.4.3 (Multi-line Route HUD, Pin Street+House, Swap, Copy)."""
from __future__ import annotations

import json
import sys
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import jinja2
import pytest
from flask import Flask


_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

_LIVE_MAP = _REPO_ROOT / "hecos" / "hpm" / "map"
_LIVE_EXT = _REPO_ROOT / "hecos" / "modules" / "web_ui" / "extensions" / "map_widget"
_SRC_MAP = Path(r"C:\Hecos-Packages\sources\plugins\map_src")
_PKG_OUT = Path(r"C:\Hecos-Packages\packages\plugins\map-1.4.3.hpkg")


def _fake_resp(status_code: int, payload=None, content: bytes = b""):
    return SimpleNamespace(status_code=status_code, json=lambda: payload, content=content)


def test_map_sync_modular_splits_and_rebuilt_hpkg():
    if _SRC_MAP.exists():
        for rel in (
            "main.py",
            "map_settings.py",
            "map_geocoder.py",
            "map_offline_regions.py",
            "map_geo_math.py",
            "map_pins.py",
            "map_state.py",
            "hpkg_manifest.toml",
            "map_widget/main.py",
            "map_widget/static/js/map_widget.js",
            "map_widget/static/js/map_widget_engine.js",
            "map_widget/static/js/map_widget_offline_ui.js",
            "map_widget/static/js/map_widget_pins_ui.js",
            "map_widget/static/js/map_widget_route_ui.js",
            "map_widget/static/css/map_widget.css",
            "map_widget/static/css/map_widget_features.css",
            "map_widget/templates/map_widget_widget.html",
        ):
            assert (_LIVE_MAP / rel).read_bytes() == (_SRC_MAP / rel).read_bytes(), f"Mismatch in {rel}"
            if rel.endswith((".py", ".js", ".css", ".html")):
                lines = len((_SRC_MAP / rel).read_text(encoding="utf-8").splitlines())
                assert lines <= 650, f"Modular file {rel} exceeded line limit ({lines} lines)"

        assert _PKG_OUT.exists()
        with zipfile.ZipFile(_PKG_OUT, "r") as zf:
            manifest_txt = zf.read("hpkg_manifest.toml").decode("utf-8")
            assert 'version = "1.4.3"' in manifest_txt
            assert "signature =" in manifest_txt
            names = set(zf.namelist())
            assert {"map_offline_regions.py", "map_geo_math.py", "map_pins.py", "map_state.py"} <= names
            assert {
                "map_widget/static/js/map_widget_engine.js",
                "map_widget/static/js/map_widget_offline_ui.js",
                "map_widget/static/js/map_widget_pins_ui.js",
                "map_widget/static/js/map_widget_route_ui.js",
            } <= names

        # All locales share identical keys and source code keeps English as reference language
        en_keys = set(json.loads((_SRC_MAP / "locales" / "en.json").read_text(encoding="utf-8")).keys())
        for loc_dir in (_SRC_MAP / "locales", _SRC_MAP / "map_widget" / "locales"):
            for lang in ("en", "it", "es"):
                data = json.loads((loc_dir / f"{lang}.json").read_text(encoding="utf-8"))
                assert set(data.keys()) == en_keys, f"Locale key mismatch in {loc_dir}/{lang}.json"
                assert "ext_map_reg_sardegna" in data

        for code_rel in ("main.py", "map_offline_regions.py", "map_widget/main.py", "map_widget/templates/map_widget_widget.html", "map_widget/static/js/map_widget.js", "map_widget/static/js/map_widget_engine.js", "map_widget/static/js/map_widget_offline_ui.js"):
            txt = (_SRC_MAP / code_rel).read_text(encoding="utf-8")
            for forbidden in ("Scaricamento", "Pronto su disco", "La tua zona", "Europa Completa", "Mondo Base", "Plugin MAP non disponibile"):
                assert forbidden not in txt, f"Hardcoded Italian '{forbidden}' found in {code_rel}"

    cr_js = (_REPO_ROOT / "hecos" / "modules" / "web_ui" / "static" / "js" / "control_room_grid_render.js").read_text(encoding="utf-8")
    assert "geolocation;" in cr_js


def test_backend_local_first_and_offline_region_downloader(tmp_path, monkeypatch):
    from hecos.hpm.map import main as map_mod
    from hecos.hpm.map import map_geocoder, map_offline_regions

    plugin = map_mod.MapPlugin(base_dir=str(tmp_path))
    monkeypatch.setattr(plugin.geocoder, "gazetteer_path", str(_LIVE_EXT / "static" / "data" / "cities_local.json"))
    monkeypatch.setattr(map_mod, "tools", plugin)

    def fake_requests_get(url, params=None, headers=None, timeout=8):
        if "nominatim.openstreetmap.org/reverse" in url:
            return _fake_resp(
                200,
                {
                    "display_name": "7, Via Vittorio Bachelet, Serdiana, Cagliari, Sardegna, Italia",
                    "address": {"road": "Via Vittorio Bachelet", "house_number": "7", "city": "Serdiana"},
                },
            )
        if "nominatim" in url:
            return _fake_resp(429, [])
        if "photon.komoot.io" in url:
            return _fake_resp(
                200,
                {
                    "features": [
                        {
                            "geometry": {"coordinates": [12.4922, 41.8902]},
                            "properties": {"name": "Colosseo", "city": "Roma", "country": "Italia"},
                        }
                    ]
                },
            )
        if "ipwho.is" in url:
            return _fake_resp(200, {"success": True, "latitude": 39.22, "longitude": 9.12, "city": "Cagliari", "region": "Sardegna", "country": "Italy"})
        if "arcgisonline" in url or "tile.openstreetmap.org" in url:
            return _fake_resp(200, content=b"\xff\xd8\xff\xe0FAKE_JPEG_TILE")
        return _fake_resp(404, {})

    monkeypatch.setattr(map_geocoder.requests, "get", fake_requests_get)
    monkeypatch.setattr(map_offline_regions.requests, "get", fake_requests_get)

    # 1. Local defaults
    assert plugin.get_widget_settings()["enable_online_services"] is False
    assert plugin.geocode("Via Bachelet, 7, Serdiana, 09040 Ca (IT), Cagliari")["provider"] == "local_gazetteer"
    assert plugin.geocode("39.3786, 9.1558")["provider"] == "local_coords"
    assert plugin.get_ip_location().get("online_disabled") is True

    # 2. World catalog contains Local, Italy, France, South America
    catalog = plugin.get_offline_catalog(lat=39.3765, lon=9.1563)
    reg_ids = {r["id"] for r in catalog}
    assert {"home_area", "italy", "france", "south_america", "world_base"} <= reg_ids

    # 3. Flask offline catalog, download, status, tile serving, and cache clear
    from hecos.hpm.map.map_widget.main import init_routes

    app = Flask(__name__)
    init_routes(app)
    client = app.test_client()

    cat_resp = client.get("/api/widgets/map/offline/catalog?lat=39.3765&lon=9.1563").get_json()
    assert cat_resp["ok"] is True

    dl_resp = client.post(
        "/api/widgets/map/offline/download",
        json={"region_id": "home_area", "provider": "esri_streets", "lat": 39.3765, "lon": 9.1563},
    )
    assert dl_resp.status_code == 200
    assert dl_resp.get_json()["ok"] is True

    # Wait briefly for background tile downloader to finish fake tiles
    deadline = time.monotonic() + 6.0
    status = {}
    while time.monotonic() < deadline:
        status = client.get("/api/widgets/map/offline/status").get_json()["status"]
        if not status.get("running"):
            break
        time.sleep(0.05)

    assert status["running"] is False
    assert status["done"] > 0
    assert status["cache"]["tiles"] == status["done"]
    prov_meta = status["cache"]["providers"]["esri_streets"]
    assert prov_meta["min_zoom"] == 10
    assert prov_meta["max_zoom"] == 15

    # Pick one downloaded tile and verify /api/widgets/map/tiles serves it even with online disabled!
    sample_z, sample_x, sample_y = map_offline_regions.enumerate_region_tiles(
        map_offline_regions.bbox_from_center(39.3765, 9.1563, 12.0), 10, 15
    )[0]
    tile_resp = client.get(f"/api/widgets/map/tiles/esri_streets/{sample_z}/{sample_x}/{sample_y}")
    assert tile_resp.status_code == 200
    assert tile_resp.data == b"\xff\xd8\xff\xe0FAKE_JPEG_TILE"

    # Uncached coordinate returns 204 cleanly while online disabled
    miss_resp = client.get("/api/widgets/map/tiles/esri_streets/18/0/0")
    assert miss_resp.status_code == 204

    # Clear cache removes stored tiles
    clr_resp = client.post("/api/widgets/map/offline/clear", json={}).get_json()
    assert clr_resp["cache"]["tiles"] == 0

    # 4. Geo math, LLM autonomous controls, slash commands & Flask Pins/Destination/State routes
    assert "/map" in plugin.slash_commands[0]["aliases"]
    assert "39°22'35\"N" in plugin.MAP__focus_location("39.3765, 9.1563", zoom=14)
    pin_out = plugin.slash_pin("HomeBase | 39.3765, 9.1563")
    assert "HomeBase" in pin_out
    assert "HomeBase" in plugin.slash_pins()

    route_out = plugin.slash_route("HomeBase -> 41.9028, 12.4964")
    assert "km" in route_out and "NE" in route_out
    assert "HomeBase" in plugin.MAP__get_map_state()

    pins_get = client.get("/api/widgets/map/pins").get_json()
    assert pins_get["ok"] is True and len(pins_get["pins"]) == 1
    pin_id = pins_get["pins"][0]["id"]

    dest_post = client.post("/api/widgets/map/destination", json={"origin": "HomeBase", "query": "40.7259, 8.5556"}).get_json()
    assert dest_post["ok"] is True
    assert 130 <= dest_post["route"]["distance_km"] <= 190

    # Swap route origin <-> destination via Flask & slash command
    swap_post = client.post("/api/widgets/map/destination/swap").get_json()
    assert swap_post["ok"] is True
    assert swap_post["route"]["destination"]["name"] == "HomeBase"
    assert "HomeBase" in plugin.slash_swap_route()

    # Typing "home" resolves local custom_address / user profile instead of geocoding "Home, USA"
    plugin.save_widget_settings({"custom_address": "Serdiana", "enable_online_services": False})
    home_alias = plugin.resolve_place("home")
    assert "Serdiana" in home_alias.get("display_name", "") and home_alias.get("lat", 0) > 38.0

    # Online reverse geocode extracts structured street + house number into /reverse & pins
    plugin.save_widget_settings({"enable_online_services": True})
    rev_res = client.get("/api/widgets/map/reverse?lat=39.37858&lon=9.15583").get_json()
    assert rev_res["ok"] is True
    assert rev_res["short_address"] == "Via Vittorio Bachelet, 7, Serdiana"

    pin_rev = client.post("/api/widgets/map/pins", json={"name": "Casa Bachelet", "lat": 39.37858, "lon": 9.15583}).get_json()
    assert pin_rev["ok"] is True
    assert pin_rev["pin"]["short_address"] == "Via Vittorio Bachelet, 7, Serdiana"
    client.delete(f"/api/widgets/map/pins/{pin_rev['pin']['id']}")

    state_snap = client.get("/api/widgets/map/state").get_json()
    assert state_snap["ok"] is True and state_snap["active_route"] is not None

    assert "cleared" in plugin.slash_map_clear().lower()
    del_res = client.delete(f"/api/widgets/map/pins/{pin_id}").get_json()
    assert del_res["ok"] is True and del_res["pins"] == []


def test_playwright_map_widget_modular_offline_regions_and_local_streets():
    playwright = pytest.importorskip("playwright.sync_api")

    tpl_dir = _LIVE_EXT / "templates"
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(tpl_dir)))
    en_i18n = json.loads((_LIVE_MAP / "locales" / "en.json").read_text(encoding="utf-8"))
    env.globals["t"] = lambda key: en_i18n.get(key, key)
    widget_html = env.get_template("map_widget_widget.html").render(version="1.4.3", in_control_room=False)

    css_text = (_LIVE_EXT / "static" / "css" / "map_widget.css").read_text(encoding="utf-8")
    css_feat = (_LIVE_EXT / "static" / "css" / "map_widget_features.css").read_text(encoding="utf-8")
    js_engine = (_LIVE_EXT / "static" / "js" / "map_widget_engine.js").read_text(encoding="utf-8")
    js_offline = (_LIVE_EXT / "static" / "js" / "map_widget_offline_ui.js").read_text(encoding="utf-8")
    js_pins = (_LIVE_EXT / "static" / "js" / "map_widget_pins_ui.js").read_text(encoding="utf-8")
    js_route = (_LIVE_EXT / "static" / "js" / "map_widget_route_ui.js").read_text(encoding="utf-8")
    js_main = (_LIVE_EXT / "static" / "js" / "map_widget.js").read_text(encoding="utf-8")
    leaflet_css = (_LIVE_EXT / "static" / "vendor" / "leaflet.css").read_text(encoding="utf-8")
    leaflet_js = (_LIVE_EXT / "static" / "vendor" / "leaflet.js").read_text(encoding="utf-8")
    maplibre_css = (_LIVE_EXT / "static" / "vendor" / "maplibre-gl.css").read_text(encoding="utf-8")
    maplibre_js = (_LIVE_EXT / "static" / "vendor" / "maplibre-gl.js").read_text(encoding="utf-8")
    countries_geo = (_LIVE_EXT / "static" / "data" / "countries.geo.json").read_text(encoding="utf-8")
    cities_json = (_LIVE_EXT / "static" / "data" / "cities_local.json").read_text(encoding="utf-8")

    # Tiny valid 1x1 PNG for mocked cached tile responses
    tiny_png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\x0bIDATx\x9cc`\x00\x02"
        b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    )

    with playwright.sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 640, "height": 820})
        errors = []
        external_requests = []
        page.on("pageerror", lambda err: errors.append(str(err)))

        try:
            html_shell = f"""
                <!DOCTYPE html>
                <html>
                <head>
                  <meta charset="utf-8">
                  <style>
                    :root {{ --bg2: #141726; --bg3: #1c2033; --text: #e2e8f0; --muted: #8b95a8; --accent: #6c8cff; --accent-rgb: 108,140,255; --border: #252b46; }}
                  </style>
                </head>
                <body>
                  {widget_html}
                </body>
                </html>
            """

            state = {
                "settings": {
                    "default_source": "profile",
                    "tile_style": "local",
                    "local_theme": "cyber_dark",
                    "offline_tile_provider": "esri_streets",
                    "zoom": 13,
                    "auto_fallback": True,
                    "show_coords": True,
                    "show_tech_hud": True,
                    "custom_address": "",
                    "enable_online_services": False,
                },
                "cache_tiles": 0,
                "dl_calls": 0,
                "pins": [],
                "route": None,
            }

            regions = [
                {"id": "home_area", "group": "local", "name": "My Area (Home / Position ±12 km · Streets)", "estimated_mb": 4.2},
                {"id": "sardegna", "group": "italy", "name": "Sardinia", "estimated_mb": 3.5},
                {"id": "italy", "group": "europe", "name": "Italy (Full)", "estimated_mb": 9.8},
                {"id": "france", "group": "europe", "name": "France", "estimated_mb": 11.4},
                {"id": "south_america", "group": "world", "name": "South America", "estimated_mb": 14.2},
            ]

            def _cache_payload():
                if not state["cache_tiles"]:
                    return {"tiles": 0, "mb": 0, "providers": {}}
                return {
                    "tiles": state["cache_tiles"],
                    "mb": round(state["cache_tiles"] * 0.015, 2),
                    "providers": {
                        "esri_streets": {
                            "tiles": state["cache_tiles"],
                            "mb": round(state["cache_tiles"] * 0.015, 2),
                            "min_zoom": 7,
                            "max_zoom": 11,
                        }
                    },
                }

            def _route_handler(route):
                url = route.request.url
                if not url.startswith("http://127.0.0.1:9884/"):
                    external_requests.append(url)
                    if url.startswith("https://tiles.openfreemap.org/styles/"):
                        route.fulfill(
                            status=200,
                            content_type="application/json",
                            body=json.dumps({"version": 8, "sources": {}, "layers": [{"id": "bg", "type": "background", "paint": {"background-color": "#0d111a"}}]}),
                        )
                    else:
                        route.abort()
                    return

                path = url.replace("http://127.0.0.1:9884", "").split("?")[0]
                static_map = {
                    "/": ("text/html; charset=utf-8", html_shell),
                    "/ext/map_widget/static/css/map_widget.css": ("text/css; charset=utf-8", css_text),
                    "/ext/map_widget/static/css/map_widget_features.css": ("text/css; charset=utf-8", css_feat),
                    "/ext/map_widget/static/vendor/leaflet.css": ("text/css; charset=utf-8", leaflet_css),
                    "/ext/map_widget/static/vendor/maplibre-gl.css": ("text/css; charset=utf-8", maplibre_css),
                    "/ext/map_widget/static/vendor/leaflet.js": ("application/javascript; charset=utf-8", leaflet_js),
                    "/ext/map_widget/static/vendor/maplibre-gl.js": ("application/javascript; charset=utf-8", maplibre_js),
                    "/ext/map_widget/static/js/map_widget_engine.js": ("application/javascript; charset=utf-8", js_engine),
                    "/ext/map_widget/static/js/map_widget_offline_ui.js": ("application/javascript; charset=utf-8", js_offline),
                    "/ext/map_widget/static/js/map_widget_pins_ui.js": ("application/javascript; charset=utf-8", js_pins),
                    "/ext/map_widget/static/js/map_widget_route_ui.js": ("application/javascript; charset=utf-8", js_route),
                    "/ext/map_widget/static/js/map_widget.js": ("application/javascript; charset=utf-8", js_main),
                    "/ext/map_widget/static/data/countries.geo.json": ("application/json; charset=utf-8", countries_geo),
                    "/ext/map_widget/static/data/cities_local.json": ("application/json; charset=utf-8", cities_json),
                }
                if path in static_map:
                    ct, body = static_map[path]
                    route.fulfill(status=200, content_type=ct, body=body)
                elif path == "/api/widgets/map/settings":
                    if route.request.method == "POST":
                        state["settings"].update(json.loads(route.request.post_data or "{}"))
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "settings": state["settings"]}))
                elif path == "/api/widgets/map/home":
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "lat": 39.3765, "lon": 9.1563, "display_name": "Serdiana, Cagliari, Italia", "provider": "local_gazetteer", "source": "profile"}))
                elif path == "/api/widgets/map/offline/catalog":
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "regions": regions, "status": {"running": False, "cache": _cache_payload()}}))
                elif path == "/api/widgets/map/offline/download":
                    state["dl_calls"] += 1
                    state["cache_tiles"] = 120
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "status": {"running": True, "region_id": "sardegna", "region_name": "Sardinia", "provider": "esri_streets", "total": 120, "done": 60, "percent": 50, "cache": _cache_payload()}}))
                elif path == "/api/widgets/map/offline/status":
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "status": {"running": False, "region_id": "sardegna", "region_name": "Sardinia", "provider": "esri_streets", "total": 120, "done": 120, "percent": 100, "cache": _cache_payload()}}))
                elif path.startswith("/api/widgets/map/tiles/"):
                    route.fulfill(status=200, content_type="image/png", body=tiny_png)
                elif path == "/api/widgets/map/reverse":
                    route.fulfill(
                        status=200,
                        content_type="application/json",
                        body=json.dumps({
                            "ok": True,
                            "short_address": "Via Vittorio Bachelet, 7, Serdiana",
                            "address": "7, Via Vittorio Bachelet, Serdiana, Cagliari, Sardegna, Italia",
                        }),
                    )
                elif path == "/api/widgets/map/origin":
                    route.fulfill(status=200, content_type="application/json", body='{"ok": true}')
                elif path == "/api/widgets/map/pins":
                    if route.request.method == "POST":
                        body = json.loads(route.request.post_data or "{}")
                        state["pins"].append({"id": f"p{len(state['pins'])+1}", "name": body["name"], "lat": body["lat"], "lon": body["lon"], "short_address": body.get("short_address") or "Via Vittorio Bachelet, 7, Serdiana", "address": body.get("address", body.get("note", "")), "note": body.get("note", "")})
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "pins": state["pins"]}))
                elif path.startswith("/api/widgets/map/pins/"):
                    pid = path.rsplit("/", 1)[-1]
                    state["pins"] = [x for x in state["pins"] if x["id"] != pid]
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "pins": state["pins"]}))
                elif path == "/api/widgets/map/destination/swap":
                    if state["route"]:
                        state["route"] = {
                            **state["route"],
                            "origin": state["route"]["destination"],
                            "destination": state["route"]["origin"],
                            "bearing_deg": 141.0,
                            "cardinal": "SE",
                        }
                    route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "route": state["route"]}))
                elif path == "/api/widgets/map/destination":
                    if route.request.method == "DELETE":
                        state["route"] = None
                        route.fulfill(status=200, content_type="application/json", body='{"ok": true, "route": null}')
                    else:
                        state["route"] = {
                            "origin": {"lat": 39.3765, "lon": 9.1563, "name": "Serdiana", "address": "Serdiana, Cagliari, Italia"},
                            "destination": {"lat": 39.9062, "lon": 8.5917, "name": "Oristano", "address": "Oristano, Sardegna, Italia"},
                            "distance_km": 76.4,
                            "bearing_deg": 321.0,
                            "cardinal": "NW",
                            "routing_mode": "geodesic_offline",
                            "eta": {"walk": {"label": "15h 17m"}, "bike": {"label": "4h 15m"}, "car": {"label": "1h 04m"}},
                            "geometry": {"type": "LineString", "coordinates": [[9.1563, 39.3765], [8.5917, 39.9062]]},
                            "bounds": [[8.5917, 39.3765], [9.1563, 39.9062]],
                        }
                        route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "route": state["route"]}))
                elif path == "/api/widgets/map/events":
                    sse_body = f"event: snapshot\ndata: {json.dumps({'pins': state['pins'], 'active_route': state['route']})}\n\n"
                    route.fulfill(status=200, content_type="text/event-stream", body=sse_body)
                else:
                    route.fulfill(status=404, content_type="application/json", body="{}")

            page.route("**/*", _route_handler)
            page.goto("http://127.0.0.1:9884/")

            # 1. Local mode renders with zero external requests, city labels & technical DMS HUD
            page.wait_for_function("() => document.getElementById('mw-location')?.textContent?.includes('Serdiana')")
            assert page.text_content("#mw-mode-chip") == "Local"
            page.wait_for_function("() => document.getElementById('mw-hud-dms')?.textContent?.includes('39°')")
            page.wait_for_function("() => document.querySelectorAll('.mw-local-city-label').length >= 3")
            assert external_requests == []

            # 1b. Save a Pin (with full-address tooltip), calculate Route, Swap Origin <-> Destination, and Save Route -> Pin
            page.click("#mw-pin-btn")
            page.fill("#mw-pin-name-input", "Serdiana HQ")
            page.click("#mw-pin-save-btn")
            page.wait_for_function("() => document.querySelectorAll('.mw-pin-chip').length === 1")
            pin_title = page.get_attribute(".mw-pin-chip", "title")
            assert "Serdiana, Cagliari, Italia" in pin_title and "39.37650" in pin_title
            assert "Via Vittorio Bachelet, 7, Serdiana" in (page.text_content(".mw-pin-chip-addr") or "")

            page.click("#mw-route-btn")
            page.fill("#mw-route-input", "Oristano")
            page.click("#mw-route-go-btn")
            page.wait_for_function("() => document.getElementById('mw-route-hud-text')?.textContent?.includes('76.4 km')")
            hud_text = page.text_content("#mw-route-hud-text") or ""
            assert "Origin" in hud_text and "Destination" in hud_text and "By car" in hud_text and "On foot" in hud_text
            assert page.locator("#mw-route-hud-text .mw-route-arrow").count() == 1

            page.click("#mw-route-swap-hud-btn")
            page.wait_for_function("() => (document.querySelectorAll('#mw-route-hud-text .mw-route-place')[0]?.textContent || '').includes('Oristano')")

            page.click("#mw-route-topin-btn")
            page.wait_for_function("() => document.getElementById('mw-pin-popover')?.classList.contains('open')")
            page.click("#mw-pin-save-btn")
            page.wait_for_function("() => document.querySelectorAll('.mw-pin-chip').length === 2")

            # 2. Open Settings gear -> English reference labels + World & Region selector populated
            page.click("#mw-settings-btn")
            page.wait_for_function("() => document.querySelectorAll('#mw-offline-region option').length === 5")
            opt_values = page.evaluate("() => Array.from(document.querySelectorAll('#mw-offline-region option')).map(o => o.value)")
            assert opt_values == ["home_area", "sardegna", "italy", "france", "south_america"]
            sard_text = page.evaluate("() => document.querySelector('#mw-offline-region option[value=\"sardegna\"]').textContent")
            assert sard_text.startswith("Sardinia")

            # 3. Select Sardinia and download offline pack -> switches badge to "Local + Streets" and mounts overzoom (maxzoom=11)
            page.select_option("#mw-offline-region", "sardegna")
            page.click("#mw-offline-dl-btn")
            page.wait_for_function("() => document.getElementById('mw-offline-cache-info')?.textContent?.includes('120 tiles')")
            page.wait_for_function("() => document.getElementById('mw-mode-chip')?.textContent === 'Local + Streets'")
            assert page.evaluate("() => window.mapWidget.renderer.offlineMaxZoom") == 11

            # 4. Switching offline layer dropdown gives immediate feedback when uncached, and switches cleanly back to cached ESRI
            page.select_option("#mw-offline-provider", "osm")
            page.wait_for_function("() => document.getElementById('mw-offline-progress-text')?.textContent?.includes('Not downloaded yet')")
            assert page.evaluate("() => window.mapWidget.settings.offline_tile_provider") == "osm"

            page.select_option("#mw-offline-provider", "esri_streets")
            page.wait_for_function("() => document.getElementById('mw-offline-progress-text')?.textContent?.includes('Ready on disk')")
            page.wait_for_function("() => document.getElementById('mw-mode-chip')?.textContent === 'Local + Streets'")

            # 5. Switching quick style dropdown to Vector Dark 3D activates online OpenFreeMap
            page.select_option("#mw-style-selector", "vector_dark")
            page.wait_for_function("() => document.getElementById('mw-mode-chip')?.textContent === 'OpenFreeMap 3D Dark'")
            assert errors == []
        finally:
            browser.close()
