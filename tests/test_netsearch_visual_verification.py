"""
tests/test_netsearch_visual_verification.py
End-to-end verification that Net Search Visual Verification lives inside the
packaged `net_search` module, persists cleanly, and drives runtime thumbnail inspection:
- Removed from Visual Perception (`config_vision.html`)
- Present in Net Search Hub (`netsearch_hub/settings_grid.html` + `netsearch_panel.js`)
- Typed persistence in `PluginsFileConfig` (`plugins.BROWSER.search.vision`)
- Flask GET/POST `/hecos/api/plugins/net_search/config` roundtrip
- Legacy fallback from `vision.yaml -> net_search`
- Runtime `extract_search_session_images()` & `MediaInterceptor.load_search_vision_images()`
"""
from __future__ import annotations

import copy
import io
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from flask import Flask
from PIL import Image

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from hecos.config.schemas.plugins_schema import PluginsFileConfig
from hecos.core.agent.media_interceptor import MediaInterceptor
from hecos.modules.net_search.search.config import get_search_config, update_search_config
from hecos.modules.web_ui.vision.netsearch_bridge import extract_search_session_images


def _sample_jpeg_bytes(color=(30, 140, 220)) -> bytes:
    img = Image.new("RGB", (64, 64), color)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def test_ui_relocated_from_vision_to_netsearch():
    tpl_vision = Path(
        _REPO_ROOT, "hecos", "modules", "web_ui", "templates", "modules", "config_vision.html"
    ).read_text(encoding="utf-8")
    assert "vision-netsearch-verify" not in tpl_vision
    assert "vision-netsearch-max" not in tpl_vision
    assert "Net Search Visual Verification" not in tpl_vision

    tpl_ns = Path(
        _REPO_ROOT, "hecos", "modules", "net_search", "web", "templates", "netsearch_hub", "settings_grid.html"
    ).read_text(encoding="utf-8")
    assert 'id="search-vision-verify"' in tpl_ns
    assert 'id="search-vision-max-thumbs"' in tpl_ns
    assert "vision.verify_results" in tpl_ns
    assert "vision.max_thumbnails" in tpl_ns

    js_ns = Path(
        _REPO_ROOT, "hecos", "modules", "net_search", "web", "static", "js", "netsearch_panel.js"
    ).read_text(encoding="utf-8")
    assert "search-vision-verify" in js_ns
    assert "search-vision-max-thumbs" in js_ns


def test_plugins_schema_and_search_config_persistence():
    validated = PluginsFileConfig.model_validate({
        "plugins": {
            "BROWSER": {
                "search": {
                    "vision": {
                        "verify_results": False,
                        "max_thumbnails": 6,
                    }
                }
            }
        }
    })
    assert validated.plugins.BROWSER.search.vision.verify_results is False
    assert validated.plugins.BROWSER.search.vision.max_thumbnails == 6

    fake_store = {"plugins": {"BROWSER": {"search": {"local_only": True}}}}

    class _FakeCfgMgr:
        def __init__(self):
            self.config = fake_store

        def update_config(self, payload):
            def _merge(d, s):
                for k, v in s.items():
                    if isinstance(v, dict) and isinstance(d.get(k), dict):
                        _merge(d[k], v)
                    else:
                        d[k] = copy.deepcopy(v)

            _merge(self.config, payload)
            PluginsFileConfig.model_validate({"plugins": self.config["plugins"]})
            return True

    mgr = _FakeCfgMgr()
    with patch("hecos.modules.net_search.search.config._get_config_manager", return_value=mgr), \
         patch("hecos.modules.web_ui.vision.config.load_vision_config", return_value={"net_search": {"verify_results": False, "max_thumbnails": 5}}):
        # Legacy fallback applies when plugins.BROWSER.search has no `vision` yet
        initial = get_search_config()
        assert initial["vision"]["verify_results"] is False
        assert initial["vision"]["max_thumbnails"] == 5

        # Explicit Net Search save overrides cleanly
        assert update_search_config({"vision": {"verify_results": True, "max_thumbnails": 3}}) is True
        saved = get_search_config()
        assert saved["vision"]["verify_results"] is True
        assert saved["vision"]["max_thumbnails"] == 3


def test_netsearch_config_flask_routes_and_runtime_extraction():
    from hecos.modules.net_search.web.routes import init_plugin_routes

    fake_store = {"plugins": {"BROWSER": {"search": {"vision": {"verify_results": True, "max_thumbnails": 2}}}}}

    class _FakeCfgMgr:
        config = fake_store

        def update_config(self, payload):
            def _merge(d, s):
                for k, v in s.items():
                    if isinstance(v, dict) and isinstance(d.get(k), dict):
                        _merge(d[k], v)
                    else:
                        d[k] = copy.deepcopy(v)

            _merge(self.config, payload)
            return True

    mgr = _FakeCfgMgr()
    app = Flask("netsearch_vision_cfg_test")
    with patch("hecos.modules.net_search.search.config._get_config_manager", return_value=mgr), \
         patch("hecos.modules.net_search.search.init_search_subsystem"), \
         patch("hecos.modules.net_search.web.search_routes.register_search_routes"):
        init_plugin_routes(app, mgr, _REPO_ROOT)
        client = app.test_client()

        r_get = client.get("/hecos/api/plugins/net_search/config").get_json()
        assert r_get["ok"] is True
        assert r_get["config"]["vision"] == {"verify_results": True, "max_thumbnails": 2}

        r_post = client.post(
            "/hecos/api/plugins/net_search/config",
            json={"vision": {"verify_results": False, "max_thumbnails": 5}},
        ).get_json()
        assert r_post["ok"] is True

        r_get2 = client.get("/hecos/api/plugins/net_search/config").get_json()
        assert r_get2["config"]["vision"] == {"verify_results": False, "max_thumbnails": 5}

    # Runtime verification: extract_search_session_images & MediaInterceptor obey Net Search config
    fake_session = SimpleNamespace(
        id="hs_test123",
        results=[
            SimpleNamespace(category="videos", thumbnail_url="https://example.com/t1.jpg", media_url="https://example.com/v1.mp4", title="Video 1"),
            SimpleNamespace(category="images", thumbnail_url=None, media_url="https://example.com/img2.jpg", title="Image 2"),
            SimpleNamespace(category="general", thumbnail_url="https://example.com/t3.jpg", media_url=None, title="Web 3"),
        ],
    )
    fake_sess_store = SimpleNamespace(get_session=lambda sid: fake_session if sid == "hs_test123" else None)
    jpeg_raw = _sample_jpeg_bytes()

    with patch("hecos.modules.net_search.search.config._get_config_manager", return_value=mgr), \
         patch("hecos.modules.net_search.search.config.is_netsearch_package_enabled", return_value=True), \
         patch("hecos.modules.web_ui.vision.netsearch_bridge.load_vision_config", return_value={"enabled": True, "timeout_seconds": 5, "max_resolution_px": 0, "jpeg_quality": 90}), \
         patch("hecos.modules.net_search.search.sessions.get_session_store", return_value=fake_sess_store), \
         patch("hecos.modules.web_ui.vision.netsearch_bridge.fetch_image_from_url", return_value=jpeg_raw) as mock_fetch:

        # 1. Disabled in Net Search config -> returns [] without fetching
        fake_store["plugins"]["BROWSER"]["search"]["vision"] = {"verify_results": False, "max_thumbnails": 2}
        assert extract_search_session_images("hs_test123") == []
        assert mock_fetch.call_count == 0

        # 2. Enabled with max_thumbnails=2 -> fetches t1.jpg and img2.jpg (respecting limit, skipping video .mp4 URL)
        fake_store["plugins"]["BROWSER"]["search"]["vision"] = {"verify_results": True, "max_thumbnails": 2}
        imgs = extract_search_session_images("hs_test123")
        assert len(imgs) == 2
        assert mock_fetch.call_args_list[0].args[0] == "https://example.com/t1.jpg"
        assert mock_fetch.call_args_list[1].args[0] == "https://example.com/img2.jpg"
        assert imgs[0]["title"] == "Video 1" and imgs[0]["mime_type"] == "image/jpeg"

        # 3. MediaInterceptor bridges [[HSEARCH:hs_test123]] into the agent's images list
        out_imgs = MediaInterceptor.load_search_vision_images("Results ready [[HSEARCH:hs_test123]]", None, None)
        assert out_imgs is not None and len(out_imgs) == 2

        # 4. Global Vision Master Switch OFF still blocks extraction cleanly
        with patch("hecos.modules.web_ui.vision.netsearch_bridge.load_vision_config", return_value={"enabled": False}):
            assert extract_search_session_images("hs_test123") == []
