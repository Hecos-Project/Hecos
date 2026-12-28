"""
hecos/core/proactive/external_dispatcher.py
External multi-channel notification dispatcher (`notifications_ext`) for
Proactive Companion Outbox. Absorbs all features of the legacy Notification Center:
  - Named destinations (`MAIL:<addr>`, `MESSENGER:<platform>:<target>`, `CONTACT:<uuid>[:channel]`)
  - Dynamic Address Book contact resolution (`list_all()` + channel-specific `email`/`telegram`/`whatsapp`/`all`)
  - Optional Templates library rendering (`template_id` + variables)
  - Multi-account Mail sender selection (`default_mail_accounts` / per-event override)
  - AFK-aware routing (`only_when_afk` + `allow_critical_even_when_present`)
  - Accurate module readiness inspection via HPM `PackageRegistry` + live runtime
"""
from __future__ import annotations

import importlib
import time
from typing import Any, Dict, List, Optional, Tuple

from hecos.core.logging import logger
from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.config.store import load_companion_config


def _load_templates_store() -> Any:
    for mod_path in ("hecos.hpm.libraries.templates.store", "hecos.hpm.templates.store"):
        try:
            return importlib.import_module(mod_path)
        except ImportError:
            continue
    return None


def _get_plugin_tools(plugin_tag: str, retries: int = 4) -> Any:
    from hecos.core.system.module_state import get_plugin_module

    tag = plugin_tag.upper().strip()
    for attempt in range(retries):
        mod = get_plugin_module(tag)
        if mod and hasattr(mod, "tools"):
            return mod.tools
        if attempt < retries - 1:
            time.sleep(0.35)
    return None


def _extract_contact_channels(contact: Dict[str, Any]) -> Dict[str, str]:
    """Return best primary value per reachable channel (`email`, `telegram`, `whatsapp`, `phone`)."""
    fields = contact.get("fields") or []
    found: Dict[str, str] = {}

    def _pick(types: Tuple[str, ...]) -> str:
        cands = [f for f in fields if str(f.get("field_type") or "").lower() in types and str(f.get("value") or "").strip()]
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


def _resolve_contact_uri(contact_id: str, channel_hint: str = "auto") -> List[str]:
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
        ch = _extract_contact_channels(contact)
        if hint == "email":
            if ch.get("email"):
                uris.append(f"MAIL:{ch['email']}")
        elif hint == "telegram":
            if ch.get("telegram"):
                uris.append(f"MESSENGER:Telegram:{ch['telegram']}")
            elif ch.get("phone"):
                uris.append(f"MESSENGER:Telegram:{ch['phone']}")
        elif hint == "whatsapp":
            if ch.get("whatsapp"):
                uris.append(f"MESSENGER:WhatsApp:{ch['whatsapp']}")
            elif ch.get("phone"):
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
        else:  # auto: prefer telegram -> whatsapp -> email -> phone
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
                f"[PROACTIVE:EXT] Contact '{contact.get('display_name') or contact_id}' has no reachable value for channel='{hint}'."
            )
    except Exception as exc:
        logger.warning(f"[PROACTIVE:EXT] Error resolving contact '{contact_id}': {exc}")
    return uris


def _parse_contact_spec(uri: str) -> Tuple[str, str]:
    """Parse `CONTACT:<uuid>[:channel]` -> `(contact_id, channel_hint)`."""
    body = uri.split(":", 1)[1].strip()
    if ":" in body:
        cid, hint = body.rsplit(":", 1)
        if hint.strip().lower() in ("auto", "email", "telegram", "whatsapp", "all"):
            return cid.strip(), hint.strip().lower()
    return body, "auto"


def _apply_template(
    template_id: str,
    subject: str,
    message: str,
    variables: Dict[str, Any],
) -> Tuple[str, str, bool]:
    """Render an optional HPM Templates library template; falls back cleanly to plain text."""
    if not template_id:
        is_html = any(tok in message.lower() for tok in ("<html", "<body", "<!doctype html"))
        return subject, message, is_html
    tpl_store = _load_templates_store()
    if tpl_store is None:
        return subject, message, False
    try:
        rendered = tpl_store.render_template(template_id, variables=variables)
        if rendered:
            out_subj = str(rendered.get("subject") or subject)
            out_body = str(rendered.get("body_html") or rendered.get("body_text") or message)
            is_html = bool(rendered.get("body_html")) or any(
                tok in out_body.lower() for tok in ("<html", "<body", "<!doctype html")
            )
            return out_subj, out_body, is_html
    except Exception as exc:
        logger.warning(f"[PROACTIVE:EXT] Template '{template_id}' render skipped: {exc}")
    return subject, message, False


def dispatch_external_notification(
    sse_payload: Dict[str, Any],
    *,
    cfg_override: Optional[CompanionConfig] = None,
    override_destinations: Optional[List[str]] = None,
    override_template_id: str = "",
    override_variables: Optional[Dict[str, Any]] = None,
    override_sender_accounts: Optional[List[str]] = None,
    force_send: bool = False,
) -> Dict[str, Any]:
    """
    Dispatch a single Proactive Companion event envelope to external destinations
    (`MAIL`, `MESSENGER`, `CONTACT`).
    Returns `{ok, sent, failed, skipped_reason, targets}`.
    """
    cfg = cfg_override or load_companion_config()
    ext = getattr(cfg, "external_notifications", None)
    if ext is None or (not ext.enabled and not force_send):
        return {"ok": True, "sent": 0, "failed": 0, "skipped_reason": "external_disabled", "targets": []}

    event_type = str(sse_payload.get("event_type") or "custom")
    severity = str(sse_payload.get("severity") or "info").lower()
    user_present = bool(sse_payload.get("afk_seen", True))
    rule = (cfg.rules or {}).get(event_type)
    rule_params = dict(getattr(rule, "params", None) or {}) if rule is not None else {}

    only_when_afk = bool(
        rule_params["ext_only_when_afk"]
        if "ext_only_when_afk" in rule_params
        else ext.only_when_afk
    )
    if not force_send and only_when_afk and user_present:
        if not (severity == "critical" and ext.allow_critical_even_when_present):
            logger.info(f"[PROACTIVE:EXT] Skipped external alert for '{event_type}' (user present at PC).")
            return {"ok": True, "sent": 0, "failed": 0, "skipped_reason": "user_present_afk_only", "targets": []}

    ev_tpl_cfg = (ext.event_templates or {}).get(event_type)
    if isinstance(ev_tpl_cfg, str):
        ev_tpl_cfg = {"template_id": ev_tpl_cfg}
    elif not isinstance(ev_tpl_cfg, dict):
        ev_tpl_cfg = {}

    dest_map = dict(ext.destinations or {})
    chosen_keys: List[str]
    if override_destinations:
        chosen_keys = [str(d).strip() for d in override_destinations if str(d).strip()]
    else:
        rule_dests = rule_params.get("ext_destinations")
        if isinstance(rule_dests, list) and rule_dests:
            chosen_keys = [str(x).strip() for x in rule_dests if str(x).strip()]
        elif isinstance(ev_tpl_cfg.get("destinations"), list) and ev_tpl_cfg["destinations"]:
            chosen_keys = [str(x).strip() for x in ev_tpl_cfg["destinations"] if str(x).strip()]
        elif ext.default_destinations:
            chosen_keys = [str(x).strip() for x in ext.default_destinations if str(x).strip()]
        else:
            chosen_keys = list(dest_map.keys())

    raw_targets: List[str] = []
    for key in chosen_keys:
        if ":" in key and key.split(":", 1)[0].upper() in ("MAIL", "MESSENGER", "CONTACT"):
            raw_targets.append(key)
        elif key in dest_map:
            raw_targets.append(dest_map[key])
        else:
            logger.debug(f"[PROACTIVE:EXT] Destination key '{key}' not found.")

    if not raw_targets:
        return {"ok": True, "sent": 0, "failed": 0, "skipped_reason": "no_destinations", "targets": []}

    resolved_uris: List[str] = []
    for uri in raw_targets:
        if uri.upper().startswith("CONTACT:"):
            cid, ch_hint = _parse_contact_spec(uri)
            resolved_uris.extend(_resolve_contact_uri(cid, channel_hint=ch_hint))
        else:
            resolved_uris.append(uri)

    # Deduplicate while preserving order
    seen_uris: set[str] = set()
    unique_uris: List[str] = []
    for u in resolved_uris:
        if u not in seen_uris:
            seen_uris.add(u)
            unique_uris.append(u)

    if not unique_uris:
        return {"ok": False, "sent": 0, "failed": len(raw_targets), "skipped_reason": "unresolved_contacts", "targets": []}

    subject = str(sse_payload.get("subject") or f"Hecos · {event_type}")
    message = str(sse_payload.get("text") or "").strip()
    if not message:
        return {"ok": True, "sent": 0, "failed": 0, "skipped_reason": "empty_message", "targets": []}

    tpl_id = (
        override_template_id
        or str(rule_params.get("ext_template_id") or "")
        or str(ev_tpl_cfg.get("template_id") or "")
        or str(ext.default_template_id or "")
    ).strip()
    tpl_vars: Dict[str, Any] = {
        "subject": subject,
        "message": message,
        "event": event_type,
        "severity": severity,
        "ts": str(sse_payload.get("ts") or ""),
    }
    if isinstance(ev_tpl_cfg.get("variables"), dict):
        tpl_vars.update(ev_tpl_cfg["variables"])
    if isinstance(rule_params.get("ext_variables"), dict):
        tpl_vars.update(rule_params["ext_variables"])
    if override_variables:
        tpl_vars.update(override_variables)

    mail_subject, mail_body, is_html = _apply_template(tpl_id, subject, message, tpl_vars)

    if override_sender_accounts:
        sender_accounts: List[Optional[str]] = list(override_sender_accounts)
    elif isinstance(ev_tpl_cfg.get("sender_accounts"), list) and ev_tpl_cfg["sender_accounts"]:
        sender_accounts = list(ev_tpl_cfg["sender_accounts"])
    elif ext.default_mail_accounts:
        sender_accounts = list(ext.default_mail_accounts)
    else:
        sender_accounts = [None]

    sent = 0
    failed = 0
    report_targets: List[Dict[str, Any]] = []

    for uri in unique_uris:
        if ":" not in uri:
            failed += 1
            report_targets.append({"uri": uri, "ok": False, "error": "invalid_uri"})
            continue
        plugin_tag, addr = uri.split(":", 1)
        plugin_tag = plugin_tag.upper().strip()
        addr = addr.strip()

        tools = _get_plugin_tools(plugin_tag)
        if tools is None:
            failed += 1
            report_targets.append({"uri": uri, "ok": False, "error": f"{plugin_tag}_not_installed_or_offline"})
            logger.warning(f"[PROACTIVE:EXT] Plugin '{plugin_tag}' unavailable for '{uri}'.")
            continue

        try:
            if plugin_tag == "MAIL" and hasattr(tools, "send_email"):
                for acc_id in sender_accounts:
                    res = tools.send_email(
                        to=addr,
                        subject=mail_subject,
                        body=mail_body,
                        is_html=is_html,
                        account_id=acc_id or None,
                    )
                    ok_flag = bool(res)
                    if ok_flag:
                        sent += 1
                    else:
                        failed += 1
                    report_targets.append({"uri": uri, "account_id": acc_id or "default", "ok": ok_flag})
            elif plugin_tag == "MESSENGER" and hasattr(tools, "send_message"):
                if ":" in addr:
                    platform, recipient = addr.split(":", 1)
                else:
                    platform, recipient = "telegram", addr
                res = tools.send_message(
                    to=recipient.strip(),
                    text=message if is_html else mail_body,
                    platform=platform.strip().lower(),
                )
                ok_flag = bool(res) and not str(res).strip().startswith(("❌", "⚠️"))
                if ok_flag:
                    sent += 1
                else:
                    failed += 1
                report_targets.append({
                    "uri": uri,
                    "ok": ok_flag,
                    "error": "" if ok_flag else str(res or "send_failed")[:160],
                })
            else:
                failed += 1
                report_targets.append({"uri": uri, "ok": False, "error": f"unsupported_plugin:{plugin_tag}"})
        except Exception as exc:
            failed += 1
            report_targets.append({"uri": uri, "ok": False, "error": str(exc)[:160]})
            logger.warning(f"[PROACTIVE:EXT] Dispatch failed for '{uri}': {exc}")

    return {"ok": sent > 0 or failed == 0, "sent": sent, "failed": failed, "skipped_reason": "", "targets": report_targets}


def _check_installed_hpm_ids() -> set[str]:
    ids: set[str] = set()
    try:
        from hecos.core.package_manager.registry import PackageRegistry
        reg = PackageRegistry()
        for rec in reg.list_all():
            if rec.get("status") == "installed" and rec.get("id"):
                ids.add(str(rec["id"]).lower())
    except Exception:
        pass
    return ids


def list_external_options() -> Dict[str, Any]:
    """Return accurate module readiness, live Address Book contacts (with channels), Mail accounts, Templates, and offline queue size."""
    mail_accounts: List[Dict[str, Any]] = []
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
    except Exception:
        pass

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
    except Exception:
        pass

    try:
        from hecos.hpm.contacts import store as contact_store
        contacts_installed = True
        rows = contact_store.list_all(limit=500) if hasattr(contact_store, "list_all") else []
        for c in (rows or []):
            cid = str(c.get("id") or "").strip()
            if not cid:
                continue
            ch_map = _extract_contact_channels(c)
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
        contacts.sort(key=lambda x: (not x["has_reachable"], not x["is_favorite"], not x["is_emergency"], x["name"].lower()))
    except Exception as exc:
        logger.warning(f"[PROACTIVE:EXT] Failed listing contacts: {exc}")

    tpl_store = _load_templates_store()
    if tpl_store is not None:
        templates_installed = True
        try:
            for t in (tpl_store.list_templates() or []):
                tid = str(t.get("id") or "")
                if tid:
                    templates.append({
                        "id": tid,
                        "name": str(t.get("name") or tid[:8]),
                        "channel": str(t.get("channel") or "all"),
                    })
        except Exception:
            pass

    offline_queue_size = 0
    try:
        from hecos.core.proactive.engine import get_proactive_engine
        offline_queue_size = int(get_proactive_engine().outbox.get_offline_queue_size())
    except Exception:
        pass

    return {
        "mail_installed": mail_installed,
        "messenger_installed": messenger_installed,
        "contacts_installed": contacts_installed,
        "templates_installed": templates_installed,
        "mail_accounts": mail_accounts,
        "contacts": contacts,
        "templates": templates,
        "offline_queue_size": offline_queue_size,
    }


def migrate_legacy_notifications_toml() -> Dict[str, Any]:
    """One-shot migration of saved destinations/templates from `hpm/notifications/notifications.toml`."""
    import os
    from hecos.core.proactive.config.store import save_companion_config

    toml_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "hpm", "notifications", "notifications.toml")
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
