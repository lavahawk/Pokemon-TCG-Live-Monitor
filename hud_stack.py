"""Where our pop-ups go over the game.

Every notice that belongs to the HUD (the deck card after a battle, Reset?,
the concede question, the import and update-list pills, the update card,
the Limitless friend and report questions...) sits in ONE column above the
mini HUD: right edges lined up with the HUD's, stacked bottom-up in a fixed
order, 6 px apart. The match chat always goes on top of the column. Bigger
windows that need room (an import panel, a decklist) open in the middle of
the game instead.

A new kind of notice joins the column by:
  1. adding its key to ORDER (where it should sit), and
  2. being listed by a provider (OverlayUI._stack_members) or added with
     HudStack.add(key, widget).
It's then placed by HudStack.layout(), which the overlay runs every tick:
widget.stack_place(anchor) if it has one (cards with their own animation),
else widget.reposition(anchor), else a plain move. anchor = (right, bottom)
of the space the widget should fill from its bottom-right corner.
"""

GAP = 6

# Bottom (nearest the HUD) first. Keys not listed go on top, in the order seen.
ORDER = (
    "deck_popup",       # the deck card after a battle
    "_reset_popup",     # Reset? (a new session)
    "_concede_card",    # battle ended with no end screen
    "_decklist_card",   # Import this decklist? (copied list)
    "decklist_wait",    # Awaiting decklist / Awaiting decklist update pill
    "_manual_notice",   # manual (no AI) mode notice
    "_update_card",     # app update available
    "friend_prompt",    # Limitless: add your opponent as a friend?
    "report_prompt",    # Limitless: report your game?
)


def _alive_visible(widget):
    try:
        return widget is not None and widget.isVisible()
    except RuntimeError:   # the Qt object was deleted
        return False


class HudStack:
    def __init__(self, order=ORDER, gap=GAP):
        self.order = list(order)
        self.gap = gap
        self._members = {}
        self._providers = []

    # ── membership ──
    def add(self, key, widget):
        self._members[key] = widget

    def discard(self, key):
        self._members.pop(key, None)

    def add_provider(self, provider):
        """provider() -> iterable of (key, widget); asked on every use, so
        cards created or replaced later are always the current ones."""
        self._providers.append(provider)

    def entries(self):
        """(key, widget) in stack order, bottom first; widgets may be hidden."""
        seen, found = set(), []
        for provider in self._providers:
            try:
                items = list(provider() or ())
            except Exception:
                items = []
            for key, widget in items:
                if widget is not None and id(widget) not in seen:
                    seen.add(id(widget))
                    found.append((key, widget))
        for key, widget in self._members.items():
            if widget is not None and id(widget) not in seen:
                seen.add(id(widget))
                found.append((key, widget))
        rank = {key: i for i, key in enumerate(self.order)}
        last = len(self.order)
        return [kw for _i, kw in sorted(enumerate(found), key=lambda p: (rank.get(p[1][0], last), p[0]))]

    def visible(self):
        return [w for _k, w in self.entries() if _alive_visible(w)]

    # ── geometry ──
    def anchor_for(self, base, target):
        """base (right, bottom) moved above every visible widget below
        `target` (its key or the widget itself)."""
        right, top = base
        for key, widget in self.entries():
            if key == target or widget is target:
                break
            if _alive_visible(widget):
                try:
                    top = min(top, widget.y() - self.gap)
                except RuntimeError:
                    pass
        return (right, top)

    def top(self, base):
        """The y just above the whole column (for the chat)."""
        top = base[1]
        for widget in self.visible():
            try:
                top = min(top, widget.y() - self.gap)
            except RuntimeError:
                pass
        return top

    def layout(self, base):
        """Place every visible widget, bottom-up, in order."""
        right, bottom = base
        for _key, widget in self.entries():
            if not _alive_visible(widget):
                continue
            anchor = (right, bottom)
            try:
                if hasattr(widget, "stack_place"):
                    widget.stack_place(anchor)
                elif hasattr(widget, "reposition"):
                    widget.reposition(anchor)
                else:
                    widget.move(int(right - widget.width()), int(bottom - widget.height()))
                bottom = min(bottom, widget.y() - self.gap)
            except (RuntimeError, TypeError):
                continue


# ── the game window in Qt coordinates ─────────────────────────────────
def game_logical_rect():
    """The game window as a QRect in Qt's coordinates, or None. Windows gives
    physical pixels; Qt keeps each screen's origin and scales from there."""
    try:
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QGuiApplication
        import game_window
        rect = game_window.game_rect()
        if not rect:
            return None
        cx = rect["left"] + rect["width"] / 2
        cy = rect["top"] + rect["height"] / 2
        for screen in QGuiApplication.screens():
            geo, dpr = screen.geometry(), screen.devicePixelRatio() or 1.0
            if (geo.x() <= cx < geo.x() + geo.width() * dpr
                    and geo.y() <= cy < geo.y() + geo.height() * dpr):
                return QRect(round(geo.x() + (rect["left"] - geo.x()) / dpr),
                             round(geo.y() + (rect["top"] - geo.y()) / dpr),
                             round(rect["width"] / dpr), round(rect["height"] / dpr))
    except Exception:
        return None
    return None


def center_rect(size, area):
    """A QRect of `size` centred in `area`, kept inside it when it fits."""
    from PySide6.QtCore import QRect
    w, h = size.width(), size.height()
    x = area.x() + (area.width() - w) // 2
    y = area.y() + (area.height() - h) // 2
    return QRect(max(area.x(), x) if w <= area.width() else x,
                 max(area.y(), y) if h <= area.height() else y, w, h)
