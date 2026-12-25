"""
hecos/core/proactive/events/catalog_audio.py
Built-in proactive event definitions for Shared Audio Perception Core.
"""
from __future__ import annotations

from typing import Any, Dict

EVT_AUDIO_AMBIENT_REACTION = "audio.ambient.reaction"
EVT_AUDIO_AMBIENT_ALERT = "audio.ambient.alert"
EVT_AUDIO_TRANSCRIPT_HEARD = "audio.transcript.heard"

AUDIO_EVENT_CATALOG: Dict[str, Dict[str, Any]] = {
    EVT_AUDIO_TRANSCRIPT_HEARD: {
        "id": EVT_AUDIO_TRANSCRIPT_HEARD,
        "category": "audio",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": False,
        "default_cooldown_sec": 15,
        "default_channels": ["webui_chat"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "payload_fields": ["text", "source_id", "source_label", "acoustic_kind"],
        "label_en": "Spoken Phrase / Keyword Heard (Mic)",
        "label_it": "Frase o Parola Chiave Sentita (Mic)",
        "label_es": "Frase o Palabra Clave Escuchada (Mic)",
        "description": "Emitted once per clean transcribed utterance after echo/dedup filtering. Combine with a Condition Filter (e.g. text contains montagne, mountain) and an Execution Action (e.g. generate_image).",
        "templates": {
            "it": "Parola chiave rilevata: {text}",
            "en": "Keyword detected: {text}",
            "es": "Palabra clave detectada: {text}",
        },
    },
    EVT_AUDIO_AMBIENT_REACTION: {
        "id": EVT_AUDIO_AMBIENT_REACTION,
        "category": "audio",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": True,
        "default_cooldown_sec": 20,
        "default_channels": ["voice_tts", "webui_chat"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "llm_directive": (
            "Respond naturally, empathetically, and concisely (1-2 sentences) to the heard ambient audio cue "
            "(`acoustic_kind`, `transcript`, `reason`) in the user's language without sounding robotic or alarming unnecessarily."
        ),
        "label_en": "Ambient Audio Cue Reaction (Mic)",
        "label_it": "Reazione Audio Ambientale (Microfono)",
        "label_es": "Reacción de Audio Ambiental (Micrófono)",
        "description": "Triggers when the Shared Audio Perception Core detects a meaningful non-command cue (e.g. sigh, distress, frustration) in continuous listening.",
        "templates": {
            "it": "Ehi {user}, ho sentito qualcosa ({reason}). Tutto bene?",
            "en": "Hey {user}, I picked up something ({reason}). Everything alright?",
            "es": "Oye {user}, escuché algo ({reason}). ¿Todo bien?",
        },
    },
    EVT_AUDIO_AMBIENT_ALERT: {
        "id": EVT_AUDIO_AMBIENT_ALERT,
        "category": "audio",
        "severity": "critical",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": True,
        "default_cooldown_sec": 10,
        "default_channels": ["voice_tts", "webui_chat", "webui_toast"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "llm_directive": (
            "An urgent vocal/audio event was detected (`acoustic_kind`, `transcript`, `reason`). "
            "React calmly, directly, and immediately to check on the user or address the situation."
        ),
        "label_en": "Ambient Audio Urgent Alert (Distress / Conflict)",
        "label_it": "Allerta Audio Urgente (Disagio / Conflitto)",
        "label_es": "Alerta de Audio Urgente (Malestar / Conflicto)",
        "description": "High-priority alert when continuous audio detects shouting, conflict, verbal abuse, or distress keywords.",
        "templates": {
            "it": "Attenzione {user}: rilevato audio critico — {transcript}",
            "en": "Alert {user}: urgent audio cue detected — {transcript}",
            "es": "Atención {user}: alerta de audio urgente — {transcript}",
        },
    },
}
