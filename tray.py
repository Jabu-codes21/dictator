"""Dictator's tray icon (DESIGN-LANGUAGE.md section 11): ctypes Shell_NotifyIconW, version 4, on its own thread.

    tray.Tray(app).start()        icon + menu; app is dictator.App
    tray.show_menu(from_bar=True) the same menu from the bar (posted to the tray thread: menus live there)
    tray.stop()                   removes the icon

Icon: icons.tray_ico(dot=...) at SM_CXSMICON. Dot: rec (red) while holding / hands-free, busy (gold) while
transcribing, error (coral) for 10 s after a failed dictation, offline (hollow) while dictation is paused. The glyph
never animates. Explorer restarts and DPI changes are handled: the icon is re-added on the TaskbarCreated broadcast.
Left click focuses the window (no page change); right click opens the menu at the icon.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import icons  # noqa: E402

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

WM_DESTROY, WM_CLOSE, WM_TIMER, WM_NULL, WM_COMMAND, WM_ENDSESSION = 0x0002, 0x0010, 0x0113, 0x0000, 0x0111, 0x0016
WM_LBUTTONUP, WM_RBUTTONUP, WM_CONTEXTMENU, WM_APP = 0x0202, 0x0205, 0x007B, 0x8000
NIN_SELECT, NIN_KEYSELECT = 0x0400, 0x0401
WM_TRAY, WM_SHOWMENU, WM_QUITTRAY = WM_APP + 1, WM_APP + 2, WM_APP + 3
NIM_ADD, NIM_MODIFY, NIM_DELETE, NIM_SETVERSION = 0, 1, 2, 4
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_SHOWTIP = 0x1, 0x2, 0x4, 0x80
NOTIFYICON_VERSION_4 = 4
MF_STRING, MF_SEPARATOR, MF_POPUP, MF_CHECKED, MF_GRAYED = 0x0, 0x800, 0x10, 0x8, 0x1
MFT_RADIOCHECK = 0x200
TPM_RIGHTBUTTON, TPM_RETURNCMD, TPM_NONOTIFY, TPM_BOTTOMALIGN = 0x2, 0x100, 0x80, 0x20
IMAGE_ICON, LR_LOADFROMFILE = 1, 0x10
SM_CXSMICON = 49


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uID", wt.UINT), ("uFlags", wt.UINT),
                ("uCallbackMessage", wt.UINT), ("hIcon", wt.HICON), ("szTip", wt.WCHAR * 128),
                ("dwState", wt.DWORD), ("dwStateMask", wt.DWORD), ("szInfo", wt.WCHAR * 256),
                ("uVersion", wt.UINT), ("szInfoTitle", wt.WCHAR * 64), ("dwInfoFlags", wt.DWORD),
                ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wt.HICON)]


class WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR)]


user32.DefWindowProcW.restype = LRESULT
user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.CreateWindowExW.restype = wt.HWND
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.LoadImageW.restype = wt.HANDLE
user32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.CreatePopupMenu.restype = wt.HMENU
user32.AppendMenuW.argtypes = [wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR]
user32.TrackPopupMenu.argtypes = [wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND, wt.LPVOID]
user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.GetForegroundWindow.restype = wt.HWND
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.DestroyMenu.argtypes = [wt.HMENU]
user32.DestroyIcon.argtypes = [wt.HICON]
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.SetTimer.argtypes = [wt.HWND, ctypes.c_size_t, wt.UINT, wt.LPVOID]
user32.DestroyWindow.restype = wt.BOOL
user32.DestroyWindow.argtypes = [wt.HWND]
user32.IsWindow.restype = wt.BOOL
user32.IsWindow.argtypes = [wt.HWND]
user32.IsIconic.argtypes = [wt.HWND]
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.GetCursorPos.restype = wt.BOOL
user32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
user32.GetMessageW.restype = wt.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
user32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
user32.DispatchMessageW.restype = LRESULT
user32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
user32.RegisterClassW.restype = wt.ATOM
user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
user32.RegisterWindowMessageW.restype = wt.UINT
user32.RegisterWindowMessageW.argtypes = [wt.LPCWSTR]
user32.PostQuitMessage.argtypes = [ctypes.c_int]
user32.AllowSetForegroundWindow.argtypes = [wt.DWORD]
kernel32.GetModuleHandleW.restype = wt.HMODULE
kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
shell32.Shell_NotifyIconW.restype = wt.BOOL
shell32.Shell_NotifyIconW.argtypes = [wt.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
ASFW_ANY = 0xFFFFFFFF  # AllowSetForegroundWindow(ASFW_ANY): the window we are about to open may take the foreground

TIP = "Dictator: hold {key}"
KEY_LABEL = {}  # labels come from dictator.key_label
(ID_OPEN, ID_SETTINGS, ID_PASTE, ID_PAUSE, ID_THEME_DICTATOR, ID_THEME_PLAIN, ID_HIDE, ID_RESET,
 ID_QUIT, ID_MEETING, ID_FEEDBACK) = range(1, 12)
SHELL_CLASSES = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow", "TopLevelWindowForOverflowXamlIsland",
                 "Progman", "WorkerW", "Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow"}


def _log(msg: str) -> None:
    try:
        import dictator
        dictator.log(msg)
    except Exception:
        pass


class Tray:
    def __init__(self, app):
        self.app = app
        self.hwnd = None
        self.tid = 0
        self.thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._icons: dict[str | None, int] = {}
        self._dot = "unset"
        self._key = None           # (dot, tooltip) last sent to the shell
        self._added = False
        self._next_add = 0.0       # no ADD attempt before this time (3 s backoff)
        self._add_logged = False
        self._v4 = True
        self._last_open = 0.0      # debounce for the tray click
        self._menu_open = False
        self.prev_fg = None        # last foreground window that was an app (for "Paste last dictation")
        self._wndproc = WNDPROC(self._proc)  # keep a reference
        self._msg_taskbar = user32.RegisterWindowMessageW("TaskbarCreated")

    # --- public, any thread ---
    def start(self) -> None:
        self.thread = threading.Thread(target=self._run, name="tray", daemon=True)
        self.thread.start()
        self._ready.wait(3)

    def stop(self) -> None:
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_QUITTRAY, 0, 0)
        if self.thread:
            self.thread.join(2)

    def show_menu(self, from_bar: bool = False) -> None:
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_SHOWMENU, 1 if from_bar else 0, 0)

    # --- tray thread ---
    def _run(self) -> None:
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW(lpfnWndProc=self._wndproc, hInstance=hinst, lpszClassName="DictatorTray")
        user32.RegisterClassW(ctypes.byref(wc))
        # a real (hidden) top-level window, not HWND_MESSAGE: only those receive the TaskbarCreated broadcast
        self.hwnd = user32.CreateWindowExW(0, "DictatorTray", "Dictator", 0, 0, 0, 0, 0, None, None, hinst, None)
        self.tid = kernel32.GetCurrentThreadId()
        self._add()
        user32.SetTimer(self.hwnd, 1, 250, None)
        self._ready.set()
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        self._delete()
        self._drop_icons()

    def _icon(self, dot: str | None) -> int:
        if dot not in self._icons:
            px = user32.GetSystemMetrics(SM_CXSMICON) or 16
            h = user32.LoadImageW(None, icons.tray_ico(dot=dot), IMAGE_ICON, px, px, LR_LOADFROMFILE)
            if not h:
                _log(f"tray: LoadImageW failed for dot={dot} (error {ctypes.get_last_error()})")
                return 0
            self._icons[dot] = h
        return self._icons[dot]

    def _drop_icons(self) -> None:
        """Forget the loaded icons (a DPI change or an Explorer restart needs the right size loaded again)."""
        for h in self._icons.values():
            user32.DestroyIcon(h)
        self._icons.clear()

    def _nid(self, flags: int) -> NOTIFYICONDATAW:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self.hwnd
        nid.uID = 1
        nid.uFlags = flags
        nid.uCallbackMessage = WM_TRAY
        return nid

    def _tip(self) -> str:
        import dictator as D
        tip = TIP.format(key=D.key_label(D.hold_bindings(self.app.cfg)[0]))
        return tip + (" (paused)" if getattr(self.app, "paused", False) else "")

    def _add(self) -> None:
        """Put the icon in the tray. TaskbarCreated also fires on a DPI change while our icon still exists, so a
        failed ADD is retried as DELETE + ADD, and a successful MODIFY counts as added. Failures back off 3 s and
        are logged once."""
        dot, tip = self._want_dot(), self._tip()
        nid = self._nid(NIF_MESSAGE | NIF_ICON | NIF_TIP | NIF_SHOWTIP)
        nid.hIcon = self._icon(dot)
        nid.szTip = tip
        ok = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))
        if not ok:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid(0)))
            ok = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))
        if not ok:
            ok = bool(shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid)))
        self._added = ok
        if ok:
            self._dot, self._key, self._add_logged = dot, (dot, tip), False
            nid.uVersion = NOTIFYICON_VERSION_4
            self._v4 = bool(shell32.Shell_NotifyIconW(NIM_SETVERSION, ctypes.byref(nid)))
            if not self._v4:
                _log("tray: NIM_SETVERSION 4 failed, using the legacy mouse messages")
        else:
            self._next_add = time.time() + 3
            if not self._add_logged:
                self._add_logged = True
                _log("tray: Shell_NotifyIcon ADD failed (retrying every 3 s)")

    def _delete(self) -> None:
        if self._added:
            shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid(0)))
            self._added = False

    def _want_dot(self) -> str | None:
        app = self.app
        st = getattr(app, "state", "idle")
        if st in ("hold", "handsfree"):
            return "rec"
        if st == "busy" or getattr(app, "pending", 0):
            return "busy"
        if time.time() - getattr(app, "last_error", 0.0) < 10:
            return "error"
        if getattr(app, "paused", False):
            return "offline"
        return None

    def _refresh(self) -> None:
        if not self._added:
            if time.time() >= self._next_add:
                self._add()
            return
        key = (self._want_dot(), self._tip())  # the tooltip follows the hold key and paused state too
        if key != self._key:
            self._key = key
            self._dot = key[0]
            nid = self._nid(NIF_ICON | NIF_TIP | NIF_SHOWTIP)
            nid.hIcon = self._icon(key[0])
            nid.szTip = key[1]
            shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def _track_foreground(self) -> None:
        fg = user32.GetForegroundWindow()
        if not fg or fg == self.hwnd:
            return
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
        if pid.value == os.getpid():
            return
        b = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(fg, b, 128)
        if b.value in SHELL_CLASSES:
            return
        self.prev_fg = fg

    def _proc(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_TIMER:
                self._track_foreground()
                self._refresh()
                return 0
            if msg == WM_TRAY:
                ev = lp & 0xFFFF
                if self._v4:  # version 4 also sends WM_LBUTTONUP / WM_RBUTTONUP: act on the select / context events only
                    if ev in (NIN_SELECT, NIN_KEYSELECT):
                        self._click()
                    elif ev == WM_CONTEXTMENU:
                        # wParam = the icon's anchor point, two signed 16-bit halves
                        x = ctypes.c_short(wp & 0xFFFF).value
                        y = ctypes.c_short((wp >> 16) & 0xFFFF).value
                        self._menu(from_bar=False, anchor=(x, y))
                elif ev == WM_LBUTTONUP:
                    self._click()
                elif ev == WM_RBUTTONUP:
                    self._menu(from_bar=False)
                return 0
            if msg == WM_SHOWMENU:
                self._menu(from_bar=bool(wp))
                return 0
            if msg == WM_QUITTRAY:
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                self._delete()
                user32.PostQuitMessage(0)
                return 0
            if msg == WM_CLOSE or (msg == WM_ENDSESSION and wp):
                # someone closed our hidden window or Windows is signing out: quit the whole app, not just the tray
                _log("tray window closed / session ending: quitting")
                self.app.quit_requested = True
                return 0
            if msg == self._msg_taskbar:  # Explorer restarted (or the DPI changed): re-add with a fresh icon
                self._drop_icons()
                self._added = False
                self._next_add = 0.0
                self._add()
                return 0
        except Exception as e:  # never let a tray bug take dictation down
            _log(f"tray error: {e}")
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    # --- the menu (same for tray and bar; the bar's omits Open) ---
    def _menu(self, from_bar: bool, anchor: tuple[int, int] | None = None) -> None:
        if self._menu_open:
            return
        app = self.app
        import dictator as D
        theme_dictator = D.themed(app.cfg)
        hidden = getattr(app, "bar_hidden_until", 0.0) > time.time()
        has_last = self._last_text() is not None
        m = user32.CreatePopupMenu()
        sub = user32.CreatePopupMenu()
        user32.AppendMenuW(sub, MF_STRING | MFT_RADIOCHECK | (MF_CHECKED if theme_dictator else 0),
                           ID_THEME_DICTATOR, "Dictator")
        user32.AppendMenuW(sub, MF_STRING | MFT_RADIOCHECK | (0 if theme_dictator else MF_CHECKED),
                           ID_THEME_PLAIN, "Plain")
        if not from_bar:
            user32.AppendMenuW(m, MF_STRING, ID_OPEN, "Open Dictator")
        user32.AppendMenuW(m, MF_STRING, ID_SETTINGS, "Settings")
        user32.AppendMenuW(m, MF_SEPARATOR, 0, None)
        if getattr(app, "meeting_busy", False):
            user32.AppendMenuW(m, MF_STRING | MF_GRAYED, ID_MEETING, "Writing the meeting notes...")
        elif getattr(app, "meeting_on", lambda: False)():
            secs = int(app.meeting.elapsed())
            user32.AppendMenuW(m, MF_STRING, ID_MEETING, f"Stop meeting notes ({secs // 60}:{secs % 60:02d})")
        else:
            user32.AppendMenuW(m, MF_STRING, ID_MEETING, "Start meeting notes")
        user32.AppendMenuW(m, MF_STRING | (0 if has_last else MF_GRAYED), ID_PASTE, "Paste last dictation")
        user32.AppendMenuW(m, MF_STRING, ID_PAUSE, "Resume dictation" if app.paused else "Pause dictation")
        user32.AppendMenuW(m, MF_POPUP, sub, "Theme")
        user32.AppendMenuW(m, MF_STRING, ID_HIDE, "Show bar" if hidden else "Hide bar for 1 hour")
        user32.AppendMenuW(m, MF_STRING, ID_RESET, "Reset bar position")
        user32.AppendMenuW(m, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(m, MF_STRING, ID_FEEDBACK, "Send feedback")
        user32.AppendMenuW(m, MF_STRING, ID_QUIT, "Quit Dictator")
        pt = wt.POINT()
        if anchor:
            pt.x, pt.y = anchor
        else:
            user32.GetCursorPos(ctypes.byref(pt))
        self._menu_open = True
        user32.SetForegroundWindow(self.hwnd)  # or the menu will not close when you click elsewhere
        cmd = user32.TrackPopupMenu(m, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY | TPM_BOTTOMALIGN,
                                    pt.x, pt.y, 0, self.hwnd, None)
        user32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
        self._menu_open = False
        user32.DestroyMenu(m)  # destroys the submenu too
        if cmd:
            self._do(cmd)

    def _last_text(self) -> str | None:
        import dictator as D
        for e in reversed(D.history_read()):
            if e.get("status") == "ok" and e.get("text") and e.get("kind") not in ("note", "meeting"):  # never pasted
                return e["text"]
        return None

    def _click(self) -> None:
        """Left click on the icon: bring the window up as it is (no page change). Debounced: some shells send the
        select event twice."""
        now = time.time()
        if now - self._last_open < 0.4:
            return
        self._last_open = now
        self._open(None)

    def _open(self, page: str | None) -> None:
        """page None = just focus (or open at Home); only Settings passes a page. Called on the tray thread, which
        has just received the click, so it may hand the foreground to the window that opens."""
        user32.AllowSetForegroundWindow(ASFW_ANY)
        opener = getattr(self.app, "open_window", None)
        if opener:
            threading.Thread(target=opener, args=(page,), daemon=True).start()

    def _do(self, cmd: int) -> None:
        import dictator as D
        app = self.app
        if cmd == ID_OPEN:
            self._open(None)
        elif cmd == ID_SETTINGS:
            self._open("settings")
        elif cmd == ID_PASTE:
            self._paste_last()
        elif cmd == ID_PAUSE:
            app.set_paused(not app.paused)
            self._key = None  # redraw the dot and tooltip at the next tick
        elif cmd in (ID_THEME_DICTATOR, ID_THEME_PLAIN):
            theme = "dictator" if cmd == ID_THEME_DICTATOR else "plain"
            app.cfg["theme"] = theme
            D.save_config_key("theme", theme)
        elif cmd == ID_HIDE:
            app.bar_hidden_until = 0.0 if app.bar_hidden_until > time.time() else time.time() + 3600
        elif cmd == ID_RESET:
            reset = getattr(app, "reset_bar", None)
            if reset:
                reset()
        elif cmd == ID_FEEDBACK:
            threading.Thread(target=D.open_feedback, daemon=True).start()
        elif cmd == ID_MEETING:
            fn = app.meeting_stop if app.meeting_on() else app.meeting_start
            threading.Thread(target=fn, daemon=True).start()
        elif cmd == ID_QUIT:
            D.log("quit from the menu")
            app.quit_requested = True

    def _paste_last(self) -> None:
        """Back to the app you were in, then paste the last dictation there (clipboard if that fails)."""
        import dictator as D
        text = self._last_text()
        if not text:
            return
        target_hwnd = self.prev_fg

        def job():
            with self.app.finish_lock:  # never in the middle of a live dictation's paste
                if target_hwnd and user32.IsWindow(target_hwnd):
                    if user32.IsIconic(target_hwnd):
                        user32.ShowWindow(target_hwnd, 9)  # SW_RESTORE
                    user32.SetForegroundWindow(target_hwnd)
                    time.sleep(0.15)
                if not target_hwnd or user32.GetForegroundWindow() != target_hwnd:
                    D.clipboard_set_text(text)
                    self.app._note("Copied to clipboard")
                    return
                how = self.app.insert(text + (" " if self.app.cfg.get("trailing_space") else ""), D.focused_target())
                D.log(f"pasted last dictation again ({how})")
        threading.Thread(target=job, daemon=True).start()
