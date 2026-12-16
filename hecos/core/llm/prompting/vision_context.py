"""Vision input notes and conditional user/persona avatar image injection."""

from __future__ import annotations

import base64
import mimetypes
import os
import re

from hecos.core.auth.auth_manager import auth_mgr
from hecos.core.logging import logger
from hecos.memory.user_vault_manager import get_vault_path

from .paths import HECOS_DIR, resolve_personality_name


_USER_ID_KEYWORDS = (
    r"\b(who am i|what do i look like|my face|my photo|my picture|my avatar|"
    r"chi sono|come sono|il mio viso|la mia foto|il mio aspetto|la mia immagine)\b"
)
# Skip stored profile avatar injection when user is explicitly asking about live camera/screen/folder media
_LIVE_MEDIA_CONTEXT_RE = re.compile(
    r"\b(webcam|camera|fotocamera|snapshot|scatt[ao]|screenshot|schermo|screen|"
    r"cartella|folder|in\s+mano|holding|allegat[aoei])\b",
    re.IGNORECASE,
)
_AI_ID_KEYWORDS = (
    r"\b(show me your face|show me your photo|show your picture|show your avatar|"
    r"mostrami la tua foto|fammi vedere la tua foto|mostrami il tuo avatar|fammi vedere il tuo avatar)\b"
)


def inject_vision_avatars(
    user_text,
    images,
    config,
    user_id,
    backend_config=None,
    is_incognito: bool = False,
) -> None:
    """Inject user or persona reference avatars into `images` on vision-capable models."""
    if not user_text or not isinstance(user_text, str) or not isinstance(images, list):
        return

    try:
        from hecos.modules.web_ui.vision import load_vision_config
        if not (load_vision_config() or {}).get("enabled", True):
            return
    except Exception:
        pass

    b_type = (backend_config or {}).get("backend_type") or (config.get("backend", {}) or {}).get("type", "ollama")
    m_name = (backend_config or {}).get("model") or ((config.get("backend", {}) or {}).get(b_type, {}) or {}).get("model", "")
    try:
        from hecos.core.llm.vision.factory import get_vision_adapter

        if not get_vision_adapter(m_name, b_type):
            return
    except Exception:
        return

    # 1. USER IDENTITY TRIGGER (withheld in Incognito mode or when querying live camera/screen media)
    if (
        not is_incognito
        and re.search(_USER_ID_KEYWORDS, user_text, re.IGNORECASE)
        and not _LIVE_MEDIA_CONTEXT_RE.search(user_text)
    ):
        profile = auth_mgr.get_profile(user_id)
        if profile and profile.get("avatar_path"):
            avatar_file = os.path.join(get_vault_path(user_id), "avatar.jpg")
            if os.path.exists(avatar_file):
                try:
                    with open(avatar_file, "rb") as af:
                        b64_avatar = base64.b64encode(af.read()).decode("utf-8")
                    images.append({
                        "data_b64": b64_avatar,
                        "mime_type": "image/jpeg",
                        "name": f"user_avatar_{user_id}.jpg",
                    })
                    logger.info("[PromptBuilder] Injected user avatar for Vision AI.")
                except Exception as e:
                    logger.error(f"[PromptBuilder] Failed to inject user avatar: {e}")

    # 2. AI SELF-PERCEPTION TRIGGER
    if re.search(_AI_ID_KEYWORDS, user_text, re.IGNORECASE):
        personality_name = resolve_personality_name(config)
        persona_avatar_dir = os.path.join(HECOS_DIR, "personas", personality_name, "avatars")
        if os.path.exists(persona_avatar_dir):
            try:
                for fname in os.listdir(persona_avatar_dir):
                    if fname.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                        av_path = os.path.join(persona_avatar_dir, fname)
                        with open(av_path, "rb") as af:
                            b64_av = base64.b64encode(af.read()).decode("utf-8")
                        mime, _ = mimetypes.guess_type(av_path)
                        images.append({
                            "data_b64": b64_av,
                            "mime_type": mime or "image/png",
                            "name": f"ai_avatar_{personality_name}{os.path.splitext(fname)[1]}",
                        })
                        logger.info(f"[PromptBuilder] Injected AI persona avatar ({personality_name}) for self-perception.")
                        break
            except Exception as e:
                logger.error(f"[PromptBuilder] Failed to inject AI avatar: {e}")


def _resolve_anti_hallucination_directive() -> str:
    """Return configured Vision anti-hallucination directive when enabled."""
    try:
        from hecos.modules.web_ui.vision.config import get_vision_anti_hallucination_directive
        return str(get_vision_anti_hallucination_directive() or "").strip()
    except Exception:
        return ""


def build_vision_note(images) -> str:
    """Return the system-prompt directive when images are attached to the turn."""
    if not images:
        return ""
    base = (
        "\n### VISION INPUT ###\n"
        "You have native visual analysis capability. One or more images have been "
        "attached to this message. Analyse them directly and describe their contents "
        "in your response. Do NOT say you cannot see or do not have a visual module.\n"
    )
    guard = _resolve_anti_hallucination_directive()
    if guard:
        base += f"\n{guard}\n"
    return base
