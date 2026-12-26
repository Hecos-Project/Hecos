import os
import datetime
import ipaddress
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization

class CertGenerator:
    """Genera certificati Host firmati dalla Hecos Root CA"""

    def __init__(self, ca_manager, certs_dir=None):
        self.ca = ca_manager
        if certs_dir is None:
            # hecos/core/security/pki/cert_generator.py -> ../../../ is hecos/
            package_root = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
            self.certs_dir = os.path.join(package_root, "certs")
        else:
            self.certs_dir = certs_dir
        
        self.cert_path = os.path.join(self.certs_dir, "cert.pem")
        self.key_path = os.path.join(self.certs_dir, "key.pem")

        if not os.path.exists(self.certs_dir):
            os.makedirs(self.certs_dir)

    def get_cert_sans(self, cert_path: str | None = None) -> list[str]:
        """Return list of SAN DNS/IP strings present in the certificate on disk."""
        target = cert_path or self.cert_path
        if not os.path.exists(target):
            return []
        try:
            with open(target, "rb") as f:
                cert = x509.load_pem_x509_certificate(f.read())
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
            out: list[str] = []
            for entry in san.value:
                if isinstance(entry, (x509.IPAddress, x509.DNSName)):
                    out.append(str(entry.value))
            return out
        except Exception:
            return []

    def _cert_covers_all(self, required: list[str]) -> bool:
        """Returns True if the existing cert on disk already covers ALL required SAN entries."""
        if not (os.path.exists(self.cert_path) and os.path.exists(self.key_path)):
            return False
        existing = {s.lower() for s in self.get_cert_sans()}
        return all(str(item).strip().lower() in existing for item in required if item)

    def _cert_covers_ip(self, ip: str) -> bool:
        """Returns True if the existing cert on disk already includes *ip* in its SANs."""
        return self._cert_covers_all([ip])

    def generate_host_cert(self, local_ip="127.0.0.1", extra_sans=None, force: bool = False):
        """Generates and signs the final host certificate for the given IP plus any
        optional extra SANs (public IP, IPv6, DDNS domains, Tailscale MagicDNS, etc.).
        Idempotent unless `force=True` or a required SAN is missing.
        """
        raw_sans = ["localhost", "127.0.0.1"]
        if local_ip:
            raw_sans.append(str(local_ip).strip())
        if extra_sans:
            for item in extra_sans:
                s = str(item or "").strip()
                if s:
                    raw_sans.append(s)

        # Deduplicate preserving order
        seen = set()
        required_sans = []
        for s in raw_sans:
            k = s.lower()
            if k not in seen:
                seen.add(k)
                required_sans.append(s)

        # ── Early exit: cert already covers every requested SAN ──────────────
        if not force and self._cert_covers_all(required_sans):
            return self.cert_path, self.key_path
        # ─────────────────────────────────────────────────────────────────────
        print(f"[PKI] Generating secure host certificate for SANs: {', '.join(required_sans)}")
        
        ca_key, ca_cert = self.ca.init_ca()

        # 1. Genera PrivKey Host
        host_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
        )

        # 2. Struttura del Subject
        subject = x509.Name([
            x509.NameAttribute(NameOID.COUNTRY_NAME, u"IT"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, u"Hecos"),
            x509.NameAttribute(NameOID.COMMON_NAME, str(local_ip or "localhost")),
        ])

        # 3. Subject Alternative Names (SAN) per browser moderni (Chrome/Safari/iOS)
        san_list = []
        for entry in required_sans:
            try:
                san_list.append(x509.IPAddress(ipaddress.ip_address(entry)))
            except ValueError:
                san_list.append(x509.DNSName(entry))

        # iOS accetta max 398 giorni di validità (mettiamo 365 per sicurezza)
        cert_builder = x509.CertificateBuilder().subject_name(
            subject
        ).issuer_name(
            ca_cert.subject
        ).public_key(
            host_key.public_key()
        ).serial_number(
            x509.random_serial_number()
        ).not_valid_before(
            datetime.datetime.utcnow()
        ).not_valid_after(
            datetime.datetime.utcnow() + datetime.timedelta(days=365)
        ).add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=True,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False
            ), critical=True
        ).add_extension(
            x509.SubjectAlternativeName(san_list),
            critical=False,
        ).add_extension(
            x509.BasicConstraints(ca=False, path_length=None), critical=True,
        ).add_extension(
            x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]),
            critical=True
        ).add_extension(
            x509.SubjectKeyIdentifier.from_public_key(host_key.public_key()),
            critical=False
        )

        # Aggiungiamo l'AuthorityKeyIdentifier che punta alla Root CA
        cert = cert_builder.add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
            critical=False
        ).sign(ca_key, hashes.SHA256()) # Firmato dalla CA!

        # 4. Salva su disco
        with open(self.key_path, "wb") as f:
            f.write(host_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.TraditionalOpenSSL,
                encryption_algorithm=serialization.NoEncryption()
            ))

        with open(self.cert_path, "wb") as f:
            f.write(cert.public_bytes(serialization.Encoding.PEM))

        print("[PKI] Host certificate generated and signed with Hecos Root CA.")
        return self.cert_path, self.key_path
