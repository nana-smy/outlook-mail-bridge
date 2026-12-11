"""Entry point with sub-commands used by the supervised child processes."""
from __future__ import annotations

import sys


def _add_vendor_to_path() -> None:
    """Make the vendored emailproxy module importable when running from source."""
    from . import paths

    try:
        vendor = paths.app_dir() / "vendor"
        if vendor.is_dir() and str(vendor) not in sys.path:
            sys.path.insert(0, str(vendor))
    except Exception:
        pass


def _selftest() -> int:
    """Verify that the packaged build can import its native dependencies."""
    import importlib

    _add_vendor_to_path()
    missing = []
    for name in ("webview", "emailproxy", "cryptography", "pystray"):
        try:
            importlib.import_module(name)
        except Exception:
            missing.append(name)
    if missing:
        try:
            from . import paths

            (paths.data_dir() / "selftest.log").write_text(
                "missing modules: %s\n" % ", ".join(missing), encoding="utf-8"
            )
        except Exception:
            pass
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)

    if "--selftest" in args:
        return _selftest()

    if "--run-proxy" in args:
        # Hand the remaining arguments to email-oauth2-proxy's own CLI parser.
        sys.argv = [sys.argv[0]] + [item for item in args if item != "--run-proxy"]
        _add_vendor_to_path()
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
