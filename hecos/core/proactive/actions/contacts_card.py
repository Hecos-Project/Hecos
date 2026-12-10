"""
hecos/core/proactive/actions/contacts_card.py
Bridge between Hecos Proactive Companion and the centralized Address Book
(`hecos.hpm.contacts.store`).

Provides two safe, read-only Context Actions:
  1. `build_useful_contacts_context`: reads Emergency / ICE contacts directly
     from `contacts.db` (Single Source of Truth) with graceful fallback to
     preset-level `useful_contacts` when Address Book has no ICE entries yet.
     Formats an ultra-readable Markdown card (avatar thumbnail, relationship,
     name, bold phone number, notes) for Chat + clean spoken highlights for TTS.
  2. `build_birthdays_context`: checks today's and upcoming birthdays in
     Address Book (`contacts.db`) for proactive morning birthday greetings.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence

from hecos.core.logging import logger
from hecos.core.proactive.events.schema import UsefulContactEntry


def _primary_phone_from_contact(contact: Dict[str, Any]) -> str:
    fields = contact.get("fields") or []
    phones = [f for f in fields if isinstance(f, dict) and f.get("field_type") == "phone" and f.get("value")]
    if not phones:
        return ""
    for f in phones:
        if f.get("is_primary"):
            return str(f.get("value") or "").strip()
    return str(phones[0].get("value") or "").strip()


def _load_address_book_emergency(
    *,
    tags_filter: Optional[List[str]] = None,
    include_public: bool = True,
    limit: int = 30,
) -> Optional[List[Dict[str, Any]]]:
    """Query Address Book emergency/ICE contacts safely without hard-coupling."""
    try:
        from hecos.hpm.contacts import store as contacts_store
        return contacts_store.list_emergency(
            tags_filter=tags_filter,
            include_public=include_public,
            limit=limit,
        )
    except Exception as exc:
        logger.debug(f"[PROACTIVE:CONTACTS] Address Book unavailable, using fallback: {exc}")
        return None


def _normalize_ab_contact(c: Dict[str, Any]) -> Dict[str, Any]:
    name = (
        str(c.get("display_name") or "").strip()
        or f"{c.get('first_name') or ''} {c.get('last_name') or ''}".strip()
        or "Contact"
    )
    role = (
        str(c.get("relationship") or "").strip()
        or str(c.get("role") or "").strip()
        or str(c.get("company") or "").strip()
    )
    phone = _primary_phone_from_contact(c)
    notes = str(c.get("notes") or "").strip()
    photo_url = str(c.get("photo_url") or "").strip()
    if not photo_url and c.get("photo_path") and c.get("id"):
        photo_url = f"/api/contacts/{c['id']}/photo"
    return {
        "id": str(c.get("id") or ""),
        "name": name,
        "role": role,
        "phone": phone,
        "notes": notes,
        "photo_url": photo_url,
        "is_public": bool(c.get("is_public_service")),
        "is_emergency": bool(c.get("is_emergency")),
        "source": "address_book",
    }


def _normalize_fallback_entry(c: UsefulContactEntry) -> Dict[str, Any]:
    return {
        "id": "",
        "name": (c.name or "").strip(),
        "role": (c.role or "").strip(),
        "phone": (c.phone or "").strip(),
        "notes": (c.notes or "").strip(),
        "photo_url": "",
        "is_public": bool(c.is_public_emergency),
        "is_emergency": True,
        "source": "preset_fallback",
    }


def build_useful_contacts_context(
    fallback_contacts: Sequence[UsefulContactEntry] = (),
    *,
    lang: str = "en",
    tags_filter: Optional[List[str]] = None,
    include_public: bool = True,
    use_address_book: bool = True,
) -> Dict[str, Any]:
    """Return structured context + clean Markdown card for Chat & Voice."""
    lang_code = str(lang or "en").lower()[:2]

    normalized: List[Dict[str, Any]] = []
    source_used = "address_book"

    if use_address_book:
        ab_rows = _load_address_book_emergency(
            tags_filter=tags_filter,
            include_public=include_public,
            limit=30,
        )
        if ab_rows:
            normalized = [_normalize_ab_contact(r) for r in ab_rows]

    if not normalized and fallback_contacts:
        source_used = "preset_fallback"
        normalized = [_normalize_fallback_entry(c) for c in fallback_contacts]

    if not normalized:
        empty_msg = {
            "it": "Nessun numero di emergenza (ICE) configurato nella Rubrica Address Book (puoi caricare un Emergency Pack in 1 click dalla Rubrica).",
            "es": "No hay números de emergencia (ICE) configurados en tu Libreta de Contactos.",
            "fr": "Aucun numéro d'urgence (ICE) configuré dans le Carnet d'adresses.",
            "de": "Keine Notfallnummern (ICE) im Adressbuch konfiguriert.",
        }.get(
            lang_code,
            "No emergency (ICE) contacts configured in Address Book yet (you can load a 1-click Emergency Pack in Address Book).",
        )
        return {
            "contacts_count": 0,
            "contacts_source": "empty",
            "contacts_card": empty_msg,
            "action_summary": empty_msg,
            "append_markdown_to_chat": "",
        }

    lines: List[str] = []
    spoken_highlights: List[str] = []
    for item in normalized:
        phone_str = item["phone"]
        name_str = item["name"]
        role_str = item["role"]
        notes_str = item["notes"]
        photo_url = item["photo_url"]

        badge = "🚨" if item["is_public"] else "📞"
        avatar_md = f"![{name_str or role_str}]({photo_url}) " if photo_url else ""
        phone_disp = f"**`{phone_str}`**" if phone_str else "*(not set yet)*"

        if role_str and name_str and role_str.lower() != name_str.lower():
            ident = f"**{role_str}** — {name_str}"
            spoken_label = f"{role_str} ({name_str})" if not item["is_public"] else role_str
        else:
            primary_lbl = name_str or role_str or "Contact"
            ident = f"**{primary_lbl}**"
            spoken_label = primary_lbl

        note_part = f" · _{notes_str}_" if notes_str else ""
        lines.append(f"- {avatar_md}{badge} {ident}: {phone_disp}{note_part}")
        if phone_str and len(spoken_highlights) < 3:
            spoken_highlights.append(f"{spoken_label}: {phone_str}")

    card_title = {
        "it": "### 📋 Numeri Utili & Emergenze (Rubrica ICE)",
        "es": "### 📋 Números Útiles y Emergencias (ICE)",
        "fr": "### 📋 Numéros Utiles & Urgences (ICE)",
        "de": "### 📋 Wichtige Rufnummern & Notfälle (ICE)",
    }.get(lang_code, "### 📋 Useful & Emergency Numbers (Address Book ICE)")

    card_md = card_title + "\n" + "\n".join(lines)
    if spoken_highlights:
        summary = "; ".join(spoken_highlights)
    else:
        summary = {
            "it": f"{len(normalized)} contatti utili pronti in chat.",
            "es": f"{len(normalized)} contactos útiles listos en el chat.",
        }.get(lang_code, f"{len(normalized)} useful contacts ready in chat.")

    return {
        "contacts_count": len(normalized),
        "contacts_source": source_used,
        "contacts_card": card_md,
        "action_summary": summary,
        "append_markdown_to_chat": card_md,
    }


def _compute_turning_age(birthday_str: str) -> Optional[int]:
    """Compute the age the contact turns this year if YYYY-MM-DD is present."""
    raw = str(birthday_str or "").strip()
    if len(raw) < 10:
        return None
    try:
        born = datetime.strptime(raw[:10], "%Y-%m-%d").date()
        today = date.today()
        if 1900 <= born.year <= today.year:
            return today.year - born.year
    except Exception:
        pass
    return None


def build_birthdays_context(
    *,
    lang: str = "en",
    upcoming_days: int = 3,
) -> Dict[str, Any]:
    """
    Query Address Book for today's and upcoming birthdays.
    Sets `suppress_delivery_if_not_test=True` when nobody has a birthday today
    so scheduled morning triggers stay completely silent on normal days.
    """
    lang_code = str(lang or "en").lower()[:2]
    today_list: List[Dict[str, Any]] = []
    upcoming_list: List[Dict[str, Any]] = []

    try:
        from hecos.hpm.contacts import store as contacts_store
        today_list = contacts_store.get_birthdays_today() or []
        if upcoming_days > 0:
            raw_up = contacts_store.get_birthdays_upcoming(days=upcoming_days) or []
            today_ids = {c.get("id") for c in today_list}
            upcoming_list = [c for c in raw_up if c.get("id") not in today_ids]
    except Exception as exc:
        logger.debug(f"[PROACTIVE:BIRTHDAYS] Address Book query failed: {exc}")

    if not today_list:
        if upcoming_list:
            names = ", ".join(
                f"{c.get('display_name') or c.get('first_name')} (+{c.get('days_until_birthday', c.get('days_until', '?'))}d)"
                for c in upcoming_list[:5]
            )
            msg = {
                "it": f"Nessun compleanno oggi in Rubrica. Prossimi compleanni: {names}.",
                "es": f"No hay cumpleaños hoy en tu agenda. Próximos: {names}.",
            }.get(lang_code, f"No birthdays today in Address Book. Upcoming: {names}.")
        else:
            msg = {
                "it": "Nessun compleanno registrato oggi o nei prossimi giorni nella Rubrica Address Book.",
                "es": "No hay cumpleaños registrados hoy ni en los próximos días en la agenda.",
            }.get(lang_code, "No birthdays today or in the next few days in Address Book.")
        return {
            "birthdays_today_count": 0,
            "birthdays_upcoming_count": len(upcoming_list),
            "birthdays_names": "",
            "action_summary": msg,
            "append_markdown_to_chat": "",
            "suppress_delivery_if_not_test": True,
        }

    lines: List[str] = []
    names_spoken: List[str] = []
    for c in today_list:
        name = (
            str(c.get("display_name") or "").strip()
            or f"{c.get('first_name') or ''} {c.get('last_name') or ''}".strip()
            or "Contact"
        )
        rel = str(c.get("relationship") or "").strip()
        phone = _primary_phone_from_contact(c)
        age = _compute_turning_age(str(c.get("birthday") or ""))
        photo_url = str(c.get("photo_url") or "").strip()
        if not photo_url and c.get("photo_path") and c.get("id"):
            photo_url = f"/api/contacts/{c['id']}/photo"

        avatar_md = f"![{name}]({photo_url}) " if photo_url else ""
        rel_txt = f" ({rel})" if rel else ""
        age_txt = f" — **{age}**" if age else ""
        phone_txt = f" · 📞 **`{phone}`**" if phone else ""
        lines.append(f"- {avatar_md}🎂 **{name}**{rel_txt}{age_txt}{phone_txt}")
        names_spoken.append(f"{name}{rel_txt}")

    if upcoming_list:
        up_hdr = {
            "it": "\n**In arrivo nei prossimi giorni:**",
            "es": "\n**Próximos días:**",
        }.get(lang_code, "\n**Coming up soon:**")
        lines.append(up_hdr)
        for u in upcoming_list[:4]:
            uname = str(u.get("display_name") or u.get("first_name") or "Contact").strip()
            days_u = u.get("days_until_birthday") if u.get("days_until_birthday") is not None else u.get("days_until", "?")
            lines.append(f"- 🗓️ {uname} (in {days_u}d)")

    card_title = {
        "it": "### 🎂 Compleanni di Oggi (Rubrica)",
        "es": "### 🎂 Cumpleaños de Hoy",
        "fr": "### 🎂 Anniversaires du Jour",
        "de": "### 🎂 Heutige Geburtstage",
    }.get(lang_code, "### 🎂 Today's Birthdays (Address Book)")

    card_md = card_title + "\n" + "\n".join(lines)
    names_joined = ", ".join(names_spoken)
    summary = {
        "it": f"Oggi è il compleanno di: {names_joined}!",
        "es": f"¡Hoy es el cumpleaños de: {names_joined}!",
    }.get(lang_code, f"Today is the birthday of: {names_joined}!")

    return {
        "birthdays_today_count": len(today_list),
        "birthdays_upcoming_count": len(upcoming_list),
        "birthdays_names": names_joined,
        "action_summary": summary,
        "append_markdown_to_chat": card_md,
        "suppress_delivery_if_not_test": False,
    }
