"""
Lightweight helpers for locating the Pokemon TCG Live window.

Shared by the monitor, the battle-end automation, the Continue blocker and
RankDetector so every component agrees on what "the game window" is.

Design notes
------------
* Matching is on the EXACT window title ("Pokémon TCG Live" / "Pokemon TCG
  Live"), never a substring. Substring matching used to pick up our own
  "Pokemon TCG Live Monitor - Startup Manager" window and browser tabs.
* The process is made per-monitor DPI aware once, so GetWindowRect, mss
  screen captures and SetCursorPos all speak physical pixels.
* No mss/GDI objects are created here (see BUG-010 in the dev vault).
"""

import os
import time

try:
    import win32gui
    import win32process
    WIN32_AVAILABLE = True
except Exception:  # non-Windows / tests
    win32gui = None
    win32process = None
    WIN32_AVAILABLE = False

GAME_TITLES = {"pokemon tcg live", "pokémon tcg live"}
GAME_PROCESS_NAMES = {"pokemon tcg live.exe", "pokémon tcg live.exe"}

_dpi_done = False


# ── our windows: above the game, under anything that covers it ──────────
_user32 = None


def _u32():
    global _user32
    if _user32 is None:
        import ctypes
        from ctypes import wintypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.GetWindow.restype = wintypes.HWND
        u.GetWindow.argtypes = (wintypes.HWND, wintypes.UINT)
        u.GetWindowLongW.restype = ctypes.c_long
        u.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
        u.GetWindowLongPtrW.restype = ctypes.c_void_p
        u.GetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int)
        u.SetWindowLongPtrW.restype = ctypes.c_void_p
        u.SetWindowLongPtrW.argtypes = (wintypes.HWND, ctypes.c_int, ctypes.c_void_p)
        u.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, wintypes.UINT)
        u.IsWindowVisible.argtypes = (wintypes.HWND,)
        _user32 = u
    return _user32


GW_HWNDPREV = 3
GWL_EXSTYLE = -20
GWLP_HWNDPARENT = -8
WS_EX_TOPMOST = 0x8
HWND_TOP, HWND_NOTOPMOST = 0, -2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_NOOWNERZORDER = 0x1, 0x2, 0x10, 0x200


def keep_above_game(hwnds, game_hwnd, own=True):
    """Put our windows (HUD, buddy, cards…) just above the game in the
    z-order, and below any other window that covers the game - so a browser
    dragged over the game covers them too, only where it overlaps, like any
    window, while the game itself never hides them.

    own: also make them owned by the game window (Windows then keeps them
    above it when the game is clicked, and hides them when it's minimized).
    Topmost is taken off them. Returns how many were moved."""
    if os.name != "nt" or not game_hwnd:
        return 0
    u = _u32()
    ours = {int(h) for h in hwnds if h}
    moved = 0
    own_by(ours, game_hwnd if own else None)
    # Walk up from the game: our windows right above it are in place; the
    # first other window is what ours must stay under. Hidden windows (the
    # IME's, Qt's title-bar helpers) sit in the z-order too but cover
    # nothing: counting them as "other" moved windows that were already in
    # place, every tick (flashing, 5 Dec 2026).
    in_place = set()
    above = u.GetWindow(int(game_hwnd), GW_HWNDPREV)
    while above and (int(above) in ours or not u.IsWindowVisible(above) or u.IsIconic(above)):
        if int(above) in ours:
            in_place.add(int(above))
        above = u.GetWindow(above, GW_HWNDPREV)
    # A topmost window (taskbar, other overlays) isn't one to slot under:
    # then ours just go to the top of the normal windows.
    after = above if above and not (u.GetWindowLongW(above, GWL_EXSTYLE) & WS_EX_TOPMOST) else HWND_TOP
    for h in ours - in_place:
        if not u.IsWindowVisible(h):
            continue
        u.SetWindowPos(h, after, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER)
        moved += 1
    return moved


def own_by(hwnds, owner_hwnd=None):
    """Take topmost off our windows and, with an owner, make them owned by it
    (the game: Windows keeps them above it and hides them with it) without
    moving them."""
    if os.name != "nt":
        return
    u = _u32()
    for h in {int(h) for h in hwnds if h}:
        if u.GetWindowLongW(h, GWL_EXSTYLE) & WS_EX_TOPMOST:
            u.SetWindowPos(h, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        if owner_hwnd and (u.GetWindowLongPtrW(h, GWLP_HWNDPARENT) or 0) != int(owner_hwnd):
            u.SetWindowLongPtrW(h, GWLP_HWNDPARENT, int(owner_hwnd))


def is_above(a, b):
    """Is window a above window b in the z-order?"""
    if os.name != "nt" or not a or not b:
        return False
    u = _u32()
    h = u.GetWindow(int(b), GW_HWNDPREV)
    for _ in range(4000):
        if not h:
            return False
        if int(h) == int(a):
            return True
        h = u.GetWindow(h, GW_HWNDPREV)
    return False


def ensure_dpi_aware():
    """Make this process per-monitor DPI aware (idempotent, Windows only)."""
    global _dpi_done
    if _dpi_done or os.name != "nt":
        return
    _dpi_done = True
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PER_MONITOR_AWARE
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def is_game_title(title):
    return (title or "").strip().casefold() in GAME_TITLES


def _process_names_toolhelp():
    """Executable names of every process via CreateToolhelp32Snapshot - one
    kernel snapshot, a few milliseconds. (psutil's per-process name lookup
    cost ~3 s of CPU for ~600 processes, every 5 s while idle.)"""
    return [name for _pid, name in process_list()]


def process_list():
    """[(pid, executable name)] of every process, from one Toolhelp snapshot
    (Windows only; raises elsewhere)."""
    import ctypes
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_void_p),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = kernel32.CreateToolhelp32Snapshot(0x00000002, 0)  # TH32CS_SNAPPROCESS
    if not snap or snap == wintypes.HANDLE(-1).value:
        raise OSError("snapshot failed")
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        procs = []
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            procs.append((entry.th32ProcessID, entry.szExeFile))
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
        return procs
    finally:
        kernel32.CloseHandle(snap)


def _is_game_name(name):
    name = (name or "").casefold()
    return name in GAME_PROCESS_NAMES or "pokemon tcg live" in name or "pokémon tcg live" in name


def is_game_process_running():
    """Is the game running? Fast Windows snapshot; psutil as a fallback."""
    if os.name == "nt":
        try:
            return any(_is_game_name(n) for n in _process_names_toolhelp())
        except Exception:
            pass
    try:
        import psutil
    except Exception:
        return False
    for proc in psutil.process_iter(["name"]):
        try:
            name = (proc.info.get("name") or "").casefold()
        except Exception:
            continue
        if name in GAME_PROCESS_NAMES or "pokemon tcg live" in name or "pokémon tcg live" in name:
            return True
    return False


def _window_rect(hwnd):
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    return {
        "hwnd": hwnd,
        "title": win32gui.GetWindowText(hwnd),
        "left": left,
        "top": top,
        "width": right - left,
        "height": bottom - top,
    }


def find_game_hwnd():
    """Return the hwnd of the visible game window, or None."""
    if not WIN32_AVAILABLE:
        return None
    ensure_dpi_aware()
    found = []

    def _cb(hwnd, _):
        try:
            if win32gui.IsWindowVisible(hwnd) and is_game_title(win32gui.GetWindowText(hwnd)):
                if win32gui.GetClassName(hwnd) != "ConsoleWindowClass":
                    found.append(hwnd)
        except Exception:
            pass
        return True

    try:
        win32gui.EnumWindows(_cb, None)
    except Exception:
        return None
    return found[0] if found else None


def game_rect(hwnd=None):
    """Return the window rect dict for hwnd (or the found game window)."""
    if not WIN32_AVAILABLE:
        return None
    hwnd = hwnd or find_game_hwnd()
    if not hwnd:
        return None
    try:
        if not win32gui.IsWindow(hwnd) or win32gui.IsIconic(hwnd):
            return None
        rect = _window_rect(hwnd)
    except Exception:
        return None
    if rect["width"] <= 0 or rect["height"] <= 0:
        return None
    return rect


PW_RENDERFULLCONTENT = 0x2
_window_shot = {"hwnd": None, "at": 0.0, "image": None, "rect": None}
WINDOW_SHOT_REUSE_S = 0.25   # one capture serves the several reads of one check


def capture_window(hwnd, reuse=True):
    """The game window's own pixels, even when other windows cover it, as
    (PIL image, its GetWindowRect dict) - or (None, None) if Windows can't
    give them (minimized, or the capture came back blank). Our HUD isn't in
    it, so it never confuses the OCR either. A capture is reused for
    WINDOW_SHOT_REUSE_S (reuse=False: always a new one, e.g. right after a
    click)."""
    if not WIN32_AVAILABLE or not hwnd:
        return None, None
    import time
    now = time.time()
    shot = _window_shot
    if reuse and shot["hwnd"] == hwnd and now - shot["at"] < WINDOW_SHOT_REUSE_S and shot["image"] is not None:
        return shot["image"], shot["rect"]
    try:
        import ctypes
        import win32ui
        from PIL import Image
        if not win32gui.IsWindow(hwnd) or win32gui.IsIconic(hwnd):
            return None, None
        rect = _window_rect(hwnd)
        w, h = rect["width"], rect["height"]
        if w <= 0 or h <= 0:
            return None, None
        hdc = win32gui.GetWindowDC(hwnd)
        src = win32ui.CreateDCFromHandle(hdc)
        mem = src.CreateCompatibleDC()
        bmp = win32ui.CreateBitmap()
        try:
            bmp.CreateCompatibleBitmap(src, w, h)
            mem.SelectObject(bmp)
            if not ctypes.windll.user32.PrintWindow(hwnd, mem.GetSafeHdc(), PW_RENDERFULLCONTENT):
                return None, None
            info = bmp.GetInfo()
            image = Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]), bmp.GetBitmapBits(True),
                                     "raw", "BGRX", 0, 1)
        finally:
            win32gui.DeleteObject(bmp.GetHandle())
            mem.DeleteDC()
            src.DeleteDC()
            win32gui.ReleaseDC(hwnd, hdc)
        if image.size != (w, h) or image.convert("L").getextrema()[1] < 16:
            return None, None   # blank: the game didn't draw into it
        shot.update(hwnd=hwnd, at=now, image=image, rect=rect)
        return image, rect
    except Exception:
        return None, None


def _token_elevated(process_handle):
    import ctypes
    from ctypes import wintypes
    advapi32 = ctypes.windll.advapi32
    advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                             wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    ctypes.windll.kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    token = wintypes.HANDLE()
    if not advapi32.OpenProcessToken(process_handle, 0x0008, ctypes.byref(token)):   # TOKEN_QUERY
        return None
    try:
        elevated, size = wintypes.DWORD(), wintypes.DWORD()
        if not advapi32.GetTokenInformation(token, 20, ctypes.byref(elevated), 4, ctypes.byref(size)):  # TokenElevation
            return None
        return bool(elevated.value)
    finally:
        ctypes.windll.kernel32.CloseHandle(token)


def clicks_blocked(hwnd):
    """True when the game runs as administrator and this app doesn't: Windows
    then drops every click and key the app sends to it (UIPI). None if unknown."""
    if os.name != "nt" or not hwnd:
        return None
    try:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        mine = _token_elevated(kernel32.GetCurrentProcess())
        if mine:
            return False
        pid = wintypes.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        kernel32.OpenProcess.restype = wintypes.HANDLE
        handle = kernel32.OpenProcess(0x1000, False, pid.value)   # QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            game = _token_elevated(handle)
        finally:
            kernel32.CloseHandle(handle)
        return None if game is None or mine is None else bool(game)
    except Exception:
        return None


def is_foreground(hwnd):
    """True if hwnd (or a window it owns) is the foreground window."""
    if not WIN32_AVAILABLE or not hwnd:
        return False
    try:
        fg = win32gui.GetForegroundWindow()
        if fg == hwnd:
            return True
        # Treat the game's own child/owned windows as foreground too.
        _, fg_pid = win32process.GetWindowThreadProcessId(fg)
        _, game_pid = win32process.GetWindowThreadProcessId(hwnd)
        return bool(fg_pid) and fg_pid == game_pid
    except Exception:
        return False


def bring_to_front(hwnd):
    """Ask Windows to put the game in front (the Alt tap lets
    SetForegroundWindow work from a background process). True if it is now."""
    if not WIN32_AVAILABLE or not hwnd:
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.keybd_event(0x12, 0, 0, 0)
        user32.SetForegroundWindow(hwnd)
        user32.keybd_event(0x12, 0, 2, 0)
        time.sleep(0.2)
    except Exception:
        return False
    return is_foreground(hwnd)


# Where the end screen's Continue button sits, as a fraction of the window
# (the blocker's default box is centred here).
CONTINUE_AT = (0.50, 0.955)


def continue_on_screen(hwnd, rect=None):
    """True when the game's own pixels are showing where Continue sits: the
    game is on screen there even if another app has the focus. A click that
    focuses the game also lands on Continue, so the cover is needed then too."""
    if not WIN32_AVAILABLE or not hwnd:
        return False
    try:
        if win32gui.IsIconic(hwnd):
            return False
        rect = rect or game_rect(hwnd)
        if not rect:
            return False
        x = rect["left"] + int(rect["width"] * CONTINUE_AT[0])
        y = rect["top"] + int(rect["height"] * CONTINUE_AT[1])
        under = win32gui.WindowFromPoint((x, y))
        if not under:
            return False
        root = win32gui.GetAncestor(under, 2)  # GA_ROOT
        if root == hwnd or under == hwnd:
            return True
        _, under_pid = win32process.GetWindowThreadProcessId(root or under)
        _, game_pid = win32process.GetWindowThreadProcessId(hwnd)
        return bool(under_pid) and under_pid == game_pid
    except Exception:
        return False


def can_cover_continue(hwnd, rect=None):
    """The Continue blocker may go up: the game has the focus, or Continue is
    visible on screen with another window focused."""
    return is_foreground(hwnd) or continue_on_screen(hwnd, rect)


class GameWindowCache:
    """Caches the game hwnd and re-validates it cheaply.

    EnumWindows only runs when the cached handle is gone or every
    `refresh_s` seconds, so callers can poll rect() at high frequency.
    """

    def __init__(self, refresh_s=5.0):
        self.refresh_s = refresh_s
        self._hwnd = None
        self._checked = 0.0

    def hwnd(self):
        now = time.time()
        valid = False
        if self._hwnd and WIN32_AVAILABLE:
            try:
                valid = win32gui.IsWindow(self._hwnd) and is_game_title(win32gui.GetWindowText(self._hwnd))
            except Exception:
                valid = False
        if not valid or now - self._checked > self.refresh_s:
            self._hwnd = find_game_hwnd()
            self._checked = now
        return self._hwnd

    def rect(self):
        h = self.hwnd()
        return game_rect(h) if h else None
