"""Desktop shell: creates the WebView window that hosts the UI."""
from __future__ import annotations

import socket
import sys

import webview

from . import paths
from .api import Api

LOCK_PORT = 47990


def _acquire_lock() -> socket.socket | None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", LOCK_PORT))
        sock.listen(1)
        return sock
    except OSError:
        sock.close()
        return None


def run_gui() -> int:
    lock = _acquire_lock()
    if lock is None:
        print("Outlook Mail Bridge is already running.")
        return 0

    webview.create_window(
        "Outlook Mail Bridge",
        url=str(paths.web_dir() / "index.html"),
        js_api=Api(),
        width=1120,
        height=760,
        min_size=(960, 660),
        background_color="#F4F5F7",
    )
    webview.start()
    return 0


if __name__ == "__main__":
    sys.exit(run_gui())
