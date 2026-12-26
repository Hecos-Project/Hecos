"""
instance_guard.py
────────────────────────────────────────────────────────────────────────────
Hecos WebUI — Single-Window / Single-Browser Instance Guard (Server-Side)

Tracks active browser profiles (identified via an HttpOnly `hecos_client_id`
cookie shared across all tabs of the same browser profile: Chat, Hub, Home,
Drive, Net Search, Flows, Workspace, Presenter).

Because different browsers (e.g. Chrome vs Edge) and separate Chrome profiles
(e.g. Chrome CDP `--user-data-dir=.../hecos_browser_profile` vs normal Chrome)
do not share BroadcastChannel/localStorage, arbitration is coordinated here
on the server side and paired with instant SSE eviction notifications.
────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import hashlib
import json
import re
import socket
import threading
import time
import urllib.request
from typing import Any, Dict, Optional, Set

CLIENT_TTL_SECONDS = 20.0
PENDING_RELEASE_GRACE_SECONDS = 3.5
EVICTION_TTL_SECONDS = 180.0
CDP_CACHE_TTL_SECONDS = 1.5
HOST_IPS_CACHE_TTL_SECONDS = 30.0

_LOCK = threading.RLock()
_ACTIVE_CLIENTS: Dict[str, Dict[str, Any]] = {}
_EVICTED_CLIENTS: Dict[str, Dict[str, Any]] = {}
_OWNERS_BY_DEVICE: Dict[str, str] = {}
_CDP_CACHE: Dict[str, Any] = {"ts": 0.0, "port": None, "webui_port": None, "data": None}
_HOST_IPS_CACHE: Dict[str, Any] = {"ts": 0.0, "ips": set()}


def _normalize_ip(ip: str) -> str:
    s = (ip or "").strip()
    if s.startswith("::ffff:"):
        s = s[7:]
    return s


def _get_host_ips() -> Set[str]:
    """Return loopback + local host LAN IP addresses (cached 30s)."""
    now = time.monotonic()
    with _LOCK:
        if _HOST_IPS_CACHE["ips"] and (now - _HOST_IPS_CACHE["ts"]) < HOST_IPS_CACHE_TTL_SECONDS:
            return set(_HOST_IPS_CACHE["ips"])

    ips: Set[str] = {"127.0.0.1", "::1", "localhost", "0.0.0.0", ""}
    try:
        hostname = socket.gethostname()
        for addr in socket.gethostbyname_ex(hostname)[2]:
            ips.add(_normalize_ip(addr))
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.254.254.254", 1))
        ips.add(_normalize_ip(s.getsockname()[0]))
        s.close()
    except Exception:
        pass

    with _LOCK:
        _HOST_IPS_CACHE["ts"] = now
        _HOST_IPS_CACHE["ips"] = set(ips)
    return ips


def build_device_key(ip: str, platform: str) -> tuple[str, str, bool]:
    """
    Build a canonical per-device lock key.
    - All loopback/local-LAN accesses from the Hecos host PC normalize to
      `local_host` so Chrome CDP on localhost and normal Chrome on LAN IP still
      collide on the host PC.
    - Phones, tablets, and remote PCs get their own `ip|platform` key so
      multiple devices coexist freely while duplicate browsers on the SAME
      device are blocked.
    Returns (device_key, device_label, is_local_host).
    """
    norm_ip = _normalize_ip(ip)
    is_local = norm_ip in _get_host_ips()
    dev_ip = "local_host" if is_local else norm_ip
    plat = (platform or "Desktop").strip()
    key = f"{dev_ip}|{plat}"
    label = f"{'This PC (Host)' if is_local else norm_ip} · {plat}"
    return key, label, is_local


def client_tag(client_id: str) -> str:
    """Return a short non-secret identifier for SSE targeting."""
    if not client_id:
        return ""
    return hashlib.sha256(client_id.encode("utf-8", errors="ignore")).hexdigest()[:16]


def parse_user_agent(ua: str) -> Dict[str, str]:
    """Parse browser family, version, and OS/platform from User-Agent."""
    s = ua or ""
    browser = "Browser"
    version = ""
    platform = "Desktop"

    # Order matters because Edge/Opera/Brave include "Chrome" and Chrome includes "Safari"
    patterns = [
        ("Microsoft Edge", r"Edg(?:e|A|iOS)?/(\d+)"),
        ("Opera", r"(?:OPR|Opera)/(\d+)"),
        ("Vivaldi", r"Vivaldi/(\d+)"),
        ("Brave", r"Brave/(\d+)"),
        ("Mozilla Firefox", r"Firefox/(\d+)"),
        ("Google Chrome", r"Chrome/(\d+)"),
        ("Chromium", r"Chromium/(\d+)"),
        ("Safari", r"Version/(\d+).*Safari"),
    ]
    for name, pat in patterns:
        m = re.search(pat, s)
        if m:
            browser = name
            version = m.group(1)
            break

    if re.search(r"iPhone", s, re.I):
        platform = "iPhone (iOS)"
    elif re.search(r"iPad", s, re.I):
        platform = "iPad (iOS)"
    elif re.search(r"Android", s, re.I):
        platform = "Android"
    elif re.search(r"Windows NT", s, re.I):
        platform = "Windows"
    elif re.search(r"Mac OS X|Macintosh", s, re.I):
        platform = "macOS"
    elif re.search(r"CrOS", s, re.I):
        platform = "ChromeOS"
    elif re.search(r"Linux", s, re.I):
        platform = "Linux"

    label = f"{browser} {version}".strip() if version else browser
    return {
        "browser": browser,
        "version": version,
        "platform": platform,
        "label": f"{label} · {platform}",
        "is_chromium": browser in ("Google Chrome", "Chromium", "Microsoft Edge", "Opera", "Vivaldi", "Brave"),
    }


def probe_cdp_status(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """
    Probe the configured Chrome CDP port to determine whether an external CDP
    browser is running and whether it currently has a Hecos tab open.
    Result is briefly cached so 5s checkins stay cheap.
    """
    browser_cfg = (cfg or {}).get("plugins", {}).get("BROWSER", {}) or {}
    webui_cfg = (cfg or {}).get("plugins", {}).get("WEB_UI", {}) or {}

    try:
        cdp_port = int(browser_cfg.get("cdp_port", 9222) or 9222)
    except Exception:
        cdp_port = 9222

    try:
        webui_port = int(webui_cfg.get("port", 7070) or 7070)
    except Exception:
        webui_port = 7070

    engine_mode = str(browser_cfg.get("browser_engine_mode") or "cdp_mode").strip().lower()
    now = time.monotonic()

    with _LOCK:
        if (
            _CDP_CACHE["data"] is not None
            and _CDP_CACHE["port"] == cdp_port
            and _CDP_CACHE["webui_port"] == webui_port
            and (now - _CDP_CACHE["ts"]) < CDP_CACHE_TTL_SECONDS
        ):
            cached = dict(_CDP_CACHE["data"])
            cached["engine_mode"] = engine_mode
            return cached

    info: Dict[str, Any] = {
        "engine_mode": engine_mode,
        "port": cdp_port,
        "webui_port": webui_port,
        "active": False,
        "hecos_tab_count": 0,
        "hecos_urls": [],
        "total_tabs": 0,
        "browser_version": "",
    }

    # Probe /json/version quickly
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/version", timeout=0.35) as resp:
            if resp.status == 200:
                vdata = json.loads(resp.read().decode("utf-8", errors="ignore"))
                info["active"] = True
                info["browser_version"] = str(vdata.get("Browser") or "")
    except Exception:
        info["active"] = False

    if info["active"]:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/list", timeout=0.45) as resp:
                if resp.status == 200:
                    targets = json.loads(resp.read().decode("utf-8", errors="ignore"))
                    if isinstance(targets, list):
                        page_targets = [t for t in targets if isinstance(t, dict) and t.get("type") == "page"]
                        info["total_tabs"] = len(page_targets)
                        port_marker = f":{webui_port}"
                        hecos_urls = []
                        for t in page_targets:
                            u = str(t.get("url") or "")
                            if port_marker in u:
                                hecos_urls.append(u)
                        info["hecos_tab_count"] = len(hecos_urls)
                        info["hecos_urls"] = hecos_urls[:5]
        except Exception:
            pass

    with _LOCK:
        _CDP_CACHE["ts"] = now
        _CDP_CACHE["port"] = cdp_port
        _CDP_CACHE["webui_port"] = webui_port
        _CDP_CACHE["data"] = dict(info)

    return info


def _prune_locked(now: float) -> None:
    stale_cids = []
    for cid, rec in _ACTIVE_CLIENTS.items():
        # Clean dead tabs
        tabs = rec.get("tabs") or {}
        dead_tabs = [
            tid for tid, tinfo in tabs.items()
            if (now - tinfo.get("last_seen", 0.0)) > CLIENT_TTL_SECONDS
            or (
                tinfo.get("released_at")
                and (now - tinfo["released_at"]) > PENDING_RELEASE_GRACE_SECONDS
            )
        ]
        for tid in dead_tabs:
            tabs.pop(tid, None)

        if not tabs:
            if (now - rec.get("last_seen", 0.0)) > CLIENT_TTL_SECONDS:
                stale_cids.append(cid)
            elif rec.get("released_at") and (now - rec["released_at"]) > PENDING_RELEASE_GRACE_SECONDS:
                stale_cids.append(cid)

    for cid in stale_cids:
        _ACTIVE_CLIENTS.pop(cid, None)

    expired_ev = [
        cid for cid, rec in _EVICTED_CLIENTS.items()
        if (now - rec.get("evicted_at", 0.0)) > EVICTION_TTL_SECONDS
    ]
    for cid in expired_ev:
        _EVICTED_CLIENTS.pop(cid, None)

    # Reconcile per-device owner map
    for dev_key in list(_OWNERS_BY_DEVICE.keys()):
        owner_cid = _OWNERS_BY_DEVICE[dev_key]
        if owner_cid not in _ACTIVE_CLIENTS:
            same_dev = [
                c for c, r in _ACTIVE_CLIENTS.items()
                if r.get("device_key") == dev_key
            ]
            if same_dev:
                _OWNERS_BY_DEVICE[dev_key] = max(
                    same_dev,
                    key=lambda k: _ACTIVE_CLIENTS[k].get("last_seen", 0.0),
                )
            else:
                _OWNERS_BY_DEVICE.pop(dev_key, None)


def _serialize_client(cid: str, rec: Dict[str, Any], now: float) -> Dict[str, Any]:
    tabs = rec.get("tabs") or {}
    pages = sorted({str(t.get("page") or "webui") for t in tabs.values()})
    primary_page = rec.get("last_page") or (pages[0] if pages else "webui")
    age_s = max(0, int(round(now - rec.get("last_seen", now))))
    return {
        "client_tag": client_tag(cid),
        "device_key": rec.get("device_key", ""),
        "device_label": rec.get("device_label", ""),
        "is_local_host": bool(rec.get("is_local_host", False)),
        "browser": rec.get("browser", "Browser"),
        "browser_label": rec.get("browser_label", "Browser"),
        "platform": rec.get("platform", ""),
        "page": primary_page,
        "pages": pages,
        "tab_count": len(tabs),
        "user": rec.get("user", ""),
        "host": rec.get("host", ""),
        "ip": rec.get("ip", ""),
        "last_seen_seconds": age_s,
        "started_at": rec.get("started_at", now),
        "visibility": rec.get("visibility", "visible"),
    }


def _touch_client_locked(
    cid: str,
    *,
    tab_id: str,
    page: str,
    ua_info: Dict[str, str],
    device_key: str,
    device_label: str,
    is_local_host: bool,
    user: str,
    host: str,
    ip: str,
    visibility: str,
    now: float,
) -> Dict[str, Any]:
    rec = _ACTIVE_CLIENTS.get(cid)
    if rec is None:
        rec = {
            "started_at": now,
            "last_seen": now,
            "tabs": {},
        }
        _ACTIVE_CLIENTS[cid] = rec

    rec["last_seen"] = now
    rec["released_at"] = None
    rec["device_key"] = device_key
    rec["device_label"] = device_label
    rec["is_local_host"] = is_local_host
    rec["browser"] = ua_info["browser"]
    rec["browser_label"] = ua_info["label"]
    rec["platform"] = ua_info["platform"]
    rec["last_page"] = page or "webui"
    rec["user"] = user or rec.get("user", "")
    rec["host"] = host or rec.get("host", "")
    rec["ip"] = _normalize_ip(ip) or rec.get("ip", "")
    rec["visibility"] = visibility or "visible"

    tabs = rec.setdefault("tabs", {})
    tid = tab_id or f"default_{page}"
    tabs[tid] = {
        "page": page or "webui",
        "last_seen": now,
        "released_at": None,
        "visibility": visibility or "visible",
    }
    return rec


def is_single_window_enabled(cfg: Dict[str, Any]) -> bool:
    """Default ON (True) unless explicitly set to False in system config."""
    wui = (cfg or {}).get("plugins", {}).get("WEB_UI", {}) or {}
    val = wui.get("single_window_mode", True)
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() not in ("false", "0", "no", "off")


def checkin(
    *,
    cfg: Dict[str, Any],
    cid: str,
    tab_id: str,
    page: str,
    user_agent: str,
    user: str,
    host: str,
    ip: str,
    visibility: str = "visible",
    claim: bool = False,
) -> Dict[str, Any]:
    """
    Register or check the single-window lock scoped PER DEVICE (`device_key`).
    Different devices (PC, phone, tablet, remote laptop) coexist freely.
    Multiple browser profiles on the SAME device trigger 'conflict' / 'evicted'.
    Returns status: 'disabled' | 'owner' | 'conflict' | 'evicted'.
    """
    now = time.time()
    ua_info = parse_user_agent(user_agent)
    norm_ip = _normalize_ip(ip)
    device_key, device_label, is_local_host = build_device_key(norm_ip, ua_info["platform"])
    enabled = is_single_window_enabled(cfg)
    cdp = probe_cdp_status(cfg)

    self_info = {
        "client_tag": client_tag(cid),
        "device_key": device_key,
        "device_label": device_label,
        "is_local_host": is_local_host,
        "browser": ua_info["browser"],
        "browser_label": ua_info["label"],
        "platform": ua_info["platform"],
        "page": page or "webui",
        "user": user or "",
        "host": host or "",
        "ip": norm_ip,
    }

    if not enabled:
        with _LOCK:
            _prune_locked(now)
            _EVICTED_CLIENTS.clear()
            _touch_client_locked(
                cid, tab_id=tab_id, page=page, ua_info=ua_info,
                device_key=device_key, device_label=device_label, is_local_host=is_local_host,
                user=user, host=host, ip=norm_ip, visibility=visibility, now=now,
            )
            other_devices = len({r.get("device_key") for r in _ACTIVE_CLIENTS.values()} - {device_key})
        return {
            "ok": True,
            "enabled": False,
            "status": "disabled",
            "self_info": self_info,
            "other_devices": other_devices,
            "cdp": cdp,
        }

    with _LOCK:
        _prune_locked(now)
        owner_cid = _OWNERS_BY_DEVICE.get(device_key)

        # Explicit takeover: claim ownership ONLY on THIS device (never touch other devices!)
        if claim:
            evicted_tags = []
            if owner_cid and owner_cid != cid:
                evicted_tags.append(client_tag(owner_cid))
                _EVICTED_CLIENTS[owner_cid] = {
                    "evicted_at": now,
                    "device_key": device_key,
                    "by": dict(self_info),
                }
                _ACTIVE_CLIENTS.pop(owner_cid, None)

            for other_cid in list(_ACTIVE_CLIENTS.keys()):
                if other_cid != cid and _ACTIVE_CLIENTS[other_cid].get("device_key") == device_key:
                    tag = client_tag(other_cid)
                    if tag not in evicted_tags:
                        evicted_tags.append(tag)
                    _EVICTED_CLIENTS[other_cid] = {
                        "evicted_at": now,
                        "device_key": device_key,
                        "by": dict(self_info),
                    }
                    _ACTIVE_CLIENTS.pop(other_cid, None)

            _EVICTED_CLIENTS.pop(cid, None)
            rec = _touch_client_locked(
                cid, tab_id=tab_id, page=page, ua_info=ua_info,
                device_key=device_key, device_label=device_label, is_local_host=is_local_host,
                user=user, host=host, ip=norm_ip, visibility=visibility, now=now,
            )
            _OWNERS_BY_DEVICE[device_key] = cid
            other_devices = len(set(_OWNERS_BY_DEVICE.keys()) - {device_key})
            return {
                "ok": True,
                "enabled": True,
                "status": "owner",
                "claimed": True,
                "evicted_client_tag": evicted_tags[0] if evicted_tags else "",
                "evicted_client_tags": evicted_tags,
                "active": _serialize_client(cid, rec, now),
                "self_info": self_info,
                "other_devices": other_devices,
                "cdp": cdp,
            }

        # Check if this client was previously kicked by another browser on THIS SAME device
        ev_rec = _EVICTED_CLIENTS.get(cid)
        if ev_rec and ev_rec.get("device_key") == device_key and owner_cid and owner_cid != cid:
            owner_rec = _ACTIVE_CLIENTS.get(owner_cid)
            other_devices = len(set(_OWNERS_BY_DEVICE.keys()) - {device_key})
            return {
                "ok": True,
                "enabled": True,
                "status": "evicted",
                "evicted_by": ev_rec.get("by", {}),
                "active": _serialize_client(owner_cid, owner_rec, now) if owner_rec else ev_rec.get("by", {}),
                "self_info": self_info,
                "other_devices": other_devices,
                "cdp": cdp,
            }

        # If no owner on this device yet, or this client IS the owner -> keep/take silently
        if not owner_cid or owner_cid == cid:
            _EVICTED_CLIENTS.pop(cid, None)
            rec = _touch_client_locked(
                cid, tab_id=tab_id, page=page, ua_info=ua_info,
                device_key=device_key, device_label=device_label, is_local_host=is_local_host,
                user=user, host=host, ip=norm_ip, visibility=visibility, now=now,
            )
            _OWNERS_BY_DEVICE[device_key] = cid
            other_devices = len(set(_OWNERS_BY_DEVICE.keys()) - {device_key})
            return {
                "ok": True,
                "enabled": True,
                "status": "owner",
                "active": _serialize_client(cid, rec, now),
                "self_info": self_info,
                "other_devices": other_devices,
                "cdp": cdp,
            }

        # Another browser/profile on the SAME device holds ownership -> report conflict!
        owner_rec = _ACTIVE_CLIENTS.get(owner_cid)
        if not owner_rec:
            rec = _touch_client_locked(
                cid, tab_id=tab_id, page=page, ua_info=ua_info,
                device_key=device_key, device_label=device_label, is_local_host=is_local_host,
                user=user, host=host, ip=norm_ip, visibility=visibility, now=now,
            )
            _OWNERS_BY_DEVICE[device_key] = cid
            other_devices = len(set(_OWNERS_BY_DEVICE.keys()) - {device_key})
            return {
                "ok": True,
                "enabled": True,
                "status": "owner",
                "active": _serialize_client(cid, rec, now),
                "self_info": self_info,
                "other_devices": other_devices,
                "cdp": cdp,
            }

        other_devices = len(set(_OWNERS_BY_DEVICE.keys()) - {device_key})
        return {
            "ok": True,
            "enabled": True,
            "status": "conflict",
            "active": _serialize_client(owner_cid, owner_rec, now),
            "self_info": self_info,
            "other_devices": other_devices,
            "cdp": cdp,
        }


def release_tab(cid: str, tab_id: str) -> None:
    """
    Soft-release a tab on pagehide/beforeunload with a short grace period so
    F5 refreshes do not drop ownership or flicker conflicts.
    """
    if not cid:
        return
    now = time.time()
    with _LOCK:
        rec = _ACTIVE_CLIENTS.get(cid)
        if not rec:
            return
        tabs = rec.get("tabs") or {}
        if tab_id and tab_id in tabs:
            tabs[tab_id]["released_at"] = now
        # If every tab in this client is pending release, mark client too
        if tabs and all(t.get("released_at") for t in tabs.values()):
            rec["released_at"] = now
        elif not tabs:
            rec["released_at"] = now
