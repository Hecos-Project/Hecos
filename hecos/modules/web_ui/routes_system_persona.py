"""
routes_system_persona.py
────────────────────────────────────────────────────────────────────────────
Hecos WebUI — Persona / Soul, Avatar & YAML Inspector APIs
Registers:
  GET  /api/persona/avatar
  POST /api/persona/avatar/upload
  GET  /api/persona/yaml
  POST /api/persona/yaml/save
────────────────────────────────────────────────────────────────────────────
"""
import os
import shutil
import yaml
import urllib.parse
from flask import jsonify, request


class _SoulYamlDumper(yaml.SafeDumper):
    """YAML dumper that preserves key order, Unicode, and renders multiline strings with literal '|' blocks."""


def _str_representer(dumper, data):
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


_SoulYamlDumper.add_representer(str, _str_representer)


def resolve_persona_yaml_path(personas_dir: str, persona_name: str):
    """Safely resolve a Soul name to `(abs_yaml_path, abs_dir_path)` inside `personas_dir`.

    Supports both `<personas_dir>/<Name>/persona.yaml`, custom single-YAML folders like
    `<personas_dir>/antonio_meloni/Antonio_Meloni.yaml`, and flat `<personas_dir>/<Name>.yaml`.
    Returns `(None, None)` if invalid or outside `personas_dir`.
    """
    raw = str(persona_name or "").strip()
    if not raw or "\x00" in raw or ".." in raw or "/" in raw or "\\" in raw:
        return None, None

    stem = raw[:-5] if raw.lower().endswith(".yaml") else raw
    if not stem or stem in (".", ".."):
        return None, None

    base_real = os.path.realpath(personas_dir)
    if not os.path.isdir(base_real):
        return None, None

    def _inside_base(path_to_check: str) -> bool:
        rp = os.path.realpath(path_to_check)
        try:
            return os.path.commonpath([base_real, rp]) == base_real and rp != base_real
        except ValueError:
            return False

    # 1. Match folder (exact first, then case-insensitive)
    target_dir = os.path.join(base_real, stem)
    if not os.path.isdir(target_dir):
        stem_low = stem.lower()
        for entry in sorted(os.listdir(base_real)):
            cand = os.path.join(base_real, entry)
            if os.path.isdir(cand) and entry.lower() == stem_low:
                target_dir = cand
                break

    if os.path.isdir(target_dir) and _inside_base(target_dir):
        primary = os.path.join(target_dir, "persona.yaml")
        if os.path.isfile(primary) and _inside_base(primary):
            return os.path.realpath(primary), os.path.realpath(target_dir)
        # Fallback: first *.yaml in that Soul folder (e.g. Antonio_Meloni.yaml)
        yamls = sorted(
            f for f in os.listdir(target_dir)
            if f.lower().endswith(".yaml") and os.path.isfile(os.path.join(target_dir, f))
        )
        if yamls:
            cand_yaml = os.path.join(target_dir, yamls[0])
            if _inside_base(cand_yaml):
                return os.path.realpath(cand_yaml), os.path.realpath(target_dir)

    # 2. Match a subdirectory whose single *.yaml matches stem (e.g. Antonio_Meloni -> antonio_meloni/Antonio_Meloni.yaml)
    stem_low = stem.lower()
    for entry in sorted(os.listdir(base_real)):
        sub = os.path.join(base_real, entry)
        if not os.path.isdir(sub):
            continue
        for f in sorted(os.listdir(sub)):
            if f.lower().endswith(".yaml") and f[:-5].lower() == stem_low:
                cand_yaml = os.path.join(sub, f)
                if os.path.isfile(cand_yaml) and _inside_base(cand_yaml):
                    return os.path.realpath(cand_yaml), os.path.realpath(sub)

    # 3. Flat file directly inside personas_dir
    flat = os.path.join(base_real, f"{stem}.yaml")
    if os.path.isfile(flat) and _inside_base(flat):
        return os.path.realpath(flat), base_real

    return None, None


def init_system_persona_routes(app, root_dir, logger):

    def _personas_dir():
        return os.path.join(root_dir, "hecos", "personas")

    @app.route("/api/persona/avatar", methods=["GET"])
    def persona_avatar_get():
        """Returns the avatar URL for a given persona name."""
        persona = request.args.get("persona", "").strip()
        if not persona:
            return jsonify({"ok": False, "error": "Missing persona name"}), 400

        from hecos.core.persona.persona_media import PersonaMediaManager
        avatar_info = PersonaMediaManager.resolve_avatar(persona)
        
        return jsonify({
            "ok": True, 
            "avatar_path": avatar_info.get("url", "/assets/Hecos_Logo_SQR_NBG_LogoOnly.png"),
            "avatar_type": avatar_info.get("type", "image")
        })

    @app.route("/api/persona/avatar/upload", methods=["POST"])
    def persona_avatar_upload():
        """Legacy route: Handles image upload for a specific personality."""
        try:
            if "file" not in request.files:
                return jsonify({"ok": False, "error": "No file part"}), 400
            file    = request.files["file"]
            persona = request.form.get("persona")
            if not file or not persona:
                return jsonify({"ok": False, "error": "Missing file or persona name"}), 400

            from hecos.core.persona.persona_media import PersonaMediaManager
            res = PersonaMediaManager.upload_media(persona, file)
            new_avatar = PersonaMediaManager.set_avatar(persona, res["name"])
            
            logger.info(f"[WebUI] Avatar uploaded for persona {persona}: {res['name']}")
            return jsonify({"ok": True, "avatar_path": new_avatar["url"]})
        except Exception as exc:
            logger.error(f"[WebUI] persona_avatar_upload error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/persona/yaml", methods=["GET"])
    def persona_yaml_get():
        """Returns raw + structured YAML content and Drive/Monaco paths for a Soul."""
        persona = request.args.get("persona", "").strip()
        if not persona:
            return jsonify({"ok": False, "error": "Missing persona name"}), 400

        pdir = _personas_dir()
        yaml_path, dir_path = resolve_persona_yaml_path(pdir, persona)
        if not yaml_path:
            return jsonify({"ok": False, "error": f"Soul YAML file not found for '{persona}'"}), 404

        try:
            with open(yaml_path, "r", encoding="utf-8") as f:
                raw_text = f.read()

            parse_error = None
            parsed = {}
            try:
                loaded = yaml.safe_load(raw_text)
                if isinstance(loaded, dict):
                    parsed = loaded
                elif loaded is not None:
                    parsed = {"value": loaded}
            except yaml.YAMLError as ye:
                parse_error = str(ye)

            st = os.stat(yaml_path)
            rel_path = os.path.relpath(yaml_path, os.path.realpath(pdir)).replace("\\", "/")
            norm_file = yaml_path.replace("\\", "/")
            norm_dir = dir_path.replace("\\", "/")

            return jsonify({
                "ok": True,
                "persona": persona[:-5] if persona.lower().endswith(".yaml") else persona,
                "filename": os.path.basename(yaml_path),
                "rel_path": rel_path,
                "file_path": norm_file,
                "dir_path": norm_dir,
                "raw": raw_text,
                "parsed": parsed,
                "section_order": list(parsed.keys()) if isinstance(parsed, dict) else [],
                "parse_error": parse_error,
                "size_bytes": st.st_size,
                "mtime": st.st_mtime,
            })
        except Exception as exc:
            logger.error(f"[WebUI] persona_yaml_get error ({persona}): {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/persona/yaml/save", methods=["POST"])
    def persona_yaml_save():
        """Validates and atomically saves a Soul YAML (structured dict or raw YAML)."""
        try:
            payload = request.get_json(force=True) or {}
            persona = str(payload.get("persona") or "").strip()
            mode = str(payload.get("mode") or "structured").strip().lower()
            if not persona:
                return jsonify({"ok": False, "error": "Missing persona name"}), 400

            pdir = _personas_dir()
            yaml_path, dir_path = resolve_persona_yaml_path(pdir, persona)
            if not yaml_path:
                return jsonify({"ok": False, "error": f"Soul YAML file not found for '{persona}'"}), 404

            if mode == "raw":
                raw_text = payload.get("raw")
                if not isinstance(raw_text, str) or not raw_text.strip():
                    return jsonify({"ok": False, "error": "YAML content cannot be empty"}), 400
                try:
                    loaded = yaml.safe_load(raw_text)
                except yaml.YAMLError as ye:
                    return jsonify({"ok": False, "error": f"Invalid YAML syntax: {ye}"}), 400
                if not isinstance(loaded, dict):
                    return jsonify({"ok": False, "error": "Soul YAML root must be a key-value mapping (object)"}), 400
                final_text = raw_text if raw_text.endswith("\n") else (raw_text + "\n")
                parsed = loaded
            else:
                data = payload.get("data")
                if not isinstance(data, dict) or not data:
                    return jsonify({"ok": False, "error": "Structured data must be a non-empty object"}), 400
                final_text = yaml.dump(
                    data,
                    Dumper=_SoulYamlDumper,
                    allow_unicode=True,
                    sort_keys=False,
                    width=100,
                    default_flow_style=False,
                )
                # Sanity round-trip check before touching disk
                parsed = yaml.safe_load(final_text)
                if not isinstance(parsed, dict):
                    return jsonify({"ok": False, "error": "Serialized YAML failed round-trip validation"}), 400

            # Lightweight .bak snapshot + atomic write
            bak_path = yaml_path + ".bak"
            try:
                shutil.copy2(yaml_path, bak_path)
            except Exception:
                pass

            tmp_path = yaml_path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8", newline="\n") as f:
                f.write(final_text)
            os.replace(tmp_path, yaml_path)

            st = os.stat(yaml_path)
            logger.info(f"[WebUI] Saved Soul YAML ({mode}) for {persona}: {yaml_path}")
            return jsonify({
                "ok": True,
                "persona": persona[:-5] if persona.lower().endswith(".yaml") else persona,
                "raw": final_text,
                "parsed": parsed,
                "section_order": list(parsed.keys()),
                "file_path": yaml_path.replace("\\", "/"),
                "dir_path": dir_path.replace("\\", "/"),
                "size_bytes": st.st_size,
                "mtime": st.st_mtime,
            })
        except Exception as exc:
            logger.error(f"[WebUI] persona_yaml_save error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500
