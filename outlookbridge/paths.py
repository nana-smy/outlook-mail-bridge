"""Path helpers shared across the app."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "Outlook Mail Bridge"
APP_ID = "OutlookMailBridge"
APP_VERSION = "1.0.2"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    """Directory that holds the executable (frozen) or the project root (source)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def resource_dir() -> Path:
    """Directory that holds bundled resources such as web assets."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base)
    return app_dir()


def web_dir() -> Path:
    return resource_dir() / "web"


def data_dir() -> Path:
    """Writable directory for settings, config, certificates and caches."""
    env = os.environ.get("OUTLOOKBRIDGE_DATA")
    if env:
        path = Path(env)
    elif is_frozen() and (app_dir() / "portable.marker").exists():
        path = app_dir() / "data"
    else:
        root = os.environ.get("APPDATA") or str(Path.home())
        path = Path(root) / APP_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings_path() -> Path:
    return data_dir() / "settings.json"


def proxy_config_path() -> Path:
    return data_dir() / "emailproxy.config"


def token_cache_path() -> Path:
    return data_dir() / "emailproxy.cache"


def proxy_log_path() -> Path:
    return data_dir() / "emailproxy.log"


def pump_log_path() -> Path:
    return data_dir() / "pump.log"


def tls_dir() -> Path:
    path = data_dir() / "local-tls"
    path.mkdir(parents=True, exist_ok=True)
    return path


def state_path() -> Path:
    return data_dir() / "runtime.json"
