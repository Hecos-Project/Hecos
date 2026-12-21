"""Modular announcement generation package for Hecos Proactive Companion."""
from hecos.core.proactive.generation.creative_generator import (
    RecentPhrasesMemory,
    generate_dynamic_announcement,
    get_phrase_memory,
)
from hecos.core.proactive.generation.language_resolver import (
    LANGUAGE_NAMES,
    get_language_display_name,
    normalize_lang_code,
    resolve_spoken_language,
)
from hecos.core.proactive.generation.template_renderer import (
    render_localized_template,
    resolve_localized_template,
)
from hecos.core.proactive.generation.text_cleaner import clean_proactive_text

__all__ = [
    "LANGUAGE_NAMES",
    "RecentPhrasesMemory",
    "clean_proactive_text",
    "generate_dynamic_announcement",
    "get_language_display_name",
    "get_phrase_memory",
    "normalize_lang_code",
    "render_localized_template",
    "resolve_localized_template",
    "resolve_spoken_language",
]
