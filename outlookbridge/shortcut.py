"""Create Windows .lnk shortcuts with ctypes only (no pywin32 dependency).

Some managed machines deny write access to the per-user Run key, so the startup
folder remains the only reliable autostart location. This module builds the
shortcut through IShellLinkW/IPersistFile from the COM shell API.
"""
from __future__ import annotations

import ctypes
from ctypes import byref, c_int, c_void_p, c_ubyte, c_wchar_p
from ctypes import wintypes

CLSID_SHELLLINK = "{00021401-0000-0000-C000-000000000046}"
IID_ISHELLLINKW = "{000214F9-0000-0000-C000-000000000046}"
IID_IPERSISTFILE = "{0000010B-0000-0000-C000-000000000046}"

CLSCTX_INPROC_SERVER = 1

# IShellLinkW vtable slots (IUnknown 0-2 included).
_VT_SET_DESCRIPTION = 7
_VT_SET_WORKING_DIR = 9
_VT_SET_ARGUMENTS = 11
_VT_SET_ICON_LOCATION = 17
_VT_SET_PATH = 20
# IPersistFile vtable slots: IUnknown 0-2, IPersist::GetClassID 3,
# IsDirty 4, Load 5, Save 6.
_VT_SAVE = 6


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", c_ubyte * 8),
    ]


def _guid(text: str) -> GUID:
    guid = GUID()
    hr = ctypes.windll.ole32.CLSIDFromString(c_wchar_p(text), byref(guid))
    if hr != 0:
        raise OSError("CLSIDFromString failed: 0x%08X" % (hr & 0xFFFFFFFF))
    return guid


def _vtable_call(obj: c_void_p, slot: int, *args):
    """Invoke method `slot` on a COM object with VARIANT-like positional args."""
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(c_void_p))).contents
    artype = ctypes.c_int if ctypes.sizeof(c_void_p) == 4 else ctypes.c_longlong
    proto = ctypes.WINFUNCTYPE(artype, c_void_p, *[type(a) for a in args])
    fn = proto(vtbl[slot])
    return fn(obj, *args)


def create_shortcut(
    lnk_path: str,
    target: str,
    arguments: str = "",
    working_dir: str = "",
    description: str = "",
    icon: str = "",
) -> None:
    """Write a .lnk file pointing at `target`. Raises OSError on failure."""
    ole32 = ctypes.windll.ole32
    hr = ole32.CoInitialize(None)
    initialized = hr in (0, 1)  # S_OK / S_FALSE
    shell_link = c_void_p()
    persist = c_void_p()
    try:
        clsid = _guid(CLSID_SHELLLINK)
        iid_link = _guid(IID_ISHELLLINKW)
        hr = ole32.CoCreateInstance(
            byref(clsid), None, CLSCTX_INPROC_SERVER, byref(iid_link), byref(shell_link)
        )
        if hr != 0:
            raise OSError("CoCreateInstance failed: 0x%08X" % (hr & 0xFFFFFFFF))

        _vtable_call(shell_link, _VT_SET_PATH, c_wchar_p(target))
        if arguments:
            _vtable_call(shell_link, _VT_SET_ARGUMENTS, c_wchar_p(arguments))
        if working_dir:
            _vtable_call(shell_link, _VT_SET_WORKING_DIR, c_wchar_p(working_dir))
        if description:
            _vtable_call(shell_link, _VT_SET_DESCRIPTION, c_wchar_p(description))
        if icon:
            _vtable_call(shell_link, _VT_SET_ICON_LOCATION, c_wchar_p(icon), c_int(0))

        iid_persist = _guid(IID_IPERSISTFILE)
        artype = ctypes.c_int if ctypes.sizeof(c_void_p) == 4 else ctypes.c_longlong
        query_proto = ctypes.WINFUNCTYPE(
            artype, c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(c_void_p)
        )
        vtbl = ctypes.cast(shell_link, ctypes.POINTER(ctypes.POINTER(c_void_p))).contents
        hr = query_proto(vtbl[0])(shell_link, byref(iid_persist), byref(persist))
        if hr != 0:
            raise OSError("QueryInterface(IPersistFile) failed: 0x%08X" % (hr & 0xFFFFFFFF))

        hr = _vtable_call(persist, _VT_SAVE, c_wchar_p(lnk_path), c_int(1))
        if hr != 0:
            raise OSError("IPersistFile::Save failed: 0x%08X" % (hr & 0xFFFFFFFF))
    finally:
        for ptr in (persist, shell_link):
            if ptr:
                vtbl_ptr = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(c_void_p))).contents
                release = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)(vtbl_ptr[2])
                release(ptr)
        if initialized:
            ole32.CoUninitialize()