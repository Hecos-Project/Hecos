"""
remote_access.py
────────────────────────────────────────────────────────────────────────────
Hecos WebUI — Provider-Agnostic Remote Access, Dynamic SAN, DDNS,
Tailscale & Reverse Proxy (Caddy) Helpers.

Zero hardcoded DDNS provider dependency:
  - Public IP detection falls back cleanly across multiple independent APIs
    (and accepts custom comma-separated endpoints in `public_ip_providers`).
  - DDNS uses a generic URL template with `{ip}` and `{domain}` placeholders
    so DuckDNS, Dynu, No-IP, Afraid.org, deSEC or any self-hosted updater
    works identically without code changes.
  - Reverse proxy snippet (Caddyfile) and Tailscale serve commands work for
    any domain / port / scheme (HTTP or HTTPS upstream).
────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

import ipaddress
import json
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

DEFAULT_PUBLIC_IP_PROVIDERS = [
    "https://api.ipify.org",
    "https://icanhazip.com",
    "https://ifconfig.me/ip",
    "https://checkip.amazonaws.com",
]

DDNS_PRESETS = {
    "duckdns": {
        "label": "DuckDNS (Free)",
        "url_template": "https://www.duckdns.org/update?domains={domain}&token=YOUR_TOKEN&ip={ip}",
        "note": "Use subdomain or full .duckdns.org host depending on your setup.",
    },
    "dynu": {
        "label": "Dynu (Free)",
        "url_template": "https://api.dynu.com/nic/update?hostname={domain}&myip={ip}&password=YOUR_PASSWORD_OR_MD5",
        "note": "Free DDNS supporting custom domains and multiple subdomains.",
    },
    "noip": {
        "label": "No-IP (Free)",
        "url_template": "https://YOUR_USER:YOUR_PASS@dynupdate.no-ip.com/nic/update?hostname={domain}&myip={ip}",
        "note": "Requires free account confirmation every 30 days.",
    },
    "afraid": {
        "label": "FreeDNS / Afraid.org",
        "url_template": "https://freedns.afraid.org/dynamic/update.php?YOUR_UPDATE_KEY&address={ip}",
        "note": "Copy your Direct URL key from freedns.afraid.org.",
    },
}

_DDNS_LOCK = threading.Lock()
_DDNS_STATE: Dict[str, Any] = {
    "last_run_ts": 0.0,
    "last_ip": "",
    "last_ok": None,
    "last_status": "idle",
    "last_message": "",
}
_DDNS_THREAD_STARTED = False


def get_lan_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.254.254.254", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def parse_csv_list(raw: str | list | None) -> List[str]:
    if not raw:
        return []
    items = raw if isinstance(raw, list) else re.split(r"[,;\s]+", str(raw))
    out: List[str] = []
    seen = set()
    for item in items:
        s = str(item or "").strip()
        if not s:
            continue
        k = s.lower()
        if k not in seen:
            seen.add(k)
            out.append(s)
    return out


def parse_extra_sans(raw: str | list | None) -> List[str]:
    """Normalize SAN entries: strip schemes, ports, paths and deduplicate."""
    cleaned: List[str] = []
    seen = set()
    for item in parse_csv_list(raw):
        s = item.strip()
        if "://" in s:
            try:
                parsed = urllib.parse.urlparse(s)
                s = parsed.hostname or s
            except Exception:
                pass
        else:
            s = s.split("/", 1)[0]
            # Strip :port for DNS/IPv4 (preserve bare IPv6)
            if s.count(":") == 1:
                s = s.split(":", 1)[0]
        s = s.strip("[] ").rstrip(".")
        if not s:
            continue
        k = s.lower()
        if k not in seen:
            seen.add(k)
            cleaned.append(s)
    return cleaned


def detect_public_ip(providers_raw: str | list | None = None, timeout: float = 3.0) -> str:
    """Detect public IP using custom providers first, then resilient defaults."""
    providers = parse_csv_list(providers_raw) + [
        p for p in DEFAULT_PUBLIC_IP_PROVIDERS if p not in parse_csv_list(providers_raw)
    ]
    for url in providers:
        if not url.startswith(("http://", "https://")):
            continue
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Hecos-RemoteAccess/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                candidate = resp.read(128).decode("utf-8", errors="ignore").strip()
                # Validate strictly as IPv4 or IPv6
                ipaddress.ip_address(candidate)
                return candidate
        except Exception:
            continue
    return ""


def collect_certificate_sans(webui_cfg: dict | None, lan_ip: str, *, include_public_override: Optional[bool] = None) -> tuple[List[str], str]:
    """
    Build the deduplicated SAN list for the Hecos PKI certificate from live config.
    Returns (san_list, detected_public_ip).
    """
    cfg = webui_cfg or {}
    sans: List[str] = ["localhost", "127.0.0.1"]
    if lan_ip:
        sans.append(lan_ip)

    include_pub = bool(cfg.get("cert_include_public_ip", False)) if include_public_override is None else include_public_override
    pub_ip = ""
    if include_pub:
        pub_ip = detect_public_ip(cfg.get("public_ip_providers"))
        if pub_ip:
            sans.append(pub_ip)

    for s in parse_extra_sans(cfg.get("extra_cert_sans")):
        sans.append(s)

    ddns_dom = parse_extra_sans(cfg.get("ddns_domain"))
    for s in ddns_dom:
        sans.append(s)

    rp_dom = parse_extra_sans(cfg.get("reverse_proxy_domain"))
    for s in rp_dom:
        sans.append(s)

    # Deduplicate preserving order
    dedup: List[str] = []
    seen = set()
    for s in sans:
        k = str(s).strip().lower()
        if k and k not in seen:
            seen.add(k)
            dedup.append(str(s).strip())
    return dedup, pub_ip


def update_ddns(webui_cfg: dict | None, *, force: bool = False, ip_override: str = "") -> Dict[str, Any]:
    """
    Generic, provider-agnostic HTTP DDNS update using `ddns_update_url`.
    Supports `{ip}` and `{domain}` placeholders.
    """
    cfg = webui_cfg or {}
    template = str(cfg.get("ddns_update_url") or "").strip()
    domain = str(cfg.get("ddns_domain") or "").strip()

    if not template:
        return {"ok": False, "status": "missing_url", "message": "DDNS Update URL template is empty."}
    if not template.startswith(("http://", "https://")):
        return {"ok": False, "status": "invalid_url", "message": "DDNS Update URL must start with http:// or https://."}

    ip = ip_override.strip() or detect_public_ip(cfg.get("public_ip_providers"))
    if "{ip}" in template and not ip:
        return {"ok": False, "status": "no_public_ip", "message": "Could not detect public IP from configured providers."}

    with _DDNS_LOCK:
        if not force and ip and _DDNS_STATE["last_ip"] == ip and _DDNS_STATE["last_ok"] is True:
            return {
                "ok": True,
                "status": "unchanged",
                "ip": ip,
                "message": f"Public IP unchanged ({ip}) — skipped redundant DDNS update.",
            }

    target_url = (
        template
        .replace("{ip}", urllib.parse.quote(ip, safe=".:"))
        .replace("{domain}", urllib.parse.quote(domain, safe=".-"))
    )

    try:
        req = urllib.request.Request(target_url, headers={"User-Agent": "Hecos-DDNS/1.0"})
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            code = int(resp.status)
            body = resp.read(256).decode("utf-8", errors="ignore").strip()
            # Generic success heuristic (covers DuckDNS "OK", Dynu/No-IP "good"/"nochg", Afraid "Updated")
            body_l = body.lower()
            looks_bad = any(tok in body_l for tok in ("ko", "badauth", "nohost", "notfqdn", "abuse", "error", "fail"))
            ok = (200 <= code < 300) and not looks_bad
            msg = f"HTTP {code}: {body[:120]}" if body else f"HTTP {code}"
            with _DDNS_LOCK:
                _DDNS_STATE.update({
                    "last_run_ts": time.time(),
                    "last_ip": ip if ok else _DDNS_STATE.get("last_ip", ""),
                    "last_ok": ok,
                    "last_status": "updated" if ok else "provider_error",
                    "last_message": msg,
                })
            return {"ok": ok, "status": _DDNS_STATE["last_status"], "ip": ip, "http_status": code, "message": msg}
    except Exception as exc:
        msg = str(exc)
        with _DDNS_LOCK:
            _DDNS_STATE.update({
                "last_run_ts": time.time(),
                "last_ok": False,
                "last_status": "network_error",
                "last_message": msg,
            })
        return {"ok": False, "status": "network_error", "ip": ip, "message": msg}


def get_ddns_status() -> Dict[str, Any]:
    with _DDNS_LOCK:
        return dict(_DDNS_STATE)


def detect_tailscale(port: int = 7070, scheme: str = "http") -> Dict[str, Any]:
    """Check if Tailscale CLI is installed & connected, and return ready serve commands."""
    ts_bin = shutil.which("tailscale")
    info: Dict[str, Any] = {
        "installed": bool(ts_bin),
        "connected": False,
        "dns_name": "",
        "tailscale_ip": "",
        "serve_cmd": (
            f"tailscale serve --bg --https=443 {'https+insecure' if scheme == 'https' else 'http'}://127.0.0.1:{port}"
        ),
        "status_cmd": "tailscale serve status",
        "reset_cmd": "tailscale serve reset",
    }
    if not ts_bin:
        return info
    try:
        out = subprocess.check_output(
            [ts_bin, "status", "--json"],
            encoding="utf-8",
            errors="ignore",
            timeout=2.5,
            creationflags=0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
        data = json.loads(out or "{}")
        self_node = data.get("Self") or {}
        dns = str(self_node.get("DNSName") or "").rstrip(".")
        ips = self_node.get("TailscaleIPs") or []
        info["connected"] = str(data.get("BackendState") or "").lower() == "running"
        info["dns_name"] = dns
        info["tailscale_ip"] = str(ips[0]) if ips else ""
        if dns:
            info["access_url"] = f"https://{dns}/chat"
    except Exception:
        pass
    return info


def build_caddyfile(port: int = 7070, domain: str = "", scheme: str = "http") -> str:
    """Generate a ready-to-use Caddyfile for ANY domain (auto Let's Encrypt + SSE flush)."""
    dom = (parse_extra_sans(domain) or ["your-domain.example.com"])[0]
    if scheme == "https":
        transport = "\n        transport http {\n            tls_insecure_skip_verify\n        }"
        upstream = f"https://127.0.0.1:{port}"
    else:
        transport = ""
        upstream = f"http://127.0.0.1:{port}"
    return (
        f"{dom} {{\n"
        f"    reverse_proxy {upstream} {{\n"
        f"        flush_interval -1{transport}\n"
        f"    }}\n"
        f"}}\n"
    )


def start_ddns_daemon_if_needed(cfg_mgr, logger=None) -> None:
    """Start a single lightweight background DDNS loop reading live config."""
    global _DDNS_THREAD_STARTED
    with _DDNS_LOCK:
        if _DDNS_THREAD_STARTED:
            return
        _DDNS_THREAD_STARTED = True

    def _loop():
        while True:
            interval_min = 15
            try:
                webui_cfg = (cfg_mgr.config or {}).get("plugins", {}).get("WEB_UI", {}) or {}
                interval_raw = int(webui_cfg.get("ddns_interval_minutes", 15) or 15)
                interval_min = max(5, min(1440, interval_raw))
                if bool(webui_cfg.get("ddns_enabled", False)) and str(webui_cfg.get("ddns_update_url") or "").strip():
                    res = update_ddns(webui_cfg, force=False)
                    if logger and res.get("status") != "unchanged":
                        log_fn = logger.info if res.get("ok") else logger.warning
                        log_fn(f"[DDNS] {res.get('status')}: {res.get('message')}")
            except Exception as exc:
                if logger:
                    logger.debug(f"[DDNS] loop warning: {exc}")
            time.sleep(interval_min * 60)

    threading.Thread(target=_loop, daemon=True, name="HecosDDNSUpdater").start()
