"""
hecos/core/proactive/events/catalog_audio.py
Built-in proactive event definitions for Shared Audio Perception Core.
"""
from __future__ import annotations

from typing import Any, Dict

EVT_AUDIO_AMBIENT_REACTION = "audio.ambient.reaction"
EVT_AUDIO_AMBIENT_ALERT = "audio.ambient.alert"
EVT_AUDIO_TRANSCRIPT_HEARD = "audio.transcript.heard"
EVT_AUDIO_SOUND_DETECTED = "audio.sound.detected"
EVT_AUDIO_SOUND_CLASSIFIED = "audio.sound.classified"
EVT_AUDIO_REC_STARTED = "audio.recording.started"
EVT_AUDIO_REC_STOPPED = "audio.recording.stopped"

AUDIO_EVENT_CATALOG: Dict[str, Dict[str, Any]] = {
    EVT_AUDIO_SOUND_CLASSIFIED: {
        "id": EVT_AUDIO_SOUND_CLASSIFIED,
        "category": "audio",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": False,
        "default_cooldown_sec": 6,
        "default_channels": ["webui_toast", "presenter_feed"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "payload_fields": ["source_id", "source_label", "label", "score", "category_hint", "top_sounds", "inference_ms"],
        "label_en": "Environmental Sound Classified (YAMNet ONNX)",
        "label_it": "Suono Ambientale Classificato (YAMNet ONNX)",
        "label_es": "Sonido Ambiental Clasificado (YAMNet ONNX)",
        "description": "Emitted by the local CPU YAMNet AudioSet classifier (521 classes: Dog/Bark, Siren, Glass, Doorbell, Applause, Cough, etc.).",
        "templates": {
            "it": "Suono rilevato: {label} ({score}) su {source_label}.",
            "en": "Sound detected: {label} ({score}) on {source_label}.",
            "es": "Sonido detectado: {label} ({score}) en {source_label}.",
        },
    },
    EVT_AUDIO_SOUND_DETECTED: {
        "id": EVT_AUDIO_SOUND_DETECTED,
        "category": "audio",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": False,
        "default_cooldown_sec": 10,
        "default_channels": ["webui_toast", "os_tray"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "payload_fields": ["source_id", "source_label", "acoustic_kind", "rms", "threshold", "duration_sec", "vad_prob"],
        "label_en": "Raw Sound Detected Above Threshold (Mic)",
        "label_it": "Suono Rilevato Sopra Soglia (Mic)",
        "label_es": "Sonido Detectado Sobre Umbral (Mic)",
        "description": "Zero-VRAM pre-STT trigger emitted whenever an allowed acoustic kind (loud_impulse, soft_sigh, speech) exceeds the user-configured RMS threshold and cooldown.",
        "templates": {
            "it": "Suono rilevato ({acoustic_kind}, RMS {rms} ≥ {threshold}) su {source_label}.",
            "en": "Sound detected ({acoustic_kind}, RMS {rms} >= {threshold}) on {source_label}.",
            "es": "Sonido detectado ({acoustic_kind}, RMS {rms} >= {threshold}) en {source_label}.",
        },
    },
    EVT_AUDIO_REC_STARTED: {
        "id": EVT_AUDIO_REC_STARTED,
        "category": "audio",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": False,
        "default_cooldown_sec": 5,
        "default_channels": ["webui_toast"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "payload_fields": ["path", "filename", "label", "trigger", "duration_sec"],
        "label_en": "Audio Clip Recording Started",
        "label_it": "Registrazione Audio Avviata",
        "label_es": "Grabación de Audio Iniciada",
        "description": "Emitted when standalone audio clip recording (`AUDIO__record_clip`) starts.",
        "templates": {
            "it": "Registrazione audio avviata: {filename} ({duration_sec}s).",
            "en": "Audio recording started: {filename} ({duration_sec}s).",
            "es": "Grabación de audio iniciada: {filename} ({duration_sec}s).",
        },
    },
    EVT_AUDIO_REC_STOPPED: {
        "id": EVT_AUDIO_REC_STOPPED,
        "category": "audio",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": False,
        "default_cooldown_sec": 5,
        "default_channels": ["webui_toast", "webui_chat"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "payload_fields": ["path", "filename", "label", "trigger", "duration_sec", "size_bytes", "error"],
        "label_en": "Audio Clip Recording Stopped",
        "label_it": "Registrazione Audio Completata",
        "label_es": "Grabación de Audio Finalizada",
        "description": "Emitted when standalone audio clip recording finishes saving a WAV file.",
        "templates": {
            "it": "Registrazione audio salvata: {filename} ({duration_sec}s).",
            "en": "Audio recording saved: {filename} ({duration_sec}s).",
            "es": "Grabación de audio guardada: {filename} ({duration_sec}s).",
        },
    },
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
        "label_en": "Spoken Phrase Transcribed (Mic)",
        "label_it": "Frase Trascritta (Mic)",
        "label_es": "Frase Transcrita (Mic)",
        "description": "Emitted on every clean transcribed utterance after echo/dedup filtering (NOT a keyword match by itself). Add a Condition Filter (e.g. text contains montagne, mountain) to react only to specific words.",
        "templates": {
            "it": "Frase trascritta (Mic): {text}",
            "en": "Transcribed phrase (Mic): {text}",
            "es": "Frase transcrita (Mic): {text}",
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
