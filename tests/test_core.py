import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from outlookbridge import autostart
from outlookbridge.settings import DEFAULT_CLIENT_ID, Account, Settings


def test_account_validation():
    assert Account("someone@outlook.com").valid
    assert not Account("someone").valid
    assert not Account("someone@localhost").valid
    assert Account("someone@outlook.com").client_id == DEFAULT_CLIENT_ID


def test_default_ports_derivation():
    settings = Settings(imap_port=1143, smtp_port=1587)
    assert settings.imap_tls_port == 1144
    assert settings.imap_plain_port == 1145
    assert settings.smtp_tls_port == 1588
    assert settings.smtp_plain_port == 1589


def test_proxy_config_contains_listeners_and_account(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTLOOKBRIDGE_DATA", str(tmp_path))
    settings = Settings(accounts=[Account("user@outlook.com")])
    text = settings.render_proxy_config()

    assert "[IMAP-1144]" in text
    assert "[IMAP-1145]" in text
    assert "[SMTP-1588]" in text
    assert "[SMTP-1589]" in text
    assert "[user@outlook.com]" in text
    assert "redirect_uri = http://localhost:8080" in text
    assert "offline_access" in text
    assert "local_certificate_path" in text


def test_invalid_accounts_are_skipped(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTLOOKBRIDGE_DATA", str(tmp_path))
    settings = Settings(accounts=[Account("broken")])
    assert "[broken]" not in settings.render_proxy_config()


def test_upsert_and_remove_account():
    settings = Settings()
    settings.upsert_account(Account("a@outlook.com"))
    settings.upsert_account(Account("A@outlook.com", client_id="custom-id"))
    assert len(settings.accounts) == 1
    assert settings.accounts[0].client_id == "custom-id"

    settings.remove_account("a@outlook.com")
    assert settings.accounts == []


def test_autostart_command_uses_hidden_flag():
    assert "--hidden" in autostart.launch_command()


def test_autostart_falls_back_to_startup_shortcut(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(autostart, "_write_run_key", lambda: False)
    monkeypatch.setattr(autostart, "_write_shortcut", lambda: True)

    assert autostart.enable() is True


def test_autostart_detects_startup_shortcut(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(autostart, "_run_key_value", lambda: None)

    target = autostart.shortcut_path()
    assert target is not None
    assert autostart.is_enabled() is False

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"stub")
    assert autostart.is_enabled() is True


def test_autostart_disable_clears_both_locations(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    calls = []
    monkeypatch.setattr(autostart, "_remove_run_key", lambda: calls.append("run") or True)
    monkeypatch.setattr(autostart, "_remove_shortcut", lambda: calls.append("link") or True)

    assert autostart.disable() is True
    assert sorted(calls) == ["link", "run"]


def test_pump_routes_follow_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTLOOKBRIDGE_DATA", str(tmp_path))
    from outlookbridge import settings as settings_module

    settings_module._current = Settings(imap_port=2143, smtp_port=2587)
    from outlookbridge.pump import build_routes

    routes = build_routes()
    assert routes[2143] == (2144, 2145)
    assert routes[2587] == (2588, 2589)
    settings_module._current = None


def _legacy_cert_without_ip():
    import datetime
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    now = datetime.datetime.now(datetime.timezone.utc)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=3000))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False
        )
        .sign(key, hashes.SHA256())
    )
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    )
    return cert.public_bytes(serialization.Encoding.PEM), key_pem


def test_ensure_certificates_replaces_legacy_certificate(tmp_path, monkeypatch):
    import ipaddress

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization

    from outlookbridge import certs, paths

    monkeypatch.setenv("OUTLOOKBRIDGE_DATA", str(tmp_path))
    tls = paths.tls_dir()
    cert_pem, key_pem = _legacy_cert_without_ip()
    (tls / "cert.pem").write_bytes(cert_pem)
    (tls / "key.pem").write_bytes(key_pem)
    legacy_thumb = x509.load_pem_x509_certificate(cert_pem).fingerprint(hashes.SHA1()).hex().upper()

    certs.ensure_certificates()

    new_thumb = certs.thumbprint()
    assert new_thumb != legacy_thumb, "legacy certificate without IP SAN must be replaced"
    rebuilt = x509.load_pem_x509_certificate(certs.cert_paths()[0].read_bytes())
    san = rebuilt.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert ipaddress.ip_address("127.0.0.1") in san.get_values_for_type(x509.IPAddress)
    assert certs.needs_rebuild(certs.cert_paths()[0]) is False


def test_pump_upstream_limits_follow_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTLOOKBRIDGE_DATA", str(tmp_path))
    from outlookbridge import settings as settings_module

    settings_module._current = Settings(imap_port=2143, smtp_port=2587)
    from outlookbridge.pump import IMAP_UPSTREAM_LIMIT, SMTP_UPSTREAM_LIMIT, build_limits

    limits = build_limits()
    assert limits[2143] == IMAP_UPSTREAM_LIMIT
    assert limits[2587] == SMTP_UPSTREAM_LIMIT
    # Microsoft refuses concurrent IMAP sessions above a small cap, and the
    # client reads that refusal as a bad password, so stay well under it.
    assert 2 <= IMAP_UPSTREAM_LIMIT <= 6
    settings_module._current = None


def test_pump_gate_created_per_listen_port(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTLOOKBRIDGE_DATA", str(tmp_path))
    from outlookbridge import certs, settings as settings_module

    settings_module._current = Settings(imap_port=2143, smtp_port=2587)
    from outlookbridge.pump import IMAP_UPSTREAM_LIMIT, Pump, build_limits, build_routes

    cert, key, _ = certs.ensure_certificates()
    pump = Pump(build_routes(), cert, key, build_limits())

    assert set(pump._slots) == {2143, 2587}
    assert pump._slots[2143]._value == IMAP_UPSTREAM_LIMIT
    settings_module._current = None


def test_pump_gate_turns_client_away_only_when_saturated(tmp_path, monkeypatch):
    """The gate must hand out exactly `limit` slots and refuse the next one."""
    monkeypatch.setenv("OUTLOOKBRIDGE_DATA", str(tmp_path))
    from outlookbridge import settings as settings_module

    settings_module._current = Settings(imap_port=2143, smtp_port=2587)
    from outlookbridge.pump import IMAP_UPSTREAM_LIMIT, Pump, build_limits, build_routes

    from outlookbridge import certs

    cert, key, _ = certs.ensure_certificates()
    pump = Pump(build_routes(), cert, key, build_limits())
    slot = pump._slots[2143]

    held = [slot.acquire(timeout=0) for _ in range(IMAP_UPSTREAM_LIMIT)]
    assert all(held)
    assert slot.acquire(timeout=0) is False

    for _ in held:
        slot.release()
    assert slot.acquire(timeout=0) is True
    slot.release()
    settings_module._current = None
