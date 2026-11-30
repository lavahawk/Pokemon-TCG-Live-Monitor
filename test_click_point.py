"""Clicks into the game go through the real cursor: our own windows over the
spot (the opponent's decklist, the chat) step aside for the friend add / deck
import and come back after; the game's pixels are read from the game window
itself (run: python test_click_point.py). Nothing is clicked."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import win32gui
import win32process
from PIL import Image

import game_window
import ptcgl_import as P

GAME, DECKLIST, SHADE, BROWSER = 100, 200, 300, 400


def _importer():
    imp = object.__new__(P.PTCGLImporter)
    imp.hwnd = GAME
    return imp


def _fake_desktop(stack, pids, exstyle=None):
    """stack: windows at the click point, top first (each hidden one drops off)."""
    shown = []
    real = (win32gui.WindowFromPoint, win32gui.GetAncestor, win32gui.GetWindowLong,
            win32process.GetWindowThreadProcessId, P.user32, P._is_our_process)

    class U32:
        def ShowWindow(self, hwnd, cmd):
            if cmd == 0:
                stack.remove(hwnd)
            else:
                shown.append(hwnd)

    win32gui.WindowFromPoint = lambda point: stack[0]
    win32gui.GetAncestor = lambda hwnd, flag: hwnd
    win32gui.GetWindowLong = lambda hwnd, index: (exstyle or {}).get(hwnd, 0)
    win32process.GetWindowThreadProcessId = lambda hwnd: (1, pids[hwnd])
    P.user32 = U32()
    P._is_our_process = lambda pid: pid == 7

    def undo():
        (win32gui.WindowFromPoint, win32gui.GetAncestor, win32gui.GetWindowLong,
         win32process.GetWindowThreadProcessId, P.user32, P._is_our_process) = real
    return shown, undo


def test_our_window_over_the_spot_steps_aside_and_comes_back():
    stack = [DECKLIST, GAME]
    shown, undo = _fake_desktop(stack, {DECKLIST: 7, GAME: 9})
    try:
        imp = _importer()
        imp._clear_click_point(50, 50)
        assert stack == [GAME], stack            # the click now reaches the game
        imp.restore_windows()
        assert shown == [DECKLIST] and not imp._hidden_windows
    finally:
        undo()


def test_click_through_shade_and_other_apps_are_left_alone():
    stack = [SHADE, GAME]
    shown, undo = _fake_desktop(stack, {SHADE: 7, GAME: 9}, exstyle={SHADE: 0x20})
    try:
        _importer()._clear_click_point(50, 50)
        assert stack == [SHADE, GAME]            # WS_EX_TRANSPARENT: clicks pass through it
    finally:
        undo()
    stack = [BROWSER, GAME]
    shown, undo = _fake_desktop(stack, {BROWSER: 5, GAME: 9})
    try:
        _importer()._clear_click_point(50, 50)
        assert stack == [BROWSER, GAME]          # not ours: never hidden
    finally:
        undo()


def test_screen_reads_the_game_window_not_the_desktop():
    """With the game's own pixels available, our windows over it can't hide the menu."""
    real = (game_window.capture_window, win32gui.GetClientRect, win32gui.ClientToScreen)
    shot = Image.new("RGB", (220, 140), (10, 20, 30))
    shot.paste((200, 100, 50), (10, 30, 210, 130))   # the client area: 200x100 at (10, 30)
    game_window.capture_window = lambda hwnd, reuse=True: (shot, {"left": 0, "top": 0})
    win32gui.GetClientRect = lambda hwnd: (0, 0, 200, 100)
    win32gui.ClientToScreen = lambda hwnd, point: (10, 30)
    try:
        screen = P.Screen(GAME)
        assert screen.image.shape == (100, 200, 3)
        assert tuple(screen.image[50, 100]) == (50, 100, 200), screen.image[50, 100]   # BGR
        assert screen.origin == (10, 30)
    finally:
        game_window.capture_window, win32gui.GetClientRect, win32gui.ClientToScreen = real


def test_is_our_process():
    assert P._is_our_process(os.getpid())
    assert not P._is_our_process(0)
    assert not P._is_our_process(4)   # System


if __name__ == "__main__":
    failures = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except AssertionError as exc:
                failures += 1
                print(f"FAIL {name}: {exc}")
    sys.exit(1 if failures else 0)
