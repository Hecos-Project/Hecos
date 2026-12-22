"""
package_schema.py
─────────────────────────────────────────────────────────────────────────────
Hecos Package Manager — hpkg_manifest.json Schema

Every .hpkg zip must contain an hpkg_manifest.json at its root that
conforms to this schema. Pydantic is used for validation so that error
messages are clear for third-party developers.

Package types and their default install destinations:
  core_module → hecos/hpm/<id>/           (Level 1 — built-in, not removable)
  plugin      → hecos/hpm/<id>/           (Level 2 — single-responsibility, reactive)
  generic_module → hecos/hpm/<id>/        (Level 2 — generic package without specific classification)
  library     → hecos/hpm/libraries/<id>/ (Level 3 — resource/asset pack, no direct user action)
  extension   → hecos/hpm/<id>/           (Level 4 — child of a plugin or core module)
  app         → hecos/hpm/<id>/           (Level 5 — autonomous, has its own full UI)
  widget      → (web_ui/extensions only)  (Level 6 — Control Room widget, no backend)
  persona     → hecos/personas/<id>/      (Level 7 — installable AI personality)
  theme       → hecos/themes/<id>/        (Level 8 — CSS/UI theme pack)
  skill_pack  → hecos/hpm/<id>/          (Level 9 — additional HDCS command pack)
─────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

from typing import List, Optional, Dict, Any, Union
from pydantic import BaseModel, Field, field_validator, model_validator


# ── Config Panel Descriptor ─────────────────────────────────────────────────

class ConfigPanelDescriptor(BaseModel):
    """Describes how to inject a configuration panel for this package."""

    tab_id: str = Field(..., description="Unique ID of the tab, e.g. 'my_plugin'")
    tab_label: str = Field(..., description="Human-readable label shown in the nav")
    tab_icon: str = Field("fa-cube", description="FontAwesome icon class, e.g. 'fa-envelope'")

    # Paths INSIDE the .hpkg zip (not absolute filesystem paths)
    template_file: str = Field(
        ...,
        description="Path inside the zip to the HTML fragment, e.g. 'web_ui/templates/config_myplugin.html'"
    )
    js_file: Optional[str] = Field(
        None,
        description="Path inside the zip to the JS file (legacy, single-file). Use js_files for multi-module panels."
    )
    js_files: Optional[List[str]] = Field(
        None,
        description=(
            "Ordered list of JS file paths inside the zip. "
            "Loaded sequentially by the Central Hub. "
            "Takes priority over js_file when present."
        )
    )
    css_file: Optional[str] = Field(
        None,
        description="Optional path to a CSS file inside the zip"
    )

    @model_validator(mode="after")
    def _normalise_js_files(self) -> "ConfigPanelDescriptor":
        """
        Backward-compat normalisation:
        - If js_files is not set but js_file is, wrap js_file in a list.
        - If both are set, js_files takes priority (js_file is ignored).
        - Consumers should always read js_files; js_file is kept for legacy.
        """
        if not self.js_files:
            if self.js_file:
                self.js_files = [self.js_file]
        return self
    
    category: Optional[str] = Field(
        "SYSTEM",
        description="Category in the Central Hub (INTELLIGENCE, MULTIMEDIA, CONNECTIVITY, RESOURCES, AUTOMATION, SYSTEM)"
    )
    
    api_routes_file: Optional[str] = Field(
        None,
        description="Path inside zip to a .py file exporting init_plugin_routes()"
    )
    
    config_api_get: Optional[str] = Field(None, description="GET endpoint for config JSON")
    config_api_post: Optional[str] = Field(None, description="POST endpoint for config JSON")

    class Config:
        extra = "allow"


# ── Capabilities Descriptor ────────────────────────────────────────────────

class CapabilitiesDescriptor(BaseModel):
    """Auto-generated capabilities block produced by the HPM Builder."""

    llm_tools: List[str] = Field(default_factory=list)
    slash_commands: List[str] = Field(default_factory=list)
    has_widget: bool = False
    has_config_panel: bool = False
    has_api_routes: bool = False
    has_system_calls: bool = False
    syscall_notes: str = ""
    notes: str = ""

    class Config:
        extra = "allow"


class GuideDescriptor(BaseModel):
    """Official quick-reference guide metadata for Package Library, Config Hub & Presenter."""

    guide_html: str = Field(
        "",
        description="Optional relative path inside the package to a specialist HTML guide (e.g. 'docs/guide.html')."
    )
    shortcuts: List[str] = Field(
        default_factory=list,
        description="Keyboard or OS shortcuts provided by this module (e.g. 'Ctrl+Alt+Space — Read selection')."
    )
    voice_examples: List[str] = Field(
        default_factory=list,
        description="Representative voice / chat prompts that invoke this module's tools."
    )
    tips: List[str] = Field(
        default_factory=list,
        description="Official usage highlights shown on install and rotated in Presenter Tip of the Day."
    )

    class Config:
        extra = "allow"


# ── Widget Descriptor ───────────────────────────────────────────────────────

class WidgetDescriptor(BaseModel):
    """Describes a sidebar/control room widget bundled with this package."""

    id: str = Field(
        ...,
        description="Unique ID of the widget extension (e.g. 'webcam_widget')"
    )
    extension_path: str = Field(
        ...,
        description="Path inside zip to the extension directory, e.g. 'web_ui/extensions/my_widget/'"
    )


# ── Main Package Manifest ────────────────────────────────────────────────────

class HpkgManifest(BaseModel):
    """
    Root manifest schema for a .hpkg package.

    Example hpkg_manifest.toml:
    id = "mail"
        "name": "Hecos Mail",
        "version": "1.0.0",
        "hecos_min_version": "0.34.0",
        "type": "plugin",
        "author": "Hecos Team",
        "description": "Full-featured email plugin.",
        "target_dir": "plugins",
        "plugin_dir": "plugin/",
        "config_panel": { ... },
        "widgets": [],
    dependencies = []
    pip_requirements = ["imapclient>=2.3"]

    [config_panel]
    tab_id = "mail"
    tab_label = "Mail"
    tab_icon = "fa-envelope"
    template_file = "web_ui/templates/config_mail.html"
    js_file = "web_ui/static/js/mail_panel.js"
    """

    # Identity
    manifest_version: str = Field("1", description="Version of the manifest schema itself")
    id: str = Field(..., description="Unique package identifier (slug, no spaces)")
    name: str = Field(..., description="Human-readable package name")
    version: str = Field(..., description="SemVer package version, e.g. '1.0.0'")
    hecos_min_version: str = Field("0.1.0", description="Minimum Hecos version required")
    hecos_max_version: Optional[str] = Field(None, description="Maximum Hecos version supported")
    type: str = Field(
        "plugin",
        description=(
            "Package type (e.g. core_module, plugin, generic_module, app, widget, etc.). "
            "Can be any string; unknown types will be installed in hpm/<type>s."
        )
    )
    category: str = Field(
        "",
        description="Store/Builder category for the package. If left empty, it will be inferred dynamically."
    )
    author: str = Field("Unknown", description="Author name or organization")
    description: str = Field("", description="Short description of what this package does")

    # Install targets
    target_dir: Optional[str] = Field(
        None,
        description="Root dir to copy plugin/module code into. If None, uses system defaults."
    )
    plugin_dir: Optional[str] = Field(
        None,
        description="Path inside zip to the plugin/module code folder. Defaults to '<id>/'"
    )

    # Optional WebUI assets
    config_panel: Optional[ConfigPanelDescriptor] = Field(
        None,
        description="Config panel tab descriptor. If present, a tab is injected in the Central Hub."
    )
    widgets: List[WidgetDescriptor] = Field(
        default_factory=list,
        description="List of sidebar/control room widgets bundled with this package"
    )
    
    # Store & Documentation
    readme: str = Field(
        "README.md",
        description="Path inside zip to the markdown documentation file. Mandatory for Store."
    )
    readme_url: Optional[str] = Field(
        None,
        description="Optional URL to a raw markdown file for Store preview."
    )
    changelog: Optional[str] = Field(
        None,
        description="Path inside zip to the changelog markdown file."
    )
    repository_url: Optional[str] = Field(
        None,
        description="URL to the package's source code repository."
    )
    homepage: Optional[str] = Field(
        None,
        description="URL to the package's homepage."
    )
    license: str = Field(
        "MIT",
        description="License of the package."
    )
    keywords: List[str] = Field(
        default_factory=list,
        description="List of keywords to help search for this package in the Store."
    )
    
    icon_url: Optional[str] = Field(
        None,
        description="Optional URL to an icon image for the package (used in Store)"
    )
    screenshots: List[str] = Field(
        default_factory=list,
        description="Optional list of screenshot URLs showcasing the package (used in Store)"
    )

    # Dependencies
    dependencies: Union[List[str], Dict[str, str]] = Field(
        default_factory=list,
        description="List of other hpkg IDs or Dict of ID -> constraint that must be installed first"
    )
    optional_dependencies: Union[List[str], Dict[str, str]] = Field(
        default_factory=list,
        description="List/Dict of other hpkg IDs that enhance this package but are NOT required"
    )
    pip_requirements: List[str] = Field(
        default_factory=list,
        description="List of pip requirements (same syntax as requirements.txt)"
    )
    pip_isolation: str = Field(
        "shared",
        description="Isolation strategy for pip requirements: 'shared' (default) or 'isolated'"
    )
    pip_requirements_locked: Dict[str, Dict[str, str]] = Field(
        default_factory=dict,
        description="Locked pip requirements mapping package name to version and sha256"
    )

    # Runtime info (extracted into manifest.json for module_scanner)
    tag: Optional[str] = Field(
        None,
        description="Runtime plugin tag (e.g., 'MAIL'). If omitted, defaults to uppercase ID."
    )
    lazy_load: bool = Field(
        True,
        description="Whether this plugin should be lazy loaded at runtime."
    )
    is_class_based: bool = Field(
        True,
        description="Whether the plugin uses the modern class-based structure."
    )
    commands: Dict[str, str] = Field(
        default_factory=dict,
        description="Map of command names to short descriptions for LLM routing."
    )
    tool_schema: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="List of OpenAI function schemas this plugin provides."
    )
    slash_commands: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="List of slash commands this plugin registers in chat."
    )

    # Configuration integration (Deprecated in 0.40+)
    config_defaults: Dict[str, Any] = Field(
        default_factory=dict,
        description="Deprecated. Use HPMBaseConfigManager (Pydantic+TOML) instead."
    )

    # Integrity
    checksum_sha256: Optional[str] = Field(
        None,
        description="Optional SHA-256 checksum of the .hpkg file itself (without this field). For future signature verification."
    )
    file_hashes: Dict[str, str] = Field(
        default_factory=dict,
        description="SHA-256 hashes of all files in the package. Used for signature verification."
    )

    # Stub fields — reserved for future features
    signature: Optional[str] = Field(
        None,
        description="[FUTURE] Cryptographic signature of the package. Not enforced in this version."
    )
    remote_registry_url: Optional[str] = Field(
        None,
        description="[FUTURE] URL of the remote registry this package was fetched from."
    )

    # Capabilities (auto-generated by HPM Builder)
    capabilities: Optional[CapabilitiesDescriptor] = Field(
        None,
        description="Auto-generated capabilities block. Populated by HPM Builder."
    )

    # Official Guide & Presenter Tips
    guide: Optional[GuideDescriptor] = Field(
        None,
        description="Official Quick Reference metadata (guide_html, shortcuts, voice_examples, tips)."
    )

    # Extra metadata passthrough
    extra: Dict[str, Any] = Field(
        default_factory=dict,
        description="Any extra metadata. Preserved but not used by the installer."
    )

    @field_validator("id")
    @classmethod
    def id_must_be_slug(cls, v: str) -> str:
        import re
        if not re.match(r"^[a-z0-9_\-\.]+$", v):
            raise ValueError(f"Package id '{v}' must be lowercase alphanumeric with underscores/hyphens/dots only.")
        return v


    @field_validator("version", "hecos_min_version")
    @classmethod
    def version_must_be_semver(cls, v: str) -> str:
        import re
        if not re.match(r"^\d+\.\d+(\.\d+)?", v):
            raise ValueError(f"Version '{v}' is not a valid SemVer string.")
        return v
