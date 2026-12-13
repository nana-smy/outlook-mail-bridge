"""Greeting-aware TCP pump.

Windows Mail opens an IMAP connection and sends commands without waiting for the
server greeting. email-oauth2-proxy closes such connections immediately, so this
pump sits in front of it: it connects to the backend, forwards the greeting to the
client, and only then starts relaying bytes in both directions.

Each listen port accepts both implicit TLS and plaintext clients, decided by the
first byte of the stream (0x16 == TLS handshake).
"""
from __future__ import annotations

import socket
import ssl
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from . import paths
from .settings import get_settings

LOG_MAX_BYTES = 1_000_000

# Windows Mail syncs several folders at once, so it opens a burst of IMAP
# sessions. Microsoft's endpoint caps concurrent sessions per mailbox: measured
# 6 concurrent logins all succeed, 8 leave half refused, 11 are all refused with
# "NO User is authenticated but not connected", which the client reports as a
# bad password. Keeping upstream sessions under that cap makes the client wait
# a moment instead of being told its credentials are wrong.
IMAP_UPSTREAM_LIMIT = 5
SMTP_UPSTREAM_LIMIT = 2
UPSTREAM_SLOT_TIMEOUT = 60.0


def _log(message: str, log_path: Path | None = None) -> None:
    target = log_path or paths.pump_log_path()
    try:
        if target.exists() and target.stat().st_size > LOG_MAX_BYTES:
            target.replace(target.with_suffix(".old.log"))
    except Exception:
        pass
    line = "%s %s\n" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), message)
    try:
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(line)
    except Exception:
        pass


class Pump:
    def __init__(
        self,
        routes: dict[int, tuple[int, int]],
        cert_path: Path,
        key_path: Path,
        limits: dict[int, int] | None = None,
    ):
        self.routes = routes
        self.limits = limits or {}
        self.log_path = paths.pump_log_path()
        self.server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.server_ctx.load_cert_chain(str(cert_path), str(key_path))
        self.client_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.client_ctx.check_hostname = False
        self.client_ctx.verify_mode = ssl.CERT_NONE
        self._sockets: list[socket.socket] = []
        self._stop = threading.Event()
        self._slots = {
            port: threading.BoundedSemaphore(self.limits.get(port, IMAP_UPSTREAM_LIMIT))
            for port in routes
        }

    # -- plumbing -----------------------------------------------------------
    UPSTREAM_WAIT_SECONDS = 20.0

    def _connect(self, port: int) -> socket.socket:
        """Connect to the backend, tolerating one that is still starting up.

        At logon the mail client can reach this listener before emailproxy has
        finished initialising. Retrying here makes the client wait a moment
        instead of receiving a dropped connection, which Windows Mail surfaces
        as "update your password".
        """
        deadline = time.time() + self.UPSTREAM_WAIT_SECONDS
        while True:
            try:
                return socket.create_connection(("127.0.0.1", port), timeout=5)
            except OSError as exc:
                if time.time() >= deadline:
                    raise
                _log("backend %s not ready (%r) - retrying" % (port, exc), self.log_path)
                time.sleep(0.5)

    def _pump(self, src, dst, tag: str) -> None:
        total = 0
        try:
            while not self._stop.is_set():
                data = src.recv(65536)
                if not data:
                    break
                total += len(data)
                dst.sendall(data)
        except Exception:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_WR)
            except Exception:
                pass
            _log("%s closed after %d bytes" % (tag, total), self.log_path)

    def _handle(self, conn: socket.socket, port: int) -> None:
        tls_port, plain_port = self.routes[port]
        upstream = None
        slot = self._slots.get(port)
        held = False
        try:
            conn.settimeout(1.5)
            try:
                first = conn.recv(1, socket.MSG_PEEK)
            except (socket.timeout, TimeoutError):
                # The client is politely waiting for the greeting: treat it as plaintext.
                first = b""
            except Exception:
                return
            if slot is not None:
                if not slot.acquire(timeout=UPSTREAM_SLOT_TIMEOUT):
                    _log(
                        "%s upstream busy for %.0fs - turning the client away"
                        % (port, UPSTREAM_SLOT_TIMEOUT),
                        self.log_path,
                    )
                    try:
                        conn.sendall(b"* BYE [UNAVAILABLE] local proxy busy, retry shortly\r\n")
                    except Exception:
                        pass
                    return
                held = True
            if not first:
                upstream = self._connect(plain_port)
                mode = "plain"
            elif first[:1] == b"\x16":
                conn = self.server_ctx.wrap_socket(conn, server_side=True)
                raw = self._connect(tls_port)
                upstream = self.client_ctx.wrap_socket(raw, server_hostname="127.0.0.1")
                mode = "tls"
            else:
                upstream = self._connect(plain_port)
                mode = "plain"
            conn.settimeout(None)

            greeting = b""
            upstream.settimeout(60)
            try:
                greeting = upstream.recv(8192)
            except Exception as exc:
                _log("%s greeting error: %r" % (port, exc), self.log_path)
            if greeting:
                try:
                    conn.sendall(greeting)
                except Exception as exc:
                    _log("%s send greeting failed: %r" % (port, exc), self.log_path)
                    return
            upstream.settimeout(None)
            threading.Thread(
                target=self._pump, args=(conn, upstream, "%s client->proxy" % port), daemon=True
            ).start()
            self._pump(upstream, conn, "%s proxy->client" % port)
            _log("%s %s relay started" % (port, mode), self.log_path)
        except Exception as exc:
            _log("%s handle error: %r" % (port, exc), self.log_path)
        finally:
            for sock in (conn, upstream):
                try:
                    if sock is not None:
                        sock.close()
                except Exception:
                    pass
            if held:
                try:
                    slot.release()
                except Exception:
                    pass

    def _serve(self, port: int) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", port))
        sock.listen(64)
        sock.settimeout(1.0)
        self._sockets.append(sock)
        _log("listening on %s" % port, self.log_path)
        while not self._stop.is_set():
            try:
                conn, _addr = sock.accept()
            except socket.timeout:
                continue
            except Exception as exc:
                _log("accept error on %s: %r" % (port, exc), self.log_path)
                break
            threading.Thread(target=self._handle, args=(conn, port), daemon=True).start()

    # -- lifecycle ----------------------------------------------------------
    def start(self) -> None:
        for port in self.routes:
            threading.Thread(target=self._serve, args=(port,), daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        for sock in self._sockets:
            try:
                sock.close()
            except Exception:
                pass


def build_routes() -> dict[int, tuple[int, int]]:
    settings = get_settings()
    return {
        settings.imap_port: (settings.imap_tls_port, settings.imap_plain_port),
        settings.smtp_port: (settings.smtp_tls_port, settings.smtp_plain_port),
    }


def build_limits() -> dict[int, int]:
    settings = get_settings()
    return {
        settings.imap_port: IMAP_UPSTREAM_LIMIT,
        settings.smtp_port: SMTP_UPSTREAM_LIMIT,
    }


def run_forever() -> None:
    from .certs import ensure_certificates

    cert, key, _ = ensure_certificates()
    pump = Pump(build_routes(), cert, key, build_limits())
    pump.start()
    _log("pump started", paths.pump_log_path())
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pump.stop()
    except Exception:  # pragma: no cover - defensive
        _log(traceback.format_exc(), paths.pump_log_path())