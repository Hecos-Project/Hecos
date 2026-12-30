"""
hecos/core/proactive/external/dispatcher.py
External multi-channel notification dispatcher (`notifications_ext`) for
Proactive Companion Outbox: Mail, Messenger (Telegram/WhatsApp), Contacts,
Templates, multi-account Mail senders, and AFK-aware routing.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from hecos.core.logging import logger
from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.config.store import load_companion_config
from hecos.core.proactive.external.contacts_resolver import (
    parse_contact_spec,
    resolve_contact_uri,
)
from hecos.core.proactive.external.rate_guard import get_external_rate_guard
from hecos.core.proactive.external.template_renderer import apply_template


def get_plugin_tools(plugin_tag: str, retries: int = 4) -> Any:
    from hecos.core.system.module_state import get_plugin_module

    tag = plugin_tag.upper().strip()
    for attempt in range(retries):
        mod = get_plugin_module(tag)
        if mod and hasattr(mod, "tools"):
            return mod.tools
        if attempt < retries - 1:
            time.sleep(0.35)
    return None


def _resolve_target_uris(
    ext: Any,
    event_type: str,
    rule_params: Dict[str, Any],
    ev_tpl_cfg: Dict[str, Any],
    override_destinations: Optional[List[str]],
) -> Tuple[List[Tuple[str, str]], int]:
    """Return `(unique_alias_uri_pairs, raw_targets_count)`."""
    dest_map = dict(ext.destinations or {})
    if override_destinations:
        chosen_keys = [str(d).strip() for d in override_destinations if str(d).strip()]
        source = "override"
    else:
        rule_dests = rule_params.get("ext_destinations")
        if isinstance(rule_dests, list) and rule_dests:
            chosen_keys = [str(x).strip() for x in rule_dests if str(x).strip()]
            source = "rule.params"
        elif isinstance(ev_tpl_cfg.get("destinations"), list) and ev_tpl_cfg["destinations"]:
            chosen_keys = [str(x).strip() for x in ev_tpl_cfg["destinations"] if str(x).strip()]
            source = "event_templates"
        elif ext.default_destinations:
            chosen_keys = [str(x).strip() for x in ext.default_destinations if str(x).strip()]
            source = "default_destinations"
        else:
            chosen_keys = list(dest_map.keys())
            source = "all_destinations"
    logger.debug("PROACTIVE:EXT", f"Event '{event_type}': selected target keys {chosen_keys} (source={source}).")

    raw_targets: List[Tuple[str, str]] = []
    for key in chosen_keys:
        if ":" in key and key.split(":", 1)[0].upper() in ("MAIL", "MESSENGER", "CONTACT"):
            raw_targets.append(("", key))
        elif key in dest_map:
            raw_targets.append((key, dest_map[key]))
        else:
            logger.debug(f"[PROACTIVE:EXT] Destination key '{key}' not found.")

    resolved_pairs: List[Tuple[str, str]] = []
    for alias, uri in raw_targets:
        if uri.upper().startswith("CONTACT:"):
            cid, ch_hint = parse_contact_spec(uri)
            for resolved_u in resolve_contact_uri(cid, channel_hint=ch_hint):
                resolved_pairs.append((alias, resolved_u))
        else:
            resolved_pairs.append((alias, uri))

    seen: set[str] = set()
    unique: List[Tuple[str, str]] = []
    for alias, u in resolved_pairs:
        if u not in seen:
            seen.add(u)
            unique.append((alias, u))
    return unique, len(raw_targets)


def dispatch_external_notification(
    sse_payload: Dict[str, Any],
    *,
    cfg_override: Optional[CompanionConfig] = None,
    override_destinations: Optional[List[str]] = None,
    override_template_id: str = "",
    override_variables: Optional[Dict[str, Any]] = None,
    override_sender_accounts: Optional[List[str]] = None,
    override_sender_bot: str = "",
    force_send: bool = False,
    plugin_tools_getter: Optional[Callable[[str], Any]] = None,
) -> Dict[str, Any]:
    """Dispatch a single Proactive Companion event envelope to external destinations."""
    t0 = time.monotonic()
    cfg = cfg_override or load_companion_config()
    ext = getattr(cfg, "external_notifications", None)
    if ext is None or (not ext.enabled and not force_send):
        logger.debug(
            "PROACTIVE:EXT",
            f"Skipped '{sse_payload.get('event_type') or 'custom'}': external_disabled (force_send={force_send}).",
        )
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
    logger.debug(
        "PROACTIVE:EXT",
        f"Dispatch start: event='{event_type}', severity='{severity}', user_present={user_present}, "
        f"only_when_afk={only_when_afk}, allow_crit_present={ext.allow_critical_even_when_present}, force_send={force_send}.",
    )
    if not force_send and only_when_afk and user_present:
        if not (severity == "critical" and ext.allow_critical_even_when_present):
            logger.info(f"[PROACTIVE:EXT] Skipped external alert for '{event_type}' (user present at PC).")
            return {"ok": True, "sent": 0, "failed": 0, "skipped_reason": "user_present_afk_only", "targets": []}

    anti_spam_cfg = getattr(ext, "anti_spam", None)
    guard = get_external_rate_guard()
    if not force_send and not guard.severity_passes(severity, anti_spam_cfg):
        min_s = getattr(anti_spam_cfg, "min_severity_for_external", "info")
        logger.info(f"[PROACTIVE:EXT:GUARD] Skipped '{event_type}' (severity='{severity}' < min_severity_for_external='{min_s}').")
        return {"ok": True, "sent": 0, "failed": 0, "skipped_reason": f"below_min_severity:{min_s}", "targets": []}

    ev_tpl_cfg = (ext.event_templates or {}).get(event_type)
    if isinstance(ev_tpl_cfg, str):
        ev_tpl_cfg = {"template_id": ev_tpl_cfg}
    elif not isinstance(ev_tpl_cfg, dict):
        ev_tpl_cfg = {}

    unique_uris, raw_count = _resolve_target_uris(ext, event_type, rule_params, ev_tpl_cfg, override_destinations)
    if raw_count == 0:
        logger.debug("PROACTIVE:EXT", f"Skipped '{event_type}': no_destinations configured.")
        return {"ok": True, "sent": 0, "failed": 0, "skipped_reason": "no_destinations", "targets": []}
    if not unique_uris:
        logger.debug("PROACTIVE:EXT", f"Aborted '{event_type}': {raw_count} target(s) unresolved.")
        return {"ok": False, "sent": 0, "failed": raw_count, "skipped_reason": "unresolved_contacts", "targets": []}

    subject = str(sse_payload.get("subject") or f"Hecos · {event_type}")
    message = str(sse_payload.get("text") or "").strip()
    if not message:
        logger.debug("PROACTIVE:EXT", f"Skipped '{event_type}': empty_message.")
        return {"ok": True, "sent": 0, "failed": 0, "skipped_reason": "empty_message", "targets": []}

    if override_template_id:
        tpl_id, tpl_src = override_template_id.strip(), "override"
    elif rule_params.get("ext_template_id"):
        tpl_id, tpl_src = str(rule_params.get("ext_template_id")).strip(), "rule.params"
    elif ev_tpl_cfg.get("template_id"):
        tpl_id, tpl_src = str(ev_tpl_cfg.get("template_id")).strip(), "event_templates"
    elif ext.default_template_id:
        tpl_id, tpl_src = str(ext.default_template_id).strip(), "default"
    else:
        tpl_id, tpl_src = "", "none"
    ts_val = str(sse_payload.get("ts") or "")
    tpl_vars: Dict[str, Any] = {
        "subject": subject,
        "title": subject,
        "message": message,
        "body": message,
        "text": message,
        "event": event_type,
        "alert_type": event_type,
        "severity": severity,
        "action": "Review in Hecos" if severity in ("important", "critical") else "None",
        "company": "Hecos",
        "ts": ts_val,
        "timestamp": ts_val,
    }
    if isinstance(ev_tpl_cfg.get("variables"), dict):
        tpl_vars.update(ev_tpl_cfg["variables"])
    if isinstance(rule_params.get("ext_variables"), dict):
        tpl_vars.update(rule_params["ext_variables"])
    if override_variables:
        tpl_vars.update(override_variables)

    dest_senders_map = dict(getattr(ext, "destination_senders", None) or {})
    default_mail_accounts: List[Optional[str]]
    if override_sender_accounts:
        default_mail_accounts, mail_src = list(override_sender_accounts), "override"
    elif isinstance(ev_tpl_cfg.get("sender_accounts"), list) and ev_tpl_cfg["sender_accounts"]:
        default_mail_accounts, mail_src = list(ev_tpl_cfg["sender_accounts"]), "event_templates"
    elif ext.default_mail_accounts:
        default_mail_accounts, mail_src = list(ext.default_mail_accounts), "default"
    else:
        default_mail_accounts, mail_src = [None], "primary"

    if str(override_sender_bot or "").strip():
        default_tg_bot, tg_src = str(override_sender_bot).strip(), "override"
    elif str(ev_tpl_cfg.get("sender_bot") or "").strip():
        default_tg_bot, tg_src = str(ev_tpl_cfg.get("sender_bot")).strip(), "event_templates"
    elif str(getattr(ext, "default_telegram_bot", "") or "").strip():
        default_tg_bot, tg_src = str(getattr(ext, "default_telegram_bot")).strip(), "default"
    else:
        default_tg_bot, tg_src = "", "primary"

    logger.debug(
        "PROACTIVE:EXT",
        f"Resolved '{event_type}': targets={unique_uris}, tpl='{tpl_id or 'none'}'({tpl_src}), "
        f"default_tg_bot='{default_tg_bot or 'primary'}'({tg_src}), default_mail_accounts={default_mail_accounts}({mail_src}).",
    )

    tools_fn = plugin_tools_getter or get_plugin_tools
    sent = 0
    failed = 0
    suppressed = 0
    last_block_reason = ""
    report_targets: List[Dict[str, Any]] = []

    for alias, uri in unique_uris:
        if ":" not in uri:
            failed += 1
            report_targets.append({"uri": uri, "ok": False, "error": "invalid_uri"})
            logger.debug("PROACTIVE:EXT", f"Invalid URI skipped: '{uri}' (alias='{alias}').")
            continue
        plugin_tag, addr = uri.split(":", 1)
        plugin_tag = plugin_tag.upper().strip()
        addr = addr.strip()

        dest_sender = dict(dest_senders_map.get(alias) or {}) if alias else {}
        if not override_sender_accounts and isinstance(dest_sender.get("mail_accounts"), list) and dest_sender["mail_accounts"]:
            eff_mail_accounts: List[Optional[str]] = list(dest_sender["mail_accounts"])
            eff_mail_src = f"destination_senders[{alias}]"
        else:
            eff_mail_accounts = default_mail_accounts
            eff_mail_src = mail_src
        if str(override_sender_bot or "").strip():
            eff_tg_bot, eff_tg_src = str(override_sender_bot).strip(), "override"
        elif str(dest_sender.get("telegram_bot") or "").strip():
            eff_tg_bot, eff_tg_src = str(dest_sender["telegram_bot"]).strip(), f"destination_senders[{alias}]"
        else:
            eff_tg_bot, eff_tg_src = default_tg_bot, tg_src

        tools = tools_fn(plugin_tag)
        if tools is None:
            failed += 1
            report_targets.append({"uri": uri, "ok": False, "error": f"{plugin_tag}_not_installed_or_offline"})
            logger.warning(f"[PROACTIVE:EXT] Plugin '{plugin_tag}' unavailable for '{uri}'.")
            continue

        try:
            if plugin_tag == "MAIL" and hasattr(tools, "send_email"):
                mail_subject, mail_body, is_html = apply_template(
                    tpl_id, subject, message, tpl_vars, target_channel="email"
                )
                if not force_send:
                    allowed, block_reason = guard.check_allowed(
                        channel="MAIL",
                        event_type=event_type,
                        target=addr,
                        severity=severity,
                        subject=mail_subject,
                        body=mail_body,
                        anti_spam_cfg=anti_spam_cfg,
                    )
                    if not allowed:
                        suppressed += 1
                        last_block_reason = block_reason
                        logger.info(f"[PROACTIVE:EXT:GUARD] Suppressed MAIL '{event_type}' -> '{addr}' ({block_reason}).")
                        report_targets.append({"uri": uri, "alias": alias, "ok": False, "suppressed": True, "error": block_reason})
                        continue
                for acc_id in eff_mail_accounts:
                    ts_send = time.monotonic()
                    res = tools.send_email(
                        to=addr, subject=mail_subject, body=mail_body,
                        is_html=is_html, account_id=acc_id or None,
                    )
                    dt_ms = (time.monotonic() - ts_send) * 1000.0
                    res_str = str(res or "").strip()
                    ok_flag = res if isinstance(res, bool) else (bool(res_str) and not res_str.startswith(("⚠️", "❌", "ERROR", "Error")))
                    sent += 1 if ok_flag else 0
                    failed += 0 if ok_flag else 1
                    if ok_flag:
                        guard.record_success(channel="MAIL", event_type=event_type, target=addr, subject=mail_subject, body=mail_body)
                    elif not force_send:
                        guard.record_failure(channel="MAIL", error_text=res_str, anti_spam_cfg=anti_spam_cfg)
                    logger.debug(
                        "PROACTIVE:EXT",
                        f"MAIL alias='{alias}' to='{addr}' account='{acc_id or 'default'}'({eff_mail_src}) "
                        f"is_html={is_html} ok={ok_flag} elapsed={dt_ms:.0f}ms res='{res_str[:100]}'",
                    )
                    report_targets.append({
                        "uri": uri, "alias": alias, "sender": acc_id or "default",
                        "account_id": acc_id or "default",
                        "ok": ok_flag, "error": "" if ok_flag else res_str[:180],
                    })
            elif plugin_tag == "MESSENGER" and hasattr(tools, "send_message"):
                platform, recipient = addr.split(":", 1) if ":" in addr else ("telegram", addr)
                plat_low = platform.strip().lower()
                _subj, msg_body, _is_html = apply_template(
                    tpl_id, subject, message, tpl_vars, target_channel=plat_low
                )
                if not force_send:
                    allowed, block_reason = guard.check_allowed(
                        channel="MESSENGER",
                        event_type=event_type,
                        target=f"{plat_low}:{recipient.strip()}",
                        severity=severity,
                        subject=_subj,
                        body=msg_body,
                        anti_spam_cfg=anti_spam_cfg,
                    )
                    if not allowed:
                        suppressed += 1
                        last_block_reason = block_reason
                        logger.info(f"[PROACTIVE:EXT:GUARD] Suppressed MESSENGER({plat_low}) '{event_type}' -> '{recipient.strip()}' ({block_reason}).")
                        report_targets.append({"uri": uri, "alias": alias, "ok": False, "suppressed": True, "error": block_reason})
                        continue
                send_kwargs: Dict[str, Any] = {
                    "to": recipient.strip(),
                    "text": msg_body,
                    "platform": plat_low,
                    "skip_default_template": True,
                }
                if plat_low == "telegram" and eff_tg_bot:
                    send_kwargs["bot_name"] = eff_tg_bot
                ts_send = time.monotonic()
                res = tools.send_message(**send_kwargs)
                dt_ms = (time.monotonic() - ts_send) * 1000.0
                res_str = str(res or "").strip()
                ok_flag = bool(res_str) and not res_str.startswith(("❌", "⚠️", "ERROR", "Error"))
                sent += 1 if ok_flag else 0
                failed += 0 if ok_flag else 1
                if ok_flag:
                    guard.record_success(channel="MESSENGER", event_type=event_type, target=f"{plat_low}:{recipient.strip()}", subject=_subj, body=msg_body)
                elif not force_send:
                    guard.record_failure(channel="MESSENGER", error_text=res_str, anti_spam_cfg=anti_spam_cfg)
                sender_lbl = eff_tg_bot if (plat_low == "telegram" and eff_tg_bot) else "default"
                logger.debug(
                    "PROACTIVE:EXT",
                    f"MESSENGER({plat_low}) alias='{alias}' to='{recipient.strip()}' sender='{sender_lbl}'({eff_tg_src if plat_low == 'telegram' else 'platform'}) "
                    f"ok={ok_flag} elapsed={dt_ms:.0f}ms res='{res_str[:100]}'",
                )
                report_targets.append({
                    "uri": uri,
                    "alias": alias,
                    "sender": sender_lbl,
                    "ok": ok_flag,
                    "error": "" if ok_flag else res_str[:180],
                })
            else:
                failed += 1
                report_targets.append({"uri": uri, "ok": False, "error": f"unsupported_plugin:{plugin_tag}"})
                logger.debug("PROACTIVE:EXT", f"Unsupported plugin '{plugin_tag}' for '{uri}'.")
        except Exception as exc:
            failed += 1
            if not force_send:
                guard.record_failure(channel=plugin_tag, error_text=str(exc), anti_spam_cfg=anti_spam_cfg)
            report_targets.append({"uri": uri, "ok": False, "error": str(exc)[:180]})
            logger.warning(f"[PROACTIVE:EXT] Dispatch failed for '{uri}': {exc}")

    total_ms = (time.monotonic() - t0) * 1000.0
    logger.debug(
        "PROACTIVE:EXT",
        f"Dispatch done: event='{event_type}', sent={sent}, failed={failed}, suppressed={suppressed}, total_elapsed={total_ms:.0f}ms.",
    )
    skip_reason = last_block_reason if (sent == 0 and failed == 0 and suppressed > 0) else ""
    return {"ok": sent > 0 or failed == 0, "sent": sent, "failed": failed, "suppressed": suppressed, "skipped_reason": skip_reason, "targets": report_targets}
