"""PyInstaller entry point.

Running ``outlookbridge/__main__.py`` directly would break the package-relative
imports, so the frozen build starts here instead.

``emailproxy`` is imported at module level on purpose: it is a single-file
dependency vendored at the repository root, and a top-level import guarantees
PyInstaller's analysis picks it up regardless of how the sub-command branches
import it later.
"""
import sys

import emailproxy  # noqa: F401  (imported for bundling, used by --run-proxy)

from outlookbridge.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
