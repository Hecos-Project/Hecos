"""
hecos/core/proactive/external/overview.py
Single source of truth for the unified Messaging Overview (Mail accounts,
Telegram bots, WhatsApp, External Notifications destinations & sender overrides,
Address Book counts, and Templates summary).
Returns both structured JSON (for Web UI tables) and formatted Markdown
(for `/messaging` direct command and LLM tools).
"""
from __future__ import annotations

from typing import Any, Dict, List

from hecos.core.logging import logger
from hecos.core.proactive.config.store import load_companion_config
from hecos.core.proactive.external.contacts_resolver import parse_contact_spec, resolve_contact_uri
from hecos.core.proactive.external.options import list_external_options


def _format_markdown(data: Dict[str, Any]) -> str:
    lines: List[str] = ["### 📡 Hecos Messaging Overview", ""]

    # Senders
    lines.append("**Mittenti (Senders)**")
    lines.append("| Canale | Nome / Account | Dettaglio | Stato |")
    lines.append("|--------|----------------|-----------|-------|")
    for m in data["mail_accounts"]:
        flags = []
        if m.get("is_default_external"):
            flags.append("External Default")
        if m.get("is_active_mail"):
            flags.append("Mail Active")
        lines.append(f"| Mail | `{m['name']}` | `{m.get('email') or '-'}` | {', '.join(flags) or 'Ready'} |")
    if not data["mail_accounts"]:
        lines.append("| Mail | *(nessuno)* | - | Non configurato |")

    for b in data["telegram_bots"]:
        flags = ["Enabled" if b.get("enabled") else "Disabled"]
        if b.get("is_primary"):
            flags.append("Primary")
        if b.get("is_default_external"):
            flags.append("External Default")
        lines.append(f"| Telegram | `{b['name']}` | `{b.get('default_chat_id') or '-'}` | {', '.join(flags)} |")
    if not data["telegram_bots"]:
        lines.append("| Telegram | *(nessun bot)* | - | Non configurato |")

    wa = data["whatsapp"]
    wa_state = "Enabled" if wa.get("enabled") else "Disabled"
    lines.append(f"| WhatsApp | `WhatsApp` | `{wa.get('default_recipient') or '-'}` | {wa_state} |")

    # Destinations
    lines.append("")
    lines.append("**Destinatari External (`notifications_ext`)**")
    lines.append("| Alias | Destinazione | Risolto | Default | Mittente Override |")
    lines.append("|-------|--------------|---------|---------|-------------------|")
    for d in data["destinations"]:
        ov_parts = []
        ov = d.get("sender_override") or {}
        if ov.get("telegram_bot"):
            ov_parts.append(f"TG: `{ov['telegram_bot']}`")
        if ov.get("mail_accounts"):
            ov_parts.append("Mail: " + ", ".join(f"`{a}`" for a in ov["mail_accounts"]))
        res_txt = ", ".join(f"`{u}`" for u in (d.get("resolved_uris") or [])) or "*(irrisolto)*"
        def_txt = "✅" if d.get("is_default") else "—"
        lines.append(
            f"| `{d['alias']}` | {d.get('label') or d['uri']} | {res_txt} | {def_txt} | {' · '.join(ov_parts) or 'Default'} |"
        )
    if not data["destinations"]:
        lines.append("| *(nessuno)* | — | — | — | — |")

    cs = data["contacts_summary"]
    ts = data["templates_summary"]
    tpl_def = f"`{ts['default_template_name']}`" if ts.get("default_template_name") else "None (plain)"
    lines.append("")
    lines.append(
        f"**Rubrica:** {cs['reachable']}/{cs['total']} raggiungibili "
        f"(Email: {cs['with_email']}, TG: {cs['with_telegram']}, WA: {cs['with_whatsapp']}, Tel: {cs['with_phone']})  \n"
        f"**Templates:** {ts['total']} notifiche · Default External: {tpl_def}  \n"
        f"**External Router:** {'ON' if data['external_enabled'] else 'OFF'} · "
        f"AFK-only: {'ON' if data['only_when_afk'] else 'OFF'} · "
        f"Critical bypass: {'ON' if data['allow_critical_even_when_present'] else 'OFF'}"
    )
    return "\n".join(lines)


def build_messaging_overview() -> Dict[str, Any]:
    """Build live JSON + Markdown summary across Mail, Telegram, WhatsApp, Contacts, Templates, and External."""
    opts = list_external_options()
    cfg = load_companion_config()
    ext = getattr(cfg, "external_notifications", None)

    def_mail = set(getattr(ext, "default_mail_accounts", None) or [])
    def_tg = str(getattr(ext, "default_telegram_bot", "") or "").strip()
    def_dests = set(getattr(ext, "default_destinations", None) or [])
    dest_senders = dict(getattr(ext, "destination_senders", None) or {})
    def_tpl_id = str(getattr(ext, "default_template_id", "") or "").strip()

    mail_accounts = [
        {
            "id": m["id"],
            "name": m["name"],
            "email": m.get("email", ""),
            "is_active_mail": bool(m.get("is_active")),
            "is_default_external": m["id"] in def_mail,
        }
        for m in (opts.get("mail_accounts") or [])
    ]
    telegram_bots = [
        {
            "name": b["name"],
            "enabled": bool(b.get("enabled")),
            "is_primary": bool(b.get("is_primary")),
            "default_chat_id": b.get("default_chat_id", ""),
            "is_default_external": bool(def_tg and b["name"] == def_tg),
        }
        for b in (opts.get("telegram_bots") or [])
    ]

    wa_info = {"enabled": False, "default_recipient": ""}
    try:
        from hecos.hpm.messenger.messenger_config.config_manager import get_config_obj as get_msg_cfg
        mcfg = get_msg_cfg()
        wa_cfg = getattr(mcfg, "whatsapp", None)
        if wa_cfg is not None:
            wa_info = {
                "enabled": bool(getattr(wa_cfg, "enabled", False)),
                "default_recipient": str(getattr(wa_cfg, "default_recipient", "") or ""),
            }
    except Exception as exc:
        logger.debug("PROACTIVE:EXT", f"WhatsApp overview lookup skipped: {exc}")

    contacts_by_id = {c["id"]: c for c in (opts.get("contacts") or [])}
    destinations: List[Dict[str, Any]] = []
    for alias, uri in (getattr(ext, "destinations", None) or {}).items():
        u = str(uri or "").strip()
        label = u
        resolved_uris: List[str] = []
        if u.upper().startswith("CONTACT:"):
            cid, hint = parse_contact_spec(u)
            cobj = contacts_by_id.get(cid)
            label = f"{cobj['name']} ({hint})" if cobj else f"Contact {cid[:8]} ({hint})"
            resolved_uris = resolve_contact_uri(cid, channel_hint=hint)
        else:
            resolved_uris = [u]
        destinations.append({
            "alias": alias,
            "uri": u,
            "label": label,
            "resolved_uris": resolved_uris,
            "is_default": alias in def_dests,
            "sender_override": dict(dest_senders.get(alias) or {}),
        })

    contacts_list = opts.get("contacts") or []
    contacts_summary = {
        "total": len(contacts_list),
        "reachable": sum(1 for c in contacts_list if c.get("has_reachable")),
        "with_email": sum(1 for c in contacts_list if (c.get("channels") or {}).get("email")),
        "with_telegram": sum(1 for c in contacts_list if (c.get("channels") or {}).get("telegram")),
        "with_whatsapp": sum(1 for c in contacts_list if (c.get("channels") or {}).get("whatsapp")),
        "with_phone": sum(1 for c in contacts_list if (c.get("channels") or {}).get("phone")),
    }
    tpls = opts.get("templates") or []
    def_tpl_obj = next((t for t in tpls if t.get("id") == def_tpl_id), None)
    templates_summary = {
        "total": len(tpls),
        "default_template_id": def_tpl_id,
        "default_template_name": def_tpl_obj["name"] if def_tpl_obj else (def_tpl_id if def_tpl_id else ""),
    }

    payload: Dict[str, Any] = {
        "external_enabled": bool(getattr(ext, "enabled", True)),
        "only_when_afk": bool(getattr(ext, "only_when_afk", False)),
        "allow_critical_even_when_present": bool(getattr(ext, "allow_critical_even_when_present", True)),
        "mail_accounts": mail_accounts,
        "telegram_bots": telegram_bots,
        "whatsapp": wa_info,
        "destinations": destinations,
        "contacts_summary": contacts_summary,
        "templates_summary": templates_summary,
        "offline_queue_size": int(opts.get("offline_queue_size") or 0),
    }
    payload["markdown"] = _format_markdown(payload)
    logger.debug(
        "PROACTIVE:EXT",
        f"Built messaging overview: mail={len(mail_accounts)}, tg_bots={len(telegram_bots)}, "
        f"dests={len(destinations)}, wa_enabled={wa_info['enabled']}.",
    )
    return payload
