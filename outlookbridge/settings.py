"""Settings model and generation of the email-oauth2-proxy configuration file."""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path

from . import paths

# Thunderbird's public client id. It is used as the default so the app works out of the box;
# users who prefer their own Azure app registration can override it per account.
DEFAULT_CLIENT_ID = "9e5f94bc-e8a4-4e73-b8be-63364c29d753"
SCOPE = (
    "https://outlook.office.com/IMAP.AccessAsUser.All "
    "https://outlook.office.com/SMTP.Send "
    "offline_access"
)
IMAP_HOST = "outlook.office365.com"
SMTP_HOST = "smtp-mail.outlook.com"


@dataclass
class Account:
    email: str
    client_id: str = DEFAULT_CLIENT_ID
    tenant: str = "common"

    @property
    def valid(self) -> bool:
        return "@" in self.email and "." in self.email.split("@")[-1]

    def to_dict(self) -> dict:
        return {"email": self.email, "client_id": self.client_id, "tenant": self.tenant}

    @classmethod
    def from_dict(cls, data: dict) -> "Account":
        return cls(
            email=str(data.get("email", "")).strip(),
            client_id=str(data.get("client_id") or DEFAULT_CLIENT_ID).strip(),
            tenant=str(data.get("tenant") or "common").strip() or "common",
        )


@dataclass
class Settings:
    accounts: list[Account] = field(default_factory=list)
    imap_port: int = 1143
    smtp_port: int = 1587
    autostart: bool = False
    log_level: str = "info"

    # ---- ports -------------------------------------------------------------
    @property
    def imap_tls_port(self) -> int:
        return self.imap_port + 1

    @property
    def imap_plain_port(self) -> int:
        return self.imap_port + 2

    @property
    def smtp_tls_port(self) -> int:
        return self.smtp_port + 1

    @property
    def smtp_plain_port(self) -> int:
        return self.smtp_port + 2

    # ---- persistence -------------------------------------------------------
    @classmethod
    def load(cls) -> "Settings":
        path = paths.settings_path()
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return cls()
        accounts = [Account.from_dict(a) for a in data.get("accounts", []) if a.get("email")]
        return cls(
            accounts=accounts,
            imap_port=int(data.get("imap_port", 1143)),
            smtp_port=int(data.get("smtp_port", 1587)),
            autostart=bool(data.get("autostart", False)),
            log_level=str(data.get("log_level", "info")),
        )

    def save(self) -> None:
        payload = {
            "accounts": [a.to_dict() for a in self.accounts],
            "imap_port": self.imap_port,
            "smtp_port": self.smtp_port,
            "autostart": self.autostart,
            "log_level": self.log_level,
        }
        paths.settings_path().write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    # ---- derived state -----------------------------------------------------
    def account(self, email: str) -> Account | None:
        for item in self.accounts:
            if item.email.lower() == email.lower():
                return item
        return None

    def upsert_account(self, account: Account) -> None:
        for index, existing in enumerate(self.accounts):
            if existing.email.lower() == account.email.lower():
                self.accounts[index] = account
                return
        self.accounts.append(account)

    def remove_account(self, email: str) -> None:
        self.accounts = [a for a in self.accounts if a.email.lower() != email.lower()]

    # ---- proxy config ------------------------------------------------------
    def render_proxy_config(self) -> str:
        cert = paths.tls_dir() / "cert.pem"
        key = paths.tls_dir() / "key.pem"
        lines: list[str] = [
            f"[IMAP-{self.imap_tls_port}]",
            f"server_address = {IMAP_HOST}",
            "server_port = 993",
            "local_address = 127.0.0.1",
            f"local_certificate_path = {cert}",
            f"local_key_path = {key}",
            "",
            f"[IMAP-{self.imap_plain_port}]",
            f"server_address = {IMAP_HOST}",
            "server_port = 993",
            "local_address = 127.0.0.1",
            "",
            f"[SMTP-{self.smtp_tls_port}]",
            f"server_address = {SMTP_HOST}",
            "server_port = 587",
            "server_starttls = True",
            "local_address = 127.0.0.1",
            f"local_certificate_path = {cert}",
            f"local_key_path = {key}",
            "",
            f"[SMTP-{self.smtp_plain_port}]",
            f"server_address = {SMTP_HOST}",
            "server_port = 587",
            "server_starttls = True",
            "local_address = 127.0.0.1",
            "",
        ]

        for account in self.accounts:
            if not account.valid:
                continue
            lines += [
                f"[{account.email}]",
                f"permission_url = https://login.microsoftonline.com/{account.tenant}/oauth2/v2.0/authorize",
                f"token_url = https://login.microsoftonline.com/{account.tenant}/oauth2/v2.0/token",
                f"oauth2_scope = {SCOPE}",
                "redirect_uri = http://localhost:8080",
                f"client_id = {account.client_id}",
                "",
            ]

        return "\n".join(lines)

    def write_proxy_config(self) -> Path:
        path = paths.proxy_config_path()
        path.write_text(self.render_proxy_config(), encoding="utf-8")
        return path


_lock = threading.Lock()
_current: Settings | None = None


def get_settings() -> Settings:
    global _current
    with _lock:
        if _current is None:
            _current = Settings.load()
        return _current


def reload_settings() -> Settings:
    global _current
    with _lock:
        _current = Settings.load()
        return _current
