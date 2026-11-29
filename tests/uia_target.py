"""Two plain Win32 edit boxes (one normal, one password) for the UI Automation check. Writes their window handles
to the file given, then runs until killed. Never takes the keyboard focus on purpose (shown without activating).

    python tests\\uia_target.py HANDLES_FILE
"""
import ctypes
import ctypes.wintypes as wt
import sys

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.CreateWindowExW.restype = wt.HWND
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
WS_OVERLAPPEDWINDOW, ES_MULTILINE, ES_PASSWORD, SW_SHOWNOACTIVATE = 0x00CF0000, 0x0004, 0x0020, 4
TEXT = "Hi team. I watched the her mozi video and joined fiver today."
edit = user32.CreateWindowExW(0, "EDIT", TEXT, WS_OVERLAPPEDWINDOW | ES_MULTILINE, 40, 40, 520, 160,
                              None, None, None, None)
pw = user32.CreateWindowExW(0, "EDIT", "secret-not-read", WS_OVERLAPPEDWINDOW | ES_PASSWORD, 40, 220, 300, 80,
                            None, None, None, None)
for h in (edit, pw):
    user32.ShowWindow(h, SW_SHOWNOACTIVATE)
with open(sys.argv[1], "w") as f:
    f.write(f"{edit} {pw}")
msg = wt.MSG()
while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
    user32.TranslateMessage(ctypes.byref(msg))
    user32.DispatchMessageW(ctypes.byref(msg))
