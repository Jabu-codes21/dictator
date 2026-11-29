"""Read the text of the focused text field through Windows UI Automation, with plain ctypes (no comtypes).

Used by auto-learning: after a paste, Dictator reads the field it typed into a few times to see which of its words the
person corrected. Read-only: nothing here types, clicks or changes anything. Password fields are never read.

    reader = FocusReader()          # one per thread (it initialises COM on that thread)
    r = reader.read()               # {"text": str | None, "password": bool, "pid": int} or None
    reader.close()
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt

ole32 = ctypes.WinDLL("ole32")
oleaut32 = ctypes.WinDLL("oleaut32")


class GUID(ctypes.Structure):
    _fields_ = [("d1", ctypes.c_uint32), ("d2", ctypes.c_uint16), ("d3", ctypes.c_uint16), ("d4", ctypes.c_ubyte * 8)]

    def __init__(self, s: str):
        super().__init__()
        ole32.CLSIDFromString(ctypes.c_wchar_p("{" + s + "}"), ctypes.byref(self))


class VARIANT(ctypes.Structure):
    _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
                ("val", ctypes.c_void_p), ("val2", ctypes.c_void_p)]


VT_BOOL, VT_BSTR = 11, 8
CLSID_CUIAutomation = "ff48dba4-60ef-4201-aa87-54103eef594e"
IID_IUIAutomation = "30cbe57d-d9d0-452a-ab13-7ac5ac4825ee"
IID_IUIAutomationTextPattern = "32eba289-3583-42c9-9c59-3b6d9a1e9b6a"
UIA_TextPatternId = 10014
UIA_IsPasswordPropertyId = 30019
UIA_ValueValuePropertyId = 30045
UIA_ProcessIdPropertyId = 30002
MAX_CHARS = 20000

oleaut32.SysFreeString.argtypes = [ctypes.c_void_p]
oleaut32.VariantClear.argtypes = [ctypes.POINTER(VARIANT)]


def _method(obj: ctypes.c_void_p, index: int, *argtypes):
    """The COM method at vtable slot `index` of interface pointer `obj`, as a callable taking the other arguments."""
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)(vtbl[index])
    return lambda *a: fn(obj, *a)


def _release(obj) -> None:
    if obj:
        _method(obj, 2)()


# vtable slots (IUnknown takes 0-2)
_IUIA_ElementFromHandle = 6
_IUIA_GetFocusedElement = 8
_ELEM_GetCurrentPropertyValue = 10
_ELEM_GetCurrentPatternAs = 14
_TEXTPATTERN_get_DocumentRange = 7
_TEXTRANGE_GetText = 12


class FocusReader:
    def __init__(self):
        hr = ole32.CoInitializeEx(None, 0x0)  # COINIT_MULTITHREADED: what UI Automation clients should use
        self._uninit = hr in (0, 1)  # S_OK / S_FALSE: this thread now owes a CoUninitialize
        self.uia = ctypes.c_void_p()
        hr = ole32.CoCreateInstance(ctypes.byref(GUID(CLSID_CUIAutomation)), None, 1 | 4,  # INPROC | LOCAL server
                                    ctypes.byref(GUID(IID_IUIAutomation)), ctypes.byref(self.uia))
        if hr != 0 or not self.uia:
            raise OSError(f"UI Automation unavailable (0x{hr & 0xFFFFFFFF:08x})")

    def close(self) -> None:
        _release(self.uia)
        self.uia = ctypes.c_void_p()
        if self._uninit:
            ole32.CoUninitialize()
            self._uninit = False

    def _prop(self, el, pid: int):
        v = VARIANT()
        try:
            _method(el, _ELEM_GetCurrentPropertyValue, ctypes.c_int, ctypes.POINTER(VARIANT))(pid, ctypes.byref(v))
        except OSError:
            return None
        try:
            if v.vt == VT_BOOL:
                return bool(ctypes.c_short(v.val or 0).value)
            if v.vt == VT_BSTR:
                return ctypes.wstring_at(v.val) if v.val else ""
            if v.vt == 3:  # VT_I4
                return ctypes.c_int32(v.val or 0).value
            return None
        finally:
            oleaut32.VariantClear(ctypes.byref(v))

    def _text_pattern(self, el) -> str | None:
        tp, rng = ctypes.c_void_p(), ctypes.c_void_p()
        try:
            _method(el, _ELEM_GetCurrentPatternAs, ctypes.c_int, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(
                UIA_TextPatternId, ctypes.byref(GUID(IID_IUIAutomationTextPattern)), ctypes.byref(tp))
            if not tp:
                return None
            _method(tp, _TEXTPATTERN_get_DocumentRange, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(rng))
            if not rng:
                return None
            bstr = ctypes.c_void_p()
            _method(rng, _TEXTRANGE_GetText, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p))(MAX_CHARS, ctypes.byref(bstr))
            try:
                return ctypes.wstring_at(bstr.value) if bstr.value else ""
            finally:
                oleaut32.SysFreeString(bstr)
        except OSError:
            return None
        finally:
            _release(rng)
            _release(tp)

    def read(self) -> dict | None:
        """The focused element's text, or None when nothing is focused. Never reads a password field."""
        el = ctypes.c_void_p()
        try:
            _method(self.uia, _IUIA_GetFocusedElement, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(el))
        except OSError:
            return None
        return self._read_el(el)

    def read_hwnd(self, hwnd: int) -> dict | None:
        """The same for one window by its handle (tests use this so they never need the keyboard focus)."""
        el = ctypes.c_void_p()
        try:
            _method(self.uia, _IUIA_ElementFromHandle, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))(
                hwnd, ctypes.byref(el))
        except OSError:
            return None
        return self._read_el(el)

    def _read_el(self, el) -> dict | None:
        if not el:
            return None
        try:
            pid = self._prop(el, UIA_ProcessIdPropertyId) or 0
            if self._prop(el, UIA_IsPasswordPropertyId):
                return {"text": None, "password": True, "pid": pid}
            text = self._text_pattern(el)
            if text is None:
                text = self._prop(el, UIA_ValueValuePropertyId)
            return {"text": None if text is None else text[:MAX_CHARS], "password": False, "pid": pid}
        finally:
            _release(el)


if __name__ == "__main__":  # manual probe: focus a text box within 3 s, its text is printed (length + start)
    import time
    time.sleep(3)
    r = FocusReader()
    try:
        got = r.read()
        print({k: (v[:80] + f"... ({len(v)} chars)" if isinstance(v, str) and len(v) > 80 else v) for k, v in (got or {}).items()})
    finally:
        r.close()
