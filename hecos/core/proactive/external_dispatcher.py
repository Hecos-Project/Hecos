"""
hecos/core/proactive/external_dispatcher.py
Backward-compatible facade re-exporting the modular `hecos.core.proactive.external` package.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from hecos.core.proactive.config.schema import CompanionConfig
from hecos.core.proactive.external.contacts_resolver import (
    extract_contact_channels as _extract_contact_channels,
    parse_contact_spec as _parse_contact_spec,
    resolve_contact_uri as _resolve_contact_uri,
)
from hecos.core.proactive.external.dispatcher import (
    dispatch_external_notification as _dispatch_impl,
    get_plugin_tools as _get_plugin_tools,
)
from hecos.core.proactive.external.options import (
    list_external_options,
    migrate_legacy_notifications_toml,
)
from hecos.core.proactive.external.template_renderer import (
    apply_template as _apply_template,
    load_templates_store as _load_templates_store,
)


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
) -> Dict[str, Any]:
    """Facade forwarding to `external.dispatcher` while preserving `_get_plugin_tools` monkeypatch hook."""
    return _dispatch_impl(
        sse_payload,
        cfg_override=cfg_override,
        override_destinations=override_destinations,
        override_template_id=override_template_id,
        override_variables=override_variables,
        override_sender_accounts=override_sender_accounts,
        override_sender_bot=override_sender_bot,
        force_send=force_send,
        plugin_tools_getter=_get_plugin_tools,
    )


__all__ = [
    "_apply_template",
    "_extract_contact_channels",
    "_get_plugin_tools",
    "_load_templates_store",
    "_parse_contact_spec",
    "_resolve_contact_uri",
    "dispatch_external_notification",
    "list_external_options",
    "migrate_legacy_notifications_toml",
]
