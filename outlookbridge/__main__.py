"""Entry point with sub-commands used by the supervised child processes."""
from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    if "--run-proxy" in args:
        # Hand the remaining arguments to email-oauth2-proxy's own CLI parser.
        sys.argv = [sys.argv[0]] + [item for item in args if item != "--run-proxy"]
        import emailproxy

        emailproxy.App()
        return 0

    if "--run-pump" in args:
        from .pump import run_forever

        run_forever()
        return 0

    if "--hidden" in args:
        from .bootstrap import boot_hidden

        return boot_hidden()

    if "--autostart-enable" in args:
        from . import autostart

        return 0 if autostart.enable() else 1

    if "--autostart-disable" in args:
        from . import autostart

        autostart.disable()
        return 0

    from .app import run_gui

    return run_gui()


if __name__ == "__main__":
    sys.exit(main())
