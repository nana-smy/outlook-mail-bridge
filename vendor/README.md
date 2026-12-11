# Vendored dependency

`emailproxy.py` is the single-file build of
[email-oauth2-proxy](https://github.com/simonrob/email-oauth2-proxy) by
Simon Robinson, vendored here because the project is not published on PyPI and
the packaged application imports it as a library (`emailproxy.App()`).

- Upstream version: `2026.11.19`
- Upstream license: Apache License 2.0 (see the header of the file)
- Local modifications: none

To update it, download `emailproxy.py` from a newer upstream release and replace
this file, then re-run the build and `OutlookMailBridge.exe --selftest`.
