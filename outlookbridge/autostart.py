"""Start with Windows support.

Two mechanisms are used, because some managed machines deny write access to
the per-user Run key:

1. ``HKCU\\...\\Run`` value (preferred, instant and easy to inspect).
2. A shortcut in the user's Startup folder (fallback).

``is_enabled`` reports True when either is present, and ``disable`` clears both.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from . import paths

try:  # pragma: no cover - availability depends on platform
    import winreg
except ImportError:  # pragma: no cover - non-Windows
    winreg = None

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "OutlookMailBridge"
LINK_NAME = "Outlook Mail Bridge.lnk"
SHORTCUT_DESCRIPTION = "Outlook Mail Bridge - local OAuth2 mail proxy"


def _launch_parts() -> tuple[str, str]:
    """Return (executable, arguments) used to start the proxy in the background."""
    exe = Path(sys.executable)
    if paths.is_frozen():
        return str(exe), "--hidden"
    pythonw = exe.with_name("pythonw.exe")
    target = pythonw if pythonw.exists() else exe
    return str(target), "-m outlookbridge --hidden"


def launch_command() -> str:
    target, args = _launch_parts()
    return '"%s" %s' % (target, args)


def startup_dir() -> Path | None:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def shortcut_path() -> Path | None:
    directory = startup_dir()
    return directory / LINK_NAME if directory else None


def _run_key_value() -> str | None:
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return value or None
    except OSError:
        return None


def _write_run_key() -> bool:
    if winreg is None:
        return False
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_WRITE) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, launch_command())
        return True
    except OSError:
        return False


def _remove_run_key() -> bool:
    if winreg is None:
        return True
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_WRITE) as key:
            winreg.DeleteValue(key, VALUE_NAME)
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return False


def _write_shortcut() -> bool:
    target = shortcut_path()
    if target is None:
        return False
    try:
        from . import shortcut as _shortcut

        target.parent.mkdir(parents=True, exist_ok=True)
        executable, arguments = _launch_parts()
        _shortcut.create_shortcut(
            str(target),
            executable,
            arguments=arguments,
            working_dir=str(paths.app_dir()),
            description=SHORTCUT_DESCRIPTION,
            icon=executable,
        )
        return True
    except Exception:
        return False


def _remove_shortcut() -> bool:
    target = shortcut_path()
    if target is None:
        return True
    try:
        target.unlink()
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return False


def is_enabled() -> bool:
    if _run_key_value():
        return True
    target = shortcut_path()
    return bool(target is not None and target.exists())


def enable() -> bool:
    if _write_run_key():
        # A leftover startup shortcut would launch a second copy; drop it.
        _remove_shortcut()
        return True
    return _write_shortcut()


def disable() -> bool:
    removed_key = _remove_run_key()
    removed_link = _remove_shortcut()
    return removed_key and removed_link


def apply(enabled: bool) -> bool:
    return enable() if enabled else disable()