"""Self-signed certificate generation and trust-store installation."""
from __future__ import annotations

import datetime
import hashlib
import ipaddress
import subprocess
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from . import paths

COMMON_NAME = "Local OAuth2 Mail Proxy"
VALID_DAYS = 3650


def cert_paths() -> tuple[Path, Path, Path]:
    folder = paths.tls_dir()
    return folder / "cert.pem", folder / "key.pem", folder / "cert.der"


def _build_certificate() -> tuple[bytes, bytes]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Local OAuth2 Mail Proxy"),
            x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1"),
        ]
    )
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=VALID_DAYS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName(
                [
                    x509.DNSName("localhost"),
                    x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                    x509.IPAddress(ipaddress.ip_address("::1")),
                ]
            ),
            critical=False,
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=True,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([x509.ObjectIdentifier("1.3.6.1.5.5.7.3.1")]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    key_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    cert_pem = cert.public_bytes(serialization.Encoding.PEM)
    return cert_pem, key_pem


def _is_expiring(cert_pem_path: Path) -> bool:
    try:
        data = cert_pem_path.read_bytes()
        cert = x509.load_pem_x509_certificate(data)
        expires = cert.not_valid_after_utc
        return expires - datetime.datetime.now(datetime.timezone.utc) < datetime.timedelta(days=30)
    except Exception:
        return True


def _missing_loopback_ip(cert_pem_path: Path) -> bool:
    """True when the certificate cannot serve 127.0.0.1 by IP.

    Clients (notably Windows Mail) connect to 127.0.0.1 and validate the
    hostname against the SAN. A certificate carrying only ``DNS:localhost``
    fails that check, so such certificates must be replaced.
    """
    try:
        cert = x509.load_pem_x509_certificate(cert_pem_path.read_bytes())
        ext = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
        ips = {str(value) for value in ext.value.get_values_for_type(x509.IPAddress)}
    except Exception:
        return True
    return "127.0.0.1" not in ips


def needs_rebuild(cert_pem_path: Path) -> bool:
    return _is_expiring(cert_pem_path) or _missing_loopback_ip(cert_pem_path)


def ensure_certificates(force: bool = False) -> tuple[Path, Path, Path]:
    cert_pem, key_pem, cert_der = cert_paths()
    if force or not cert_pem.exists() or not key_pem.exists() or needs_rebuild(cert_pem):
        cert_bytes, key_bytes = _build_certificate()
        cert_pem.write_bytes(cert_bytes)
        key_pem.write_bytes(key_bytes)
        der = x509.load_pem_x509_certificate(cert_bytes).public_bytes(serialization.Encoding.DER)
        cert_der.write_bytes(der)
        try:
            key_pem.chmod(0o600)
        except Exception:
            pass
    elif not cert_der.exists():
        der = x509.load_pem_x509_certificate(cert_pem.read_bytes()).public_bytes(
            serialization.Encoding.DER
        )
        cert_der.write_bytes(der)
    return cert_pem, key_pem, cert_der


def thumbprint() -> str:
    _, _, cert_der = ensure_certificates()
    return hashlib.sha1(cert_der.read_bytes()).hexdigest().upper()


def _certutil(args: list[str]) -> tuple[int, str]:
    result = subprocess.run(
        ["certutil"] + args,
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    raw = (result.stdout or b"") + (result.stderr or b"")
    for encoding in ("gbk", "utf-8", "mbcs"):
        try:
            return result.returncode, raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return result.returncode, raw.decode("utf-8", errors="replace")


def is_trusted() -> bool:
    try:
        ensure_certificates()
        code, output = _certutil(["-user", "-store", "Root", thumbprint()])
        return code == 0 and thumbprint() in output.replace(" ", "").upper()
    except Exception:
        return False


def install_trust() -> tuple[bool, str]:
    try:
        _, _, cert_der = ensure_certificates()
        code, output = _certutil(["-user", "-addstore", "-f", "Root", str(cert_der)])
        return code == 0, output.strip()
    except Exception as exc:  # pragma: no cover - defensive
        return False, str(exc)
