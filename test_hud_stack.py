"""The one column of notices above the mini HUD (hud_stack.py), and the
import / update-list pill joining it (StatsUI.GlassPanel). Offscreen."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

app = QApplication.instance() or QApplication([])

import hud_stack  # noqa: E402
from hud_stack import HudStack  # noqa: E402

BASE = (1001, 794)   # (right, bottom): the HUD's top-right corner, 6 px up


FRAMELESS = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool   # like our cards


def _card(w, h):
    card = QWidget(None, FRAMELESS)
    card.resize(w, h)
    card.show()
    return card


def test_cards_stack_bottom_up_in_order():
    stack = HudStack()
    update, deck = _card(300, 80), _card(320, 120)
    stack.add("_update_card", update)
    stack.add("deck_popup", deck)          # added later, still at the bottom
    stack.layout(BASE)
    assert deck.geometry().bottom() + 1 == 794 and deck.geometry().right() + 1 == 1001
    assert update.geometry().bottom() + 1 == deck.y() - 6
    assert update.geometry().right() + 1 == 1001
    assert stack.visible() == [deck, update]


def test_a_hidden_card_leaves_no_gap():
    stack = HudStack()
    low, high = _card(300, 50), _card(300, 50)
    stack.add("_concede_card", low)
    stack.add("_update_card", high)
    low.hide()
    stack.layout(BASE)
    assert high.geometry().bottom() + 1 == 794


def test_unknown_keys_go_on_top_and_anchor_for():
    stack = HudStack()
    deck, new = _card(300, 100), _card(200, 40)
    stack.add("something_new", new)
    stack.add("deck_popup", deck)
    stack.layout(BASE)
    assert new.geometry().bottom() + 1 == deck.y() - 6
    assert stack.anchor_for(BASE, "something_new") == (1001, deck.y() - 6)
    assert stack.anchor_for(BASE, deck) == BASE


def test_providers_are_asked_every_time():
    holder = {"card": None}
    stack = HudStack()
    stack.add_provider(lambda: [("_decklist_card", holder["card"])])
    assert stack.visible() == []
    holder["card"] = _card(200, 40)
    assert stack.visible() == [holder["card"]]


def test_card_with_its_own_placement_is_asked():
    placed = []

    class Animated(QWidget):
        def stack_place(self, anchor):
            placed.append(anchor)
            self.move(anchor[0] - self.width(), anchor[1] - self.height())
    card = Animated(None, FRAMELESS)
    card.resize(100, 30)
    card.show()
    stack = HudStack()
    stack.add("deck_popup", card)
    stack.layout(BASE)
    assert placed == [BASE]


def test_center_rect_keeps_inside():
    rect = hud_stack.center_rect(QRect(0, 0, 400, 300).size(), QRect(100, 100, 1000, 600))
    assert rect == QRect(400, 250, 400, 300)


# ── the import / update-list pill ─────────────────────────────────────
class FakeOverlay(QWidget):
    def __init__(self, dashboard):
        super().__init__(None, FRAMELESS)
        self.dashboard = dashboard
        self.setGeometry(800, 800, 201, 40)
        self.stack = HudStack()
        self.stack.add_provider(self._members)
        self.show()

    def _members(self):
        for panel in self.dashboard._glass_panels:
            if getattr(panel, "_hud_home", False) and panel._collapsed:
                yield "decklist_wait", panel

    def restack_hud(self):
        geo = self.frameGeometry()
        self.stack.layout((geo.right() + 1, geo.top() - 6))


class FakeDashboard(QWidget):
    surface_opacity_scale = 1.0

    def __init__(self):
        super().__init__()
        self._glass_panels = []
        self.parent_overlay = FakeOverlay(self)


def test_update_pill_sits_above_the_hud_and_opens_on_the_game():
    import StatsUI
    hud_stack.game_logical_rect = lambda: QRect(0, 0, 1920, 1080)
    dash = FakeDashboard()          # hidden, as when it steps aside for the game
    deck_card = _card(320, 100)
    dash.parent_overlay.stack.add("deck_popup", deck_card)
    panel = StatsUI.GlassPanel(dash, "Update decklist", size=(500, 560))
    panel.open_as_toast("Awaiting decklist update", loading=True)
    hud = dash.parent_overlay.frameGeometry()
    assert panel._collapsed and panel.isVisible()
    assert panel.geometry().right() == hud.right(), (panel.geometry(), hud)
    # above the deck card, which sits nearest the HUD
    assert panel.geometry().bottom() + 1 == deck_card.y() - 6, (panel.geometry(), deck_card.geometry())
    panel.expand()
    assert panel.size().width() == 500 and panel.geometry().center().x() in (959, 960), panel.geometry()
    assert abs(panel.geometry().center().y() - 540) <= 1, panel.geometry()
    # opened, it leaves the column
    assert panel not in dash.parent_overlay.stack.visible()
    panel.collapse()
    assert panel in dash.parent_overlay.stack.visible()
    assert panel.geometry().bottom() + 1 == deck_card.y() - 6
    panel.close()


def test_no_hud_falls_back_to_the_corner():
    import StatsUI
    dash = FakeDashboard()
    dash.parent_overlay.hide()
    panel = StatsUI.GlassPanel(dash, "Import decklist", size=(500, 560))
    panel.open_as_toast("Awaiting decklist", loading=True)
    assert not panel._hud_home
    area = panel._screen_area()
    assert panel.geometry().right() == area.right() - 16
    panel.close()


if __name__ == "__main__":
    passed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            passed += 1
            print(f"PASS {name}")
    print(f"{passed} passed")
