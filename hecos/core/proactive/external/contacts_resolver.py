"""
hecos/core/proactive/external/contacts_resolver.py
Address Book contact channel extraction and `CONTACT:<uuid>[:channel]` URI resolution.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from hecos.core.logging import logger


def extract_contact_channels(contact: Dict[str, Any]) -> Dict[str, str]:
    """Return best primary value per reachable channel (`email`, `telegram`, `whatsapp`, `phone`)."""
    fields = contact.get("fields") or []
    found: Dict[str, str] = {}

    def _pick(types: Tuple[str, ...]) -> str:
        cands = [
            f for f in fields
            if str(f.get("field_type") or "").lower() in types and str(f.get("value") or "").strip()
        ]
        if not cands:
            return ""
        prim = next((x for x in cands if x.get("is_primary") == 1), cands[0])
        return str(prim.get("value") or "").strip()

    email = _pick(("email",))
    tg = _pick(("telegram_id", "telegram"))
    wa = _pick(("whatsapp_id", "whatsapp"))
    phone = _pick(("phone", "mobile"))

    if email:
        found["email"] = email
    if tg:
        found["telegram"] = tg
    if wa:
        found["whatsapp"] = wa
    if phone:
        found["phone"] = phone
    return found


def parse_contact_spec(uri: str) -> Tuple[str, str]:
    """Parse `CONTACT:<uuid>[:channel]` -> `(contact_id, channel_hint)`."""
    body = uri.split(":", 1)[1].strip()
    if ":" in body:
        cid, hint = body.rsplit(":", 1)
        if hint.strip().lower() in ("auto", "email", "telegram", "whatsapp", "all"):
            return cid.strip(), hint.strip().lower()
    return body, "auto"


def resolve_contact_uri(contact_id: str, channel_hint: str = "auto") -> List[str]:
    """
    Resolve `CONTACT:<uuid>` (with optional `:email` | `:telegram` | `:whatsapp` | `:all`)
    into concrete `MAIL:` / `MESSENGER:` URIs.
    """
    uris: List[str] = []
    hint = str(channel_hint or "auto").strip().lower()
    try:
        from hecos.hpm.contacts import store as contact_store
        contact = contact_store.get_by_id(contact_id)
        if not contact:
            logger.warning(f"[PROACTIVE:EXT] Contact '{contact_id}' not found in Address Book.")
            return uris
        ch = extract_contact_channels(contact)
        disp = contact.get("display_name") or contact_id
        logger.debug(
            "PROACTIVE:EXT",
            f"Resolving contact '{disp}' (id={contact_id}, hint={hint}, available={sorted(ch.keys())})",
        )
        if hint == "email":
            if ch.get("email"):
                uris.append(f"MAIL:{ch['email']}")
        elif hint == "telegram":
            if ch.get("telegram"):
                uris.append(f"MESSENGER:Telegram:{ch['telegram']}")
            elif ch.get("phone"):
                logger.debug("PROACTIVE:EXT", f"Contact '{disp}' has no telegram_id; falling back to phone.")
                uris.append(f"MESSENGER:Telegram:{ch['phone']}")
        elif hint == "whatsapp":
            if ch.get("whatsapp"):
                uris.append(f"MESSENGER:WhatsApp:{ch['whatsapp']}")
            elif ch.get("phone"):
                logger.debug("PROACTIVE:EXT", f"Contact '{disp}' has no whatsapp_id; falling back to phone.")
                uris.append(f"MESSENGER:WhatsApp:{ch['phone']}")
        elif hint == "all":
            if ch.get("email"):
                uris.append(f"MAIL:{ch['email']}")
            if ch.get("telegram"):
                uris.append(f"MESSENGER:Telegram:{ch['telegram']}")
            if ch.get("whatsapp"):
                uris.append(f"MESSENGER:WhatsApp:{ch['whatsapp']}")
            elif ch.get("phone") and not ch.get("telegram"):
                uris.append(f"MESSENGER:WhatsApp:{ch['phone']}")
        else:
            if ch.get("email"):
                uris.append(f"MAIL:{ch['email']}")
            elif ch.get("telegram"):
                uris.append(f"MESSENGER:Telegram:{ch['telegram']}")
            elif ch.get("whatsapp"):
                uris.append(f"MESSENGER:WhatsApp:{ch['whatsapp']}")
            elif ch.get("phone"):
                uris.append(f"MESSENGER:WhatsApp:{ch['phone']}")

        if not uris:
            logger.warning(
                f"[PROACTIVE:EXT] Contact '{disp}' "
                f"has no reachable value for channel='{hint}'."
            )
        else:
            logger.debug("PROACTIVE:EXT", f"Resolved contact '{disp}' (hint={hint}) -> {uris}")
    except Exception as exc:
        logger.warning(f"[PROACTIVE:EXT] Error resolving contact '{contact_id}': {exc}")
    return uris
