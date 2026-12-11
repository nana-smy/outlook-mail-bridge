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
