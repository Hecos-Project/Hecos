"""
MODULE: Plugin State
DESCRIPTION: Holds global state references for loaded plugins and their configurations.
"""

import os
_BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REGISTRY_PATH = os.path.join(_BASE_DIR, "core", "registry.json")

# Stores configuration schemas collected from plugins
_plugin_config_schemas = {}

# Active plugins (Native and Legacy)
_loaded_plugins = {}          # tag -> module (for JSON Calling / old single plugins)
_loaded_legacy_plugins = {}   # tag -> instance of LegacyPlugin class

# Lazy Load references
_lazy_plugins_paths = {}      # tag -> absolute path to main.py
_lazy_tool_schemas = {}       # Caches function calling schemas for dormant plugins
_lazy_llm_callable = {}       # tag -> bool: True if dormant plugin should expose schemas to LLM

def get_active_tags():
    """Returns a deduplicated list of all currently active plugin tags (order-preserving)."""
    return list(dict.fromkeys(
        list(_loaded_plugins.keys()) + list(_loaded_legacy_plugins.keys()) + list(_lazy_plugins_paths.keys())
    ))

def get_plugin_module(tag, legacy=False):
    """Returns the plugin module if active, or triggers a lazy load if dormant.
    
    For isolated HPM plugins, _loaded_plugins may contain a ModuleProxy instead
    of a real Python module. ModuleProxy is duck-type compatible (it has a .tools
    attribute), so the caller (processing/__init__.py) works without modification.
    """
    # 1. Quick check if already loaded
    if legacy:
        module = _loaded_legacy_plugins.get(tag)
    else:
        module = _loaded_plugins.get(tag)
    
    if module is not None:
        return module

    # 2. Just-In-Time (JIT) Import logic for dormant plugins
    if tag in _lazy_plugins_paths:
        main_file = _lazy_plugins_paths.get(tag)
        if not main_file:
            # Another thread already started loading it or deleted it. Fall back to returning what's in loaded.
            return _loaded_legacy_plugins.get(tag) if legacy else _loaded_plugins.get(tag)
            
        import importlib.util
        import os
        from hecos.core.logging import logger

        # Forced warning level for Yellow color in terminal as requested by user
        logger.warning(f"[LAZY LOAD] Awakening dormant plugin '{tag}' from {main_file}")
        
        try:
            plugin_dir = os.path.basename(os.path.dirname(main_file))
            parent_dir_name = os.path.basename(os.path.dirname(os.path.dirname(main_file)))
            if plugin_dir in ("core_logic", "plugin"):
                sub_pkg = plugin_dir
                plugin_dir = parent_dir_name
                parent_dir_name = os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(main_file))))
                leaf_suffix = f"{plugin_dir}.{sub_pkg}.main"
            else:
                leaf_suffix = f"{plugin_dir}.main"
            
            if parent_dir_name == "modules":
                module_name = f"hecos.modules.{leaf_suffix}"
            elif parent_dir_name == "hpm":
                module_name = f"hecos.hpm.{leaf_suffix}"
            elif parent_dir_name == "plugins":
                module_name = f"hecos.plugins.{leaf_suffix}"
            else:
                module_name = f"plugins.{leaf_suffix}"
            
            spec = importlib.util.spec_from_file_location(module_name, main_file)
            if spec:
                new_module = importlib.util.module_from_spec(spec)
                # Need to inject the parent module into sys.modules to fix relative imports
                import sys
                parent_module_name = module_name.rsplit('.', 1)[0]
                if parent_module_name not in sys.modules:
                    sys.modules[parent_module_name] = type(sys)(parent_module_name)
                    sys.modules[parent_module_name].__path__ = [os.path.dirname(main_file)]
                
                spec.loader.exec_module(new_module)
                
                # Check if it was a legacy tool or class-based
                # Legacy usually has an 'info' and 'run' function, Native usually has a 'tools' class.
                is_legacy = hasattr(new_module, "info") and not hasattr(new_module, "tools")
                
                if is_legacy:
                    _loaded_legacy_plugins[tag] = new_module
                else:
                    _loaded_plugins[tag] = new_module
                    
                # Cache schemas if present (for future calls)
                if hasattr(new_module, "tools") and hasattr(new_module.tools, "config_schema"):
                    _plugin_config_schemas[tag] = new_module.tools.config_schema
                elif hasattr(new_module, "config_schema"):
                    _plugin_config_schemas[tag] = new_module.config_schema()

                # ── on_load hook (matches eager loader in module_scanner.py) ────
                if hasattr(new_module, "on_load") and callable(new_module.on_load):
                    try:
                        # Fetch full config so on_load can navigate to its own section
                        try:
                            from hecos.app.config import ConfigManager
                        except ImportError:
                            from app.config import ConfigManager
                        full_cfg = ConfigManager().config
                        new_module.on_load(full_cfg)
                        logger.warning(f"[LAZY LOAD] on_load() called for awakened plugin '{tag}'")
                    except Exception as _ol_e:
                        logger.error(f"[LAZY LOAD] on_load() error for {tag}: {_ol_e}")
                # ─────────────────────────────────────────────────────────────────

                # Clean up lazy path reference
                _lazy_plugins_paths.pop(tag, None)
                
                # Return the correct one based on what was requested
                return _loaded_legacy_plugins.get(tag) if legacy else _loaded_plugins.get(tag)
                
        except Exception as e:
            logger.error(f"[LAZY LOAD] Failed to awaken plugin {tag}: {e}")
            
    return None
