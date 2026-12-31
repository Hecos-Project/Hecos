"""
security_guards.py
────────────────────────────────────────────────────────────────────────────
Hecos WebUI — Configurable Remote-Access & Auth Security Guards

All hardening features default to ON (safe for LAN and WAN) and can be toggled
individually in Central Hub -> Web Server (`plugins.WEB_UI.*`) when temporary
testing friction-free access is desired:
  - strict_internal_backup_auth  (default: True)
  - require_auth_media_endpoints (default: True)
  - login_rate_limit_enabled     (default: True)
  - trust_proxy_headers          (default: False)

`flask_secret_key` is always auto-generated securely if missing or set to the
legacy hardcoded default (zero UX friction).
────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import hmac
import os
import secrets
import sys
import threading
import time
from typing import Dict, List, Tuple

_LEGACY_DEFAULT_SECRET = "hecos_default_secret_key_84nd"
_LOCAL_ADDRS = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}

_RATE_LOCK = threading.Lock()
_FAILED_LOGINS: Dict[str, List[float]] = {}
_LOCKED_UNTIL: Dict[str, float] = {}

MAX_LOGIN_ATTEMPTS = 5
LOGIN_WINDOW_SECONDS = 300.0   # 5 minutes
LOGIN_LOCKOUT_SECONDS = 60.0   # 1 minute temporary lockout


def _bool_opt(webui_cfg: dict | None, key: str, default: bool) -> bool:
    val = (webui_cfg or {}).get(key, default)
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() not in ("false", "0", "no", "off")


def get_internal_backup_token() -> str:
    """Return a process-local cryptographically random token for internal backup calls."""
    tok = getattr(sys, "_hecos_internal_backup_token", "")
    if not tok:
        tok = secrets.token_urlsafe(32)
        setattr(sys, "_hecos_internal_backup_token", tok)
    return tok


def is_valid_internal_backup_request(req, webui_cfg: dict | None = None) -> bool:
    """
    Verify an `X-Hecos-Internal: backup` bypass request.
    When `strict_internal_backup_auth` is ON (default): requires loopback/in-process
    origin AND a valid process-local `X-Hecos-Internal-Token` header.
    """
    if req.headers.get("X-Hecos-Internal") != "backup":
        return False

    if not _bool_opt(webui_cfg, "strict_internal_backup_auth", True):
        return True

    remote = (req.remote_addr or "").strip()
    if remote and remote not in _LOCAL_ADDRS:
        return False

    provided = req.headers.get("X-Hecos-Internal-Token", "")
    expected = get_internal_backup_token()
    return bool(provided) and hmac.compare_digest(provided, expected)


def is_auth_required_for_media(webui_cfg: dict | None = None) -> bool:
    return _bool_opt(webui_cfg, "require_auth_media_endpoints", True)


def is_login_rate_limit_enabled(webui_cfg: dict | None = None) -> bool:
    return _bool_opt(webui_cfg, "login_rate_limit_enabled", True)


def get_client_ip(req, webui_cfg: dict | None = None) -> str:
    """
    Return the client IP. Only trusts `X-Forwarded-For` when
    `trust_proxy_headers` is explicitly enabled (behind a trusted reverse proxy).
    """
    if _bool_opt(webui_cfg, "trust_proxy_headers", False):
        xff = (req.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        if xff:
            return xff
    return (req.remote_addr or "").strip()


def _secret_key_file_path(cfg_mgr=None) -> str:
    """Return untracked local path for the persisted Flask secret key."""
    data_dir = None
    try:
        data_dir = getattr(cfg_mgr, "data_dir", None)
    except Exception:
        data_dir = None
    if not data_dir:
        try:
            from hecos.core.constants import CONFIG_DIR
            data_dir = os.path.join(CONFIG_DIR, "data")
        except Exception:
            data_dir = os.path.join(os.getcwd(), "hecos", "config", "data")
    return os.path.join(str(data_dir), "flask_secret.key")


def ensure_flask_secret_key(cfg_mgr, logger=None) -> str:
    """
    Ensure Flask uses a strong random secret key persisted locally across restarts
    (in gitignored `hecos/config/data/flask_secret.key`, never in tracked system.yaml).
    """
    try:
        key_path = _secret_key_file_path(cfg_mgr)

        # 1. Read persisted local secret key file (survives restarts + Pydantic save)
        if os.path.isfile(key_path):
            try:
                with open(key_path, "r", encoding="utf-8") as fh:
                    stored = fh.read().strip()
                if stored and stored != _LEGACY_DEFAULT_SECRET and len(stored) >= 32:
                    return stored
            except Exception as read_err:
                if logger:
                    logger.warning(f"[WebUI Security] Could not read '{key_path}': {read_err}")

        # 2. One-time migration if a valid key existed in memory / legacy config
        current = ""
        try:
            sys_cfg = (getattr(cfg_mgr, "config", None) or {}).get("system", {}) or {}
            current = str(sys_cfg.get("flask_secret_key") or "").strip()
        except Exception:
            current = ""

        key = current if (current and current != _LEGACY_DEFAULT_SECRET and len(current) >= 32) else secrets.token_hex(32)

        # 3. Persist locally (atomic write, owner-only best effort)
        try:
            os.makedirs(os.path.dirname(key_path), exist_ok=True)
            tmp_path = key_path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as fh:
                fh.write(key)
            try:
                os.chmod(tmp_path, 0o600)
            except Exception:
                pass
            os.replace(tmp_path, key_path)
            if logger:
                logger.info(f"[WebUI Security] Persisted strong Flask secret key to local file: {os.path.basename(key_path)}")
        except Exception as save_err:
            if logger:
                logger.warning(f"[WebUI Security] Generated Flask secret key in memory (could not persist): {save_err}")
        return key
    except Exception:
        return secrets.token_hex(32)


def check_login_rate_limit(ip: str, webui_cfg: dict | None = None) -> Tuple[bool, int]:
    """
    Check if `ip` is temporarily locked out from /login.
    Returns (is_allowed, retry_after_seconds).
    """
    if not is_login_rate_limit_enabled(webui_cfg):
        return True, 0
    key = (ip or "unknown").strip()
    now = time.monotonic()
    with _RATE_LOCK:
        until = _LOCKED_UNTIL.get(key, 0.0)
        if until > now:
            return False, max(1, int(round(until - now)))
        if key in _LOCKED_UNTIL:
            _LOCKED_UNTIL.pop(key, None)
    return True, 0


def record_login_failure(ip: str, webui_cfg: dict | None = None) -> Tuple[bool, int]:
    """
    Record a failed login attempt for `ip`.
    Returns (now_locked, retry_after_seconds).
    """
    if not is_login_rate_limit_enabled(webui_cfg):
        return False, 0
    key = (ip or "unknown").strip()
    now = time.monotonic()
    cutoff = now - LOGIN_WINDOW_SECONDS
    with _RATE_LOCK:
        attempts = [t for t in _FAILED_LOGINS.get(key, []) if t >= cutoff]
        attempts.append(now)
        _FAILED_LOGINS[key] = attempts
        if len(attempts) >= MAX_LOGIN_ATTEMPTS:
            _LOCKED_UNTIL[key] = now + LOGIN_LOCKOUT_SECONDS
            _FAILED_LOGINS.pop(key, None)
            return True, int(LOGIN_LOCKOUT_SECONDS)
    return False, 0


def clear_login_failures(ip: str) -> None:
    key = (ip or "unknown").strip()
    with _RATE_LOCK:
        _FAILED_LOGINS.pop(key, None)
        _LOCKED_UNTIL.pop(key, None)
