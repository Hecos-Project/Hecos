"""
hecos/modules/web_ui/routes_global_presets.py
REST API for Preset Manager (Global Presets), Session Drafts, Quick Test Lab, and Inference Presets.
"""

from flask import jsonify, request

from hecos.core.global_presets import (
    InferencePreset,
    SoulProfile,
    delete_inference_preset,
    delete_soul,
    duplicate_soul,
    get_all_preset_usage,
    get_preset_usage,
    get_soul,
    list_inference_presets,
    list_souls,
    resolve_soul_created_at,
    save_inference_preset,
    save_soul,
)
from hecos.core.logging import logger
from .routes_global_presets_activation import activate_soul_preset
from .routes_global_presets_testlab import run_quick_test_lab


def _serialize_soul_with_stats(soul: SoulProfile, usage_map=None) -> dict:
    data = soul.model_dump()
    meta = data.setdefault("meta", {})
    sid = str(meta.get("id") or "")
    meta["created_at"] = resolve_soul_created_at(sid, str(meta.get("created_at") or ""))
    usage = (usage_map.get(sid) if isinstance(usage_map, dict) else None) or get_preset_usage(sid)
    msg_count = int(usage.get("message_count") or usage.get("use_count") or 0)
    data["usage"] = {
        "chat_count": int(usage.get("chat_count") or 0),
        "message_count": msg_count,
        "use_count": msg_count,
        "last_used_at": str(usage.get("last_used_at") or ""),
    }
    return data


def init_global_presets_routes(app, root_dir, logger, cfg_mgr=None):
    # ── Global Presets (Preset Manager) ───────────────────────────────────────

    @app.route("/api/presets", methods=["GET"])
    @app.route("/api/souls", methods=["GET"])
    def api_get_souls():
        try:
            souls = list_souls()
            usage_map = get_all_preset_usage()
            serialized = [_serialize_soul_with_stats(s, usage_map) for s in souls]
            return jsonify({"ok": True, "souls": serialized, "presets": serialized})
        except Exception as e:
            logger.error(f"[GlobalPresets] Error listing souls: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/presets/<soul_id>", methods=["GET"])
    @app.route("/api/souls/<soul_id>", methods=["GET"])
    def api_get_soul(soul_id):
        try:
            soul = get_soul(soul_id)
            if soul:
                serialized = _serialize_soul_with_stats(soul)
                return jsonify({"ok": True, "soul": serialized, "preset": serialized})
            return jsonify({"ok": False, "error": "Not found"}), 404
        except Exception as e:
            logger.error(f"[GlobalPresets] Error getting soul {soul_id}: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/presets", methods=["POST"])
    @app.route("/api/souls", methods=["POST"])
    def api_save_soul():
        try:
            data = request.json
            soul = SoulProfile.model_validate(data)
            if save_soul(soul):
                return jsonify({"ok": True, "soul_id": soul.meta.id, "preset_id": soul.meta.id})
            return jsonify({"ok": False, "error": "Save failed"}), 500
        except Exception as e:
            logger.error(f"[GlobalPresets] Error saving soul: {e}")
            return jsonify({"ok": False, "error": str(e)}), 400

    @app.route("/api/presets/<soul_id>/duplicate", methods=["POST"])
    @app.route("/api/souls/<soul_id>/duplicate", methods=["POST"])
    def api_duplicate_soul(soul_id):
        try:
            data = request.json or {}
            new_name = (data.get("name") or "").strip() or None
            new_id = (data.get("id") or "").strip() or None
            cloned = duplicate_soul(soul_id, new_name=new_name, new_id=new_id)
            if cloned:
                serialized = _serialize_soul_with_stats(cloned)
                return jsonify({
                    "ok": True,
                    "soul_id": cloned.meta.id,
                    "preset_id": cloned.meta.id,
                    "soul": serialized,
                    "preset": serialized,
                })
            return jsonify({"ok": False, "error": "Source preset not found"}), 404
        except Exception as e:
            logger.error(f"[GlobalPresets] Error duplicating soul {soul_id}: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/presets/<soul_id>", methods=["DELETE"])
    @app.route("/api/souls/<soul_id>", methods=["DELETE"])
    def api_delete_soul(soul_id):
        try:
            if delete_soul(soul_id):
                return jsonify({"ok": True})
            return jsonify({"ok": False, "error": "Not found or delete failed"}), 404
        except Exception as e:
            logger.error(f"[GlobalPresets] Error deleting soul {soul_id}: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/presets/activate", methods=["POST"])
    @app.route("/api/souls/activate", methods=["POST"])
    def api_activate_soul():
        try:
            data = request.json or {}
            return activate_soul_preset(data, cfg_mgr, _serialize_soul_with_stats)
        except Exception as e:
            logger.error(f"[GlobalPresets] Error activating soul: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    # ── Quick Test Lab (Ephemeral LLM Test without polluting chat history) ────

    @app.route("/api/presets/test", methods=["POST"])
    @app.route("/api/souls/test", methods=["POST"])
    def api_test_soul_config():
        try:
            data = request.json or {}
            return run_quick_test_lab(data, cfg_mgr)
        except Exception as e:
            logger.error(f"[GlobalPresets] Error in /api/souls/test: {e}", exc_info=True)
            return jsonify({"ok": False, "error": str(e)}), 500

    # ── Dynamic Tools Catalog (for Soul Forge granular tool selector) ─────────

    @app.route("/api/tools/catalog", methods=["GET"])
    def api_get_tools_catalog():
        try:
            from hecos.core.system.module_docs import get_available_tools_catalog
            cfg = cfg_mgr.config if cfg_mgr else None
            catalog = get_available_tools_catalog(config=cfg)
            return jsonify({"ok": True, **catalog})
        except Exception as e:
            logger.error(f"[GlobalPresets] Error building tools catalog: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    # ── Inference Presets ─────────────────────────────────────────────────────

    @app.route("/api/souls/presets/inference", methods=["GET"])
    def api_get_inference_presets():
        try:
            presets = list_inference_presets()
            return jsonify({"ok": True, "presets": {k: v.model_dump() for k, v in presets.items()}})
        except Exception as e:
            logger.error(f"[GlobalPresets] Error listing inference presets: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500

    @app.route("/api/souls/presets/inference/<name>", methods=["POST"])
    def api_save_inference_preset(name):
        try:
            data = request.json
            preset = InferencePreset.model_validate(data)
            if save_inference_preset(name, preset):
                return jsonify({"ok": True})
            return jsonify({"ok": False, "error": "Save failed"}), 500
        except Exception as e:
            logger.error(f"[GlobalPresets] Error saving inference preset {name}: {e}")
            return jsonify({"ok": False, "error": str(e)}), 400

    @app.route("/api/souls/presets/inference/<name>", methods=["DELETE"])
    def api_delete_inference_preset(name):
        try:
            if delete_inference_preset(name):
                return jsonify({"ok": True})
            return jsonify({"ok": False, "error": "Not found or delete failed"}), 404
        except Exception as e:
            logger.error(f"[GlobalPresets] Error deleting inference preset {name}: {e}")
            return jsonify({"ok": False, "error": str(e)}), 500
