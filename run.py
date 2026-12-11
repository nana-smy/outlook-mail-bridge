"""PyInstaller entry point.

Running ``outlookbridge/__main__.py`` directly would break the package-relative
imports, so the frozen build starts here instead.
"""
import sys

from outlookbridge.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
