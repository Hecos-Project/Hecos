"""
installer_steps.py
"""
import os
import shutil
import time
from contextlib import contextmanager
from typing import List
from hecos.core.logging import logger
from .package_schema import HpkgManifest


@contextmanager
def hpm_monitor_guard(hecos_root: str):
    """Signal monitor.py that HPM is modifying package code so it will not auto-kill mid-operation."""
    run_dir = os.path.join(hecos_root, "data", "run")
    installing_flag = os.path.join(run_dir, ".hpm_installing")
    updated_flag = os.path.join(run_dir, ".hpm_code_updated_by_app")
    try:
        os.makedirs(run_dir, exist_ok=True)
        with open(installing_flag, "w", encoding="utf-8") as f:
            f.write(str(time.time()))
    except Exception:
        pass
    try:
        yield
    finally:
        # Write the completion timestamp before removing the lock so monitor never sees an unguarded gap.
        try:
            os.makedirs(run_dir, exist_ok=True)
            with open(updated_flag, "w", encoding="utf-8") as f:
                f.write(str(time.time()))
        except Exception:
            pass
        try:
            if os.path.exists(installing_flag):
                os.remove(installing_flag)
        except Exception:
            pass

# ── Default target directory per module type ────────────────────────────────
# Used when the manifest does not override `target_dir` explicitly.
# All HPM-managed types with backend code land in `hpm/`.
# Pure data types (persona, theme) keep their own semantic directories.
# widget-only packages have no backend code to install.
TYPE_DEFAULT_DIR = {
    "core_module":    "modules",
    "system_app":     "modules",       # WebUI pillar apps (Drive, Flows, etc.)
    "generic_module": "hpm",
    "plugin":         "hpm",
    "library":        "hpm",
    "extension":      "hpm",
    "app":            "hpm",
    "widget":         None,            # widget-only: no backend, skip code install
    "persona":        "personas",
    "theme":          "themes",
    "playbook":       "hpm/playbooks",
    "skill_pack":     "hpm/skill_packs",
    "flow_pack":      "hpm/flow_packs",
    "event_pack":     "hpm/event_packs",  # deprecated legacy alias
}

def copy_tree(src: str, dst: str) -> List[str]:
    copied: List[str] = []
    for root, _, files in os.walk(src):
        rel = os.path.relpath(root, src)
        dest_dir = os.path.join(dst, rel) if rel != "." else dst
        os.makedirs(dest_dir, exist_ok=True)
        for fname in files:
            src_file = os.path.join(root, fname)
            dst_file = os.path.join(dest_dir, fname)
            shutil.copy2(src_file, dst_file)
            copied.append(dst_file)
    return copied

def rollback(installed_files: List[str], pkg_id: str) -> None:
    logger.warning(f"[HPM:Installer] Rolling back installation of '{pkg_id}' ({len(installed_files)} files)...")
    for fp in installed_files:
        try:
            if os.path.isfile(fp):
                os.remove(fp)
        except Exception as e:
            logger.error(f"[HPM:Installer] Rollback: could not remove '{fp}': {e}")
    logger.info(f"[HPM:Installer] Rollback complete for '{pkg_id}'.")


def _resolve_target_dir(manifest: HpkgManifest) -> str | None:
    """
    Return the resolved target directory for this package type.
    Returns None for types that have no backend code to install (e.g. widget).
    If `manifest.target_dir` is explicitly set to something other than 'hpm'
    (the schema default), we honour that override.
    """
    pkg_type = manifest.type
    default_for_type = TYPE_DEFAULT_DIR.get(pkg_type)

    # 1. Developer explicitly overrode target_dir
    if manifest.target_dir:
        # Exception: if it's a known type with NO backend (e.g. widget), still return None
        if pkg_type in TYPE_DEFAULT_DIR and TYPE_DEFAULT_DIR[pkg_type] is None:
            return None
        return manifest.target_dir

    # 2. Use system default if known
    if pkg_type in TYPE_DEFAULT_DIR:
        return default_for_type

    # 3. Dynamic fallback for unknown types (e.g. "tony_app" -> "hpm/tony_apps")
    return f"hpm/{pkg_type}s"


def install_plugin_code(staging: str, manifest: HpkgManifest, hecos_root: str) -> List[str]:
    # Determine the target directory based on module type
    target_dir_name = _resolve_target_dir(manifest)

    if target_dir_name is None:
        logger.info(
            f"[HPM:Installer] Type '{manifest.type}' has no backend code — "
            f"skipping code install for '{manifest.id}'."
        )
        return []

    plugin_dir_in_zip = manifest.plugin_dir or f"{manifest.id}/"
    plugin_src = os.path.join(staging, plugin_dir_in_zip.rstrip("/"))

    if not os.path.isdir(plugin_src):
        for candidate in ["plugin", "module", "app", "persona", "personas", manifest.id]:
            candidate_path = os.path.join(staging, candidate)
            if os.path.isdir(candidate_path):
                plugin_src = candidate_path
                break
        else:
            if manifest.type in ["persona", "theme", "playbook", "flow_pack", "event_pack"] or getattr(manifest, "category", "") == "playbooks" or os.path.isfile(os.path.join(staging, "playbook.toml")) or os.path.isdir(os.path.join(staging, "flows")) or os.path.isfile(os.path.join(staging, "companion_events.json")):
                plugin_src = staging
            else:
                logger.warning(f"[HPM:Installer] No plugin code directory found in package '{manifest.id}'. Skipping code install.")
                return []


    target_base = os.path.join(hecos_root, target_dir_name)
    os.makedirs(target_base, exist_ok=True)
    target_dir = os.path.join(target_base, manifest.id)

    copied_files = copy_tree(plugin_src, target_dir)

    runtime_manifest_path = os.path.join(target_dir, "manifest.json")
    import json
    runtime_manifest_data = {}
    if os.path.exists(runtime_manifest_path):
        try:
            with open(runtime_manifest_path, "r", encoding="utf-8") as f:
                runtime_manifest_data = json.load(f)
        except Exception as e:
            logger.warning(f"Could not read existing manifest.json: {e}")

    # ── Resolve slash_commands ───────────────────────────────────────────────
    # The HPM Builder converts hpkg_manifest.toml → JSON for bundling, but the
    # TOML `[[slash_commands]]` array-of-tables is sometimes dropped during that
    # conversion (the Pydantic model gets an empty list).
    # Fix: if slash_commands is empty, read the raw hpkg_manifest.toml directly
    # from the staging directory and extract the data from there as the ground truth.
    resolved_slash_commands = manifest.slash_commands or []
    if not resolved_slash_commands:
        toml_path = os.path.join(staging, "hpkg_manifest.toml")
        if os.path.exists(toml_path):
            try:
                try:
                    import tomllib
                except ImportError:
                    import tomli as tomllib  # type: ignore
                with open(toml_path, "rb") as tf:
                    raw_toml = tomllib.load(tf)
                # [[slash_commands]] in TOML becomes a list of dicts at top-level
                raw_cmds = raw_toml.get("slash_commands", [])
                if isinstance(raw_cmds, list) and raw_cmds and isinstance(raw_cmds[0], dict):
                    resolved_slash_commands = raw_cmds
                    logger.debug(
                        f"[HPM:Installer] slash_commands resolved from TOML "
                        f"for '{manifest.id}': {len(resolved_slash_commands)} command(s)"
                    )
            except Exception as toml_e:
                logger.warning(
                    f"[HPM:Installer] Could not read hpkg_manifest.toml for "
                    f"slash_commands fallback: {toml_e}"
                )

    runtime_manifest_data.update({
        "tag": manifest.tag or manifest.id.upper(),
        "name": manifest.name,
        "version": manifest.version,
        "description": manifest.description,
        "lazy_load": manifest.lazy_load,
        "is_class_based": manifest.is_class_based,
        "commands": manifest.commands,
        "tool_schema": manifest.tool_schema,
        "slash_commands": resolved_slash_commands,
    })
    if manifest.config_panel:
        runtime_manifest_data["icon"] = manifest.config_panel.tab_icon
        runtime_manifest_data["config_panel"] = manifest.config_panel.model_dump()

    with open(runtime_manifest_path, "w", encoding="utf-8") as f:
        json.dump(runtime_manifest_data, f, indent=4, ensure_ascii=False)

    if runtime_manifest_path not in copied_files:
        copied_files.append(runtime_manifest_path)
    return copied_files


def install_webui_assets(staging: str, manifest: HpkgManifest, hecos_root: str) -> List[str]:
    webui_src = os.path.join(staging, "web_ui")
    if not os.path.isdir(webui_src):
        # Fallback for packages that use 'web' instead of 'web_ui' (like image_gen)
        webui_src = os.path.join(staging, "web")
        if not os.path.isdir(webui_src):
            return []
            
    webui_base = os.path.join(hecos_root, "modules", "web_ui")
    installed: List[str] = []

    templates_src = os.path.join(webui_src, "templates")
    if os.path.isdir(templates_src):
        templates_dst = os.path.join(webui_base, "templates", "modules")
        os.makedirs(templates_dst, exist_ok=True)
        # Collision check: warn if a template file is a generic name that
        # could conflict with templates from other packages (e.g. config_panel.html).
        for fname in os.listdir(templates_src):
            dst_file = os.path.join(templates_dst, fname)
            if os.path.isfile(dst_file):
                # Check if the existing file looks like it belongs to another package
                # by seeing if its content references a different tab id
                generic_names = {"config_panel.html", "config.html", "panel.html", "settings.html"}
                if fname in generic_names:
                    logger.warning(
                        f"[HPM:Installer] ⚠ Template collision risk: '{fname}' already exists in "
                        f"templates/modules/ and may belong to another package. "
                        f"Rename your template to a unique name (e.g. 'config_{manifest.id}.html') "
                        f"to avoid overwriting it."
                    )
        installed.extend(copy_tree(templates_src, templates_dst))

    static_src = os.path.join(webui_src, "static")
    if os.path.isdir(static_src):
        static_dst = os.path.join(webui_base, "static")
        installed.extend(copy_tree(static_src, static_dst))

    return installed


def install_widgets(staging: str, manifest: HpkgManifest, hecos_root: str) -> List[str]:
    if not manifest.widgets:
        return []
    installed: List[str] = []
    ext_base = os.path.join(hecos_root, "modules", "web_ui", "extensions")
    os.makedirs(ext_base, exist_ok=True)

    for w in manifest.widgets:
        src = os.path.join(staging, w.extension_path.rstrip("/"))
        if not os.path.isdir(src):
            logger.warning(f"[HPM:Installer] Widget source '{w.extension_path}' not found in package.")
            continue
        widget_name = os.path.basename(src)
        dst = os.path.join(ext_base, widget_name)
        installed.extend(copy_tree(src, dst))

    return installed


def install_i18n(staging: str, manifest: HpkgManifest, hecos_root: str) -> List[str]:
    i18n_src = os.path.join(staging, "i18n")
    if not os.path.isdir(i18n_src):
        return []
    i18n_dst = os.path.join(hecos_root, "core", "i18n", "locales")
    os.makedirs(i18n_dst, exist_ok=True)
    return copy_tree(i18n_src, i18n_dst)

def install_docs(staging: str, manifest: HpkgManifest, hecos_root: str) -> List[str]:
    target_dir_name = _resolve_target_dir(manifest)
    if target_dir_name is None:
        # Fallback for widgets
        if manifest.widgets:
            ext_base = os.path.join(hecos_root, "modules", "web_ui", "extensions")
            target_base = os.path.join(ext_base, os.path.basename(manifest.widgets[0].extension_path.rstrip("/")))
        else:
            return []
    else:
        target_base = os.path.join(hecos_root, target_dir_name, manifest.id)
        
    os.makedirs(target_base, exist_ok=True)
    installed = []
    
    docs = []
    if getattr(manifest, "readme", None): docs.append(manifest.readme)
    if getattr(manifest, "changelog", None): docs.append(manifest.changelog)
    
    for doc in docs:
        src = os.path.join(staging, doc)
        if os.path.isfile(src):
            dst = os.path.join(target_base, os.path.basename(doc))
            shutil.copy2(src, dst)
            installed.append(dst)
            
    return installed

def install_assets(staging: str, manifest: HpkgManifest, hecos_root: str) -> List[str]:
    """
    Copies global assets (like sounds, images, fonts) to the Hecos assets directory.
    These files are tracked and will be cleanly removed on uninstall.
    """
    installed: List[str] = []
    
    # 1. Check for 'assets' directory
    assets_src = os.path.join(staging, "assets")
    if os.path.isdir(assets_src):
        assets_dst = os.path.join(hecos_root, "assets")
        os.makedirs(assets_dst, exist_ok=True)
        installed.extend(copy_tree(assets_src, assets_dst))
        
    # 2. Check for 'sounds' directory (often used by sound packs directly at root)
    sounds_src = os.path.join(staging, "sounds")
    if os.path.isdir(sounds_src):
        sounds_dst = os.path.join(hecos_root, "assets", "sounds")
        os.makedirs(sounds_dst, exist_ok=True)
        installed.extend(copy_tree(sounds_src, sounds_dst))
        
    return installed
