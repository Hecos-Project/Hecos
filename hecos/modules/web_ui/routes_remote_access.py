"""
routes_remote_access.py
────────────────────────────────────────────────────────────────────────────
Hecos WebUI — Provider-Agnostic Remote Access, PKI SAN, DDNS, Tailscale &
Caddy API Routes.

Registers:
  GET  /api/remote-access/info
  POST /api/remote-access/ddns/test
  POST /api/remote-access/cert/regenerate
────────────────────────────────────────────────────────────────────────────
"""
from __future__ import annotations

from flask import jsonify, request

from hecos.modules.web_ui import remote_access as ra


def init_remote_access_routes(app, cfg_mgr, logger):

    def _wui():
        return (cfg_mgr.config or {}).get("plugins", {}).get("WEB_UI", {}) or {}

    @app.route("/api/remote-access/info", methods=["GET"])
    def remote_access_info():
        try:
            wui = _wui()
            port = int(wui.get("port", 7070) or 7070)
            scheme = "https" if bool(wui.get("https_enabled", False)) else "http"
            lan_ip = ra.get_lan_ip()
            pub_ip = ra.detect_public_ip(wui.get("public_ip_providers"))
            domain = (
                request.args.get("domain")
                or wui.get("reverse_proxy_domain")
                or wui.get("ddns_domain")
                or ""
            ).strip()

            # Read current certificate SANs from disk
            cert_sans = []
            try:
                from hecos.core.security.pki.ca_manager import CAManager
                from hecos.core.security.pki.cert_generator import CertGenerator
                cert_gen = CertGenerator(CAManager())
                cert_sans = cert_gen.get_cert_sans(wui.get("cert_file") or None)
            except Exception:
                pass

            return jsonify({
                "ok": True,
                "port": port,
                "scheme": scheme,
                "https_enabled": bool(wui.get("https_enabled", False)),
                "lan_ip": lan_ip,
                "public_ip": pub_ip,
                "cert_sans": cert_sans,
                "ddns_presets": ra.DDNS_PRESETS,
                "ddns_status": ra.get_ddns_status(),
                "tailscale": ra.detect_tailscale(port=port, scheme=scheme),
                "caddyfile": ra.build_caddyfile(port=port, domain=domain, scheme=scheme),
            })
        except Exception as exc:
            logger.error(f"[RemoteAccess] info error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/remote-access/ddns/test", methods=["POST"])
    def remote_access_ddns_test():
        try:
            body = request.get_json(silent=True) or {}
            cfg = dict(_wui())
            for k in ("ddns_update_url", "ddns_domain", "public_ip_providers"):
                if k in body and body[k] is not None:
                    cfg[k] = body[k]
            res = ra.update_ddns(cfg, force=True)
            return jsonify(res), (200 if res.get("ok") else 400)
        except Exception as exc:
            logger.error(f"[RemoteAccess] ddns test error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/remote-access/cert/regenerate", methods=["POST"])
    def remote_access_cert_regenerate():
        try:
            body = request.get_json(silent=True) or {}
            cfg = dict(_wui())
            for k in ("cert_include_public_ip", "extra_cert_sans", "ddns_domain", "reverse_proxy_domain", "public_ip_providers"):
                if k in body and body[k] is not None:
                    cfg[k] = body[k]

            lan_ip = ra.get_lan_ip()
            target_sans, pub_ip = ra.collect_certificate_sans(cfg, lan_ip)
            extra = [s for s in target_sans if s.lower() not in ("localhost", "127.0.0.1", lan_ip.lower())]

            from hecos.core.security.pki.ca_manager import CAManager
            from hecos.core.security.pki.cert_generator import CertGenerator

            cert_gen = CertGenerator(CAManager())
            c_path, k_path = cert_gen.generate_host_cert(lan_ip, extra_sans=extra, force=True)

            # Persist updated paths safely
            try:
                cfg_mgr.config.setdefault("plugins", {}).setdefault("WEB_UI", {})
                cfg_mgr.config["plugins"]["WEB_UI"]["cert_file"] = c_path
                cfg_mgr.config["plugins"]["WEB_UI"]["key_file"] = k_path
                cfg_mgr.save()
            except Exception as save_err:
                logger.debug(f"[RemoteAccess] cert path persist notice: {save_err}")

            return jsonify({
                "ok": True,
                "cert_file": c_path,
                "key_file": k_path,
                "public_ip": pub_ip,
                "sans": cert_gen.get_cert_sans(c_path),
                "message": "Certificate regenerated. Restart Hecos WebUI to apply the new TLS certificate.",
            })
        except Exception as exc:
            logger.error(f"[RemoteAccess] cert regenerate error: {exc}")
            return jsonify({"ok": False, "error": str(exc)}), 500
