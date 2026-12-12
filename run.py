"""PyInstaller entry point.

Running ``outlookbridge/__main__.py`` directly would break the package-relative
imports, so the frozen build starts here instead.

``emailproxy`` is imported at module level on purpose: it is a single-file
dependency vendored at the repository root, and a top-level import guarantees
PyInstaller's analysis picks it up regardless of how the sub-command branches
import it later.
"""
import os
import sys


def _configure_ca_bundle() -> None:
    """Point OpenSSL at the bundled CA store before anything opens a socket.

    A frozen build cannot see the interpreter's site-packages, so without this
    the TLS handshake towards outlook.office365.com falls back to whatever the
    Windows certificate store happens to expose and fails intermittently - the
    mail client reports that as "update your password". Doing it here runs
    earlier than ``emailproxy``'s own bootstrap and every spawned subprocess
    inherits the environment.
    """
    if os.environ.get("SSL_CERT_FILE"):
        return
    try:
        import certifi
    except Exception:  # pragma: no cover - certifi is a hard build dependency
        return
    bundle = certifi.where()
    if bundle and os.path.exists(bundle):
        os.environ["SSL_CERT_FILE"] = bundle


_configure_ca_bundle()

import emailproxy  # noqa: F401,E402  (imported for bundling, used by --run-proxy)

from outlookbridge.__main__ import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())