"""Unified local ONNX sensor/model registry for Hecos."""
from .service import (
    add_user_url_model,
    check_all_updates,
    check_runtime_dependencies,
    download_model,
    get_download_status,
    get_registry_payload,
    import_local_model,
    inspect_model_graph,
    remove_model,
    remove_user_model,
    set_all_runtime,
    set_model_runtime,
    start_download_async,
)

__all__ = [
    "get_registry_payload",
    "check_all_updates",
    "check_runtime_dependencies",
    "download_model",
    "start_download_async",
    "get_download_status",
    "remove_model",
    "remove_user_model",
    "add_user_url_model",
    "import_local_model",
    "inspect_model_graph",
    "set_model_runtime",
    "set_all_runtime",
]
