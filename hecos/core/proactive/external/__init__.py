"""External Notifications (`notifications_ext`) subpackage for Proactive Companion."""
from hecos.core.proactive.external.contacts_resolver import (
    extract_contact_channels,
    parse_contact_spec,
    resolve_contact_uri,
)
from hecos.core.proactive.external.dispatcher import (
    dispatch_external_notification,
    get_plugin_tools,
)
from hecos.core.proactive.external.options import (
    list_external_options,
    migrate_legacy_notifications_toml,
)
from hecos.core.proactive.external.overview import build_messaging_overview
from hecos.core.proactive.external.template_renderer import (
    apply_template,
    load_templates_store,
)

__all__ = [
    "apply_template",
    "build_messaging_overview",
    "dispatch_external_notification",
    "extract_contact_channels",
    "get_plugin_tools",
    "list_external_options",
    "load_templates_store",
    "migrate_legacy_notifications_toml",
    "parse_contact_spec",
    "resolve_contact_uri",
]
