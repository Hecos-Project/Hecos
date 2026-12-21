"""
hecos/core/vision_core/identity/__init__.py
"""
from hecos.core.vision_core.identity.face_engine import (
    DetectedFace,
    LocalFaceEngine,
    compute_liveness_delta,
    cosine_similarity,
    get_face_engine,
    normalize_embedding,
)
from hecos.core.vision_core.identity.face_vault import FaceIdentityVault
from hecos.core.vision_core.identity.model_manager import (
    download_face_models,
    download_object_model,
    get_model_path,
    get_models_status,
    get_object_model_status,
    get_vision_models_dir,
    is_object_model_ready,
    models_ready,
)
from hecos.core.vision_core.identity.presence_tracker import (
    EVT_VISION_CHANGED,
    EVT_VISION_LEFT,
    EVT_VISION_RECOGNIZED,
    EVT_VISION_UNKNOWN,
    PresenceTracker,
)

__all__ = [
    "DetectedFace",
    "LocalFaceEngine",
    "get_face_engine",
    "normalize_embedding",
    "cosine_similarity",
    "compute_liveness_delta",
    "FaceIdentityVault",
    "download_face_models",
    "download_object_model",
    "get_model_path",
    "get_models_status",
    "get_object_model_status",
    "get_vision_models_dir",
    "is_object_model_ready",
    "models_ready",
    "PresenceTracker",
    "EVT_VISION_RECOGNIZED",
    "EVT_VISION_CHANGED",
    "EVT_VISION_UNKNOWN",
    "EVT_VISION_LEFT",
]
