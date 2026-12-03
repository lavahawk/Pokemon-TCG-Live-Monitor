"""The HUD's z-order keeper leaves the window you're typing in on top of a
notice, so the two don't flash over each other (run: python test_overlay_zorder.py)."""
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QWidget

import game_window
import OverlayUI as O

app = QApplication.instance() or QApplication(sys.argv)


class MatchReadyToast(QWidget):   # stands in for the notice (matched by class name)
    pass


def _keeper(foreground_of):
    chat, toast = QWidget(), MatchReadyToast()
    chat.show()
    toast.show()
    calls = []
    real = (game_window.keep_above_game, game_window.is_above, O.win32gui.GetForegroundWindow)
    game_window.keep_above_game = lambda hwnds, anchor, own=True: calls.append((list(hwnds), own))
    game_window.is_above = lambda a, b: False
    O.win32gui.GetForegroundWindow = lambda: int(foreground_of(chat).winId()) if foreground_of(chat) else 0
    hud = types.SimpleNamespace(game_hwnd=1, stats_window=None, isVisible=lambda: True)
    try:
        O.MinimalOverlay._keep_above_game(hud)
    finally:
        game_window.keep_above_game, game_window.is_above, O.win32gui.GetForegroundWindow = real
    return int(chat.winId()), int(toast.winId()), calls, (chat, toast)


def test_chat_in_use_is_not_pushed_under_the_notice():
    chat, toast, calls, keep = _keeper(lambda c: c)
    first, notices = calls[0][0], calls[-1][0]
    assert chat not in first, "the chat was put back under the notice"
    assert chat in notices and toast in notices


def test_chat_not_in_use_sits_under_the_notice():
    chat, toast, calls, keep = _keeper(lambda c: None)
    assert chat in calls[0][0]


class OpponentDeckWindow(QWidget):   # stands in for StatsUI.OpponentDeckWindow (a GlassPanel)
    pass


def test_opponent_decklist_stays_over_the_game():
    deck = OpponentDeckWindow()
    deck.show()
    calls = []
    real = (game_window.keep_above_game, game_window.is_above, O.win32gui.GetForegroundWindow)
    game_window.keep_above_game = lambda hwnds, anchor, own=True: calls.append((list(hwnds), own))
    game_window.is_above = lambda a, b: False
    O.win32gui.GetForegroundWindow = lambda: 0
    hud = types.SimpleNamespace(game_hwnd=1, stats_window=None, isVisible=lambda: True)
    try:
        O.MinimalOverlay._keep_above_game(hud)
        assert (int(deck.winId()) in calls[-1][0]) and calls[-1][1] is False, calls   # not owned: keeps its taskbar button
        calls.clear()
        deck.showMinimized()
        O.MinimalOverlay._keep_above_game(hud)
        assert all(int(deck.winId()) not in c[0] for c in calls), "a minimized decklist was put back up"
    finally:
        game_window.keep_above_game, game_window.is_above, O.win32gui.GetForegroundWindow = real
        deck.close()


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
