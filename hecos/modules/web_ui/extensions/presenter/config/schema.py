from typing import List, Set
from pydantic import BaseModel, ConfigDict, Field


COMMENT_EVENT_TYPES: Set[str] = {
    "user_comment",
    "ai_comment",
    "message_exchange",
    "persona_switched",
    "new_chat",
    "coach_advice",
    "coach_evaluation",
    "search_commentary",
}

SEARCH_EVENT_TYPES: Set[str] = {
    "search_milestone",
    "search_commentary",
}


def resolve_presenter_mode(notifications_enabled: bool, commentary_enabled: bool) -> str:
    """Resolve one of: 'off' | 'notifications' | 'comments' | 'both'."""
    n = bool(notifications_enabled)
    c = bool(commentary_enabled)
    if n and c:
        return "both"
    if n:
        return "notifications"
    if c:
        return "comments"
    return "off"


def should_engine_run(cfg: "PresenterConfig") -> bool:
    """Return True whenever any Presenter channel (notifications or AI commentary) is active."""
    if not getattr(cfg, "enabled", True):
        return False
    return bool(
        getattr(cfg, "notifications_enabled", True)
        or getattr(cfg, "search_notifications_enabled", True)
        or getattr(cfg, "commentary_on_messages", False)
        or getattr(cfg, "commentary_on_search", False)
    )


class PresenterVoiceConfig(BaseModel):
    enabled: bool = False
    preset_id: str = "" # Uses global presets to set up cloud capabilities
    events: List[str] = Field(default_factory=lambda: ["persona_switched", "new_chat"])
    persona_self_intro: bool = True
    max_tokens: int = 60
    timeout_s: int = 8
    rate_per_min: int = 3

class PresenterFeedConfig(BaseModel):
    persist: bool = True
    max_items: int = 50
    max_file_mb: int = 5
    backups: int = 3

class PresenterUIConfig(BaseModel):
    model_config = ConfigDict(extra='ignore')

    save_ui: bool = False
    max_lines: int = Field(default=4, ge=1, le=500)
    height_px: int = Field(default=0, ge=0, le=2000)


class PresenterConfig(BaseModel):
    model_config = ConfigDict(extra='ignore')

    enabled: bool = True
    notifications_enabled: bool = True
    search_notifications_enabled: bool = True
    allow_commands: bool = False
    panel_default: str = "collapsed"
    feed_style: str = "console"  # "console" (compact Console Pro) | "cards" (airy Event Feed)
    token_style: str = "terminal"  # "terminal" (Linux TTY / IDE) | "subtle" (flat minimal) | "chips" (classic glowing badges)
    briefing_on_new_chat: bool = True
    briefing_sections: List[str] = Field(default_factory=lambda: ["system", "backend", "persona", "tips"])
    install_guide_announcements: bool = True
    tip_of_day_enabled: bool = True
    tip_of_day_interval_hours: int = Field(default=24, ge=1, le=168)
    toast_seconds: int = 5
    
    live_commentary: bool = True
    commentary_on_messages: bool = True
    commentary_on_search: bool = True
    commentary_mode: str = "full"  # "full" = comment user + AI separately, "exchange" = comment only after AI response
    verbosity: str = "normal"
    log_level: str = "warning"
    custom_instructions: str = ""

    voice: PresenterVoiceConfig = Field(default_factory=PresenterVoiceConfig)
    feed: PresenterFeedConfig = Field(default_factory=PresenterFeedConfig)
    ui: PresenterUIConfig = Field(default_factory=PresenterUIConfig)

    @property
    def chat_mode(self) -> str:
        if not self.enabled:
            return "off"
        return resolve_presenter_mode(self.notifications_enabled, self.commentary_on_messages)

    @property
    def search_mode(self) -> str:
        if not self.enabled:
            return "off"
        return resolve_presenter_mode(self.search_notifications_enabled, self.commentary_on_search)


