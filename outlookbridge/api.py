"""Bridge between the HTML UI and the Python backend."""
from __future__ import annotations

import os
import threading
import time
import webbrowser

from . import autostart, paths, service
from .settings import DEFAULT_CLIENT_ID, Account, get_settings

_lock = threading.Lock()
_busy = {"action": "", "started": 0.0}


def _set_busy(action: str) -> None:
    _busy["action"] = action
    _busy["started"] = time.time()


def _idle() -> None:
    _busy["action"] = ""


class Api:
    """Exposed to JavaScript as window.pywebview.api."""

    # ---- state ------------------------------------------------------------
    def get_state(self) -> dict:
        settings = get_settings()
        data = service.status()
        data["busy"] = _busy["action"]
        data["autostart"] = autostart.is_enabled()
        data["client_id_default"] = settings.accounts[0].client_id if settings.accounts else ""
        data["accounts"] = data.get("accounts", [])
        return data

    def get_suggested_client_id(self) -> str:
        return DEFAULT_CLIENT_ID

    # ---- accounts ---------------------------------------------------------
    def add_account(self, email: str, client_id: str = "", tenant: str = "") -> dict:
        email = (email or "").strip()
        account = Account(
            email=email,
            client_id=(client_id or "").strip() or DEFAULT_CLIENT_ID,
            tenant=(tenant or "").strip() or "common",
        )
        if not account.valid:
            return {"ok": False, "message": "邮箱地址格式不正确。"}
        with _lock:
            settings = get_settings()
            settings.upsert_account(account)
            settings.save()
            settings.write_proxy_config()
        return {"ok": True, "message": "账户已添加。", "state": self.get_state()}

    def remove_account(self, email: str) -> dict:
        with _lock:
            settings = get_settings()
            settings.remove_account(email)
            settings.save()
            settings.write_proxy_config()
        return {"ok": True, "message": "账户已移除。", "state": self.get_state()}

    # ---- oauth ------------------------------------------------------------
    def authorize(self, email: str) -> dict:
        _set_busy("authorize")
        try:
            result = service.authorize(email)
        finally:
            _idle()
        result["state"] = self.get_state()
        return result

    # ---- service ----------------------------------------------------------
    def start(self) -> dict:
        _set_busy("start")
        try:
            result = service.start()
        finally:
            _idle()
        result["state"] = self.get_state()
        return result

    def stop(self) -> dict:
        _set_busy("stop")
        try:
            result = service.stop()
        finally:
            _idle()
        result["state"] = self.get_state()
        return result

    def restart(self) -> dict:
        _set_busy("restart")
        try:
            result = service.restart()
        finally:
            _idle()
        result["state"] = self.get_state()
        return result

    # ---- settings ---------------------------------------------------------
    def set_autostart(self, enabled: bool) -> dict:
        ok = autostart.apply(bool(enabled))
        settings = get_settings()
        settings.autostart = bool(enabled)
        settings.save()
        return {
            "ok": ok,
            "message": "已开启开机自启。" if enabled else "已关闭开机自启。",
            "state": self.get_state(),
        }

    def set_ports(self, imap_port: int, smtp_port: int) -> dict:
        try:
            imap_port = int(imap_port)
            smtp_port = int(smtp_port)
        except Exception:
            return {"ok": False, "message": "端口必须是数字。"}
        if not (1024 <= imap_port <= 65000 and 1024 <= smtp_port <= 65000):
            return {"ok": False, "message": "端口需要在 1024-65000 之间。"}
        if abs(imap_port - smtp_port) < 3:
            return {"ok": False, "message": "两组端口需要至少相差 3。"}
        with _lock:
            settings = get_settings()
            settings.imap_port = imap_port
            settings.smtp_port = smtp_port
            settings.save()
            settings.write_proxy_config()
        return {"ok": True, "message": "端口已更新，重启服务后生效。", "state": self.get_state()}

    # ---- certificates -----------------------------------------------------
    def install_certificate(self) -> dict:
        info = service.ensure_certificates()
        return {
            "ok": info["trusted"],
            "message": "证书已安装并受信任。" if info["trusted"] else "证书安装失败。",
            "state": self.get_state(),
        }

    # ---- misc -------------------------------------------------------------
    def get_logs(self, which: str = "proxy") -> str:
        return service.logs(which)

    def open_data_dir(self) -> dict:
        try:
            os.startfile(str(paths.data_dir()))
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def open_url(self, url: str) -> dict:
        try:
            webbrowser.open(url)
            return {"ok": True}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def client_hint(self) -> dict:
        settings = get_settings()
        return {
            "server": "127.0.0.1",
            "imap_port": settings.imap_port,
            "smtp_port": settings.smtp_port,
            "password": "proxy",
            "note": "在邮件应用里新建 IMAP 账户：服务器填 127.0.0.1，"
            "IMAP 端口 %d，SMTP 端口 %d，用户名填完整邮箱，密码填 proxy，不要勾选 SSL。"
            % (settings.imap_port, settings.smtp_port),
        }

    def quit(self) -> dict:
        return {"ok": True}
