"""
hecos/core/audio/perception/voice_aliases.py
Instant zero-LLM Voice Aliases (direct reply or slash command on spoken trigger phrases).
Works even when Ollama/AI backends are offline, across PC mic and remote Web/Webhook satellites.
"""
from __future__ import annotations

import os
import re
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

from hecos.core.logging import logger

_SOUNDS_DIR = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "assets", "sounds")
)
_PUNCT_RE = re.compile(r"[^\w\sà-öø-ÿ]+", re.UNICODE)
_WS_RE = re.compile(r"\s+")
_VALID_ACTION_TYPES = ("reply", "command")
_ALLOWED_CHIME_EXTS = (".wav",)
_MAX_ALIASES = 64

# Mirrors Proactive Companion's canonical output channels (core/proactive/outbox.py)
VALID_ALIAS_CHANNELS = ("voice_tts", "webui_toast", "webui_chat", "presenter_feed", "os_tray")
DEFAULT_ALIAS_CHANNELS = ("voice_tts", "webui_toast")

_PREFERRED_SOUNDS = (
    "bleep-confirmation-2520.wav",
    "high-tech-bleep-2521.wav",
    "interface-hint-notification-911.wav",
    "interface-option-select-2573.wav",
    "item-chirp-3212.wav",
    "on-or-off-light-switch-tap-2585.wav",
)

_DEFAULT_REPLIES_BY_LANG = {
    "en": ("Operational.", "Ready and listening."),
    "it": ("Operativo.", "Eccomi, pronto e in ascolto."),
    "es": ("Operativo.", "Listo y escuchando."),
    "fr": ("Opérationnel.", "Prêt et à l'écoute."),
    "de": ("Einsatzbereit.", "Bereit und höre zu."),
}

_DEFAULT_TRIGGERS_BY_LANG = {
    "en": ("hecos check, haicos check, hecos status", "hecos respond, haicos respond, hecos ready"),
    "it": ("hecos check, haicos check, hecos operativo, haicos operativo", "hecos rispondi, haicos rispondi, hecos pronto, haicos pronto"),
    "es": ("hecos check, haicos check, hecos operativo", "hecos responde, haicos responde, hecos listo"),
    "fr": ("hecos check, haicos check, hecos statut", "hecos reponds, haicos reponds, hecos pret"),
    "de": ("hecos check, haicos check, hecos status", "hecos antworte, haicos antworte, hecos bereit"),
}


def list_available_alias_sounds() -> List[str]:
    """Return short local WAV chimes safely inside `assets/sounds` (for zero-dep Windows playback)."""
    if not os.path.isdir(_SOUNDS_DIR):
        return []
    found: List[str] = []
    for name in _PREFERRED_SOUNDS:
        full = os.path.join(_SOUNDS_DIR, name)
        if os.path.isfile(full):
            found.append(name)
    try:
        for entry in sorted(os.listdir(_SOUNDS_DIR)):
            if entry in found or not entry.lower().endswith(_ALLOWED_CHIME_EXTS):
                continue
            full = os.path.join(_SOUNDS_DIR, entry)
            if os.path.isfile(full) and os.path.getsize(full) <= 1_500_000:
                found.append(entry)
            if len(found) >= 16:
                break
    except OSError:
        pass
    return found


def default_voice_aliases(langs: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Build multilingual default instant aliases (editable & deletable by the user)."""
    active_langs = list(langs or [])
    if not active_langs:
        try:
            from hecos.core.audio.perception.decision_gate import resolve_active_audio_langs
            active_langs = resolve_active_audio_langs()
        except Exception:
            active_langs = ["en"]

    primary = "en"
    for candidate in active_langs:
        if candidate != "en" and candidate in _DEFAULT_REPLIES_BY_LANG:
            primary = candidate
            break

    r1, r2 = _DEFAULT_REPLIES_BY_LANG.get(primary, _DEFAULT_REPLIES_BY_LANG["en"])
    t1, t2 = _DEFAULT_TRIGGERS_BY_LANG.get(primary, _DEFAULT_TRIGGERS_BY_LANG["en"])
    avail = list_available_alias_sounds()
    s1 = "bleep-confirmation-2520.wav" if "bleep-confirmation-2520.wav" in avail else (avail[0] if avail else "")
    s2 = "high-tech-bleep-2521.wav" if "high-tech-bleep-2521.wav" in avail else (avail[0] if avail else "")

    return [
        {
            "id": "preset_operational",
            "enabled": True,
            "triggers": t1,
            "action_type": "reply",
            "value": r1,
            "channels": list(DEFAULT_ALIAS_CHANNELS),
            "speak": True,
            "show_chat": False,
            "sound": s1,
        },
        {
            "id": "preset_ready",
            "enabled": True,
            "triggers": t2,
            "action_type": "reply",
            "value": r2,
            "channels": list(DEFAULT_ALIAS_CHANNELS),
            "speak": True,
            "show_chat": False,
            "sound": s2,
        },
    ]


def sanitize_alias_entry(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Normalize and validate one alias dict from config or API payload."""
    if not isinstance(raw, dict):
        return None
    triggers = str(raw.get("triggers") or "").strip()[:300]
    value = str(raw.get("value") or "").strip()[:300]
    action_type = str(raw.get("action_type") or "reply").strip().lower()
    if action_type not in _VALID_ACTION_TYPES:
        action_type = "reply"
    aid = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(raw.get("id") or "").strip())[:48]
    if not aid:
        aid = f"alias_{uuid.uuid4().hex[:8]}"
    sound = os.path.basename(str(raw.get("sound") or "").strip())
    if sound and not sound.lower().endswith(_ALLOWED_CHIME_EXTS):
        sound = ""
    if sound and not os.path.isfile(os.path.join(_SOUNDS_DIR, sound)):
        sound = ""
    raw_channels = raw.get("channels")
    if isinstance(raw_channels, list):
        channels = [str(c).strip() for c in raw_channels if str(c).strip() in VALID_ALIAS_CHANNELS]
    else:
        # Migrate legacy speak/show_chat booleans -> canonical Proactive channels
        channels = []
        if raw.get("speak", True):
            channels.append("voice_tts")
        channels.append("webui_toast")
        if raw.get("show_chat", False):
            channels.append("webui_chat")
    # Preserve unique order
    dedup_channels: List[str] = []
    for ch in channels:
        if ch not in dedup_channels:
            dedup_channels.append(ch)
    return {
        "id": aid,
        "enabled": bool(raw.get("enabled", True)),
        "triggers": triggers,
        "action_type": action_type,
        "value": value,
        "channels": dedup_channels,
        "speak": "voice_tts" in dedup_channels,
        "show_chat": "webui_chat" in dedup_channels,
        "sound": sound,
    }


def sanitize_alias_list(raw_list: Any) -> List[Dict[str, Any]]:
    if not isinstance(raw_list, list):
        return []
    out: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    for item in raw_list[:_MAX_ALIASES]:
        clean = sanitize_alias_entry(item)
        if clean is None:
            continue
        if clean["id"] in seen_ids:
            clean["id"] = f"{clean['id'][:38]}_{uuid.uuid4().hex[:6]}"
        seen_ids.add(clean["id"])
        out.append(clean)
    return out


def resolve_effective_voice_aliases(cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Return the active alias list.
    - When `voice_aliases` is absent/None in config, return dynamic multilingual defaults.
    - When `voice_aliases` is an explicit list (even `[]`), honor the user's customization.
    """
    raw = cfg.get("voice_aliases")
    if isinstance(raw, list):
        return sanitize_alias_list(raw)
    return default_voice_aliases()


def _normalize_phrase(text: str) -> str:
    low = str(text or "").strip().lower()
    low = _PUNCT_RE.sub(" ", low)
    return _WS_RE.sub(" ", low).strip()


def match_voice_alias(transcript: str, cfg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Match `transcript` against enabled voice aliases (longest trigger phrase wins).
    Returns matched alias dict augmented with `matched_trigger`, or None.
    """
    if not cfg.get("voice_aliases_enabled", True):
        return None
    norm_text = _normalize_phrase(transcript)
    if not norm_text:
        return None

    best_alias: Optional[Dict[str, Any]] = None
    best_trigger = ""

    for alias in resolve_effective_voice_aliases(cfg):
        if not alias.get("enabled", True):
            continue
        if not alias.get("value") or not alias.get("triggers"):
            continue
        for raw_trig in str(alias["triggers"]).split(","):
            norm_trig = _normalize_phrase(raw_trig)
            if not norm_trig:
                continue
            matched = (
                norm_text == norm_trig
                or re.search(rf"(?:^|\s){re.escape(norm_trig)}(?:\s|$)", norm_text) is not None
            )
            if matched and len(norm_trig) > len(best_trigger):
                best_trigger = norm_trig
                best_alias = {**alias, "matched_trigger": norm_trig}

    return best_alias


def _play_chime_async(sound_name: str) -> None:
    """Play a short local WAV chime safely without blocking STT/UI."""
    clean_name = os.path.basename(str(sound_name or "").strip())
    if not clean_name or not clean_name.lower().endswith(_ALLOWED_CHIME_EXTS):
        return
    full_path = os.path.normpath(os.path.join(_SOUNDS_DIR, clean_name))
    if not full_path.startswith(_SOUNDS_DIR) or not os.path.isfile(full_path):
        return

    def _run() -> None:
        try:
            import winsound  # Windows stdlib, zero dependencies
            winsound.PlaySound(full_path, winsound.SND_FILENAME | winsound.SND_ASYNC)
        except Exception as exc:
            logger.debug(f"[AUDIO:ALIAS] Chime playback skipped: {exc}")

    threading.Thread(target=_run, daemon=True, name="hecos-alias-chime").start()


def _is_voice_tts_enabled() -> bool:
    try:
        from hecos.core.audio.device_manager import get_audio_config
        return bool((get_audio_config() or {}).get("voice_status", True))
    except Exception:
        return True


def _speak_reply_async(reply_text: str) -> None:
    """Speak instant reply via active TTS engine in a background thread (records in Echo Guard)."""
    text = str(reply_text or "").strip()
    if not text or not _is_voice_tts_enabled():
        return

    def _run() -> None:
        try:
            from hecos.core.audio import voice
            voice.speak(text)
        except Exception as exc:
            logger.warning(f"[AUDIO:ALIAS] Instant TTS reply error: {exc}")

    threading.Thread(target=_run, daemon=True, name="hecos-alias-tts").start()


def execute_voice_alias(
    alias: Dict[str, Any],
    *,
    transcript: str = "",
    source_id: str = "local:default",
    source_label: str = "",
    voice_preset: str = "active",
) -> Dict[str, Any]:
    """
    Execute a matched alias immediately:
      - `reply`: plays optional chime, emits chat bubble + toast, speaks reply via TTS (zero LLM!)
      - `command`: plays optional chime + toast; caller forwards `value` as direct command
    """
    action_type = str(alias.get("action_type") or "reply").lower()
    value = str(alias.get("value") or "").strip()
    trig = str(alias.get("matched_trigger") or alias.get("triggers") or "").strip()
    chime = str(alias.get("sound") or "").strip()

    if chime:
        _play_chime_async(chime)

    try:
        from hecos.modules.web_ui.server import get_state_manager
        sm = get_state_manager()
    except Exception:
        sm = None

    raw_ch = alias.get("channels")
    if isinstance(raw_ch, list):
        channels = [str(c).strip() for c in raw_ch if str(c).strip() in VALID_ALIAS_CHANNELS]
    else:
        channels = list(DEFAULT_ALIAS_CHANNELS)

    src_hint = f" · {source_label}" if source_label else ""
    delivered_channels: List[str] = []

    if action_type == "reply":
        # 1. Toast banner (webui_toast)
        if "webui_toast" in channels and sm is not None:
            try:
                sm.add_event("stt_notice", {
                    "message": f"▸ Alias '{trig}'{src_hint} → {value}",
                    "offline": False,
                })
                delivered_channels.append("webui_toast")
            except Exception as exc:
                logger.debug(f"[AUDIO:ALIAS] Toast emit skipped: {exc}")

        # 2. Chat bubble (webui_chat)
        if "webui_chat" in channels and sm is not None:
            try:
                persona = "Hecos Direct"
                try:
                    from hecos.core.vision_core.scene.live_persona_context import resolve_live_persona_context
                    pn = str((resolve_live_persona_context() or {}).get("persona_name") or "").strip()
                    if pn:
                        persona = pn
                except Exception:
                    pass
                sm.add_event("chat_background_append", {
                    "role": "assistant",
                    "message": f"▸ {value}",
                    "persona_name": persona,
                })
                delivered_channels.append("webui_chat")
            except Exception as exc:
                logger.debug(f"[AUDIO:ALIAS] Chat emit skipped: {exc}")

        # 3. Presenter feed (presenter_feed) — reuses Proactive's exact Presenter helper
        if "presenter_feed" in channels:
            try:
                from hecos.modules.web_ui.extensions.presenter.feed import add_feed_entry
                from hecos.core.vision_core.config.store import is_incognito
                add_feed_entry(
                    "audio.voice_alias",
                    f"▸ {trig}{src_hint} → {value}",
                    session_id="global",
                    persist=not is_incognito(),
                )
                delivered_channels.append("presenter_feed")
            except Exception as exc:
                logger.debug(f"[AUDIO:ALIAS] Presenter feed skipped: {exc}")

        # 4. OS Tray (os_tray) — reuses Proactive Outbox tray listeners
        if "os_tray" in channels:
            try:
                from hecos.core.proactive.engine import get_proactive_engine
                outbox = getattr(get_proactive_engine(), "_outbox", None)
                tray_cbs = []
                if outbox is not None:
                    with outbox._lock:
                        tray_cbs = list(outbox._tray_listeners)
                tray_payload = {
                    "event_type": "audio.voice_alias",
                    "source": "AUDIO_ALIAS",
                    "severity": "info",
                    "text": f"▸ {trig}{src_hint} → {value}",
                    "channels": channels,
                    "ts": time.time(),
                }
                for cb in tray_cbs:
                    try:
                        cb(tray_payload)
                    except Exception:
                        pass
                if tray_cbs:
                    delivered_channels.append("os_tray")
            except Exception as exc:
                logger.debug(f"[AUDIO:ALIAS] OS Tray emit skipped: {exc}")

        # 5. Voice TTS (voice_tts) — routed to satellite, PC server, or both per device policy!
        audio_route = {}
        if "voice_tts" in channels:
            try:
                from hecos.core.audio.sources.output_router import route_spoken_reply
                audio_route = route_spoken_reply(
                    value,
                    target_source_id=source_id,
                    source_label=source_label,
                    chime_name=chime,
                    origin="alias",
                    voice_preset=voice_preset,
                )
            except Exception as exc:
                logger.warning(f"[AUDIO:ALIAS] output_router fallback: {exc}")
                _speak_reply_async(value)
                audio_route = {"played_on": ["server"]}
            if audio_route.get("played_on"):
                delivered_channels.append("voice_tts")
        elif chime:
            # Even if TTS channel is OFF, play confirmation chime via router if configured
            try:
                from hecos.core.audio.sources.output_router import route_spoken_reply
                audio_route = route_spoken_reply(
                    "",
                    target_source_id=source_id,
                    source_label=source_label,
                    chime_name=chime,
                    origin="alias_chime",
                    voice_preset=voice_preset,
                )
            except Exception:
                _play_chime_async(chime)

        return {
            "ok": True,
            "action_type": "reply",
            "reply": value,
            "command": "",
            "channels": channels,
            "delivered_channels": delivered_channels,
            "audio_output": audio_route.get("audio_output", ""),
            "audio_url": audio_route.get("audio_url", ""),
            "chime_url": audio_route.get("chime_url", ""),
            "clip_id": audio_route.get("clip_id", ""),
            "played_on": audio_route.get("played_on", []),
            "alias_id": str(alias.get("id") or ""),
            "matched_trigger": trig,
            "ts": time.time(),
        }

    # Direct command mode — honor toast/presenter feedback channels + return command
    if "webui_toast" in channels and sm is not None:
        try:
            sm.add_event("stt_notice", {
                "message": f"▸ Voice command alias '{trig}'{src_hint} → {value}",
                "offline": False,
            })
            delivered_channels.append("webui_toast")
        except Exception:
            pass
    if "presenter_feed" in channels:
        try:
            from hecos.modules.web_ui.extensions.presenter.feed import add_feed_entry
            from hecos.core.vision_core.config.store import is_incognito
            add_feed_entry(
                "audio.voice_alias",
                f"▸ {trig}{src_hint} → {value}",
                session_id="global",
                persist=not is_incognito(),
            )
            delivered_channels.append("presenter_feed")
        except Exception:
            pass

    return {
        "ok": True,
        "action_type": "command",
        "reply": "",
        "command": value,
        "channels": channels,
        "delivered_channels": delivered_channels,
        "alias_id": str(alias.get("id") or ""),
        "matched_trigger": trig,
        "ts": time.time(),
    }
