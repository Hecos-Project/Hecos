"""
hecos/core/proactive/events/catalog_vision.py
Built-in proactive event definitions for Vision & Identity domain.
"""
from __future__ import annotations

from typing import Any, Dict

EVT_VISION_RECOGNIZED = "vision.identity.recognized"
EVT_VISION_CHANGED = "vision.identity.changed"
EVT_VISION_UNKNOWN = "vision.identity.unknown_person"
EVT_VISION_LEFT = "vision.presence.left"
EVT_VISION_SCENE_CHECKIN = "vision.scene.user_checkin"
EVT_VISION_LIVE_COMMENTARY = "vision.live.commentary"
EVT_VISION_LIVE_INTERACTION = "vision.live.interaction"
EVT_VISION_LIVE_ALERT = "vision.live.alert"
EVT_VISION_EPISODE_STARTED = "vision.episode.started"
EVT_VISION_EPISODE_ENDED = "vision.episode.ended"
EVT_VISION_OBJECT_DETECTED = "vision.object.detected"
EVT_VISION_POSE_DETECTED = "vision.pose.detected"
EVT_VISION_MOTION_DETECTED = "vision.motion.detected"
EVT_VISION_TRIPWIRE_CROSSED = "vision.tripwire.crossed"
EVT_VISION_CAMERA_OCCLUDED = "vision.camera.occluded"

VISION_EVENT_CATALOG: Dict[str, Dict[str, Any]] = {
    EVT_VISION_POSE_DETECTED: {
        "id": EVT_VISION_POSE_DETECTED,
        "category": "vision",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": False,
        "default_cooldown_sec": 10,
        "default_channels": ["webui_toast", "presenter_feed"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "payload_fields": ["camera_id", "posture", "score", "count", "summary"],
        "label_en": "Human Pose / Posture Detected (YOLOv8n-Pose ONNX)",
        "label_it": "Postura / Scheletro Rilevato (YOLOv8n-Pose ONNX)",
        "label_es": "Postura Detectada (YOLOv8n-Pose ONNX)",
        "description": "Emitted by the local CPU YOLOv8n-Pose 17-keypoint detector (upright, hand_raised, both_hands_up, lying_or_fall).",
        "templates": {
            "it": "Postura rilevata su {camera_id}: {posture} ({count} persona/e).",
            "en": "Pose detected on {camera_id}: {posture} ({count} person(s)).",
            "es": "Postura detectada en {camera_id}: {posture} ({count} persona(s)).",
        },
    },
    EVT_VISION_CAMERA_OCCLUDED: {
        "id": EVT_VISION_CAMERA_OCCLUDED,
        "category": "vision",
        "severity": "warning",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": False,
        "default_cooldown_sec": 30,
        "default_channels": ["os_tray", "webui_chat", "webui_toast"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "payload_fields": ["camera_id", "reason", "mean_luma", "std_luma", "held_sec"],
        "label_en": "Camera Lens Covered / Occluded",
        "label_it": "Obiettivo Camera Oscurato / Coperto",
        "label_es": "Lente de Cámara Cubierta / Oscurecida",
        "description": "Zero-VRAM tamper detector emitted when camera brightness or contrast collapses (e.g. cloth, hand, or tape over lens) longer than the configured hold duration.",
        "templates": {
            "it": "Allerta manomissione: camera {camera_id} oscurata o coperta ({reason}, luma={mean_luma}, std={std_luma}).",
            "en": "Tamper alert: camera {camera_id} appears covered or blocked ({reason}, luma={mean_luma}, std={std_luma}).",
            "es": "Alerta de manipulación: cámara {camera_id} cubierta o bloqueada ({reason}, luma={mean_luma}, std={std_luma}).",
        },
    },
    EVT_VISION_MOTION_DETECTED: {
        "id": EVT_VISION_MOTION_DETECTED,
        "category": "vision",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": False,
        "default_cooldown_sec": 15,
        "default_channels": ["webui_toast", "os_tray"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "payload_fields": ["camera_id", "motion_score", "region_count", "max_area_pct", "summary"],
        "label_en": "Motion Detected by Camera (Classic CPU)",
        "label_it": "Movimento Rilevato in Camera (CPU Classico)",
        "label_es": "Movimiento Detectado en Cámara (CPU Clásico)",
        "description": "Emitted by the zero-VRAM OpenCV frame-diff motion detector whenever any unmasked movement occurs (hands, doors, objects, shadows).",
        "templates": {
            "it": "Movimento rilevato su {camera_id} (intensità {motion_score}, aree: {region_count}).",
            "en": "Motion detected on {camera_id} (score {motion_score}, regions: {region_count}).",
            "es": "Movimiento detectado en {camera_id} (nivel {motion_score}, áreas: {region_count}).",
        },
    },
    EVT_VISION_TRIPWIRE_CROSSED: {
        "id": EVT_VISION_TRIPWIRE_CROSSED,
        "category": "vision",
        "severity": "warning",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": False,
        "default_cooldown_sec": 10,
        "default_channels": ["webui_toast", "os_tray", "webui_chat"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "payload_fields": ["tripwire_id", "tripwire_label", "camera_id", "target", "kind", "direction"],
        "label_en": "Laser Tripwire Crossed",
        "label_it": "Laser Tripwire Attraversato",
        "label_es": "Laser Tripwire Cruzado",
        "description": "Emitted when motion, a YOLO object, or a face crosses a persisted Webcam Feed Pro virtual Laser Tripwire (works 24/7 even with browser closed).",
        "templates": {
            "it": "Tripwire '{tripwire_label}' attraversato su {camera_id} da {target} ({kind}, {direction}).",
            "en": "Tripwire '{tripwire_label}' crossed on {camera_id} by {target} ({kind}, {direction}).",
            "es": "Tripwire '{tripwire_label}' cruzado en {camera_id} por {target} ({kind}, {direction}).",
        },
    },
    EVT_VISION_OBJECT_DETECTED: {
        "id": EVT_VISION_OBJECT_DETECTED,
        "category": "vision",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": False,
        "default_cooldown_sec": 30,
        "default_channels": ["webui_toast", "webui_chat"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "payload_fields": ["camera_id", "label", "confidence", "count", "summary"],
        "label_en": "Object Detected by Camera (YOLO)",
        "label_it": "Oggetto Rilevato in Camera (YOLO)",
        "label_es": "Objeto Detectado en Cámara (YOLO)",
        "description": "Emitted by local YOLOv8n whenever a tracked object class appears (e.g. cat, dog, cup, phone). Combine with a Condition Filter (e.g. label contains cat).",
        "templates": {
            "it": "Rilevato {label} sulla camera {camera_id} (confidenza {confidence}).",
            "en": "Detected {label} on camera {camera_id} (confidence {confidence}).",
            "es": "Detectado {label} en la cámara {camera_id} (confianza {confidence}).",
        },
    },
    EVT_VISION_RECOGNIZED: {
        "id": EVT_VISION_RECOGNIZED,
        "category": "vision",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "Known Person Recognized (Camera)",
        "label_it": "Persona Riconosciuta alla Camera",
        "label_es": "Persona Conocida Reconocida (Cámara)",
        "description": "Triggers when Vision Core recognizes a registered face sitting in front of the camera.",
        "templates": {
            "it": "Ciao {viewer_name}, ti ho riconosciuto davanti al terminale.",
            "en": "Hello {viewer_name}, welcome back! I recognized you at the desk.",
            "es": "Hola {viewer_name}, te he reconocido frente a la pantalla.",
        },
    },
    EVT_VISION_CHANGED: {
        "id": EVT_VISION_CHANGED,
        "category": "vision",
        "severity": "important",
        "offline_safe": True,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "Active Viewer Changed (Camera)",
        "label_it": "Cambio Persona alla Camera",
        "label_es": "Cambio de Persona en Cámara",
        "description": "Alerts when a different person sits in front of the screen.",
        "templates": {
            "it": "Attenzione {user}: è cambiata la persona davanti alla camera ({viewer_name}).",
            "en": "Notice {user}: active viewer at the camera changed ({viewer_name}).",
            "es": "Atención {user}: ha cambiado la persona frente a la cámara ({viewer_name}).",
        },
    },
    EVT_VISION_UNKNOWN: {
        "id": EVT_VISION_UNKNOWN,
        "category": "vision",
        "severity": "important",
        "offline_safe": True,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "Unknown Person at Camera",
        "label_it": "Persona Sconosciuta alla Camera",
        "label_es": "Persona Desconocida en Cámara",
        "description": "Security notice when an unrecognized face appears on the configured camera.",
        "templates": {
            "it": "Avviso {user}: rilevata una persona sconosciuta davanti alla telecamera.",
            "en": "Security notice {user}: an unrecognized person was spotted on the camera.",
            "es": "Aviso {user}: se detectó una persona desconocida frente a la cámara.",
        },
    },
    EVT_VISION_LEFT: {
        "id": EVT_VISION_LEFT,
        "category": "vision",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "Viewer Left Desk (Camera)",
        "label_it": "Utente Allontanato dalla Camera",
        "label_es": "Usuario Salió de Cámara",
        "description": "Notes when nobody is detected in front of the camera after the absence timeout.",
        "templates": {
            "it": "Sembra che {viewer_name} si sia allontanato dalla postazione.",
            "en": "Looks like {viewer_name} stepped away from the desk.",
            "es": "Parece que {viewer_name} se ha alejado del escritorio.",
        },
    },
    EVT_VISION_SCENE_CHECKIN: {
        "id": EVT_VISION_SCENE_CHECKIN,
        "category": "vision",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": False,
        "default_cooldown_sec": 5400,
        "default_channels": ["voice_tts", "webui_chat"],
        "trigger_type": "interval",
        "trigger_config": {"every_minutes": 90, "active_start": "08:30", "active_end": "22:30"},
        "context_action": "none",
        "action_params": {},
        "execution_action": "run_module_tool",
        "execution_mode": "before_context",
        "suppress_if_empty": True,
        "execution_params": {"module": "WEBCAM", "method": "scene_checkin", "args": {}},
        "llm_directive": (
            "React warmly and naturally in 1-2 short sentences to the verified visual check-in facts "
            "(expression, mood, or attire/style from `scene_observation`, `expression`, `attire`). "
            "Compliment style or gently ask how they are doing if they look tired/serious. "
            "NEVER invent visual details beyond the observed facts."
        ),
        "label_en": "Optical Look & Expression Check-In (Camera)",
        "label_it": "Commento Estetica & Espressione (Webcam)",
        "label_es": "Comentario de Estilo y Expresión (Cámara)",
        "description": (
            "Opt-in RAM-only periodic webcam check-in: uses local Vision AI when a face is present "
            "to warmly comment on outfit, mood, or expression (stays silent when away or shutter closed)."
        ),
        "templates": {
            "it": "Ehi {viewer_name}, {action_summary}",
            "en": "Hey {viewer_name}, {action_summary}",
            "es": "Hola {viewer_name}, {action_summary}",
        },
    },
    EVT_VISION_LIVE_COMMENTARY: {
        "id": EVT_VISION_LIVE_COMMENTARY,
        "category": "vision",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": True,
        "default_cooldown_sec": 15,
        "default_channels": ["voice_tts", "webui_chat"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "llm_directive": (
            "You are seeing this happen right now on live camera. React naturally in 1-2 short spontaneous sentences "
            "like an attentive friend in the room, using ONLY verified details from `scene_summary`, `notable_change`, "
            "`category`, `subject`, `action`, `suggested_reaction`, and `camera_name`. "
            "Examples: if `category` is `eating` or `suggested_reaction` is `bon_appetit`, wish them a warm meal ('Buon appetito!'); "
            "if `category` is `pet`, react warmly/playfully to the cat/animal; if `drinking`, make a light natural remark. "
            "NEVER invent details not present in the facts and never sound like a surveillance log."
        ),
        "label_en": "Live Vision Spontaneous Commentary (Cameras)",
        "label_it": "Commento Spontaneo Live Vision (Camere)",
        "label_es": "Comentario Espontáneo Live Vision (Cámaras)",
        "description": (
            "Fires in real time when Continuous Live Vision is toggled ON and spots a meaningful new action, meal, pet, "
            "visitor, or scene change across watched cameras."
        ),
        "templates": {
            "it": "Ehi {viewer_name}, vedo dalla camera ({camera_name}): {scene_summary}",
            "en": "Hey {viewer_name}, I spotted on {camera_name}: {scene_summary}",
            "es": "Hola {viewer_name}, veo en la cámara ({camera_name}): {scene_summary}",
        },
    },
    EVT_VISION_LIVE_INTERACTION: {
        "id": EVT_VISION_LIVE_INTERACTION,
        "category": "vision",
        "severity": "important",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": True,
        "default_cooldown_sec": 12,
        "default_channels": ["voice_tts", "webui_chat"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "llm_directive": (
            "The user is directly interacting with you on camera right now (showing an object or making a gesture like waving/thumbs up). "
            "Respond promptly, warmly, and naturally in 1-2 sentences to the verified `subject`, `action`, and `scene_summary`."
        ),
        "label_en": "Live Vision Object / Gesture Reaction",
        "label_it": "Reazione Live a Oggetti & Gesti (Camere)",
        "label_es": "Reacción Live a Objetos y Gestos (Cámaras)",
        "description": (
            "Quick response when Continuous Live Vision detects someone waving, gesturing, or holding an object up to the camera."
        ),
        "templates": {
            "it": "Ehi {viewer_name}, ho notato che stai mostrando qualcosa ({scene_summary}).",
            "en": "Hey {viewer_name}, I see what you're showing ({scene_summary}).",
            "es": "Hola {viewer_name}, veo lo que muestras ({scene_summary}).",
        },
    },
    EVT_VISION_LIVE_ALERT: {
        "id": EVT_VISION_LIVE_ALERT,
        "category": "vision",
        "severity": "critical",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": True,
        "default_cooldown_sec": 20,
        "default_channels": ["voice_tts", "webui_toast", "webui_chat"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "llm_directive": (
            "Important or urgent visual event detected on camera (`camera_name`). "
            "Alert the user clearly, concisely, and calmly based strictly on `scene_summary` and `notable_change`."
        ),
        "label_en": "Live Vision Important / Safety Alert",
        "label_it": "Allerta Visiva Live (Camere)",
        "label_es": "Alerta Visual Live (Cámaras)",
        "description": (
            "Urgent alert triggered by Continuous Live Vision when a watched camera detects a safety or critical scene change."
        ),
        "templates": {
            "it": "Attenzione {user}: rilevato evento visivo su {camera_name} — {scene_summary}",
            "en": "Attention {user}: visual alert on {camera_name} — {scene_summary}",
            "es": "Atención {user}: alerta visual en {camera_name} — {scene_summary}",
        },
    },
    EVT_VISION_EPISODE_STARTED: {
        "id": EVT_VISION_EPISODE_STARTED,
        "category": "vision",
        "severity": "info",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": False,
        "default_cooldown_sec": 15,
        "default_channels": ["webui_toast"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "Scene Episode Watch Started",
        "label_it": "Monitoraggio Episodio Scena Avviato",
        "label_es": "Seguimiento de Episodio Iniciado",
        "description": "Emitted when Watch / Episode Mode begins tracking a multi-frame scene sequence.",
        "templates": {
            "it": "Osservazione episodio avviata ({topic}).",
            "en": "Episode Watch Mode started ({topic}).",
            "es": "Seguimiento de episodio iniciado ({topic}).",
        },
    },
    EVT_VISION_EPISODE_ENDED: {
        "id": EVT_VISION_EPISODE_ENDED,
        "category": "vision",
        "severity": "important",
        "offline_safe": True,
        "is_builtin": True,
        "default_enabled": True,
        "default_cooldown_sec": 5,
        "default_channels": ["voice_tts", "webui_chat", "webui_toast"],
        "trigger_type": "bus_event",
        "trigger_config": {},
        "context_action": "none",
        "action_params": {},
        "label_en": "Scene Episode Summary Completed",
        "label_it": "Resoconto Finale Episodio Scena",
        "label_es": "Resumen Final de Episodio",
        "description": "Delivers the full timeline summary when an Episode / Watch Mode session completes.",
        "templates": {
            "it": "Episodio concluso ({duration_str}): {scene_summary}",
            "en": "Episode completed ({duration_str}): {scene_summary}",
            "es": "Episodio finalizado ({duration_str}): {scene_summary}",
        },
    },
}
