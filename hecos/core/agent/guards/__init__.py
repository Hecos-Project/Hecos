"""
hecos/core/agent/guards/__init__.py
Modular domain-specific anti-hallucination and verification guards.
"""

from .executor_files import (
    _FILE_CLAIM_RE,
    _NEGATIVE_FILE_CLAIM_RE,
    _WRITE_EXECUTOR_ACTIONS,
    _has_nonexistent_file_uri,
    _is_image_only_user_request,
    append_verified_file_links,
    are_executor_write_tools_enabled,
    check_executor_guard,
    detect_unexecuted_file_claim,
    extract_verified_files_from_results,
    is_executor_anti_hallucination_enabled,
)
from .media_search import (
    _IMAGE_GEN_INTENT_RE,
    _NETSEARCH_REQUEST_RE,
    _WEB_SEARCH_EXCLUSION_RE,
    are_image_gen_tools_enabled,
    are_netsearch_tools_enabled,
    check_image_gen_guard,
    check_netsearch_guard,
    check_stream_guard,
    detect_unexecuted_netsearch_request,
    emit_missing_image_gen_warning,
    get_netsearch_unexecuted_guard_message,
    is_uninstalled_image_gen_request,
)
from .messenger_guard import (
    are_messenger_tools_enabled,
    check_messenger_guard,
    detect_unexecuted_messenger_claim,
    get_messenger_unexecuted_guard_message,
)
from .plugin_guards import (
    check_lists_guard,
    check_mermaid_guard,
    check_reminder_guard,
    check_weather_pro_guard,
)
from .vision_guard import (
    are_webcam_tools_enabled,
    check_vision_guard,
    detect_unexecuted_vision_request,
)

__all__ = [
    "is_uninstalled_image_gen_request",
    "emit_missing_image_gen_warning",
    "are_image_gen_tools_enabled",
    "check_image_gen_guard",
    "are_netsearch_tools_enabled",
    "detect_unexecuted_netsearch_request",
    "get_netsearch_unexecuted_guard_message",
    "check_stream_guard",
    "check_netsearch_guard",
    "are_messenger_tools_enabled",
    "detect_unexecuted_messenger_claim",
    "get_messenger_unexecuted_guard_message",
    "check_messenger_guard",
    "extract_verified_files_from_results",
    "are_executor_write_tools_enabled",
    "is_executor_anti_hallucination_enabled",
    "detect_unexecuted_file_claim",
    "append_verified_file_links",
    "check_executor_guard",
    "_FILE_CLAIM_RE",
    "_NEGATIVE_FILE_CLAIM_RE",
    "_WRITE_EXECUTOR_ACTIONS",
    "_IMAGE_GEN_INTENT_RE",
    "_NETSEARCH_REQUEST_RE",
    "_WEB_SEARCH_EXCLUSION_RE",
    "_is_image_only_user_request",
    "_has_nonexistent_file_uri",
    "check_reminder_guard",
    "check_lists_guard",
    "check_weather_pro_guard",
    "check_mermaid_guard",
    "are_webcam_tools_enabled",
    "detect_unexecuted_vision_request",
    "check_vision_guard",
]
