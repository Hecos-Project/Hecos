"""
webcam_feed_pro/main.py
─────────────────────────────────────────────────────────────────
Hecos Widget — Webcam Feed Pro
Exposes a static file route and registers multi-instance camera
slots from Vision Core into the generic extension slot provider.
─────────────────────────────────────────────────────────────────
"""
import os
from flask import send_from_directory


def _get_webcam_slots() -> dict:
    try:
        from hecos.core.vision_core import get_vision_core, list_all_cameras

        vcfg = get_vision_core().get_config()
        cams = list_all_cameras(vcfg.camera_hub, probe_hardware=False)
        out = {}
        for c in cams:
            cid = str(c.get("id") or "").strip()
            if not cid or cid == "browser" or c.get("kind") == "browser":
                continue
            out[cid] = {
                "id": cid,
                "name": str(c.get("name") or cid).strip(),
                "preselect": f"vcam:{cid}",
            }
        return out
    except Exception:
        return {}


try:
    from hecos.core.system.extension_loader import register_widget_slot_provider
    register_widget_slot_provider("webcam_feed_pro", _get_webcam_slots)
except Exception:
    pass


def init_routes(app):
    try:
        from hecos.core.system.extension_loader import register_widget_slot_provider
        register_widget_slot_provider("webcam_feed_pro", _get_webcam_slots)
    except Exception:
        pass

    _static_dir = os.path.join(os.path.dirname(__file__), "static")

    @app.route("/ext/webcam_feed_pro/<path:filename>")
    def webcam_feed_pro_static(filename):
        return send_from_directory(_static_dir, filename)
