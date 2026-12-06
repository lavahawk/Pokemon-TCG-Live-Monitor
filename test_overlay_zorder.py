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
    assert all(chat not in hwnds for hwnds, _own in calls), "the window in use was moved"
    assert toast in calls[-1][0]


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


def _run(widgets, foreground=0, dash=None, dash_in_front=False):
    """One keeper tick; returns [(hwnds, anchor, own)] and the hwnds own_by got."""
    calls, owned = [], []
    real = (game_window.keep_above_game, game_window.is_above, game_window.own_by, O.win32gui.GetForegroundWindow)
    game_window.keep_above_game = lambda hwnds, anchor, own=True: calls.append((list(hwnds), anchor, own))
    game_window.is_above = lambda a, b: dash_in_front
    game_window.own_by = lambda hwnds, owner=None: owned.extend(hwnds)
    O.win32gui.GetForegroundWindow = lambda: foreground
    hud = types.SimpleNamespace(game_hwnd=1, stats_window=dash, isVisible=lambda: True)
    try:
        O.MinimalOverlay._keep_above_game(hud)
    finally:
        game_window.keep_above_game, game_window.is_above, game_window.own_by, O.win32gui.GetForegroundWindow = real
    return calls, owned


class FriendRequestPrompt(QWidget):   # a notice, matched by class name
    pass


def test_clicked_decklist_or_prompt_is_left_on_top():
    # Cayco, 5 Dec 2026: clicking the decklist (or the friend prompt) raised it,
    # and every tick pushed it back under the window covering the game.
    deck, prompt, hud_bit = OpponentDeckWindow(), FriendRequestPrompt(), QWidget()
    for w in (deck, prompt, hud_bit):
        w.show()
    try:
        for clicked in (deck, prompt):
            calls, _owned = _run([deck, prompt, hud_bit], foreground=int(clicked.winId()))
            assert all(int(clicked.winId()) not in hwnds for hwnds, _a, _o in calls), calls
    finally:
        for w in (deck, prompt, hud_bit):
            w.close()


def test_hud_over_the_dashboard_is_placed_once():
    # With the dashboard in front, the HUD went above the game (under the
    # dashboard) and back over the dashboard on every tick: it flashed.
    dash, prompt, hud_bit = QWidget(), FriendRequestPrompt(), QWidget()
    for w in (dash, prompt, hud_bit):
        w.show()
    try:
        calls, owned = _run([dash, prompt, hud_bit], dash=dash, dash_in_front=True)
        assert [anchor for _h, anchor, _o in calls] == [int(dash.winId())], calls
        assert int(hud_bit.winId()) in owned and int(hud_bit.winId()) in calls[0][0]
    finally:
        for w in (dash, prompt, hud_bit):
            w.close()


class _FakeUser32:
    """A z-order (top first) for game_window.keep_above_game."""
    def __init__(self, order, hidden=()):
        self.order, self.hidden, self.moves = list(order), set(hidden), []

    def GetWindow(self, h, cmd):
        i = self.order.index(int(h))
        return self.order[i - 1] if i > 0 else 0

    def IsWindowVisible(self, h):
        return int(h) not in self.hidden

    def IsIconic(self, h):
        return 0

    def GetWindowLongW(self, h, idx):
        return 0

    def GetWindowLongPtrW(self, h, idx):
        return 0

    def SetWindowLongPtrW(self, h, idx, v):
        pass

    def SetWindowPos(self, h, after, *a):
        self.moves.append(int(h))


def test_hidden_windows_dont_count_as_covering_the_game():
    # The IME's and Qt's hidden helper windows sit in the z-order; counting
    # them as "another window over the game" moved our windows every tick.
    if os.name != "nt":
        return
    fake = _FakeUser32([50, 11, 90, 10, 91, 1], hidden={90, 91})   # 50 other app, 10/11 ours, 1 the game
    real = game_window._u32
    game_window._u32 = lambda: fake
    try:
        assert game_window.keep_above_game([10, 11], 1, own=False) == 0 and fake.moves == []
        fake.order = [11, 50, 10, 1]   # one of ours above another app's window: moved under it
        assert game_window.keep_above_game([10, 11], 1, own=False) == 1 and fake.moves == [11]
    finally:
        game_window._u32 = real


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
