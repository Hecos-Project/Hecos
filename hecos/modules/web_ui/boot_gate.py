"""
WEB_UI — Early Boot Gate & Live Log Splash Screen (WSGI Dispatcher)

Binds port 7070 immediately at Hecos WebUI startup so the browser / Hecos Tray
can connect right away while heavy subsystems (Memory Vault, Plugins, MCP Bridge,
Flask Blueprints & Extensions) finish initializing in parallel.

Key guarantees:
  1. Flask 3.x safety: The real Flask app never handles a request until
     `create_flask_app()` has 100% completed route/blueprint registration.
  2. Existing open tabs are untouched: Non-HTML API/status polls (e.g.
     `GET /hecos/status`) receive `503 Service Booting` (`text/plain`) during
     boot so already-open `/chat` tabs simply show "Offline" in the topbar and
     flip back to "Online" automatically once promoted — without reloading.
  3. Fresh browser opens / manual F5 during boot: Receive a self-contained
     Hecos Boot Splash Screen displaying the official Hecos logo and real-time
     boot logs streamed from `hecos.core.logging.hub.LogHub`, auto-reloading
     into `/chat` (with Neural Link intact) as soon as `ready=True`.
"""

import json
import os
import re
import threading
import time

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


_BOOT_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Hecos — Starting System...</title>
  <link rel="icon" type="image/png" href="/boot-assets/logo.png">
  <style>
    :root {
      --bg: #080a0f;
      --card: rgba(16, 20, 30, 0.88);
      --border: rgba(255, 255, 255, 0.08);
      --accent: #00d4ff;
      --accent2: #6366f1;
      --green: #22c55e;
      --amber: #f59e0b;
      --red: #ef4444;
      --text: #e5e7eb;
      --muted: #8b95a5;
      --term: #06080c;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    html, body {
      width: 100%; height: 100%;
      background: var(--bg);
      color: var(--text);
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      overflow: hidden;
      display: flex;
      align-items: center;
      justify-content: center;
      background-image:
        radial-gradient(circle at 22% 20%, rgba(0, 212, 255, 0.09) 0%, transparent 45%),
        radial-gradient(circle at 78% 80%, rgba(99, 102, 241, 0.08) 0%, transparent 45%);
    }
    .boot-shell {
      width: min(740px, 92vw);
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 18px;
      padding: 28px 28px 22px;
      box-shadow: 0 24px 70px rgba(0, 0, 0, 0.65), 0 0 0 1px rgba(0, 212, 255, 0.04) inset;
      backdrop-filter: blur(16px);
      transition: opacity 0.25s ease, transform 0.25s ease;
    }
    .boot-shell.launching {
      opacity: 0;
      transform: scale(0.985);
    }
    .header {
      display: flex;
      align-items: center;
      gap: 18px;
      margin-bottom: 22px;
    }
    .logo-wrap {
      position: relative;
      width: 62px;
      height: 62px;
      flex-shrink: 0;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .logo-ring {
      position: absolute;
      inset: 0;
      border-radius: 50%;
      border: 2px solid rgba(0, 212, 255, 0.16);
      border-top-color: var(--accent);
      animation: spin 1.35s linear infinite;
    }
    .logo-ring.done {
      animation: none;
      border-color: var(--green);
      box-shadow: 0 0 14px rgba(34, 197, 94, 0.35);
    }
    .logo-wrap img {
      width: 40px;
      height: 40px;
      object-fit: contain;
      filter: drop-shadow(0 0 10px rgba(0, 212, 255, 0.28));
    }
    @keyframes spin {
      to { transform: rotate(360deg); }
    }
    .title-group {
      flex: 1;
      min-width: 0;
    }
    .brand-row {
      display: flex;
      align-items: center;
      gap: 10px;
    }
    .brand {
      font-size: 22px;
      font-weight: 700;
      letter-spacing: 0.12em;
      color: #ffffff;
    }
    .badge {
      font-size: 10.5px;
      font-weight: 600;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      padding: 3px 9px;
      border-radius: 999px;
      background: rgba(0, 212, 255, 0.12);
      color: var(--accent);
      border: 1px solid rgba(0, 212, 255, 0.25);
    }
    .badge.online {
      background: rgba(34, 197, 94, 0.15);
      color: var(--green);
      border-color: rgba(34, 197, 94, 0.35);
    }
    .subtitle {
      font-size: 12.5px;
      color: var(--muted);
      margin-top: 4px;
    }
    .elapsed {
      font-family: 'JetBrains Mono', Consolas, monospace;
      font-size: 12px;
      color: var(--muted);
      background: rgba(255, 255, 255, 0.04);
      padding: 5px 10px;
      border-radius: 8px;
      border: 1px solid var(--border);
    }
    .progress-meta {
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 12.5px;
      margin-bottom: 8px;
    }
    .phase-label {
      color: #d1d5db;
      font-weight: 500;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .pct-label {
      font-family: 'JetBrains Mono', Consolas, monospace;
      font-size: 11.5px;
      color: var(--accent);
      margin-left: 12px;
    }
    .progress-track {
      width: 100%;
      height: 5px;
      background: rgba(255, 255, 255, 0.06);
      border-radius: 999px;
      overflow: hidden;
      margin-bottom: 16px;
    }
    .progress-fill {
      height: 100%;
      width: 12%;
      border-radius: 999px;
      background: linear-gradient(90deg, var(--accent2), var(--accent));
      box-shadow: 0 0 12px rgba(0, 212, 255, 0.45);
      transition: width 0.3s ease, background 0.25s ease;
    }
    .progress-fill.done {
      background: var(--green);
      box-shadow: 0 0 12px rgba(34, 197, 94, 0.5);
    }
    .log-box {
      background: var(--term);
      border: 1px solid rgba(255, 255, 255, 0.07);
      border-radius: 11px;
      height: 250px;
      overflow-y: auto;
      padding: 12px 14px;
      font-family: 'JetBrains Mono', 'Cascadia Code', Consolas, monospace;
      font-size: 11.5px;
      line-height: 1.58;
    }
    .log-box::-webkit-scrollbar { width: 6px; }
    .log-box::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.14); border-radius: 3px; }
    .log-line {
      white-space: pre-wrap;
      word-break: break-word;
      color: #cbd5e1;
    }
    .log-ts { color: #525e70; margin-right: 7px; }
    .log-lvl { font-weight: 600; margin-right: 7px; }
    .lvl-INFO { color: #38bdf8; }
    .lvl-DEBUG { color: #64748b; }
    .lvl-WARNING { color: var(--amber); }
    .lvl-ERROR, .lvl-CRITICAL { color: var(--red); }
    .log-ok { color: #86efac; }
    .footer {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-top: 12px;
      font-size: 11px;
      color: #64748b;
    }
  </style>
</head>
<body>
  <div class="boot-shell" id="shell">
    <div class="header">
      <div class="logo-wrap">
        <div class="logo-ring" id="ring"></div>
        <img src="/boot-assets/logo.png" alt="Hecos" onerror="this.style.display='none'">
      </div>
      <div class="title-group">
        <div class="brand-row">
          <span class="brand">HECOS</span>
          <span class="badge" id="badge">BOOTING CORE</span>
        </div>
        <div class="subtitle">Helping Companion System — Live Initialization Console</div>
      </div>
      <div class="elapsed" id="elapsed">0.0s</div>
    </div>

    <div class="progress-meta">
      <span class="phase-label" id="phase">Initializing Hecos runtime...</span>
      <span class="pct-label" id="pct">12%</span>
    </div>
    <div class="progress-track">
      <div class="progress-fill" id="bar"></div>
    </div>

    <div class="log-box" id="logs"></div>

    <div class="footer">
      <span>Live stream from Hecos LogHub</span>
      <span id="log-count">0 events</span>
    </div>
  </div>

  <script>
    (function() {
      const logsEl = document.getElementById('logs');
      const phaseEl = document.getElementById('phase');
      const pctEl = document.getElementById('pct');
      const barEl = document.getElementById('bar');
      const badgeEl = document.getElementById('badge');
      const ringEl = document.getElementById('ring');
      const shellEl = document.getElementById('shell');
      const elapsedEl = document.getElementById('elapsed');
      const countEl = document.getElementById('log-count');

      let renderedKeys = new Set();
      let totalEvents = 0;
      let transitioning = false;
      const tStart = performance.now();

      const timerId = setInterval(() => {
        if (!transitioning) {
          elapsedEl.textContent = ((performance.now() - tStart) / 1000).toFixed(1) + 's';
        }
      }, 100);

      function appendLogs(entries) {
        if (!Array.isArray(entries) || !entries.length) return;
        const nearBottom = (logsEl.scrollHeight - logsEl.scrollTop - logsEl.clientHeight) < 48;
        const frag = document.createDocumentFragment();
        let added = 0;

        for (let i = 0; i < entries.length; i++) {
          const e = entries[i];
          const key = (e.seq !== undefined) ? ('s' + e.seq) : (e.time + '|' + e.level + '|' + e.text);
          if (renderedKeys.has(key)) continue;
          renderedKeys.add(key);

          const row = document.createElement('div');
          row.className = 'log-line';

          const ts = document.createElement('span');
          ts.className = 'log-ts';
          ts.textContent = '[' + (e.time || '--:--:--') + ']';

          const lvl = document.createElement('span');
          const lv = (e.level || 'INFO').toUpperCase();
          lvl.className = 'log-lvl lvl-' + lv;
          lvl.textContent = lv.padEnd(5, ' ');

          const txt = document.createElement('span');
          const raw = String(e.text || '');
          if (raw.indexOf('✅') !== -1 || raw.indexOf('🚀') !== -1 || raw.indexOf('ONLINE') !== -1) {
            txt.className = 'log-ok';
          }
          txt.textContent = raw;

          row.appendChild(ts);
          row.appendChild(lvl);
          row.appendChild(txt);
          frag.appendChild(row);
          added++;
          totalEvents++;
        }

        if (added > 0) {
          logsEl.appendChild(frag);
          countEl.textContent = totalEvents + (totalEvents === 1 ? ' event' : ' events');
          if (nearBottom) {
            logsEl.scrollTop = logsEl.scrollHeight;
          }
        }
      }

      async function pollBoot() {
        if (transitioning) return;
        try {
          const res = await fetch('/api/boot/status', { cache: 'no-store' });
          if (!res.ok) return;
          const data = await res.json();

          if (data.phase) phaseEl.textContent = data.phase;
          if (typeof data.progress === 'number') {
            const p = Math.max(8, Math.min(100, Math.round(data.progress)));
            barEl.style.width = p + '%';
            pctEl.textContent = p + '%';
          }
          if (typeof data.elapsed === 'number') {
            elapsedEl.textContent = data.elapsed.toFixed(1) + 's';
          }
          if (data.logs) {
            appendLogs(data.logs);
          }

          if (data.ready) {
            transitioning = true;
            clearInterval(pollId);
            clearInterval(timerId);
            barEl.style.width = '100%';
            barEl.classList.add('done');
            pctEl.textContent = '100%';
            pctEl.style.color = '#22c55e';
            phaseEl.textContent = 'System ready — opening interface...';
            badgeEl.textContent = 'ONLINE';
            badgeEl.classList.add('online');
            ringEl.classList.add('done');
            setTimeout(() => {
              shellEl.classList.add('launching');
              setTimeout(() => {
                // Use GET navigation (`replace`) instead of `reload()` so a POST form (e.g. /login)
                // never triggers "Confirm Form Resubmission" or gets stuck.
                window.location.replace(window.location.href);
              }, 200);
            }, 220);
          }
        } catch (_err) {
          // Server still binding or transient step — next poll will catch up
        } finally {
          inFlight = false;
        }
      }

      let inFlight = false;
      function tickBoot() {
        if (transitioning || inFlight) return;
        inFlight = true;
        pollBoot();
      }
      const pollId = setInterval(tickBoot, 300);
      tickBoot();
    })();
  </script>
</body>
</html>
"""


class BootGateWSGI:
    """
    Hot-swappable WSGI wrapper.
    Serves the Hecos Boot Splash & `/api/boot/status` while Hecos initializes,
    then delegates transparently to `flask_app.wsgi_app` once `promote(flask_app)` is called.
    """

    def __init__(self, root_dir: str):
        self.root_dir = root_dir
        self._lock = threading.Lock()
        self._flask_app = None
        self._ready = False
        self._phase = "Initializing Hecos Core..."
        self._progress = 12
        self._boot_t0 = time.time()
        self._logo_bytes = None
        self._seq_counter = 0

    def set_phase(self, phase: str, progress: int = None) -> None:
        with self._lock:
            self._phase = phase
            if progress is not None:
                self._progress = max(self._progress, min(99, int(progress)))

    def promote(self, flask_app) -> None:
        """Atomically switch traffic from Boot Splash to the fully-registered Flask app."""
        with self._lock:
            self._flask_app = flask_app
            self._phase = "System Online"
            self._progress = 100
            self._ready = True

    @property
    def is_ready(self) -> bool:
        return self._ready

    def _get_logo_bytes(self) -> bytes:
        if self._logo_bytes is not None:
            return self._logo_bytes
        candidates = [
            os.path.join(self.root_dir, "hecos", "assets", "Hecos_Logo_SQR_NBG_LogoOnly.png"),
            os.path.join(self.root_dir, "assets", "Hecos_Logo_SQR_NBG_LogoOnly.png"),
        ]
        for p in candidates:
            if os.path.isfile(p):
                try:
                    with open(p, "rb") as f:
                        self._logo_bytes = f.read()
                        return self._logo_bytes
                except Exception:
                    pass
        self._logo_bytes = b""
        return self._logo_bytes

    def _collect_boot_logs(self) -> list:
        cleaned = []
        try:
            from hecos.core.logging.hub import get_hub
            hub = get_hub()
            with hub._sub_lock:
                for item in hub.history:
                    if "_boot_seq" not in item:
                        self._seq_counter += 1
                        item["_boot_seq"] = self._seq_counter
                snapshot = list(hub.history[-80:])
        except Exception:
            snapshot = []

        for item in snapshot:
            txt = _ANSI_RE.sub("", str(item.get("text") or "")).strip()
            if not txt:
                continue
            cleaned.append({
                "seq": item.get("_boot_seq"),
                "time": item.get("time", ""),
                "level": item.get("level", "INFO"),
                "module": item.get("module", "SYSTEM"),
                "text": txt,
            })
        return cleaned

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "/") or "/"
        method = (environ.get("REQUEST_METHOD", "GET") or "GET").upper()

        # 1. Always serve /api/boot/status & /boot-assets/logo.png directly (no auth barrier)
        if path == "/api/boot/status":
            payload = {
                "ready": self._ready,
                "phase": self._phase,
                "progress": 100 if self._ready else self._progress,
                "elapsed": round(time.time() - self._boot_t0, 1),
                "logs": [] if self._ready else self._collect_boot_logs(),
            }
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            start_response("200 OK", [
                ("Content-Type", "application/json; charset=utf-8"),
                ("Content-Length", str(len(body))),
                ("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0"),
            ])
            return [body]

        if path == "/boot-assets/logo.png" or (not self._ready and path == "/favicon.ico"):
            data = self._get_logo_bytes()
            if data:
                start_response("200 OK", [
                    ("Content-Type", "image/png"),
                    ("Content-Length", str(len(data))),
                    ("Cache-Control", "public, max-age=3600"),
                ])
                return [data]
            start_response("404 Not Found", [("Content-Type", "text/plain"), ("Content-Length", "0")])
            return [b""]

        # 2. Once promoted, forward 100% of traffic directly to the real Flask app
        flask_app = self._flask_app
        if self._ready and flask_app is not None:
            return flask_app(environ, start_response)

        # 3. Still booting: keep existing open tabs peacefully in Offline mode without reload
        if path == "/hecos/heartbeat" and method == "POST":
            body = b'{"ok":true,"booting":true}'
            start_response("200 OK", [
                ("Content-Type", "application/json"),
                ("Content-Length", str(len(body))),
                ("Cache-Control", "no-store"),
            ])
            return [body]

        is_asset_or_api = path.startswith((
            "/api/",
            "/hecos/api/",
            "/hecos/status",
            "/static/",
            "/assets/",
            "/drive_static/",
            "/editor_static/",
            "/ext/",
            "/hpm_plugin/",
            "/hpm/",
            "/snapshots/",
        )) or path.startswith(("/drive/api/", "/flows/api/", "/coder/api/", "/builder/api/"))
        accept = (environ.get("HTTP_ACCEPT") or "").lower()
        sec_fetch_dest = (environ.get("HTTP_SEC_FETCH_DEST") or "").lower()
        sec_fetch_mode = (environ.get("HTTP_SEC_FETCH_MODE") or "").lower()
        xhr = (environ.get("HTTP_X_REQUESTED_WITH") or "").lower() == "xmlhttprequest"

        # Any real browser document navigation (including GET/HEAD to /drive, /flows, /editor,
        # tab restores with Accept: */*, and POST form submissions such as POST /login!)
        # must receive the animated Boot Splash so the user is never stuck on plain-text "Service Booting".
        is_browser_document = (
            sec_fetch_dest in ("document", "iframe")
            or sec_fetch_mode == "navigate"
        )
        is_non_doc_fetch = (
            (sec_fetch_dest and sec_fetch_dest not in ("document", "iframe"))
            or (sec_fetch_mode and sec_fetch_mode != "navigate")
        )
        known_pages = (
            "/", "/home", "/chat", "/control-room", "/room", "/login", "/hecos/config/ui", "/hecos/logs",
            "/workspace", "/search", "/drive", "/drive/", "/flows", "/flows/",
            "/editor", "/coder", "/builder", "/dashboard", "/docs",
        )
        is_page_nav = (
            not xhr
            and not is_asset_or_api
            and (
                (is_browser_document and method in ("GET", "HEAD", "POST"))
                or (
                    not is_non_doc_fetch
                    and method in ("GET", "HEAD")
                    and (
                        path in known_pages
                        or path.startswith(("/drive/", "/flows/", "/editor/"))
                        or "text/html" in accept
                        or (not accept or accept.strip() == "*/*")
                    )
                )
            )
        )

        # Also handle browser form POST /login even if a browser omits Sec-Fetch-* headers
        if not is_page_nav and not xhr and not is_asset_or_api and not is_non_doc_fetch and method == "POST" and "text/html" in accept:
            is_page_nav = True

        if is_page_nav:
            body = _BOOT_HTML.encode("utf-8")
            start_response("200 OK", [
                ("Content-Type", "text/html; charset=utf-8"),
                ("Content-Length", str(len(body))),
                ("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0"),
                ("Pragma", "no-cache"),
                ("Expires", "0"),
            ])
            return [b""] if method == "HEAD" else [body]

        # Non-HTML / status polls during boot -> 503 plain text so open tabs show Offline in topbar
        body = b"Service Booting"
        start_response("503 Service Unavailable", [
            ("Content-Type", "text/plain; charset=utf-8"),
            ("Content-Length", str(len(body))),
            ("Cache-Control", "no-store"),
            ("Retry-After", "1"),
        ])
        return [body]
