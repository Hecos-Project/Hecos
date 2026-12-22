"""
hecos/core/proactive/actions/vision_scene.py
Privacy-locked optical appearance/expression check-in context action for Proactive Companion.
Bridges `hecos.core.vision_core.scene.analyze_ephemeral_scene` into `vision.scene.user_checkin`
so Hecos can spontaneously compliment the user's look or check in on their expression/mood
strictly in RAM (zero saved photos, suppressed automatically when away or shutter closed).
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Callable, Dict, Optional

from hecos.core.logging import logger
from hecos.core.vision_core.config.store import is_incognito

_SCENE_CHECKIN_PROMPT = (
    "Inspect this live webcam frame of the user objectively and briefly. "
    "SPATIAL PERSPECTIVE: This is an unmirrored front-facing camera looking AT the person — "
    "the LEFT side of the image is the person's RIGHT hand/arm/side, and the RIGHT side of the image "
    "is the person's LEFT hand/arm/side. Never confuse image-left with the person's left hand. "
    "Return ONLY one compact JSON object with these exact keys: "
    '{"person_visible": true/false, '
    '"expression": "2-4 words e.g. smiling, relaxed, focused, tired, serious", '
    '"attire": "2-5 words e.g. black hoodie, sharp suit, glasses, casual shirt", '
    '"environment": "2-4 words e.g. warm desk light, bright room", '
    '"observation": "one short factual sentence describing their visible look/expression without inventing unseen details"}. '
    "If nobody is clearly visible, set person_visible to false. Do NOT invent or speculate."
)


def _parse_scene_json(raw_text: str) -> Dict[str, Any]:
    """Parse structured JSON response from local scene analyzer, tolerating markdown wrappers."""
    clean = str(raw_text or "").strip()
    if not clean:
        return {}
    m = re.search(r"\{[\s\S]*\}", clean)
    if m:
        try:
            parsed = json.loads(m.group(0))
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return {"person_visible": True, "observation": clean}


def _localized_status_msg(lang_code: str, key: str) -> str:
    msgs = {
        "it": {
            "incognito": "Modalità Incognito attiva: analisi visiva proattiva sospesa.",
            "disabled": "Visione Ottica disabilitata o otturatore chiuso nelle impostazioni.",
            "no_frame": "Nessun frame webcam disponibile (verifica otturatore o Browser Relay).",
            "no_person": "Nessuna persona visibile davanti alla webcam in questo momento.",
            "dry_run": "Anteprima check-in visivo: utente presente con espressione serena e look curato.",
            "failed": "Analisi scena non disponibile (nessun modello vision locale attivo).",
        },
        "es": {
            "incognito": "Modo Incógnito activo: análisis visual proactivo pausado.",
            "disabled": "Visión Óptica desactivada u obturador cerrado en ajustes.",
            "no_frame": "No hay frame de cámara disponible (revisa obturador o Browser Relay).",
            "no_person": "No hay ninguna persona visible frente a la cámara ahora mismo.",
            "dry_run": "Vista previa de check-in visual: usuario presente con expresión tranquila.",
            "failed": "Análisis de escena no disponible (sin modelo de visión local activo).",
        },
    }
    en = {
        "incognito": "Incognito mode active: proactive optical check-in paused.",
        "disabled": "Optical vision is disabled or privacy shutter is closed.",
        "no_frame": "No webcam frame available right now (check shutter or Browser Relay).",
        "no_person": "No person visible in front of the camera right now.",
        "dry_run": "Dry-run optical check-in preview: user present at desk looking sharp and relaxed.",
        "failed": "Optical scene analysis unavailable (no local vision model responded).",
    }
    return msgs.get(lang_code, en).get(key, en[key])


def collect_vision_scene_checkin(
    *,
    lang: str = "en",
    user_label: str = "Admin",
    dry_run: bool = False,
    is_interactive_test: bool = False,
    scene_fn: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Capture an ephemeral RAM-only webcam frame (respecting shutter + Incognito),
    run privacy-locked SceneAnalyzer when a person is visible, and return factual
    expression/attire context for Proactive Companion greeting/check-in generation.
    """
    lang_code = str(lang or "en").lower()[:2]

    if is_incognito():
        return {
            "person_visible": False,
            "suppress_delivery_if_not_test": True,
            "action_summary": _localized_status_msg(lang_code, "incognito"),
        }

    if dry_run and scene_fn is None:
        return {
            "person_visible": True,
            "viewer_name": user_label,
            "expression": "relaxed and focused",
            "attire": "smart casual",
            "environment": "desk lighting",
            "scene_observation": _localized_status_msg(lang_code, "dry_run"),
            "action_summary": _localized_status_msg(lang_code, "dry_run"),
        }

    if scene_fn is not None:
        raw_res = scene_fn(prompt=_SCENE_CHECKIN_PROMPT) or {}
        if not raw_res.get("ok"):
            return {
                "person_visible": False,
                "suppress_delivery_if_not_test": True,
                "action_summary": _localized_status_msg(lang_code, "failed"),
            }
        parsed = _parse_scene_json(str(raw_res.get("description") or ""))
        return _format_scene_payload(parsed, lang_code=lang_code, user_label=user_label, viewer_name=raw_res.get("viewer_name"))

    try:
        from hecos.core.vision_core import get_vision_core
        from hecos.core.vision_core.scene import analyze_ephemeral_scene

        vc = get_vision_core()
        vcfg = vc.get_config()
        if not vcfg.enabled or (not is_interactive_test and not vcfg.optical_privacy.shutter_open):
            return {
                "person_visible": False,
                "suppress_delivery_if_not_test": True,
                "action_summary": _localized_status_msg(lang_code, "disabled"),
            }

        if not is_interactive_test and vc._tracker.is_running():
            tstate = vc._tracker.get_state()
            checked_ts = float(tstate.get("checked_ts") or 0.0)
            if (
                tstate.get("status") not in ("shutter_closed", "paused")
                and not tstate.get("present")
                and checked_ts > 0.0
                and (time.time() - checked_ts) < 30.0
            ):
                return {
                    "person_visible": False,
                    "suppress_delivery_if_not_test": True,
                    "action_summary": _localized_status_msg(lang_code, "no_person"),
                }

        frame = vc.capture_frame(explicit_user_action=bool(is_interactive_test))
        if frame is None:
            return {
                "person_visible": False,
                "suppress_delivery_if_not_test": True,
                "action_summary": _localized_status_msg(lang_code, "no_frame"),
            }

        try:
            viewer_name = user_label
            # Fast CPU face gate: do not wake Vision LLM when desk is empty
            if vc._engine.is_ready():
                faces = vc._engine.detect_and_embed(frame.bgr, max_faces=3)
                if not faces:
                    return {
                        "person_visible": False,
                        "suppress_delivery_if_not_test": True,
                        "action_summary": _localized_status_msg(lang_code, "no_person"),
                    }
                try:
                    match = vc.vault.match_embedding(
                        faces[0].embedding,
                        threshold=float(vcfg.face_identity.similarity_threshold),
                        require_face_login=False,
                    )
                    if match.get("matched") and match.get("display_name"):
                        viewer_name = str(match["display_name"])
                except Exception:
                    pass

            scene_res = analyze_ephemeral_scene(frame, vcfg, custom_prompt=_SCENE_CHECKIN_PROMPT)
        finally:
            frame.wipe()

        if not scene_res.get("ok"):
            return {
                "person_visible": False,
                "suppress_delivery_if_not_test": True,
                "action_summary": _localized_status_msg(lang_code, "failed"),
            }

        parsed = _parse_scene_json(str(scene_res.get("description") or ""))
        return _format_scene_payload(parsed, lang_code=lang_code, user_label=user_label, viewer_name=viewer_name)
    except Exception as exc:
        logger.debug(f"[PROACTIVE:SCENE] Optical check-in skipped: {exc}")
        return {
            "person_visible": False,
            "suppress_delivery_if_not_test": True,
            "action_summary": _localized_status_msg(lang_code, "failed"),
        }


def _format_scene_payload(
    parsed: Dict[str, Any],
    *,
    lang_code: str,
    user_label: str,
    viewer_name: Optional[str] = None,
) -> Dict[str, Any]:
    if parsed.get("person_visible") is False:
        return {
            "person_visible": False,
            "suppress_delivery_if_not_test": True,
            "action_summary": _localized_status_msg(lang_code, "no_person"),
        }

    expression = str(parsed.get("expression") or "").strip()
    attire = str(parsed.get("attire") or "").strip()
    environment = str(parsed.get("environment") or "").strip()
    observation = str(parsed.get("observation") or "").strip()

    parts = [p for p in (observation, f"expression={expression}" if expression else "", f"attire={attire}" if attire else "", f"setting={environment}" if environment else "") if p]
    summary = " | ".join(parts) if parts else _localized_status_msg(lang_code, "no_person")
    if not observation and not expression and not attire:
        return {
            "person_visible": False,
            "suppress_delivery_if_not_test": True,
            "action_summary": _localized_status_msg(lang_code, "failed"),
        }

    return {
        "person_visible": True,
        "viewer_name": viewer_name or user_label,
        "expression": expression or "neutral",
        "attire": attire or "casual",
        "environment": environment,
        "scene_observation": observation or summary,
        "action_summary": observation or summary,
    }
