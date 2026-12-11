"""Headless start-up used by the logon autostart entry."""
from __future__ import annotations

from . import paths
from .settings import get_settings


def boot_hidden() -> int:
    from . import service

    try:
        settings = get_settings()
        if not settings.accounts:
            return 0
        service.ensure_certificates()
        settings.write_proxy_config()
        result = service.start(require_auth=False)
        if not result.get("ok"):
            service.logs("proxy", 5)
        return 0
    except Exception as exc:  # pragma: no cover - defensive
        try:
            log = paths.data_dir() / "boot.log"
            log.write_text("boot failed: %r\n" % (exc,), encoding="utf-8")
        except Exception:
            pass
        return 1
