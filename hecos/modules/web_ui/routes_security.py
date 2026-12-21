"""
MODULE: Web UI Security Routes
DESCRIPTION: Exposes endpoints to download the Local Root CA public certificate.
"""
import os
from flask import send_file, jsonify


def init_security_routes(app, logger):

    @app.route('/api/security/download-ca', methods=['GET'])
    def download_root_ca():
        """Serve the public X.509 Root CA certificate (no private key) pre-auth for /login HTTPS onboarding."""
        hecos_dir = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
        ca_path = os.path.join(hecos_dir, "certs", "ca", "rootCA.pem")
        if not os.path.exists(ca_path):
            return jsonify({"error": "Root CA not found. System is not configured for HTTPS."}), 404

        try:
            # Send with correct mimetype for x509 certificates
            return send_file(
                ca_path,
                mimetype='application/pkix-cert',
                as_attachment=True,
                download_name='hecos_rootCA.crt'
            )
        except Exception as e:
            logger.error(f"[PKI] Certificate send error: {str(e)}")
            return jsonify({"error": "Unable to read the certificate file."}), 500
