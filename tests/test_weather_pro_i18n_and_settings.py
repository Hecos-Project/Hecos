import json
import sys
from pathlib import Path

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from flask import Flask
from flask_login import LoginManager

from hecos.hpm.weather_pro.weather_pro_config.config_manager import WeatherProConfig
from hecos.modules.web_ui.extensions.weather_pro_widget.main import SUPPORTED_LANGUAGES, init_routes

_WIDGET_LOCALES = Path(_REPO_ROOT) / "hecos" / "modules" / "web_ui" / "extensions" / "weather_pro_widget" / "locales"
_PLUGIN_LOCALES = Path(_REPO_ROOT) / "hecos" / "hpm" / "weather_pro" / "locales"


def test_all_15_locale_packs_have_complete_keys():
    codes = [item["code"] for item in SUPPORTED_LANGUAGES if item["code"] != "auto"]
    assert len(codes) == 15
    for asian_code in ("zh", "ja", "ko", "hi", "th", "vi", "id"):
        assert asian_code in codes

    en_widget = json.loads((_WIDGET_LOCALES / "en.json").read_text(encoding="utf-8"))
    en_plugin = json.loads((_PLUGIN_LOCALES / "en.json").read_text(encoding="utf-8"))

    for code in codes:
        w_data = json.loads((_WIDGET_LOCALES / f"{code}.json").read_text(encoding="utf-8"))
        p_data = json.loads((_PLUGIN_LOCALES / f"{code}.json").read_text(encoding="utf-8"))
        missing_w = set(en_widget.keys()) - set(w_data.keys())
        missing_p = set(en_plugin.keys()) - set(p_data.keys())
        assert not missing_w, f"Missing widget keys in {code}: {missing_w}"
        assert not missing_p, f"Missing plugin keys in {code}: {missing_p}"


def test_weather_pro_widget_routes_and_config_language():
    app = Flask(__name__)
    app.secret_key = "test-secret"
    app.config["LOGIN_DISABLED"] = True
    LoginManager(app)
    init_routes(app)

    client = app.test_client()
    for code in ("ja", "zh", "ko", "hi", "ar", "it"):
        resp = client.get(f"/api/weather_pro/locales?lang={code}")
        assert resp.status_code == 200
        payload = resp.get_json()
        assert payload["ok"] is True
        assert payload["lang"] == code
        assert payload["translations"]["wp_sunrise"]
        cfg = WeatherProConfig(widget_language=code)
        assert cfg.widget_language == code

    js_resp = client.get("/ext/weather_pro_widget/static/js/weather_pro_widget.js")
    assert js_resp.status_code == 200
    css_resp = client.get("/ext/weather_pro_widget/static/css/weather_pro.css")
    assert css_resp.status_code == 200
