"""Process supervision for the proxy and pump, plus the OAuth authorisation flow."""
from __future__ import annotations

import configparser
import ctypes
import json
import os
import re
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from . import certs, paths
from .settings import get_settings

URL_RE = re.compile(r"https://login\.microsoftonline\.com/[^\s\"'<>]+")
STILL_ACTIVE = 259
CREATE_FLAGS = 0
if sys.platform == "win32":
    CREATE_FLAGS = subprocess.CREATE_NO_WINDOW | 0x00000008  # DETACHED_PROCESS


# --------------------------------------------------------------------------- utils
def base_command() -> list[str]:
    if paths.is_frozen():
        return [sys.executable]
    return [sys.executable, "-m", "outlookbridge"]


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
            return True
        except Exception:
            return False
    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        return bool(ok) and code.value == STILL_ACTIVE
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def port_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def read_state() -> dict:
    path = paths.state_path()
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_state(state: dict) -> None:
    paths.state_path().write_text(json.dumps(state, indent=2), encoding="utf-8")


def _spawn(args: list[str], log_path: Path) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(log_path, "ab")
    try:
        process = subprocess.Popen(
            base_command() + args,
            stdout=handle,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            creationflags=CREATE_FLAGS,
            cwd=str(paths.app_dir()),
            close_fds=True,
        )
    finally:
        handle.close()
    return process.pid


def _kill(pid: int | None) -> None:
    if not pid_alive(pid):
        return
    subprocess.run(
        ["taskkill", "/PID", str(pid), "/T", "/F"],
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def tail(path: Path, lines: int = 120) -> str:
    try:
        data = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        return "\n".join(data[-lines:])
    except Exception:
        return ""


# --------------------------------------------------------------------------- accounts
def authorised_accounts() -> set[str]:
    path = paths.token_cache_path()
    if not path.exists():
        return set()
    parser = configparser.ConfigParser()
    try:
        parser.read_string(path.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return set()
    found = set()
    for section in parser.sections():
        if parser.has_option(section, "refresh_token") and parser.get(section, "refresh_token").strip():
            found.add(section.lower())
    return found


def is_authorised(email: str) -> bool:
    return email.lower() in authorised_accounts()


# --------------------------------------------------------------------------- lifecycle
def status() -> dict:
    settings = get_settings()
    state = read_state()
    proxy_pid = state.get("proxy_pid")
    pump_pid = state.get("pump_pid")
    proxy_up = pid_alive(proxy_pid) or port_open(settings.imap_tls_port)
    pump_up = pid_alive(pump_pid) or port_open(settings.imap_port)
    cert_ok = certs.is_trusted()
    return {
        "running": bool(proxy_up and pump_up),
        "proxy_running": bool(proxy_up),
        "pump_running": bool(pump_up),
        "cert_trusted": cert_ok,
        "imap_port": settings.imap_port,
        "smtp_port": settings.smtp_port,
        "accounts": [
            {
                "email": account.email,
                "client_id": account.client_id,
                "tenant": account.tenant,
                "authorised": is_authorised(account.email),
            }
            for account in settings.accounts
        ],
        "data_dir": str(paths.data_dir()),
        "version": paths.APP_VERSION,
    }


def ensure_certificates(force: bool = False) -> dict:
    cert, key, der = certs.ensure_certificates(force=force)
    trusted = certs.is_trusted()
    if not trusted:
        ok, _output = certs.install_trust()
        trusted = ok
    return {"cert": str(cert), "key": str(key), "der": str(der), "trusted": trusted}


def start(require_auth: bool = True) -> dict:
    settings = get_settings()
    if not settings.accounts:
        return {"ok": False, "message": "还没有添加邮箱账户。"}
    if require_auth and not any(is_authorised(a.email) for a in settings.accounts):
        return {"ok": False, "message": "账户尚未授权，请先点击“授权”。"}

    settings.write_proxy_config()
    ensure_certificates()

    state = read_state()
    started = []

    if not (pid_alive(state.get("pump_pid")) or port_open(settings.imap_port)):
        state["pump_pid"] = _spawn(["--run-pump"], paths.pump_log_path())
        started.append("pump")

    if not (pid_alive(state.get("proxy_pid")) or port_open(settings.imap_tls_port)):
        state["proxy_pid"] = _spawn(
            [
                "--run-proxy",
                "--no-gui",
                "--config-file",
                str(paths.proxy_config_path()),
                "--cache-store",
                str(paths.token_cache_path()),
                "--log-file",
                str(paths.proxy_log_path()),
            ],
            paths.proxy_log_path(),
        )
        started.append("proxy")

    write_state(state)
    time.sleep(1.2)
    current = status()
    return {
        "ok": current["proxy_running"] and current["pump_running"],
        "message": "服务已启动" if started else "服务已在运行",
        "status": current,
    }


def stop() -> dict:
    state = read_state()
    _kill(state.get("proxy_pid"))
    _kill(state.get("pump_pid"))
    write_state({})
    time.sleep(0.8)
    return {"ok": True, "message": "服务已停止", "status": status()}


def restart() -> dict:
    stop()
    time.sleep(1.0)
    return start(require_auth=False)


# --------------------------------------------------------------------------- oauth
def _collect_url(log_path: Path, pid: int, timeout: float = 90.0) -> str | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        text = log_path.read_text(encoding="utf-8", errors="ignore") if log_path.exists() else ""
        match = URL_RE.search(text)
        if match:
            return match.group(0)
        if not pid_alive(pid):
            return None
        time.sleep(0.4)
    return None


def authorize(email: str, timeout: float = 300.0) -> dict:
    settings = get_settings()
    account = settings.account(email)
    if account is None:
        return {"ok": False, "message": "账户不存在。"}

    settings.write_proxy_config()
    ensure_certificates()

    auth_log = paths.data_dir() / "auth.log"
    auth_log.write_text("", encoding="utf-8")
    cache = paths.token_cache_path()
    baseline = cache.stat().st_mtime if cache.exists() else 0.0

    # Ask the proxy to run its own authorisation server, which listens on :8080.
    pid = _spawn(
        [
            "--run-proxy",
            "--no-gui",
            "--local-server-auth",
            "--config-file",
            str(paths.proxy_config_path()),
            "--cache-store",
            str(cache),
            "--log-file",
            str(auth_log),
        ],
        auth_log,
    )

    url = _collect_url(auth_log, pid)
    if not url:
        _kill(pid)
        return {
            "ok": False,
            "message": "没有取到授权链接，请检查 auth.log。",
            "detail": tail(auth_log, 40),
        }

    try:
        webbrowser.open(url)
    except Exception:
        pass

    deadline = time.time() + timeout
    while time.time() < deadline:
        if cache.exists() and cache.stat().st_mtime > baseline and is_authorised(email):
            break
        if not pid_alive(pid):
            break
        time.sleep(0.8)

    _kill(pid)
    time.sleep(0.4)

    if is_authorised(email):
        return {"ok": True, "message": "授权成功。", "url": url}
    return {
        "ok": False,
        "message": "授权未完成，请重新尝试。",
        "url": url,
        "detail": tail(auth_log, 60),
    }


def logs(which: str = "proxy", lines: int = 200) -> str:
    mapping = {
        "proxy": paths.proxy_log_path(),
        "pump": paths.pump_log_path(),
        "auth": paths.data_dir() / "auth.log",
    }
    return tail(mapping.get(which, paths.proxy_log_path()), lines)
