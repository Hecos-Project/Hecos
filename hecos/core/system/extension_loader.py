"""
MODULE: Extension Loader
DESCRIPTION: Handles discovery and JIT loading of Plugin Extensions.
Extensions are optional sub-modules stored under plugins/<name>/extensions/<ext>/
WEB_UI Shared Extensions live under modules/web_ui/extensions/<ext>/
Each extension follows the same manifest contract as a plugin.
"""

import os
import re
import json
import importlib.util
from hecos.core.logging import logger

# Registry of discovered extensions: {plugin_tag: {ext_id: manifest_data}}
_extension_registry = {}

# Lazy paths for JIT loading: {(plugin_tag, ext_id): abs_path_to_main.py}
_extension_paths = {}

# Optional dynamic multi-instance slot providers registered by widget packages:
# {base_ext_id: callable() -> dict[slot_id, {"id": str, "name": str, "preselect": str, ...}]}
_widget_slot_providers = {}


def register_widget_slot_provider(ext_id: str, provider_fn):
    """Register a backend slot-discovery callback for a multi-instance widget."""
    if ext_id and callable(provider_fn):
        _widget_slot_providers[str(ext_id).strip()] = provider_fn


def get_widget_slots(ext_id: str) -> dict:
    """Query dynamic slots declared by an extension slot provider, if registered."""
    fn = _widget_slot_providers.get(str(ext_id or "").strip())
    if not callable(fn):
        return {}
    try:
        res = fn()
        return res if isinstance(res, dict) else {}
    except Exception as exc:
        logger.debug("EXT_LOADER", f"Slot provider failed for [{ext_id}]: {exc}")
        return {}


_ICON_CLASS_RE = re.compile(r"^(?:fa[srbl]?\s+)?fa-[a-z0-9-]+$", re.IGNORECASE)


def resolve_widget_icon(raw_icon) -> str:
    """Validate and normalize a manifest icon class without hardcoded widget fallbacks."""
    if isinstance(raw_icon, str):
        cleaned = raw_icon.strip()
        if re.match(r"^fa[srbl]?\s+fa-[a-z0-9-]+$", cleaned, re.IGNORECASE):
            return cleaned
        if _ICON_CLASS_RE.match(cleaned):
            return f"fas {cleaned}"
    return "fas fa-cube"


def resolve_widget_display_text(raw_text, ext_id: str = "", default_empty: str = "") -> str:
    """Translate a manifest display_name/description key cleanly without leaving raw underscores."""
    candidate = str(raw_text or "").strip()
    if candidate:
        try:
            from hecos.core.i18n.translator import t
            translated = t(candidate)
            if translated and translated != candidate:
                return str(translated).strip()
        except Exception:
            pass
        if " " in candidate or "_" not in candidate:
            return candidate
        cleaned = re.sub(r"^(?:ext|hub_mod|webui)_", "", candidate)
        cleaned = re.sub(r"_(?:title|desc)$", "", cleaned)
        return cleaned.replace("_", " ").strip().title() or candidate
    if default_empty is not None and default_empty != "":
        return str(default_empty)
    return str(ext_id or "").replace("_", " ").strip().title()


def discover_extensions(plugin_tag: str, plugin_dir: str):
    """
    Scans the extensions/ subfolder of a plugin and registers found extensions.
    Called by module_scanner during the capability scan.
    """
    ext_root = os.path.join(plugin_dir, "extensions")
    if not os.path.isdir(ext_root):
        return

    for ext_name in os.listdir(ext_root):
        if ext_name.startswith((".", "__")) or ext_name.endswith((".bak", ".old", ".disabled")):
            continue
            
        ext_dir = os.path.join(ext_root, ext_name)
        if not os.path.isdir(ext_dir):
            continue

        manifest_path = os.path.join(ext_dir, "manifest.json")
        main_path = os.path.join(ext_dir, "main.py")

        if not os.path.exists(manifest_path) or not os.path.exists(main_path):
            logger.debug("EXT_LOADER", f"Extension {ext_name} missing manifest or main.py, skipped.")
            continue

        try:
            with open(manifest_path, "r", encoding="utf-8-sig") as f:
                manifest = json.load(f)

            ext_id = manifest.get("extension_id", ext_name)

            locales_dir = os.path.join(ext_dir, "locales")
            if os.path.isdir(locales_dir):
                try:
                    from hecos.core.i18n.translator import register_package_locales
                    register_package_locales(locales_dir)
                except Exception as loc_exc:
                    logger.error(f"EXT_LOADER: Failed to register locales for {ext_id}: {loc_exc}")

            if plugin_tag not in _extension_registry:
                _extension_registry[plugin_tag] = {}

            _extension_registry[plugin_tag][ext_id] = manifest
            _extension_paths[(plugin_tag, ext_id)] = os.path.abspath(main_path)

            logger.debug("EXT_LOADER", f"Extension registered: [{plugin_tag}] → [{ext_id}]")
        except Exception as e:
            logger.error(f"EXT_LOADER: Failed to parse extension manifest {manifest_path}: {e}")


def get_extension_config(plugin_tag: str, ext_id: str) -> dict:
    """
    Returns the config schema defaults for an extension.
    Can be overridden by system.yaml in the future.
    """
    manifest = _extension_registry.get(plugin_tag, {}).get(ext_id, {})
    schema = manifest.get("config_schema", {})
    return {k: v.get("default") for k, v in schema.items()}


def get_registered_extensions(plugin_tag: str) -> dict:
    """Returns all registered extension manifests for a given plugin."""
    return _extension_registry.get(plugin_tag, {})\


def _is_plugin_active(required_plugin: str, config: dict) -> bool:
    """
    Checks whether the plugin identified by `required_plugin` tag is enabled
    in the given config dict. Returns True if no config is given (permissive default).
    """
    if not config or not required_plugin:
        return True
    return config.get("plugins", {}).get(required_plugin, {}).get("enabled", True)


def _get_widget_prefs(ext_id: str, config: dict) -> dict:
    """
    Returns the per-widget user preferences from config["widgets"]["per_widget"][ext_id].
    Defaults: visible=True, room_visible=False, room_span=1, theme=default.
    """
    if not config:
        return {"visible": True, "room_visible": True, "room_span": 1, "theme": "default"}
    
    prefs = config.get("widgets", {}).get("per_widget", {}).get(ext_id, {})
    
    # Support both dict (from raw yaml) and Pydantic model
    if hasattr(prefs, 'model_dump'):
        prefs = prefs.model_dump()
    elif hasattr(prefs, '__dict__'):
        prefs = prefs.__dict__

    return {
        "enabled":      prefs.get("enabled", True) if isinstance(prefs, dict) else getattr(prefs, 'enabled', True),
        "visible":      prefs.get("visible", True) if isinstance(prefs, dict) else getattr(prefs, 'visible', True),
        "room_visible": prefs.get("room_visible", True) if isinstance(prefs, dict) else getattr(prefs, 'room_visible', True),
        "room_span":    prefs.get("room_span", 1) if isinstance(prefs, dict) else getattr(prefs, 'room_span', 1),
        "room_height":  prefs.get("room_height", None) if isinstance(prefs, dict) else getattr(prefs, 'room_height', None),
        "theme":        prefs.get("theme", "default") if isinstance(prefs, dict) else getattr(prefs, 'theme', 'default'),
        "bg_color":     prefs.get("bg_color", "") if isinstance(prefs, dict) else getattr(prefs, 'bg_color', ""),
        "bg_image":     prefs.get("bg_image", "") if isinstance(prefs, dict) else getattr(prefs, 'bg_image', ""),
    }


def _sidebar_order(config: dict) -> list:
    """Returns the user-defined sidebar order list from config, or empty list."""
    if not config:
        return []
    return config.get("widgets", {}).get("sidebar_order", [])


def get_sidebar_widgets(config: dict = None) -> list:
    """
    Returns a list of manifests for widgets that should be in the sidebar.
    Considers parent plugin status, user visibility preference, and custom order.
    """
    # 1. Get all candidates
    all_widgets = get_all_widgets(config)
    
    # 2. Filter by active, enabled, and visible
    visible_widgets = {
        w["extension_id"]: w
        for w in all_widgets
        if w.get("plugin_active") and w.get("enabled", True) and w.get("visible")
    }
    
    # 3. Apply order
    if not config:
        return list(visible_widgets.values())
        
    order = config.get("widgets", {}).get("sidebar_order", [])
    result = []
    
    # First, add widgets that are in the ordered list (if they are visible)
    for ext_id in order:
        if ext_id in visible_widgets:
            result.append(visible_widgets.pop(ext_id))
            
    # Then, append any remaining visible widgets that weren't in the explicit order list
    # (this ensures new widgets or unordered ones don't disappear)
    for ext_id, manifest in visible_widgets.items():
        result.append(manifest)
        
    return result


def get_all_widgets(config: dict = None) -> list:
    """
    Returns ALL WEB_UI sidebar widgets as enriched dicts for the Widget Manager panel.
    Includes disabled/hidden widgets with their status.

    Each item contains:
      - All manifest fields
      - plugin_active (bool): whether the required_plugin is currently enabled
      - visible (bool): user visibility preference
      - order_index (int): current position in sidebar_order (None if not set)
    """
    all_webui = _extension_registry.get("WEB_UI", {})
    order = _sidebar_order(config)

    # ── Pre-load HPM disabled widget set (ONE query before the loop) ──────────
    _hpm_disabled_ext_ids: set = set()
    try:
        from hecos.core.package_manager.registry import PackageRegistry
        data_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data")
        reg = PackageRegistry(data_dir=data_dir)
        hpm_packages = reg.list_all()
        for p in hpm_packages:
            if p.get("status") in ("installed", "active"):
                continue
            # Package is disabled — collect all its widget ext_ids
            snap = p.get("manifest_snapshot") or {}
            if isinstance(snap, str):
                try: snap = json.loads(snap)
                except: snap = {}
            for w in snap.get("widgets", []):
                epath = w.get("extension_path", "").rstrip("/")
                if epath:
                    # ext_id is the last segment of the extension_path
                    _hpm_disabled_ext_ids.add(epath.split("/")[-1].split("\\")[-1])
    except Exception:
        pass
    # ─────────────────────────────────────────────────────────────────────────

    result = []
    for ext_id, manifest in all_webui.items():
        if not manifest.get("sidebar_widget", False):
            continue

        req_plugin = manifest.get("required_plugin")
        plugin_active = _is_plugin_active(req_plugin, config)

        # Override: if the widget belongs to a disabled HPM package, mark inactive
        if ext_id in _hpm_disabled_ext_ids:
            plugin_active = False

        prefs = _get_widget_prefs(ext_id, config)

        try:
            order_index = order.index(ext_id)
        except ValueError:
            order_index = None

        enriched = dict(manifest)
        raw_display = manifest.get("display_name") or ext_id
        raw_desc = manifest.get("description") or ""
        enriched["extension_id"]  = ext_id
        enriched["display_name_key"] = str(raw_display)
        enriched["description_key"]  = str(raw_desc)
        enriched["display_name"]  = resolve_widget_display_text(raw_display, ext_id)
        enriched["description"]   = resolve_widget_display_text(raw_desc, "", default_empty="") if raw_desc else ""
        enriched["icon"]          = resolve_widget_icon(manifest.get("icon"))
        enriched["plugin_active"] = plugin_active
        enriched["enabled"]       = prefs.get("enabled", manifest.get("enabled", True))
        enriched["visible"]       = prefs.get("visible", manifest.get("visible", False))
        enriched["room_visible"]  = prefs.get("room_visible", manifest.get("room_visible", True))
        enriched["room_span"]     = prefs.get("room_span", 1)
        enriched["room_height"]   = prefs.get("room_height", None)
        enriched["theme"]         = prefs.get("theme", "default")
        enriched["bg_color"]      = prefs.get("bg_color", "")
        enriched["bg_image"]      = prefs.get("bg_image", "")
        enriched["order_index"]   = order_index
        result.append(enriched)

        logger.debug("EXT_LOADER",
            f"Widget [{ext_id}] plugin_active={plugin_active} "
            f"visible={enriched['visible']} room_visible={enriched['room_visible']} "
            f"room_span={enriched['room_span']}")

    # Sort: widgets with an explicit order index first, then by discovery order
    result.sort(key=lambda m: (m["order_index"] is None, m["order_index"] or 0))
    logger.debug("EXT_LOADER", f"get_all_widgets -> {len(result)} widgets found")
    # Ensure Flask Jinja loader includes any newly hot-installed widget template dirs
    sync_jinja_extension_loaders()
    return result


def sync_jinja_extension_loaders(webui_module_dir: str = None, app=None) -> int:
    """
    Synchronizes `app.jinja_loader` with every `extensions/<ext>/templates/` folder
    present on disk so hot-installed HPM widgets render immediately without restart.
    Returns number of new template directories added.
    """
    try:
        import sys
        from jinja2 import ChoiceLoader, FileSystemLoader

        target_app = app or getattr(sys, "hecos_flask_app", None)
        if target_app is None or not hasattr(target_app, "jinja_loader"):
            return 0

        if not webui_module_dir:
            from hecos.core.constants import HECOS_DIR
            webui_module_dir = os.path.join(HECOS_DIR, "modules", "web_ui")

        ext_root = os.path.join(webui_module_dir, "extensions")
        if not os.path.isdir(ext_root):
            return 0

        desired_dirs = []
        for ext_name in os.listdir(ext_root):
            if ext_name.startswith((".", "__")) or ext_name.endswith((".bak", ".old", ".disabled")):
                continue
            ext_tpl = os.path.normpath(os.path.join(ext_root, ext_name, "templates"))
            if os.path.isdir(ext_tpl):
                desired_dirs.append(ext_tpl)

        loader = target_app.jinja_loader
        if not isinstance(loader, ChoiceLoader):
            loader = ChoiceLoader([loader] if loader is not None else [])
            target_app.jinja_loader = loader

        existing_paths = set()
        kept_loaders = []
        for l in list(loader.loaders):
            if isinstance(l, FileSystemLoader):
                sp = [os.path.normpath(p) for p in (l.searchpath or [])]
                # Keep core non-extension loaders and still-existing extension loaders
                is_ext = any(
                    os.path.normpath(ext_root).lower() in p.lower()
                    for p in sp
                )
                if is_ext and not all(os.path.isdir(p) for p in sp):
                    continue
                for p in sp:
                    existing_paths.add(p.lower())
            kept_loaders.append(l)

        added = 0
        for d in desired_dirs:
            if d.lower() not in existing_paths:
                kept_loaders.append(FileSystemLoader(d))
                existing_paths.add(d.lower())
                added += 1

        if added > 0 or len(kept_loaders) != len(loader.loaders):
            loader.loaders = kept_loaders
            if hasattr(target_app, "jinja_env") and getattr(target_app.jinja_env, "cache", None):
                try:
                    target_app.jinja_env.cache.clear()
                except Exception:
                    pass
            logger.debug("EXT_LOADER", f"Synced Jinja extension template loaders (+{added} added).")
        return added
    except Exception as exc:
        logger.debug(f"[EXT_LOADER] Jinja extension loader sync skipped: {exc}")
        return 0


def discover_webui_extensions(webui_module_dir: str):
    """
    Scans modules/web_ui/extensions/ and registers found extensions under
    the synthetic 'WEB_UI' parent tag.  Called at boot and during HPM hot-reload.
    """
    discover_extensions("WEB_UI", webui_module_dir)
    sync_jinja_extension_loaders(webui_module_dir=webui_module_dir)


def purge_extension(ext_id: str, plugin_tag: str = "WEB_UI") -> bool:
    """
    Remove an extension from the in-memory registry immediately (runtime purge).
    Called after a package is uninstalled so the widget disappears without restart.
    Returns True if the extension was found and removed, False otherwise.
    """
    removed = False
    if plugin_tag in _extension_registry and ext_id in _extension_registry[plugin_tag]:
        del _extension_registry[plugin_tag][ext_id]
        removed = True
        logger.info(f"[EXT_LOADER] Extension '{ext_id}' purged from registry.")

    key = (plugin_tag, ext_id)
    if key in _extension_paths:
        del _extension_paths[key]

    return removed


def load_eager_extensions(app, plugin_tag: str):
    """
    Immediately loads all extensions for *plugin_tag* that have 'eager_load': true.
    Should be called after discover_extensions() so the registry is populated.
    """
    for ext_id, manifest in _extension_registry.get(plugin_tag, {}).items():
        if manifest.get("eager_load", False):
            load_extension_routes(app, plugin_tag, ext_id)


def load_extension_routes(app, plugin_tag: str, ext_id: str):
    """
    JIT loads an extension's main.py and calls init_routes(app) if defined.
    Safe to call multiple times — subsequent calls are no-ops if already loaded.
    """
    key = (plugin_tag, ext_id)
    main_path = _extension_paths.get(key)

    if not main_path or not os.path.exists(main_path):
        logger.error(f"EXT_LOADER: Extension [{plugin_tag}:{ext_id}] not found or not registered.")
        return False

    try:
        import sys

        # Build a stable, unique module name from the actual file path.
        # We normalise the path so it works regardless of whether the
        # extension lives under modules/web_ui/extensions/, hpm/<pkg>/<ext>/,
        # or any other future location.
        abs_path   = os.path.abspath(main_path)
        # Replace path separators with dots and strip the .py suffix to get
        # a dotted module name fragment, then keep only the last 5 segments
        # so the name stays reasonably short while remaining unique.
        path_parts = abs_path.replace("\\", "/").rstrip("/")
        parts      = [p for p in path_parts.split("/") if p]
        # Take up to last 5 path components, drop .py from the last one
        tail       = parts[-5:]
        tail[-1]   = tail[-1].replace(".py", "")
        module_name = ".".join(tail)

        # If already loaded, skip
        if module_name in sys.modules:
            return True

        spec = importlib.util.spec_from_file_location(module_name, abs_path)
        if not spec:
            return False

        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module

        spec.loader.exec_module(module)

        if hasattr(module, "init_routes"):
            try:
                module.init_routes(app)
                logger.debug("EXT_LOADER", f"Extension [{plugin_tag}:{ext_id}] routes registered.")
            except AssertionError as flask_err:
                # Flask raises AssertionError when routes are added after the first
                # request has been handled (hot-reload scenario).  Log it as a
                # warning instead of an error — the extension will be fully active
                # on the next clean boot.
                logger.warning(
                    f"EXT_LOADER: Extension [{plugin_tag}:{ext_id}] routes could not be "
                    f"registered during hot-reload (Flask already started): {flask_err}. "
                    f"Will be active on next restart."
                )

        return True
    except Exception as e:
        import traceback
        logger.error(f"EXT_LOADER: Failed to load extension [{plugin_tag}:{ext_id}]: {e}")
        return False

