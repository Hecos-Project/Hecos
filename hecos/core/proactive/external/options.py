"""
hecos/core/proactive/external/options.py
Readiness discovery (Mail, Messenger, Contacts, Templates, offline queue)
and one-shot legacy `notifications.toml` migration helper.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List

from hecos.core.logging import logger
from hecos.core.proactive.config.store import load_companion_config, save_companion_config
from hecos.core.proactive.external.contacts_resolver import extract_contact_channels
from hecos.core.proactive.external.template_renderer import load_templates_store


def _check_installed_hpm_ids() -> set[str]:
    ids: set[str] = set()
    try:
        from hecos.core.package_manager.registry import PackageRegistry
        reg = PackageRegistry()
        for rec in reg.list_all():
            if rec.get("status") == "installed" and rec.get("id"):
                ids.add(str(rec["id"]).lower())
    except Exception as exc:
        logger.debug("PROACTIVE:EXT", f"PackageRegistry scan skipped: {exc}")
    return ids


def list_external_options() -> Dict[str, Any]:
    """Return accurate module readiness, live Address Book contacts, Mail accounts, notification Templates, and offline queue size."""
    mail_accounts: List[Dict[str, Any]] = []
    telegram_bots: List[Dict[str, Any]] = []
    contacts: List[Dict[str, Any]] = []
    templates: List[Dict[str, Any]] = []

    installed_ids = _check_installed_hpm_ids()
    mail_installed = "mail" in installed_ids
    messenger_installed = "messenger" in installed_ids
    contacts_installed = "contacts" in installed_ids
    templates_installed = "templates" in installed_ids

    try:
        from hecos.core.system.module_state import get_plugin_module
        mail_installed = mail_installed or (get_plugin_module("MAIL") is not None)
        messenger_installed = messenger_installed or (get_plugin_module("MESSENGER") is not None)
        contacts_installed = contacts_installed or (get_plugin_module("CONTACTS") is not None)
    except Exception as exc:
        logger.debug("PROACTIVE:EXT", f"Runtime module_state check skipped: {exc}")

    try:
        from hecos.hpm.mail.mail_config.config_manager import get_config as get_mail_config
        mcfg = get_mail_config() or {}
        active_id = str(mcfg.get("active_account_id") or "")
        for acc in (mcfg.get("accounts") or []):
            aid = str(acc.get("id") or "")
            if aid:
                mail_accounts.append({
                    "id": aid,
                    "name": str(acc.get("name") or aid),
                    "email": str(acc.get("mail_address") or ""),
                    "is_active": aid == active_id,
                })
        mail_installed = mail_installed or bool(mail_accounts)
    except Exception as exc:
        logger.debug("PROACTIVE:EXT", f"Mail accounts discovery skipped: {exc}")

    try:
        from hecos.hpm.messenger.messenger_config.config_manager import get_config_obj as get_msg_cfg
        msg_cfg = get_msg_cfg()
        tg_cfg = getattr(msg_cfg, "telegram", None)
        for b in (getattr(tg_cfg, "bots", None) or []):
            bname = str(getattr(b, "name", "") or "").strip()
            if bname:
                telegram_bots.append({
                    "name": bname,
                    "enabled": bool(getattr(b, "enabled", False)),
                    "is_primary": bool(getattr(b, "is_primary", False)),
                    "default_chat_id": str(getattr(b, "default_chat_id", "") or ""),
                })
        messenger_installed = messenger_installed or bool(telegram_bots)
    except Exception as exc:
        logger.debug("PROACTIVE:EXT", f"Messenger Telegram bots discovery skipped: {exc}")

    try:
        from hecos.hpm.contacts import store as contact_store
        contacts_installed = True
        rows = contact_store.list_all(limit=500) if hasattr(contact_store, "list_all") else []
        for c in (rows or []):
            cid = str(c.get("id") or "").strip()
            if not cid:
                continue
            ch_map = extract_contact_channels(c)
            dname = str(
                c.get("display_name")
                or f"{c.get('first_name') or ''} {c.get('last_name') or ''}".strip()
                or cid[:8]
            )
            contacts.append({
                "id": cid,
                "name": dname,
                "is_emergency": bool(c.get("is_emergency")),
                "is_public_service": bool(c.get("is_public_service")),
                "is_favorite": bool(c.get("is_favorite")),
                "channels": ch_map,
                "has_reachable": bool(ch_map),
                "photo_url": str(c.get("photo_url") or ""),
            })
        contacts.sort(
            key=lambda x: (not x["has_reachable"], not x["is_favorite"], not x["is_emergency"], x["name"].lower())
        )
    except Exception as exc:
        logger.warning(f"[PROACTIVE:EXT] Failed listing contacts: {exc}")

    tpl_store = load_templates_store()
    if tpl_store is not None:
        templates_installed = True
        try:
            for t in (tpl_store.list_templates() or []):
                tid = str(t.get("id") or "")
                ch_low = str(t.get("channel") or "all").strip().lower()
                if ch_low == "document":
                    continue
                if tid:
                    templates.append({
                        "id": tid,
                        "name": str(t.get("name") or tid[:8]),
                        "channel": ch_low,
                    })
            templates.sort(key=lambda x: (x["channel"], x["name"].lower()))
        except Exception as exc:
            logger.debug("PROACTIVE:EXT", f"Templates listing skipped: {exc}")

    offline_queue_size = 0
    try:
        from hecos.core.proactive.engine import get_proactive_engine
        offline_queue_size = int(get_proactive_engine().outbox.get_offline_queue_size())
    except Exception as exc:
        logger.debug("PROACTIVE:EXT", f"Offline queue size check skipped: {exc}")

    logger.debug(
        "PROACTIVE:EXT",
        f"Options discovered: mail={mail_installed}({len(mail_accounts)}), "
        f"messenger={messenger_installed}(tg_bots={len(telegram_bots)}), "
        f"contacts={contacts_installed}({len(contacts)}), "
        f"templates={templates_installed}({len(templates)}), queue={offline_queue_size}",
    )

    return {
        "mail_installed": mail_installed,
        "messenger_installed": messenger_installed,
        "contacts_installed": contacts_installed,
        "templates_installed": templates_installed,
        "mail_accounts": mail_accounts,
        "telegram_bots": telegram_bots,
        "contacts": contacts,
        "templates": templates,
        "offline_queue_size": offline_queue_size,
    }


def migrate_legacy_notifications_toml() -> Dict[str, Any]:
    """One-shot migration of saved destinations/templates from `hpm/notifications/notifications.toml`."""
    toml_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "hpm", "notifications", "notifications.toml")
    )
    if not os.path.isfile(toml_path):
        return {"migrated": False, "reason": "no_legacy_file"}
    try:
        import tomllib
        with open(toml_path, "rb") as fh:
            raw = tomllib.load(fh)
        ntf = raw.get("notifications") or raw
        dests = dict(ntf.get("destinations") or {})
        ev_tpls = dict(ntf.get("event_templates") or {})
        if not dests and not ev_tpls:
            return {"migrated": False, "reason": "empty_legacy_config"}
        cfg = load_companion_config(force_reload=True)
        added_dests = 0
        for k, v in dests.items():
            if k not in cfg.external_notifications.destinations:
                cfg.external_notifications.destinations[str(k)] = str(v)
                added_dests += 1
        for k, v in ev_tpls.items():
            if k not in cfg.external_notifications.event_templates:
                cfg.external_notifications.event_templates[str(k)] = v
        if not cfg.external_notifications.default_destinations and cfg.external_notifications.destinations:
            cfg.external_notifications.default_destinations = list(cfg.external_notifications.destinations.keys())
        save_companion_config(cfg)
        logger.info(f"[PROACTIVE:EXT] Migrated {added_dests} destination(s) from legacy notifications.toml.")
        return {"migrated": True, "added_destinations": added_dests}
    except Exception as exc:
        logger.warning(f"[PROACTIVE:EXT] Legacy migration skipped: {exc}")
        return {"migrated": False, "error": str(exc)}
