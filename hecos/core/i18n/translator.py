import os
import json
from hecos.core.logging import logger

class Translator:
    _instance = None
    
    def __new__(cls, *args, **kwargs):
        if not cls._instance:
            cls._instance = super(Translator, cls).__new__(cls)
        return cls._instance

    def __init__(self, language='en'):
        if hasattr(self, '_initialized') and self._initialized:
            # Allow updating language if explicitly passed during init
            if language != self.language:
                self.set_language(language)
            return
        self.language = language
        self.translations = {}
        self.base_translations = {}  # Fallback (en)
        self._package_locale_dirs = []
        self._loaded_mtimes = {}
        self._last_mtime_check = 0.0
        self.locales_path = os.path.join(os.path.dirname(__file__), "locales")
        self._load_translations()
        self._initialized = True

    def _load_translations(self):
        """Loads JSON files for the selected language and the base one from their respective directories.
        
        Only loads core Hecos translations (commands, core, lists, webui/).
        Module-specific translations are loaded via register_package_locales()
        when each HPM package boots.
        """
        self.base_translations = {}
        self.translations = {}
        self._loaded_mtimes = {}
        
        # Subdirectories that belong to HPM packages — skip them here.
        _PACKAGE_DIRS = {"extensions", "plugins"}

        # Load base (en)
        en_dir = os.path.join(self.locales_path, "en")
        if os.path.exists(en_dir) and os.path.isdir(en_dir):
            for root, dirs, files in os.walk(en_dir):
                # Prune package-owned subdirs so os.walk never descends into them
                dirs[:] = [d for d in dirs if d not in _PACKAGE_DIRS]
                for file in files:
                    if file.endswith(".json"):
                        fpath = os.path.join(root, file)
                        try:
                            with open(fpath, 'r', encoding='utf-8') as f:
                                self.base_translations.update(json.load(f))
                            self._loaded_mtimes[fpath] = os.path.getmtime(fpath)
                        except Exception as e:
                            logger.error(f"I18N: Error loading {file} for en: {e}")

        # Load current language
        lang_dir = os.path.join(self.locales_path, self.language)
        if os.path.exists(lang_dir) and os.path.isdir(lang_dir):
            for root, dirs, files in os.walk(lang_dir):
                dirs[:] = [d for d in dirs if d not in _PACKAGE_DIRS]
                for file in files:
                    if file.endswith(".json"):
                        fpath = os.path.join(root, file)
                        try:
                            with open(fpath, 'r', encoding='utf-8') as f:
                                self.translations.update(json.load(f))
                            self._loaded_mtimes[fpath] = os.path.getmtime(fpath)
                        except Exception as e:
                            logger.error(f"I18N: Error loading {file} for {self.language}: {e}")
        else:
            if self.language != 'en':
                logger.warning("I18N", f"Language directory '{self.language}' not found; using fallback 'en'.")
            self.translations = self.base_translations.copy()

        # Re-apply any HPM / WebUI extension locale directories registered earlier
        for pkg_loc_dir in list(getattr(self, "_package_locale_dirs", []) or []):
            self._merge_package_locale_dir(pkg_loc_dir)

    def _merge_package_locale_dir(self, locales_dir: str):
        """Internal helper merging a single package/extension `locales/` directory."""
        if not os.path.isdir(locales_dir):
            return

        # Always merge EN into base_translations (fallback)
        en_path = os.path.join(locales_dir, "en.json")
        if os.path.exists(en_path):
            try:
                with open(en_path, 'r', encoding='utf-8-sig') as f:
                    data = json.load(f)
                    self.base_translations.update(data)
                    if self.language == 'en':
                        self.translations.update(data)
            except Exception as e:
                logger.error(f"I18N: Error loading package locale en.json from {locales_dir}: {e}")

        # Merge current language (skip if already handled above)
        if self.language != 'en':
            lang_path = os.path.join(locales_dir, f"{self.language}.json")
            if os.path.exists(lang_path):
                try:
                    with open(lang_path, 'r', encoding='utf-8-sig') as f:
                        self.translations.update(json.load(f))
                except Exception as e:
                    logger.error(f"I18N: Error loading package locale {self.language}.json from {locales_dir}: {e}")
            else:
                if os.path.exists(en_path):
                    try:
                        with open(en_path, 'r', encoding='utf-8-sig') as f:
                            self.translations.update(json.load(f))
                    except Exception:
                        pass

    def register_package_locales(self, locales_dir: str):
        """Merges translations from an HPM package's or extension's locales/ directory
        into global translation dictionaries and remembers it across language switches."""
        if not locales_dir or not os.path.isdir(locales_dir):
            return
        abs_dir = os.path.abspath(locales_dir)
        if not hasattr(self, "_package_locale_dirs"):
            self._package_locale_dirs = []
        if abs_dir not in self._package_locale_dirs:
            self._package_locale_dirs.append(abs_dir)
        self._merge_package_locale_dir(abs_dir)

    def set_language(self, language):
        """Changes the language at runtime."""
        if self.language != language:
            self.language = language
            self._load_translations()

    def reload_if_stale(self):
        """Hot-reloads locale JSON files if modified on disk (throttled every 2s)."""
        import time
        now = time.monotonic()
        if now - getattr(self, "_last_mtime_check", 0.0) < 2.0:
            return
        self._last_mtime_check = now
        for fpath, old_mtime in list(getattr(self, "_loaded_mtimes", {}).items()):
            try:
                if os.path.getmtime(fpath) != old_mtime:
                    self._load_translations()
                    return
            except OSError:
                continue

    def get_translations(self):
        """Returns the full dictionary for the current language."""
        self.reload_if_stale()
        return self.translations

    def t(self, key, **kwargs):
        """
        Retrieves the translated string and interpolates variables.
        Supports `default='...'` fallback when a key is not yet registered.
        """
        self.reload_if_stale()
        default_val = kwargs.pop("default", None)
        text = self.translations.get(key)
        if text is None:
            text = self.base_translations.get(key)
        if text is None:
            text = default_val if default_val is not None else key

        if not kwargs:
            return text
        try:
            return text.format(**kwargs)
        except Exception as e:
            logger.error(f"I18N: Formatting error for '{key}': {e}")
            return text

# Global instance
_global_translator = None

def init_translator(language='en'):
    global _global_translator
    _global_translator = Translator(language)
    return _global_translator

def get_translator():
    global _global_translator
    if _global_translator is None:
        return init_translator()
    return _global_translator

def t(key, **kwargs):
    """Shorthand for translating."""
    return get_translator().t(key, **kwargs)

def register_package_locales(locales_dir: str):
    """Module-level helper: registers an HPM package's locales/ folder with the
    global Translator instance. Call this from the HPM loader or from the package's
    own __init__.py / main.py after the package boots.

    Args:
        locales_dir: Absolute path to the package's locales/ directory.
    """
    get_translator().register_package_locales(locales_dir)
