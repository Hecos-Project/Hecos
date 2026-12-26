"""
WEB_UI Plugin — Server SSL Automation
Contains logic to handle SSL certificate validation, generation, and extraction.
"""
import os
import logging

def ensure_ssl_context(webui_cfg, lan_ip, config_manager, logger=None):
    """
    Validates or generates SSL certificates based on LAN IP matching.
    Returns:
        tuple or None: (cert_abs_path, key_abs_path) for SSL context or None if fallback.
    """
    logger = logger or logging.getLogger(__name__)
    
    use_https = webui_cfg.get("https_enabled", False)
    if not use_https:
        return None

    cert_file = webui_cfg.get("cert_file")
    key_file = webui_cfg.get("key_file")

    # Resolve relative paths to absolute (relative to project root)
    _plugin_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__))) # modules/web_ui -> we want project root
    # Actually __file__ is hecos/modules/web_ui/server_ssl.py
    # So __file__ dir is web_ui, dir dir is modules, dir dir dir is hecos
    _project_root = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))

    def _resolve(p):
        if p and not os.path.isabs(p):
            return os.path.join(_project_root, p)
        return p

    cert_file_abs = _resolve(cert_file)
    key_file_abs  = _resolve(key_file)

    def _cert_covers_all(cert_path, required_sans):
        """Returns True if the cert covers ALL required SAN entries (IPv4/IPv6/DNS)."""
        try:
            from cryptography import x509
            with open(cert_path, "rb") as f:
                cert = x509.load_pem_x509_certificate(f.read())
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
            existing = {str(entry.value).lower() for entry in san.value if isinstance(entry, (x509.IPAddress, x509.DNSName))}
            return all(str(item).strip().lower() in existing for item in required_sans if item)
        except Exception:
            pass
        return False

    from .remote_access import collect_certificate_sans
    required_sans, detected_pub_ip = collect_certificate_sans(webui_cfg, lan_ip)
    logger.info("[PKI] Current LAN IP: %s (target SANs: %s)", lan_ip, ", ".join(required_sans))
    if detected_pub_ip:
        logger.info("[PKI] Detected public IP for SAN: %s", detected_pub_ip)

    certs_exist = (
        cert_file_abs and key_file_abs
        and os.path.exists(cert_file_abs)
        and os.path.exists(key_file_abs)
    )
    sans_covered = certs_exist and _cert_covers_all(cert_file_abs, required_sans)
    certs_ok = certs_exist and sans_covered

    if certs_exist and not sans_covered:
        logger.warning(
            "[PKI] Certificate found but does NOT cover all required SANs (%s) — regenerating.",
            ", ".join(required_sans),
        )
        logger.warning(
            "[PKI] ACTION REQUIRED: After restart, re-download/trust the Hecos Root CA only if it changed "
            "(host cert renewal normally keeps the same Root CA)."
        )
    elif not certs_exist:
        logger.warning(
            "[PKI] Certificate files not found. Generating for %s...", ", ".join(required_sans)
        )
        logger.warning(
            "[PKI] ACTION REQUIRED: After server starts, install the Hecos Root CA in your "
            "browser/OS to avoid 'Not Secure' warnings: https://%s:7070/api/security/download-ca", lan_ip
        )
    else:
        logger.info("[PKI] Certificate OK — covers all SANs (%s). HTTPS ready.", ", ".join(required_sans))

    # Auto-generate only when truly missing or required SANs changed
    if not certs_ok:
        try:
            from hecos.core.security.pki.ca_manager import CAManager
            from hecos.core.security.pki.cert_generator import CertGenerator

            logger.info("[PKI] Certificates missing or missing SANs. Regenerating...")
            ca_mgr  = CAManager()
            cert_gen = CertGenerator(ca_mgr)

            extra = [s for s in required_sans if s.lower() not in ("localhost", "127.0.0.1", lan_ip.lower())]
            c_path, k_path = cert_gen.generate_host_cert(lan_ip, extra_sans=extra)

            # Persist the absolute paths so the next restart resolves correctly
            # Modify config structure in place
            webui_cfg["cert_file"] = c_path
            webui_cfg["key_file"]  = k_path
            config_manager.save()

            cert_file_abs = c_path
            key_file_abs  = k_path
            ca_cert_path  = os.path.join(os.path.dirname(c_path), "ca", "rootCA.pem")
            logger.info("[PKI] New certificates saved for %s.", lan_ip)
            logger.warning(
                "[PKI] *** BROWSER TRUST ACTION REQUIRED *** "
                "The SSL certificate has been regenerated for the new IP %s. "
                "Your browser will show 'Not Secure' until you re-install the Root CA. "
                "Download it at: https://%s:7070/hecos/ca.crt  "
                "(or find it locally at: %s)",
                lan_ip, lan_ip, ca_cert_path
            )
        except Exception as pki_e:
            logger.error("[PKI] Automation failed: %s", pki_e)

    if cert_file_abs and key_file_abs and os.path.exists(cert_file_abs) and os.path.exists(key_file_abs):
        return (cert_file_abs, key_file_abs)
    else:
        logger.warning("[WebUI] HTTPS enabled but cert/key not found. Fallback to HTTP for this boot only.")
        return None
