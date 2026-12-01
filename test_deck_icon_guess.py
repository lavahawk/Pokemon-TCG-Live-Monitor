"""Icons for a deck whose name matches no meta deck, guessed from its list
(StatsUI.StatsWindow._icons_from_list). Temp decklist store; no window."""
import os
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import decklists as D  # noqa: E402

TMP = tempfile.mkdtemp(prefix="ptcgl_test_icon_guess_")
from test_decklists import DRAGAPULT, GENGAR  # noqa: E402
D.STORE_FILE = os.path.join(TMP, ".decklists.json")

import card_usage  # noqa: E402
import StatsUI  # noqa: E402
import AIParseBattleLog  # noqa: E402


def _meta_row(deck_id, icons, text):
    cards = [{"cat": cat, "name": name, "per_list": float(n), "incl": 100.0, "avg": float(n)}
             for (cat, name), n in card_usage.parse_list(text).items()]
    return {"id": deck_id, "deck": deck_id.title(), "icons": icons, "cards": cards, "lists": 50}


ROWS = [_meta_row("dragapult", ["dragapult"], DRAGAPULT), _meta_row("gengar", ["gengar"], GENGAR)]
AIParseBattleLog.load_meta_rows = lambda: ROWS


def _window(overrides=None):
    win = types.SimpleNamespace(limitless_standard_meta={"rows": ROWS}, deck_icon_overrides=overrides or {},
                                ICON_LIST_MATCH=StatsUI.StatsWindow.ICON_LIST_MATCH)
    win._match_limitless_row = lambda name: None          # no name matches anything
    win._resolved_deck_icons = lambda n, m=None: StatsUI.StatsWindow._resolved_deck_icons(win, n, m)
    return win


def test_a_limitless_list_gives_the_icons():
    win = _window()
    assert StatsUI.StatsWindow._icons_from_list(win, "my pult", DRAGAPULT) == ["dragapult"]
    assert StatsUI.StatsWindow._icons_from_list(win, "spooky", GENGAR) == ["gengar"]


def test_your_own_deck_with_the_same_list_wins():
    D.import_decklist(DRAGAPULT, "Kellers Pult")
    win = _window({"Kellers Pult": ["dragapult", "dusknoir"]})
    assert StatsUI.StatsWindow._icons_from_list(win, "pult v2", DRAGAPULT) == ["dragapult", "dusknoir"]
    # ...but never itself
    assert StatsUI.StatsWindow._icons_from_list(win, "Kellers Pult", DRAGAPULT) == ["dragapult"]


def test_nothing_close_gives_nothing():
    win = _window()
    odd = "Pokémon: 4\n4 Pikachu SVI 1\n\nTrainer: 56\n56 Nest Ball SVI 181\n"
    assert StatsUI.StatsWindow._icons_from_list(win, "odd", odd) == []
    assert StatsUI.StatsWindow._icons_from_list(win, "empty", "") == []


if __name__ == "__main__":
    passed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            passed += 1
            print(f"PASS {name}")
    print(f"{passed} passed")
