"""
Stats Dashboard for Pokemon TCG Live Monitor (version: version.py)
Modern, sleek UI with transparent glass-morphism design
"""

import sys
import os
import re
import math
import threading
import subprocess
import webbrowser

# Console prints use ✓/→ etc.; a cp1252 pipe or log would raise UnicodeEncodeError.
for _stream in (sys.stdout, sys.stderr):
    try:
        if _stream is not None:
            _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
    QFrame, QPushButton, QScrollArea, QGridLayout,
    QTabWidget, QMessageBox, QLineEdit, QToolButton, QDialog,
    QDialogButtonBox, QComboBox, QCompleter, QSlider, QCheckBox, QListWidget, QListWidgetItem,
    QButtonGroup, QListView, QSpinBox
)
from PySide6.QtCore import Qt, QTimer, QEasingCurve, QThread, Signal, QSize, QObject, QPoint, QEvent, QRectF, QPointF, QRect, QElapsedTimer, QVariantAnimation
from PySide6.QtGui import QPixmap, QPainter, QColor, QPen, QIcon, QCursor, QGuiApplication, QKeySequence, QShortcut, QImage, QLinearGradient, QPainterPath
from PySide6.QtWidgets import QTableWidget, QTableWidgetItem, QHeaderView, QSizePolicy, QAbstractItemView
from BattleDatabase import BattleDatabase
from weights import cached_expansions, load_weights, save_weights, DEFAULT_WEIGHTS, LABELS as WEIGHT_LABELS
from deck_analytics import (
    CREDIBLE_LEVEL,
    TIE_MODES,
    battle_weight,
    game_rank,
    result_rate,
    tie_mode,
    weighted_record,
    SIMPLE_PRIOR_GAMES,
    confidence_tier,
    confidence_text,
    record_par,
    deck_archetypes,
    deck_archetypes_signature,
    match_meta_row,
    set_deck_archetype,
    meta_adjusted_winrate,
    probability_above,
    rank_weighted_winrate,
    verdict_from_probability,
    win_rate_posterior,
)
from charts import SeriesChart, TrendChart, MAX_SERIES, series_style, MatchupCellDelegate, MatchupLegend, MATCHUP_SURE_WIDTH
from charts import IconHeader, HEADER_PIXMAP_ROLE, matchup_card
from charts import deck_rank_points, deck_rank_summary, make_deck_rank_chart, WIN_COLOR, LOSS_COLOR
import meta_trend
import trainerhill_trend
import adblock
import card_usage
from deck_score import compute_scores
import formulas
import ai_provider
import theme
import infotip
from ui_widgets import DeckFlagButton, DeckTabBar, DeckTitle, EditHintDelegate, MineRowDelegate, MINE_ROLE
from leagues import LEAGUES, league_name
from app_settings import (
    clear_api_key,
    load_api_key,
    load_app_settings,
    save_api_key,
    save_app_settings,
)

try:
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtCore import QUrl
    from PySide6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage, QWebEngineSettings
    WEBENGINE_AVAILABLE = True

    class ToolsPage(QWebEnginePage):
        """A page that stays on one site: links elsewhere open in the
        system browser; target=_blank links load in place."""

        def __init__(self, profile, parent, allowed_suffix):
            super().__init__(profile, parent)
            self.allowed_suffix = allowed_suffix

        def acceptNavigationRequest(self, url, nav_type, is_main_frame):
            host = (url.host() or "").lower()
            if (is_main_frame and url.scheme() in ("http", "https")
                    and not (host == self.allowed_suffix or host.endswith("." + self.allowed_suffix))):
                link = url.toString()
                if _is_safe_web_url(link):
                    _allow_browser_to_front()
                    webbrowser.open(link)
                return False
            return super().acceptNavigationRequest(url, nav_type, is_main_frame)

        def createWindow(self, _window_type):
            return self

    def _limitless_host(url):
        host = (url.host() or "").lower()
        return host == "limitlesstcg.com" or host.endswith(".limitlesstcg.com")

    def _allow_limitless_page_features(page):
        """What the Limitless site's own buttons need: new tabs (Open as
        Image, card links), its Copy buttons, and its notifications."""
        attrs = QWebEngineSettings.WebAttribute
        for attr in (attrs.JavascriptEnabled, attrs.LocalStorageEnabled, attrs.JavascriptCanOpenWindows,
                     attrs.JavascriptCanAccessClipboard, attrs.JavascriptCanPaste):
            try:
                page.settings().setAttribute(attr, True)
            except Exception:
                pass

        def on_permission(permission):
            try:
                from PySide6.QtWebEngineCore import QWebEnginePermission
                kind = permission.permissionType()
                wanted = (QWebEnginePermission.PermissionType.ClipboardReadWrite,
                          QWebEnginePermission.PermissionType.Notifications)
                if kind in wanted and _limitless_host(permission.origin()):
                    permission.grant()
                else:
                    permission.deny()
            except Exception:
                pass
        try:
            page.permissionRequested.connect(on_permission)
        except Exception:
            pass

    class LimitlessPage(QWebEnginePage):
        """The Limitless tab's page. Links and forms that open a new tab
        (Open as Image, card links) open in a small window of their own;
        new tabs to other sites open in the browser."""

        def __init__(self, profile, parent, open_popup):
            super().__init__(profile, parent)
            self._open_popup = open_popup
            _allow_limitless_page_features(self)

        def createWindow(self, _window_type):
            return self._open_popup()

    class LimitlessPopupPage(QWebEnginePage):
        """A new tab from the Limitless tab. Its first navigation decides
        where it goes: Limitless pages show in a window, anything else opens
        in the browser and the page is dropped."""

        def __init__(self, profile, parent, on_decided):
            super().__init__(profile, parent)
            self._decided = False
            self._on_decided = on_decided
            _allow_limitless_page_features(self)

        def acceptNavigationRequest(self, url, nav_type, is_main_frame):
            if is_main_frame and url.scheme() in ("http", "https") and not _limitless_host(url):
                link = url.toString()
                if _is_safe_web_url(link):
                    _allow_browser_to_front()
                    webbrowser.open(link)
                if not self._decided:
                    self._decided = True
                    self._on_decided(self, False)
                return False
            if is_main_frame and not self._decided and url.scheme() in ("http", "https"):
                self._decided = True
                self._on_decided(self, True)
            return super().acceptNavigationRequest(url, nav_type, is_main_frame)

        def createWindow(self, _window_type):
            return self
except ImportError:
    WEBENGINE_AVAILABLE = False
    print("Warning: PySide6 WebEngine not available, web-based tabs will use link buttons")

try:
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry
    from bs4 import BeautifulSoup
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False
    HTTPAdapter = None
    Retry = None
    print("Warning: requests/beautifulsoup4 not available, meta scraping disabled")

import html
import json
import shutil
import time
import sounds
import startup_utils
import weakref


def _short_day(value):
    """'Oct 12' (adds the year when it isn't this year)."""
    text = f"{value:%b} {value.day}"
    return text if value.year == datetime.now().year else f"{text}, {value.year}"


def _clock(value):
    hour = value.hour % 12 or 12
    return f"{hour}:{value:%M} {'AM' if value.hour < 12 else 'PM'}"


def _pct_range(low, high):
    """'53–79%' - how every confidence range is written."""
    return f"{low * 100:.0f}–{high * 100:.0f}%"


RANGE_EXPLAINED = "Range ({level}%): where the true win rate likely sits. It narrows as you play."


def _range_dates(items, key="t"):
    first, last = items[0][key], items[-1][key]
    if first.date() == last.date():
        return _short_day(first)
    return f"{_short_day(first)} – {_short_day(last)}"


class PageScrollArea(QScrollArea):
    """A QScrollArea that keeps the wheel scroll on the page.

    By default, when the cursor is over a child QTableWidget, the table's own
    scrollbar captures the wheel event and scrolls the table instead of the
    page — which feels clunky. This subclass intercepts wheel events anywhere
    inside the page and scrolls the page's vertical scrollbar instead, so the
    whole page scrolls smoothly like a normal webpage. (Tables are still
    scrollable via their own scrollbars when the page itself can't scroll.)
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setObjectName("scrollArea")
        try:
            self.verticalScrollBar().setSingleStep(24)
            self.verticalScrollBar().setPageStep(160)
        except Exception:
            pass

    def wheelEvent(self, event):
        # Always scroll the page's vertical scrollbar, regardless of which
        # child widget the cursor is over. This prevents inner tables from
        # hijacking the wheel.
        vbar = self.verticalScrollBar()
        if vbar is None:
            super().wheelEvent(event)
            return
        delta = event.angleDelta().y()
        if delta == 0:
            super().wheelEvent(event)
            return
        # If the page can still scroll, consume the event and scroll the page.
        if vbar.maximum() > 0:
            vbar.setValue(vbar.value() - delta)
            event.accept()
        else:
            # Page is at top/bottom — let the event propagate (e.g. to a
            # parent scroll area) so nested pages still feel natural.
            super().wheelEvent(event)


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
META_ICON_CACHE_DIR = os.path.join(BASE_DIR, ".meta_icon_cache")
POKESPRITE_BASE_URL = "https://raw.githubusercontent.com/bradley-erickson/pokesprite/master/pokemon/regular"
POKEAPI_POKEMON_URL = "https://pokeapi.co/api/v2/pokemon/{name}"
# TrainerHill tab: their tools site, embedded.
TRAINERHILL_TOOLS_URL = "https://tools.trainerhill.com/"
TRAINERHILL_TOOLS = [
    ("Home", ""),
    ("Meta Trend", "dashboards/meta-trend/"),
    ("Meta Breakdown", "dashboards/breakdown/"),
    ("Tier List", "dashboards/tier-list/"),
    ("Meta Matchups", "dashboards/meta-matchups/"),
    ("Deck Profile", "dashboards/deck-profile/"),
    ("Deck Evolution", "dashboards/deck-evolution/"),
    ("Deck Diff", "dashboards/deck-diff/"),
    ("Card Usage", "dashboards/card-usage/"),
    ("Card Trend", "dashboards/card-trend/"),
    ("Card Matchups", "dashboards/card-matchups/"),
    ("Bracket", "dashboards/bracket/"),
]
ALL_META_SOURCES = ("online", "in_person", "japan")  # Meta tab Data toggles (meta_sources.ALL_SOURCES)
# Meta archetype rows: what the search box matches (name, icon Pokemon, Pokemon in the lists).
META_SEARCH_ROLE = Qt.ItemDataRole.UserRole + 8
META_MATCH_ROLE = Qt.ItemDataRole.UserRole + 9  # that row's match tier for the current search (None = no match)
STATS_WINDOW_STATE_FILE = os.path.join(BASE_DIR, ".stats_window_geometry.json")
LIMITLESS_DASHBOARD_URL = "https://play.limitlesstcg.com/dashboard"
LIMITLESS_LOGIN_URL = "https://play.limitlesstcg.com/login"
LIMITLESS_PROFILE_DIR = os.path.join(BASE_DIR, ".limitless_web_profile")
LIMITLESS_DASHBOARD_STATE_FILE = os.path.join(BASE_DIR, ".limitless_dashboard_state.json")
# Shared flag file written by the Limitless dashboard manager and read by
# AIParseBattleLog.py so battles played while enrolled in a tournament get
# tagged and weighted as tournament games.
LIMITLESS_TOURNAMENT_FLAG_FILE = os.path.join(BASE_DIR, ".in_tournament")
# Written by AIParseBattleLog after a tournament game: {battle_id, result, at}.
LIMITLESS_REPORT_REQUEST_FILE = os.path.join(BASE_DIR, "Logs", ".limitless_report.json")
# Shared capture file written by the Limitless dashboard manager and read by
# AIParseBattleLog.py so the current match's chat (with round info) can be
# attached to the battle record for later review.
LIMITLESS_CHAT_CAPTURE_FILE = os.path.join(BASE_DIR, ".chat_capture.json")
LIMITLESS_LOG_FILE = os.path.join(BASE_DIR, "Logs", "limitless.log")


def _limitless_log(message):
    """Status trail of the Limitless tools (check-ins, opponent, friend adds)."""
    try:
        os.makedirs(os.path.dirname(LIMITLESS_LOG_FILE), exist_ok=True)
        with open(LIMITLESS_LOG_FILE, "a", encoding="utf-8") as handle:
            handle.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {message}\n")
    except Exception:
        pass

# A Limitless check-in button: its own short text is the action. A card or
# link that only mentions check-in ("Check-in opens at 10:00 AM") is not one:
# matching any text with "check-in" in it clicked such a link and announced
# "Checked in to the tournament" right after a PC start-up (#11, Dec 2026).
CHECKIN_ACTION_JS = r"""
const isCheckinAction = (text, href) => {
    const t = (text || '').replace(/\s+/g, ' ').trim();
    if (!t) return /check-?in/i.test(href || '');
    if (t.length > 40) return false;
    if (!/^(?:confirm\s+|late\s+|match\s+)?check[\s-]?in\b/i.test(t)) return false;
    return !/\b(?:opens?|opening|closes?|closed|ended|starts?|required|at\s+\d|in\s+\d)\b/i.test(t);
};
"""


BATTLE_MGMT_LIMIT = 50  # rows in Settings → Battle Database
SETTINGS_TAB = "Settings"
# Old tab names still in saved tab orders, restart notes and other windows' calls.
TAB_ALIASES = {"Advanced": SETTINGS_TAB}
LIMITLESS_CHECK_INTERVAL_MS = 60000
LIMITLESS_CHECK_DELAY_MS = 12000
LIMITLESS_CHAT_POLL_INTERVAL_MS = 3000
DECK_ICON_OVERRIDE_FILE = os.path.join(BASE_DIR, ".deck_icon_overrides.json")
PINNED_DECKS_FILE = os.path.join(BASE_DIR, ".pinned_decks.json")
DECK_FLAGS_FILE = os.path.join(BASE_DIR, ".deck_flags.json")  # starred / ignored decks
PTCGL_REPLAY_URL = "https://www.ptcglreplay.com/"
SPRITE_NAME_ALIASES = {
    "ogerpon": ["ogerpon-teal-mask"],
    "ogerpon-wellspring": ["ogerpon-wellspring-mask", "ogerpon-teal-mask"],
    "ogerpon-hearthflame": ["ogerpon-hearthflame-mask", "ogerpon-teal-mask"],
    "ogerpon-cornerstone": ["ogerpon-cornerstone-mask", "ogerpon-teal-mask"],
    "ogerpon-teal": ["ogerpon-teal-mask"],
    "charizard-mega-x": ["charizard"],
    "charizard-mega-y": ["charizard"],
}


def _normalize_sprite_name(sprite_name):
    return (sprite_name or "").strip().lower().replace(" ", "-")


def _invert_str(value):
    """Invert a string so ascending sort yields descending order.

    Complements each byte so lexicographic order reverses. Empty strings sort
    last (least recently played) which is what we want for deck tabs.
    """
    if not value:
        return "\uffff"
    return "".join(chr(0xFFFF - ord(ch)) for ch in value)


def _pixel_art_pixmap(source, size, dpr=1.0):
    """A size x size (logical) pixmap of a pixel-art sprite that stays sharp:
    trimmed to its opaque pixels and drawn at the screen's real resolution
    (dpr), enlarged only by whole steps with hard edges. A sprite bigger than
    the slot is shrunk smoothly instead (dropping pixels would break it up)."""
    image = source.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    box = QRect()
    for y in range(image.height()):
        for x in range(image.width()):
            if image.pixelColor(x, y).alpha():
                box = box.united(QRect(x, y, 1, 1))
    if not box.isNull():
        image = image.copy(box)
    target = max(1, round(size * dpr))
    side = max(image.width(), image.height())
    if side <= target:
        step = target // side
        image = image.scaled(image.width() * step, image.height() * step,
                             Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
    else:
        image = image.scaled(target, target, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)
    canvas = QPixmap(target, target)
    canvas.fill(Qt.GlobalColor.transparent)
    painter = QPainter(canvas)
    painter.drawImage((target - image.width()) // 2, (target - image.height()) // 2, image)
    painter.end()
    canvas.setDevicePixelRatio(dpr)
    return canvas


def _sprite_cache_path(sprite_name):
    normalized = _normalize_sprite_name(sprite_name)
    if not normalized:
        return None
    # Only [a-z0-9-] reach the filesystem (names come from remote APIs; SEC-08).
    safe = re.sub(r"[^a-z0-9-]", "_", normalized)
    return os.path.join(META_ICON_CACHE_DIR, f"{safe}.png")


def _sprite_name_candidates(sprite_name):
    normalized = _normalize_sprite_name(sprite_name)
    if not normalized:
        return []

    candidates = []
    seen = set()

    def add(name):
        normalized_name = _normalize_sprite_name(name)
        if normalized_name and normalized_name not in seen:
            seen.add(normalized_name)
            candidates.append(normalized_name)

    add(normalized)
    for alias in SPRITE_NAME_ALIASES.get(normalized, []):
        add(alias)

    parts = normalized.split("-")
    while len(parts) > 1:
        parts = parts[:-1]
        fallback = "-".join(parts)
        add(fallback)
        for alias in SPRITE_NAME_ALIASES.get(fallback, []):
            add(alias)

    return candidates


def _promote_cached_sprite(sprite_name, cached_path):
    requested_path = _sprite_cache_path(sprite_name)
    if not requested_path or not cached_path or not os.path.exists(cached_path):
        return None
    if requested_path == cached_path:
        return requested_path
    try:
        os.makedirs(META_ICON_CACHE_DIR, exist_ok=True)
        if not os.path.exists(requested_path):
            shutil.copyfile(cached_path, requested_path)
        return requested_path if os.path.exists(requested_path) else cached_path
    except Exception:
        return cached_path


def _find_cached_sprite_path(sprite_name):
    requested_path = _sprite_cache_path(sprite_name)
    if requested_path and os.path.exists(requested_path):
        return requested_path
    for candidate in _sprite_name_candidates(sprite_name):
        candidate_path = _sprite_cache_path(candidate)
        if candidate_path and os.path.exists(candidate_path):
            return _promote_cached_sprite(sprite_name, candidate_path)
    return None


def _fetch_sprite_to_cache(sprite_name, session=None):
    existing_path = _find_cached_sprite_path(sprite_name)
    if existing_path:
        return existing_path
    if not REQUESTS_AVAILABLE:
        return None

    requested_name = _normalize_sprite_name(sprite_name)
    if not requested_name:
        return None

    owns_session = session is None
    active_session = session or _build_retry_session()
    try:
        os.makedirs(META_ICON_CACHE_DIR, exist_ok=True)
        requested_path = _sprite_cache_path(requested_name)
        for candidate in _sprite_name_candidates(requested_name):
            response = active_session.get(f"{POKESPRITE_BASE_URL}/{candidate}.png", timeout=15)
            if response.status_code == 200 and response.content:
                with open(requested_path, "wb") as handle:
                    handle.write(response.content)
                candidate_path = _sprite_cache_path(candidate)
                if candidate_path and candidate_path != requested_path and not os.path.exists(candidate_path):
                    with open(candidate_path, "wb") as handle:
                        handle.write(response.content)
                return requested_path
            try:
                pokeapi_response = active_session.get(POKEAPI_POKEMON_URL.format(name=candidate), timeout=15)
                if pokeapi_response.status_code != 200:
                    continue
                payload = pokeapi_response.json()
                sprites = payload.get("sprites") or {}
                other = sprites.get("other") or {}
                sprite_url = (
                    (((other.get("home") or {}).get("front_default")))
                    or (((other.get("official-artwork") or {}).get("front_default")))
                    or sprites.get("front_default")
                )
                if not sprite_url:
                    continue
                image_response = active_session.get(sprite_url, timeout=20)
                if image_response.status_code == 200 and image_response.content:
                    with open(requested_path, "wb") as handle:
                        handle.write(image_response.content)
                    candidate_path = _sprite_cache_path(candidate)
                    if candidate_path and candidate_path != requested_path and not os.path.exists(candidate_path):
                        with open(candidate_path, "wb") as handle:
                            handle.write(image_response.content)
                    return requested_path
            except Exception:
                continue
    except Exception:
        return None
    finally:
        if owns_session:
            try:
                active_session.close()
            except Exception:
                pass
    return None


def _build_retry_session():
    session = requests.Session()
    session.headers.update({
        "User-Agent": "TCGLiveMonitor/2.3 (+https://github.com/lavahawk)",
        "Accept": "application/json, text/plain, */*",
    })
    if Retry and HTTPAdapter:
        retry = Retry(
            total=3,
            connect=3,
            read=3,
            backoff_factor=0.4,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=("GET", "POST"),
        )
        adapter = HTTPAdapter(max_retries=retry)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
    return session


def _dash_text(node):
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, (int, float)):
        return str(node)
    if isinstance(node, list):
        return "".join(_dash_text(child) for child in node)
    if isinstance(node, dict):
        return _dash_text(node.get("props", {}).get("children"))
    return ""


def _dash_find_first(node, *, type_name=None, class_contains=None):
    if isinstance(node, dict):
        node_type = node.get("type")
        class_name = node.get("props", {}).get("className", "")
        if (type_name is None or node_type == type_name) and (
            class_contains is None or class_contains in class_name
        ):
            return node
        for value in node.values():
            match = _dash_find_first(value, type_name=type_name, class_contains=class_contains)
            if match is not None:
                return match
    elif isinstance(node, list):
        for child in node:
            match = _dash_find_first(child, type_name=type_name, class_contains=class_contains)
            if match is not None:
                return match
    return None


def _dash_find_all(node, *, type_name=None, class_contains=None):
    matches = []
    if isinstance(node, dict):
        node_type = node.get("type")
        class_name = node.get("props", {}).get("className", "")
        if (type_name is None or node_type == type_name) and (
            class_contains is None or class_contains in class_name
        ):
            matches.append(node)
        for value in node.values():
            matches.extend(_dash_find_all(value, type_name=type_name, class_contains=class_contains))
    elif isinstance(node, list):
        for child in node:
            matches.extend(_dash_find_all(child, type_name=type_name, class_contains=class_contains))
    return matches


_last_limitless_sound = [0.0]
LIMITLESS_SOUND_GAP_S = 20   # a new round and its check-in share one ding
REPORT_RETRY_MS = 4000       # a report that found no button: reload, wait this, try once more


def _play_limitless_notification_sound():
    now = time.time()
    if now - _last_limitless_sound[0] < LIMITLESS_SOUND_GAP_S:
        return
    _last_limitless_sound[0] = now
    # winsound via sounds.py: lets the speakers go after, and stays quiet
    # during a Discord/Teams call (pygame held Bluetooth headphones in
    # stereo mode and cut the call's audio)
    sounds.play("ding", 100)


def _list_or_link(text):
    """A pasted decklist as is; a shared deck link (deck_share) as its list."""
    text = (text or "").strip()
    if "#" in text or (text[:1] in "ab" and " " not in text and len(text) > 8):
        try:
            import deck_share
            return deck_share.parse(text)[0]
        except Exception:
            pass
    return text


def _par_text(par):
    """'50%', or 'par 44.1%' when ties count as losses."""
    return "50%" if abs(par - 0.5) < 0.0005 else f"par {par * 100:.1f}%"


def _is_safe_web_url(url):
    """Only plain https links are opened in the user's browser (SEC-04)."""
    from urllib.parse import urlparse
    try:
        parsed = urlparse(str(url or ""))
    except Exception:
        return False
    return parsed.scheme == "https" and bool(parsed.netloc) and "\\" not in str(url)


def _is_limitless_url(url):
    from urllib.parse import urlparse
    try:
        host = (urlparse(str(url or "")).hostname or "").lower()
    except Exception:
        return False
    return _is_safe_web_url(url) and (host == "limitlesstcg.com" or host.endswith(".limitlesstcg.com"))


class MatchReadyToast(QWidget):
    """A small notice at the top of the game: the next round is up, and
    whether Auto Check-In checked you in. Never takes the focus from the
    game, fades out by itself, click to dismiss."""

    HOLD_MS = 9000

    def __init__(self):
        # Not always-on-top: the HUD's z-order keeper puts it over the game
        # (or the dashboard). Forcing topmost here fought the keeper and the
        # card flashed (25 Nov 2026).
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(54)
        row = QHBoxLayout(self)
        row.setContentsMargins(36, 8, 18, 8)   # the status dot is painted at x 16-26
        row.setSpacing(12)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(1)
        self.title = QLabel("")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setStyleSheet("color: rgba(240,244,250,0.97); font-size: 13px; font-weight: 700; background: transparent;")
        self.sub = QLabel("")
        self.sub.setTextFormat(Qt.TextFormat.PlainText)
        self.sub.setStyleSheet("color: rgba(168,182,204,0.92); font-size: 11px; background: transparent;")
        text.addWidget(self.title)
        text.addWidget(self.sub)
        row.addLayout(text)
        self.accent = QColor(74, 159, 216)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.fade_out)
        self._anim = None
        # Check-in: the card flashes yellow a few times, then stays yellow-edged.
        self._flash_left = 0
        self._flash_timer = QTimer(self)
        self._flash_timer.setInterval(40)
        self._flash_timer.timeout.connect(self._flash_tick)

    FLASH_STEPS = 36   # 3 pulses of ~0.5 s

    def _flash_tick(self):
        self._flash_left -= 1
        if self._flash_left <= 0:
            self._flash_left = 0
            self._flash_timer.stop()
        self.update()

    def _flash_level(self):
        import math
        if not self._flash_left:
            return 0.0
        done = self.FLASH_STEPS - self._flash_left
        return abs(math.sin(done / 12.0 * math.pi))   # 0 -> 1 -> 0, three times

    def notify(self, title, sub, done=False, flash=None):
        """done: checked in (yellow edge); otherwise a round waiting (blue).
        flash: pulse yellow to catch the eye (default: when done)."""
        self.title.setText(title)
        self.sub.setText(sub)
        self.accent = QColor(249, 168, 37) if done else QColor(74, 159, 216)
        if done if flash is None else flash:
            self._flash_left = self.FLASH_STEPS
            self._flash_timer.start()
        self.adjustSize()
        self.setFixedWidth(max(260, min(420, self.sizeHint().width())))
        self._place()
        if not self.isVisible():
            self.setWindowOpacity(0.0)
            self.show()
            self._fade(0.0, 1.0, 220)
        elif self.windowOpacity() < 1.0:
            self._fade(self.windowOpacity(), 1.0, 150)
        self.update()
        self.raise_()
        self._hide_timer.start(self.HOLD_MS)

    def _place(self):
        try:
            import game_window
            rect = game_window.game_rect()
        except Exception:
            rect = None
        if rect:
            # Physical pixels from win32; Qt positions in logical ones.
            screen = QApplication.screenAt(QPoint(rect["left"] + rect["width"] // 2, rect["top"] + 40)) \
                or QApplication.primaryScreen()
            ratio = screen.devicePixelRatio() if screen else 1.0
            cx = int((rect["left"] + rect["width"] / 2) / ratio)
            top = int((rect["top"] + rect["height"] * 0.06) / ratio)
            self.move(cx - self.width() // 2, top)
            return
        screen = QApplication.primaryScreen()
        if screen:
            area = screen.availableGeometry()
            self.move(area.center().x() - self.width() // 2, area.top() + 40)

    def _fade(self, start, end, ms, then=None):
        from PySide6.QtCore import QPropertyAnimation
        if self._anim is not None:
            self._anim.stop()
        self._anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._anim.setDuration(ms)
        self._anim.setStartValue(float(start))
        self._anim.setEndValue(float(end))
        if then:
            self._anim.finished.connect(then)
        self._anim.start()

    def fade_out(self):
        self._hide_timer.stop()
        self._fade(self.windowOpacity(), 0.0, 400, self._gone)

    def _gone(self):
        if self.windowOpacity() <= 0.01:
            self.hide()

    def mousePressEvent(self, event):
        self.fade_out()

    def paintEvent(self, event):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QPainterPath
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        p.fillPath(path, theme.qcolor(13, 20, 31, 245))
        flash = self._flash_level()
        if flash:
            glow = QColor(249, 168, 37, int(150 * flash))
            p.fillPath(path, glow)
        border = QColor(self.accent)
        border.setAlpha(150 + int(105 * flash))
        p.setPen(QPen(border, 1.5 if flash else 1))
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.accent)
        p.drawEllipse(QPointF(16 + 5, self.height() / 2), 5, 5)
        p.end()


class LimitlessCheckInAlert(QWidget):
    """Small alert banner for Limitless tournament check-ins. Placed over the
    game (or the dashboard) by the HUD's z-order keeper, not always-on-top."""

    check_in_requested = Signal()
    dismissed = Signal()

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFixedWidth(360)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        card = QFrame()
        card.setObjectName("limitlessCheckinAlert")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(8)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(8)

        title = QLabel("Limitless Check-In Ready")
        title.setObjectName("limitlessCheckinTitle")
        title_row.addWidget(title)
        title_row.addStretch()

        close_btn = QPushButton("×")
        close_btn.setObjectName("limitlessCheckinCloseBtn")
        close_btn.setFixedSize(24, 24)
        close_btn.clicked.connect(self._dismiss)
        title_row.addWidget(close_btn)
        card_layout.addLayout(title_row)

        self.body_label = QLabel("A tournament on your dashboard needs a check-in.")
        self.body_label.setObjectName("limitlessCheckinBody")
        self.body_label.setWordWrap(True)
        card_layout.addWidget(self.body_label)

        action_row = QHBoxLayout()
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(8)

        self.action_btn = QPushButton("Open Check-In")
        self.action_btn.setObjectName("limitlessCheckinActionBtn")
        self.action_btn.setFixedHeight(32)
        self.action_btn.clicked.connect(self.check_in_requested.emit)
        action_row.addWidget(self.action_btn)

        dismiss_btn = QPushButton("Dismiss")
        dismiss_btn.setObjectName("limitlessCheckinSecondaryBtn")
        dismiss_btn.setFixedHeight(32)
        dismiss_btn.clicked.connect(self._dismiss)
        action_row.addWidget(dismiss_btn)
        card_layout.addLayout(action_row)

        outer.addWidget(card)

        self.setStyleSheet("""
            QFrame#limitlessCheckinAlert {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 rgba(13, 20, 31, 0.97),
                    stop:1 rgba(9, 14, 22, 0.97));
                border: 1px solid rgba(249, 168, 37, 0.45);
                border-radius: 12px;
            }
            QLabel#limitlessCheckinTitle {
                color: rgba(255, 240, 200, 0.97);
                font-size: 13px;
                font-weight: 700;
            }
            QLabel#limitlessCheckinBody {
                color: rgba(233, 240, 250, 0.88);
                font-size: 11px;
                line-height: 1.3;
            }
            QPushButton#limitlessCheckinActionBtn {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 rgba(249,168,37,0.42),
                    stop:1 rgba(230,126,34,0.42));
                border: 1px solid rgba(249,168,37,0.5);
                border-radius: 8px;
                color: rgba(255,255,255,0.96);
                font-size: 11px;
                font-weight: 700;
                padding: 6px 12px;
            }
            QPushButton#limitlessCheckinActionBtn:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 rgba(249,168,37,0.56),
                    stop:1 rgba(230,126,34,0.56));
            }
            QPushButton#limitlessCheckinSecondaryBtn, QPushButton#limitlessCheckinCloseBtn {
                background: rgba(255,255,255,0.05);
                border: 1px solid rgba(255,255,255,0.12);
                border-radius: 8px;
                color: rgba(233, 240, 250, 0.82);
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton#limitlessCheckinSecondaryBtn:hover, QPushButton#limitlessCheckinCloseBtn:hover {
                background: rgba(255,255,255,0.10);
            }
        """)

    def _dismiss(self):
        self.hide()
        self.dismissed.emit()

    def show_message(self, text):
        self.body_label.setText(text)
        self.adjustSize()
        self.show()
        self.raise_()   # no activateWindow: the game keeps the keyboard

    def position_near_overlay(self, overlay):
        try:
            if overlay and hasattr(overlay, "find_game_window"):
                hwnd = overlay.find_game_window()
                if hwnd:
                    import win32gui
                    left, top, right, _ = win32gui.GetWindowRect(hwnd)
                    x = max(20, right - self.width() - 20)
                    y = max(20, top + 20)
                    self.move(x, y)
                    return
        except Exception:
            pass

        screen = QApplication.primaryScreen()
        if screen:
            geometry = screen.availableGeometry()
            self.move(geometry.right() - self.width() - 20, geometry.top() + 20)


class FriendRequestPrompt(LimitlessCheckInAlert):
    """'Add <opponent> as a friend?' over the game, asked once the main menu
    is up. answered(bool): Add friend / Not now (closing or no answer within
    the timeout counts as Not now)."""

    answered = Signal(bool)

    def __init__(self, timeout_s=60):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedWidth(330)
        self.body_label.setTextFormat(Qt.TextFormat.RichText)
        self.findChild(QLabel, "limitlessCheckinTitle").setText("Add your opponent as a friend?")
        self.action_btn.setText("Add friend")
        for btn in self.findChildren(QPushButton):
            if btn.objectName() == "limitlessCheckinSecondaryBtn":
                btn.setText("Not now")
        self.check_in_requested.connect(lambda: self._answer(True))
        self.dismissed.connect(lambda: self._answer(False))
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(int(timeout_s * 1000))
        self._timer.timeout.connect(lambda: (self.hide(), self._answer(False)))
        self._open = False

    def ask(self, name, overlay=None):
        self._open = True
        self.body_label.setText(
            f"Send a friend request to <b>{html.escape(name)}</b> in Pokémon TCG Live?<br>"
            f"<span style='color:rgba(233,240,250,0.6);'>It takes a few seconds; your mouse and "
            f"keyboard pause while it clicks. Esc stops it.</span>")
        self.adjustSize()
        self._overlay = overlay
        self._place(overlay)
        self.show()
        self.raise_()
        self._restack(overlay)
        self._timer.start()

    def _place(self, overlay):
        try:
            if overlay is not None and overlay.isVisible():
                geo = overlay.frameGeometry()
                anchor = (geo.right() + 1, geo.top() - 6)
                if hasattr(overlay, "_stack_anchor"):
                    anchor = overlay._stack_anchor(anchor, self)   # above the cards below it
                self.move(max(0, int(anchor[0] - self.width())), max(0, int(anchor[1] - self.height())))
                return
        except Exception:
            pass
        self.position_near_overlay(overlay)

    def _restack(self, overlay):
        """Move the HUD chat above (or back down after) this popup."""
        try:
            if overlay is not None and hasattr(overlay, "_position_chat_window"):
                overlay._position_chat_window()
        except Exception:
            pass

    def _answer(self, yes):
        if not self._open:
            return
        self._open = False
        self._timer.stop()
        self.hide()
        self._restack(getattr(self, "_overlay", None))
        self.answered.emit(bool(yes))


class ReportResultPrompt(FriendRequestPrompt):
    """'Report game 1 as a win?' after a tournament game. chosen(str):
    "win", "loss", or "" (not now: ×, or no answer within the timeout).
    The main button is the result the battle log gave; the second button is
    the other result, for when that was wrong."""

    chosen = Signal(str)

    def __init__(self, timeout_s=180):
        super().__init__(timeout_s=timeout_s)
        self.findChild(QLabel, "limitlessCheckinTitle").setText("Report your game on Limitless")
        self._result = "win"
        self.other_btn = None
        for btn in self.findChildren(QPushButton):
            if btn.objectName() == "limitlessCheckinSecondaryBtn":
                self.other_btn = btn
                btn.clicked.disconnect()
                btn.clicked.connect(lambda: self._pick("loss" if self._result == "win" else "win"))
        self.check_in_requested.disconnect()
        self.check_in_requested.connect(lambda: self._pick(self._result))
        self.answered.connect(lambda yes: None if yes else self.chosen.emit(""))

    def ask_result(self, result, game, opponent, overlay=None):
        self._result = "win" if result == "win" else "loss"
        other = "loss" if self._result == "win" else "win"
        self.action_btn.setText(f"Report {self._result}")
        if self.other_btn is not None:
            self.other_btn.setText(f"It was a {other}")
        verb = "won" if self._result == "win" else "lost"
        vs = f" against <b>{html.escape(opponent)}</b>" if opponent else ""
        self._open = True
        self.body_label.setText(
            f"You {verb} game {html.escape(str(game or 1))}{vs}.<br>"
            f"<span style='color:rgba(233,240,250,0.6);'>Report it on your Limitless match page?</span>")
        self.adjustSize()
        self._overlay = overlay
        self._place(overlay)
        self.show()
        self.raise_()
        self._restack(overlay)
        self._timer.start()

    def _pick(self, result):
        if not self._open:
            return
        self._open = False
        self._timer.stop()
        self.hide()
        self._restack(getattr(self, "_overlay", None))
        self.chosen.emit(result)


class WindowResizeHandle(QFrame):
    """Simple bottom-right resize handle that works reliably with frameless windows."""

    resize_started = Signal(object)
    resize_delta = Signal(object)
    resize_finished = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._dragging = False
        self.setObjectName("windowSizeHandle")
        self.setFixedSize(18, 18)
        self.setCursor(Qt.CursorShape.SizeFDiagCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self.resize_started.emit(event.globalPosition().toPoint())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging:
            self.resize_delta.emit(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self.resize_finished.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(QColor(174, 196, 220, 190), 1.5)
        painter.setPen(pen)
        w = self.width()
        h = self.height()
        for offset in (5, 9, 13):
            painter.drawLine(w - offset, h - 2, w - 2, h - offset)
        painter.end()


class _ResizeWatcher(QObject):
    """Calls callback whenever the watched widget is resized."""

    def __init__(self, callback, parent=None):
        super().__init__(parent)
        self._callback = callback

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize:
            self._callback()
        return False


class ReplayWebPage(QWebEnginePage if WEBENGINE_AVAILABLE else QObject):
    """WebEngine page that can auto-answer the replay site's file picker."""

    upload_requested = Signal(str)

    def __init__(self, profile=None, parent=None):
        if WEBENGINE_AVAILABLE:
            super().__init__(profile, parent)
        else:
            super().__init__(parent)
        self.pending_upload_path = None

    def queue_upload(self, file_path):
        self.pending_upload_path = file_path

    if WEBENGINE_AVAILABLE:
        def chooseFiles(self, mode, old_files, accepted_mime_types):
            if self.pending_upload_path and os.path.exists(self.pending_upload_path):
                chosen = self.pending_upload_path
                self.pending_upload_path = None
                self.upload_requested.emit(chosen)
                return [chosen]
            self.upload_requested.emit("")
            return super().chooseFiles(mode, old_files, accepted_mime_types)


class LimitlessDashboardManager(QObject):
    """Persistent Limitless dashboard/profile manager with background check-in polling."""

    auth_state_changed = Signal(bool)
    status_changed = Signal(str)
    checkin_state_changed = Signal(dict)
    chat_state_changed = Signal(dict)
    friend_ask = Signal(str, object)   # worker thread -> popup on the UI thread
    friend_shade = Signal(object)      # worker thread -> dim + progress card

    def __init__(self, app):
        super().__init__(app)
        self.friend_ask.connect(self._show_friend_prompt)
        self.friend_shade.connect(self._on_friend_shade)
        self._friend_prompt = None
        self._friend_shade = None
        self.app = app
        self.profile = None
        self.background_view = None
        self.background_page = None
        self.background_enabled = True
        self.auto_checkin_enabled = True
        self.auto_friend_request = False  # True: no "Add as friend?" popup
        self.auto_report = True           # report each tournament game's result without asking
        self.auto_end_screenshot = True   # save the end screen of each tournament game (end_screens.py)
        self.authenticated = False
        self.in_tournament = False
        self.last_status = "Limitless dashboard idle."
        self.last_checkin = None
        self.last_chat_state = {}
        self.pending_visible_checkin = False
        self.visible_view = None
        self.visible_status_label = None
        self.chat_view = None
        self.chat_page = None
        self.chat_target_url = ""
        self.overlay_ref = None
        self.alert = LimitlessCheckInAlert()
        self.match_toast = MatchReadyToast()
        self._toast_match = None     # (url, title) the toast is showing
        self._enrolled_seen = 0.0    # last scan with a match or check-in
        try:  # a restart between rounds keeps the fast poll (last match notice)
            self._enrolled_seen = os.path.getmtime(os.path.join(BASE_DIR, ".last_match_notice"))
        except OSError:
            pass
        self._background_loaded_at = 0.0
        self.alert.check_in_requested.connect(self.handle_checkin_requested)
        self.alert.dismissed.connect(self._handle_alert_dismissed)

        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(LIMITLESS_CHECK_INTERVAL_MS)
        self.poll_timer.timeout.connect(self.poll_for_checkin)

        # While enrolled in a tournament, poll the dashboard every 10s so a
        # new round's match URL (and its check-in button) is picked up immediately —
        # match check-in windows are short and missing one = auto-loss.
        self.tournament_poll_timer = QTimer(self)
        self.tournament_poll_timer.setInterval(10000)
        self.tournament_poll_timer.timeout.connect(self._tournament_poll)

        self.delayed_poll_timer = QTimer(self)
        self.delayed_poll_timer.setSingleShot(True)
        self.delayed_poll_timer.timeout.connect(self.poll_for_checkin)

        self.chat_poll_timer = QTimer(self)
        self.chat_poll_timer.setInterval(LIMITLESS_CHAT_POLL_INTERVAL_MS)
        self.chat_poll_timer.timeout.connect(self.poll_for_chat)

        # A finished tournament game (AIParseBattleLog writes the request):
        # ask, then report the result on the match page.
        self._report_prompt = None
        self._report_pending = None
        self.report_timer = QTimer(self)
        self.report_timer.setInterval(1500)
        self.report_timer.timeout.connect(self._check_report_request)
        self.report_timer.start()

        self._load_state()
        # Every status change goes to Logs/limitless.log (once per change).
        self._logged_status = ""
        self.status_changed.connect(self._log_status)
        if WEBENGINE_AVAILABLE:
            self._ensure_profile()

    def _log_status(self, message):
        if message and message != self._logged_status:
            self._logged_status = message
            _limitless_log(message)

    def _tournament_poll(self):
        """Fast poll while in a tournament: reload the dashboard so fresh
        round pairings appear, then scan for the active match + check-in."""
        self.poll_for_checkin()
        # Reload the background dashboard so new-round pairings show up
        # (the React page may otherwise sit stale).
        try:
            if self.background_page is not None:
                self.background_page.load(QUrl(LIMITLESS_DASHBOARD_URL))
        except Exception:
            pass


    def _load_state(self):
        try:
            if os.path.exists(LIMITLESS_DASHBOARD_STATE_FILE):
                with open(LIMITLESS_DASHBOARD_STATE_FILE, "r", encoding="utf-8") as handle:
                    state = json.load(handle)
                legacy_enabled = bool(state.get("background_enabled", True))
                self.auto_checkin_enabled = bool(state.get("auto_checkin_enabled", legacy_enabled))
                self.auto_friend_request = bool(state.get("auto_friend_request", False))
                self.auto_report = bool(state.get("auto_report", True))
                self.auto_end_screenshot = bool(state.get("auto_end_screenshot", True))
        except Exception:
            self.auto_checkin_enabled = True
        self.background_enabled = True

    def _save_state(self):
        try:
            with open(LIMITLESS_DASHBOARD_STATE_FILE, "w", encoding="utf-8") as handle:
                json.dump(
                    {
                        "background_enabled": True,
                        "auto_checkin_enabled": self.auto_checkin_enabled,
                        "auto_friend_request": bool(getattr(self, "auto_friend_request", False)),
                        "auto_report": bool(getattr(self, "auto_report", True)),
                        "auto_end_screenshot": bool(getattr(self, "auto_end_screenshot", True)),
                    },
                    handle,
                )
        except Exception:
            pass

    # Keep the fast poll this long after the last match or check-in: between
    # rounds the dashboard can show neither, and the next pairing has to be
    # seen within seconds (a missed match check-in is a loss).
    TOURNAMENT_GRACE_S = 75 * 60

    def _set_enrolled(self, enrolled):
        """Fast-poll the dashboard while a tournament is on (a match or
        check-in now, or one in the last TOURNAMENT_GRACE_S)."""
        try:
            now = time.time()
            if enrolled:
                self._enrolled_seen = now
            if enrolled or now - self._enrolled_seen < self.TOURNAMENT_GRACE_S:
                if not self.tournament_poll_timer.isActive():
                    self.tournament_poll_timer.start()
            else:
                self.tournament_poll_timer.stop()
        except Exception:
            pass

    # ── the next-round notice ──
    def _notify_match(self, url, title, sub, checked_in=False):
        """One notice per round (updated, not repeated, when the check-in
        lands) and one ding, whether or not the Limitless page is open."""
        try:
            if checked_in:
                _play_limitless_notification_sound()
                self.match_toast.notify(title, sub, done=True)
                self._toast_match = (url, "checked")
                return
            if self._toast_match and self._toast_match[0] == url:
                return
            # Remembered across restarts: reopening the HUD mid-match reads
            # the same match page again and must not announce it twice.
            notice_file = os.path.join(BASE_DIR, ".last_match_notice")
            try:
                with open(notice_file, "r", encoding="utf-8") as handle:
                    if handle.read().strip() == url:
                        self._toast_match = (url, "up")
                        return
            except OSError:
                pass
            try:
                with open(notice_file, "w", encoding="utf-8") as handle:
                    handle.write(url or "")
            except OSError:
                pass
            self._toast_match = (url, "up")
            _play_limitless_notification_sound()
            self.match_toast.notify(title, sub)
        except Exception as exc:
            _limitless_log(f"Match notice failed: {exc}")

    def _update_tournament_flag(self, in_tournament, opponent=None, screen_name=None):
        """Persist the current tournament-MATCH state for AIParseBattleLog.

        The flag is only written when an active match with a known opponent
        is open (from the match chat page). The parser tags a battle as a
        tournament game only if the battle-log opponent matches, and ignores
        flags older than a few hours. (v2.4: the dashboard-wide "inTournament"
        heuristic matched almost any page and left a stale flag - BUG-017.)
        """
        opponent = (opponent or "").strip()
        self.in_tournament = bool(in_tournament and opponent)
        try:
            if self.in_tournament:
                # The battle log names them by their PTCGL screen name, which
                # is often not their Limitless name (rounds 7 and 8 on
                # 2026-11-22 went untagged for that).
                payload = {"in_tournament": True, "opponent": opponent,
                           "screen_name": (screen_name or "").strip(),
                           "updated_at": datetime.now().isoformat(timespec="seconds")}
                with open(LIMITLESS_TOURNAMENT_FLAG_FILE, "w", encoding="utf-8") as handle:
                    json.dump(payload, handle)
            elif os.path.exists(LIMITLESS_TOURNAMENT_FLAG_FILE):
                os.remove(LIMITLESS_TOURNAMENT_FLAG_FILE)
        except Exception:
            pass

    def _ensure_profile(self):
        if self.profile is not None:
            return
        os.makedirs(LIMITLESS_PROFILE_DIR, exist_ok=True)
        self.profile = QWebEngineProfile("limitless-dashboard", self)
        self.profile.setPersistentStoragePath(LIMITLESS_PROFILE_DIR)
        self.profile.setCachePath(os.path.join(LIMITLESS_PROFILE_DIR, "cache"))
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        self.profile.setHttpUserAgent("TCGLiveMonitor/2.3 Limitless Dashboard")
        adblock.install(self.profile)
        try:
            self.profile.downloadRequested.connect(self._on_download)
            self.profile.setNotificationPresenter(self._show_site_notification)
        except Exception:
            pass

        page = QWebEnginePage(self.profile, self)
        try:
            page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
            page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        except Exception:
            pass
        page.urlChanged.connect(self._on_background_url_changed)
        page.loadFinished.connect(self._on_background_load_finished)
        self.background_page = page
        self.background_view = QWebEngineView()
        self.background_view.setPage(page)
        self.background_view.hide()

        chat_page = QWebEnginePage(self.profile, self)
        try:
            chat_page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
            chat_page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        except Exception:
            pass
        chat_page.loadFinished.connect(self._on_chat_page_load_finished)
        self.chat_page = chat_page
        self.chat_view = QWebEngineView()
        self.chat_view.setPage(chat_page)
        self.chat_view.hide()

        if self.background_enabled:
            self.ensure_background_loaded()

    def set_overlay(self, overlay):
        self.overlay_ref = weakref.ref(overlay) if overlay else None

    def get_overlay(self):
        return self.overlay_ref() if self.overlay_ref else None

    def register_view(self, view, status_label=None):
        if not WEBENGINE_AVAILABLE:
            return
        self._ensure_profile()
        page = LimitlessPage(self.profile, view, self._new_popup_page)
        page.urlChanged.connect(lambda url: self._update_view_status(url.toString()))
        page.urlChanged.connect(lambda url: self._on_visible_url_changed(url.toString(), view))
        page.loadFinished.connect(lambda ok: self._on_visible_load_finished(ok, view))
        view.setPage(page)
        self.visible_view = view
        self.visible_status_label = status_label
        self._update_view_status(page.url().toString())

    # ── new tabs, downloads and notifications from the Limitless tab ──
    def _new_popup_page(self):
        page = LimitlessPopupPage(self.profile, self, self._popup_decided)
        return page

    def _popup_decided(self, page, show):
        if not show:
            QTimer.singleShot(0, page.deleteLater)
            return
        owner = getattr(self.get_overlay(), "stats_window", None)
        if owner is None and self.visible_view is not None:
            owner = self.visible_view.window()
        window = LimitlessPopupWindow(owner, page)
        # Shown once the click that opened it is done: shown from inside the
        # page's navigation, the dashboard took the focus back and the new
        # window ended up behind it (25 Nov 2026).
        self._popups = [w for w in getattr(self, "_popups", []) if w.isVisible()] + [window]
        QTimer.singleShot(0, window.open_panel)
        for delay in (60, 300):
            QTimer.singleShot(delay, lambda w=window: _bring_to_front(w))
        _limitless_log(f"Opened {page.requestedUrl().toString() or 'a Limitless page'} in a window.")

    def _on_download(self, item):
        """A download from a Limitless page: save it to Downloads."""
        try:
            folder = os.path.join(os.path.expanduser("~"), "Downloads")
            item.setDownloadDirectory(folder)
            item.accept()
            name = item.downloadFileName()

            def finished():
                if item.isFinished() and item.state() == item.DownloadState.DownloadCompleted:
                    _limitless_log(f"Saved {name} to Downloads.")
                    self.match_toast.notify("Saved to Downloads", name, done=False)
            item.isFinishedChanged.connect(finished)
        except Exception as exc:
            _limitless_log(f"Download failed: {exc}")

    def _show_site_notification(self, notification):
        """Limitless's own browser notifications, as the in-game notice."""
        try:
            title = notification.title() or "Limitless"
            self.match_toast.notify(title[:60], (notification.message() or "")[:80])
            notification.show()
        except Exception:
            pass

    # ── report the game result on Limitless ──
    REPORT_MAX_AGE_S = 600

    def _check_report_request(self):
        try:
            if not os.path.exists(LIMITLESS_REPORT_REQUEST_FILE):
                return
            with open(LIMITLESS_REPORT_REQUEST_FILE, "r", encoding="utf-8") as handle:
                request = json.load(handle)
            os.remove(LIMITLESS_REPORT_REQUEST_FILE)
        except Exception:
            return
        try:
            age = time.time() - float(request.get("at") or 0)
        except (TypeError, ValueError):
            age = 1e9
        result = str(request.get("result") or "").lower()
        if age > self.REPORT_MAX_AGE_S or result not in ("win", "loss"):
            return
        state = self.last_chat_state or {}
        if not self.chat_target_url or "/match/" not in self.chat_target_url:
            _limitless_log("Tournament game saved, but no open Limitless match to report it on.")
            return
        if any(re.search(r"the match has (?:finished|ended)|match is over", m.get("text") or "", re.I)
               for m in state.get("messages") or []):
            # A loser's report settles it: nothing left to report.
            _limitless_log("Tournament game saved; the match already finished on Limitless.")
            return
        if self._next_report_game(state) is None:
            _limitless_log("Tournament game saved; you already reported every game of this match.")
            return
        self._ask_report(result, state)

    @classmethod
    def _report_sides(cls, messages, opponent):
        """{game: {"me": bool, "opp": bool}} from the chat's report lines;
        a removal undoes that side's report."""
        sides = {}
        for m in messages or []:
            text = (m.get("text") or "").strip()
            hit = re.search(r"has (reported|removed) game (\d+)", text, re.I)
            if not hit:
                continue
            side = "me" if cls._is_own_message(text, opponent) else "opp"
            sides.setdefault(int(hit.group(2)), {})[side] = hit.group(1).lower() == "reported"
        return sides

    def _next_report_game(self, state):
        """The first game you haven't reported (None: a finished match where
        you reported them all)."""
        sides = self._report_sides(state.get("messages"), state.get("opponent"))
        for game in sorted(sides):
            if not sides[game].get("me"):
                return game
        if state.get("match_done") and sides:
            return None
        return (max(sides) + 1) if any(v.get("me") for v in sides.values()) else 1

    def _ask_report(self, result, state):
        url = self.chat_target_url
        opponent = state.get("opponent") or ""
        game = self._next_report_game(state) or 1
        if getattr(self, "auto_report", True):
            # Auto Report: no question; the notice says what was reported.
            _limitless_log(f"Auto Report: game {game} as a {result} vs {opponent or '?'}.")
            self._report_pending = {"url": url, "game": game, "opponent": opponent}
            self._report_chosen(result)
            return
        try:
            if self._report_prompt is None:
                self._report_prompt = ReportResultPrompt()
                self._report_prompt.chosen.connect(self._report_chosen)
            self._report_pending = {"url": url, "game": game, "opponent": opponent}
            _play_limitless_notification_sound()
            self._report_prompt.ask_result(result, game, opponent, self.get_overlay())
            _limitless_log(f"Asked to report game {game} as a {result} vs {opponent or '?'}.")
        except Exception as exc:
            _limitless_log(f"Report prompt failed: {exc}")

    @staticmethod
    def _is_own_message(text, opponent=""):
        """A chat line about you, not your opponent. Limitless names you by
        your Limitless name, which the app doesn't keep (the saved username
        is the game's), so: any line that doesn't start with theirs."""
        opponent = (opponent or "").strip().lower()
        return not opponent or not text.strip().lower().startswith(opponent)

    def _report_chosen(self, result):
        pending, self._report_pending = self._report_pending, None
        if not result or not pending:
            _limitless_log("Report: not now.")
            return
        if self.chat_page is None or self.chat_page.url().toString() != pending["url"]:
            self._report_failed(pending, "the match page isn't open")
            return
        want_win = "true" if result == "win" else "false"
        click_js = """
            (() => {
                const visible = (el) => !!el && el.getClientRects().length > 0;
                const games = Array.from(document.querySelectorAll('.reporting .game'));
                const open = games.find(g => g.getAttribute('data-game') === '""" + str(int(pending["game"])) + """')
                    || games[""" + str(int(pending["game"]) - 1) + """];
                if (!open) return JSON.stringify({ok: false, why: 'game """ + str(int(pending["game"])) + """ is not on the page'});
                const btn = open.querySelector(""" + want_win + """ ? '.report.win' : '.report.loss');
                if (!btn) return JSON.stringify({ok: false, why: 'no report button'});
                btn.click();
                return JSON.stringify({ok: true, game: open.getAttribute('data-game') || ''});
            })();
        """
        pending["result"] = result
        _limitless_log(f"Reporting game {pending['game']} as a {result}.")
        self.chat_page.runJavaScript(click_js, lambda out, p=pending: self._report_clicked(p, out))

    def _report_clicked(self, pending, out):
        try:
            out = json.loads(out) if isinstance(out, str) else (out or {})
        except Exception:
            out = {}
        if not out.get("ok"):
            if not pending.get("retried") and self.chat_page is not None:
                # The match page wasn't ready (25 Nov: just back from a
                # reboot, "game 1 is not on the page"): reload, try once more.
                pending["retried"] = True
                _limitless_log(f"Report: {out.get('why') or 'no click'}; reloading the match page to try again.")
                try:
                    self.chat_page.triggerAction(QWebEnginePage.WebAction.Reload)
                except Exception:
                    pass

                def again(pending=pending):
                    self._report_pending = pending
                    self._report_chosen(pending.get("result"))
                QTimer.singleShot(REPORT_RETRY_MS, again)
                return
            self._report_failed(pending, out.get("why") or "the page didn't take the click")
            return
        if out.get("game"):
            pending["game"] = out["game"]
        # Limitless may ask to confirm: press its confirm button if one shows.
        confirm_js = """
            (() => {
                const visible = (el) => !!el && el.getClientRects().length > 0;
                const btn = Array.from(document.querySelectorAll('.modal button, .modal .button, [role="dialog"] button'))
                    .find(b => visible(b) && /^(confirm|yes|submit|ok|report)$/i.test((b.innerText || '').trim()));
                if (btn) { btn.click(); return true; }
                return false;
            })();
        """
        QTimer.singleShot(1200, lambda: self.chat_page.runJavaScript(confirm_js))
        pending["deadline"] = time.time() + 12
        QTimer.singleShot(2500, lambda: self._verify_report(pending))

    def _verify_report(self, pending):
        word = "win" if pending.get("result") == "win" else "loss"
        pattern = re.compile(rf"has reported game {re.escape(str(pending['game']))} as an? {word}", re.I)
        texts = [m.get("text", "") for m in (self.last_chat_state or {}).get("messages") or []]
        if any(pattern.search(t) and self._is_own_message(t, pending.get("opponent")) for t in texts):
            _limitless_log(f"Reported game {pending['game']} as a {word} on Limitless.")
            self.match_toast.notify(f"Reported game {pending['game']} as a {word}",
                                    f"vs {pending['opponent']}" if pending.get("opponent") else "Limitless",
                                    done=True, flash=False)   # just news: no pulsing
            return
        if time.time() < pending.get("deadline", 0):
            try:
                self.poll_for_chat()
            except Exception:
                pass
            QTimer.singleShot(1500, lambda: self._verify_report(pending))
            return
        self._report_failed(pending, "Limitless didn't show the report")

    def _report_failed(self, pending, why):
        _limitless_log(f"Report failed: {why}.")
        self.match_toast.notify("Couldn't report on Limitless", f"Report it on the match page ({why})")

    def _update_view_status(self, url_text):
        if self.visible_status_label is None:
            return
        if not url_text:
            self.visible_status_label.setText(self.last_status)
        elif "/login" in url_text:
            self.visible_status_label.setText("Login required. Sign in here and your session will be remembered.")
        else:
            self.visible_status_label.setText(self.last_status)

    def enable_background_mode(self):
        self.background_enabled = True
        self.ensure_background_loaded()

    def ensure_background_loaded(self):
        if not WEBENGINE_AVAILABLE:
            return
        self._ensure_profile()
        current = self.background_page.url().toString()
        if not current or "/login" in current or "play.limitlesstcg.com" not in current:
            self.background_page.load(QUrl(LIMITLESS_DASHBOARD_URL))

    def ensure_visible_dashboard_loaded(self, force_login=False):
        if not WEBENGINE_AVAILABLE or self.visible_view is None:
            return
        page = self.visible_view.page()
        target = LIMITLESS_LOGIN_URL if force_login else LIMITLESS_DASHBOARD_URL
        if page.url().toString() != target:
            page.load(QUrl(target))

    def _on_background_url_changed(self, url):
        url_text = url.toString()
        if "/login" in url_text:
            self.authenticated = False
            self.auth_state_changed.emit(False)
            self.last_status = "Limitless dashboard is waiting for login."
            self.status_changed.emit(self.last_status)
        elif url_text:
            self.last_status = "Limitless dashboard is loading in the background."
            self.status_changed.emit(self.last_status)
        self._update_view_status(url_text)

    def _on_background_load_finished(self, ok):
        self._background_loaded_at = time.time()
        current_url = self.background_page.url().toString() if self.background_page else ""
        if not ok and not current_url:
            self.last_status = "Limitless dashboard failed to load."
            self.status_changed.emit(self.last_status)
            self._update_view_status("")
            return
        self.delayed_poll_timer.start(LIMITLESS_CHECK_DELAY_MS)
        if self.background_enabled and not self.poll_timer.isActive():
            self.poll_timer.start()
        self._update_view_status(self.background_page.url().toString())

    def _on_visible_load_finished(self, ok, view):
        if not ok:
            return
        try:
            current_url = view.page().url().toString()
            if current_url and "play.limitlesstcg.com" in current_url and self.background_page is not None:
                QTimer.singleShot(400, lambda: self.background_page.load(QUrl(LIMITLESS_DASHBOARD_URL)))
        except Exception:
            pass
        try:
            view.page().runJavaScript(
                self._chat_extract_js(),
                lambda result, source="visible": self._handle_chat_probe_result(result, source),
            )
        except Exception:
            pass
        if self.pending_visible_checkin and view is self.visible_view:
            QTimer.singleShot(1200, self.perform_checkin_click)

    def _on_visible_url_changed(self, url_text, view):
        try:
            if view is self.visible_view and url_text and "play.limitlesstcg.com" in url_text:
                QTimer.singleShot(800, lambda: view.page().runJavaScript(
                    self._chat_extract_js(),
                    lambda result, source="visible": self._handle_chat_probe_result(result, source),
                ))
        except Exception:
            pass

    def _checkin_scan_js(self):
        return """
            (() => {
                /*CHECKIN_ACTION*/
                const visible = (el) => {
                    if (!el) return false;
                    const style = window.getComputedStyle(el);
                    const rect = el.getBoundingClientRect();
                    return style && style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0;
                };
                const clickables = Array.from(document.querySelectorAll('button, a, input[type="button"], input[type="submit"], div[role="button"], [role="button"], span[role="button"]'));
                const authText = clickables.map(el => ((el.innerText || el.value || el.getAttribute('aria-label') || '') + '').trim()).join(' ');
                const loginForm = !!document.querySelector('input[type="password"]');
                // Match tournament check-in, match check-in, and late check-in.
                const checkinRe = /(?:match\\s+)?check[\\s-]?in|checkin|late\\s+check[\\s-]?in/i;
                const candidates = [];
                clickables.forEach((el, index) => {
                    const text = ((el.innerText || el.value || el.getAttribute('aria-label') || '') + '').replace(/\\s+/g, ' ').trim();
                    const href = el.href || el.getAttribute('href') || '';
                    if (!visible(el)) return;
                    if (!isCheckinAction(text, href)) return;
                    el.setAttribute('data-tcglive-checkin-id', String(index));
                    let context = '';
                    const container = el.closest('article, section, .card, .event, .tournament, [class*="event"], [class*="tournament"], li, tr, .dashboard-card, main');
                    if (container && container.innerText) {
                        context = container.innerText.replace(/\\s+/g, ' ').trim();
                    } else if (document.title) {
                        context = document.title;
                    }
                    if (context.length > 220) context = context.slice(0, 220) + '...';
                    candidates.push({
                        id: String(index),
                        text,
                        href,
                        context,
                        url: window.location.href
                    });
                });

                // Detect whether the player is enrolled in / checked into a
                // Limitless tournament. We look for tournament cards on the
                // dashboard that mention check-in, "enrolled", "registered",
                // "round", or a tournament/event heading.
                const bodyText = (document.body ? document.body.innerText : '').replace(/\\s+/g, ' ').trim();
                const tournamentHints = /check[\\s-]?in|enrolled|registered|tournament|round \\d+|\\brounds?\\b|\\bstandings\\b|\\bdecklist\\b|\\bmatch\\b/i;
                const inTournament = tournamentHints.test(bodyText) && !/\\/login(?:[?#]|$)/i.test(window.location.pathname + window.location.search);

                // Detect the active match link on the dashboard so the app can
                // navigate to the match page (where match check-in happens).
                // The dashboard only links to YOUR matches, so any /match/
                // link is ours. Prefer the one marked "Active Match" or the
                // current round ("R# vs ..."), else take the first.
                const cleanText = (t) => (t || '').replace(/\\s+/g, ' ').trim();
                let activeMatchUrl = '';
                const matchLinks = Array.from(document.querySelectorAll('a[href*="/match/"]'));
                const activeLink = matchLinks.find(el => /active match/i.test(cleanText(el.innerText || '')))
                    || matchLinks.find(el => /^R\\d+\\s+vs/i.test(cleanText(el.innerText || '')))
                    || matchLinks[0];
                let activeMatchText = '';
                if (activeLink && activeLink.href) {
                    activeMatchUrl = activeLink.href;
                    // Raw (line-broken) text: "R1 vs Name" - the opponent's
                    // name when the match page header doesn't give it.
                    activeMatchText = (activeLink.innerText || '').slice(0, 200);
                }

                return JSON.stringify({
                    url: window.location.href,
                    title: document.title || '',
                    loggedIn: !/\\/login(?:[?#]|$)/i.test(window.location.pathname + window.location.search) && !loginForm && !/\\blog\\s*in\\b|\\bsign\\s*in\\b/i.test(authText),
                    inTournament,
                    activeMatchUrl,
                    activeMatchText,
                    candidates
                });
            })();
        """.replace("/*CHECKIN_ACTION*/", CHECKIN_ACTION_JS)

    def poll_for_checkin(self):
        if not WEBENGINE_AVAILABLE or self.background_page is None:
            return
        url_text = self.background_page.url().toString()
        if not url_text:
            self.ensure_background_loaded()
            return
        if (self._background_loaded_at and time.time() - self._background_loaded_at > 180
                and not self.tournament_poll_timer.isActive()):
            # The hidden dashboard isn't on screen to refresh itself: reload
            # it now and then so a new pairing or check-in shows up even when
            # the Limitless tab was never opened.
            self.background_page.load(QUrl(LIMITLESS_DASHBOARD_URL))
            return
        self.background_page.runJavaScript(self._checkin_scan_js(), self._handle_checkin_scan_result)

    def _handle_checkin_scan_result(self, result):
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except Exception:
                result = None
        if not isinstance(result, dict):
            return
        self.authenticated = bool(result.get("loggedIn"))
        self.auth_state_changed.emit(self.authenticated)
        self._confirm_auto_checkin(result)
        # Poll faster only while a match or check-in is actually live.
        self._set_enrolled(bool(result.get("activeMatchUrl")) or bool(result.get("candidates")))

        # If the dashboard shows an active match, navigate the hidden chat
        # page to it so match check-in (and chat capture) can happen there.
        active_match_url = result.get("activeMatchUrl") or ""
        if active_match_url and not _is_limitless_url(active_match_url):
            active_match_url = ""
        if active_match_url:
            try:
                from ptcgl_friend import opponent_from_match_link
                name = opponent_from_match_link(result.get("activeMatchText") or "")
            except Exception:
                name = ""
            if name:
                self._dashboard_opponent = (active_match_url, name)
        if active_match_url and self.chat_page is not None:
            try:
                current = self.chat_page.url().toString()
                if current != active_match_url:
                    self.chat_target_url = active_match_url
                    self.chat_page.load(QUrl(active_match_url))
            except Exception:
                pass

        # An empty dashboard (logged in, no active match, nothing to check in
        # to) means the tournament is over. Two scans in a row, so a page
        # caught mid-reload doesn't end it.
        idle = bool(result.get("loggedIn")) and not active_match_url and not result.get("candidates")
        self._idle_scans = getattr(self, "_idle_scans", 0) + 1 if idle else 0
        if self._idle_scans >= 2 and self.chat_target_url:
            self._end_tournament()

        if not self.authenticated:
            self.last_checkin = None
            self.last_status = "Limitless dashboard is waiting for login."
            self.status_changed.emit(self.last_status)
            self._update_view_status(LIMITLESS_LOGIN_URL)
            if self.alert.isVisible():
                self.alert.hide()
            self.checkin_state_changed.emit({})
            return

        candidates = result.get("candidates") or []
        if not candidates:
            self.last_checkin = None
            self.last_status = "Limitless dashboard is loaded. No active check-in is currently required."
            self.status_changed.emit(self.last_status)
            self._update_view_status(result.get("url", ""))
            if self.alert.isVisible():
                self.alert.hide()
            self.checkin_state_changed.emit({})
            return

        candidate = candidates[0]
        key = "|".join(filter(None, [candidate.get("id"), candidate.get("text"), candidate.get("href"), candidate.get("context")]))
        is_new = not self.last_checkin or self.last_checkin.get("key") != key
        self.last_checkin = {
            "key": key,
            "candidate": candidate,
        }
        self.last_status = "Tournament check-in found on the Limitless dashboard."
        self.status_changed.emit(self.last_status)
        self._update_view_status(result.get("url", ""))
        self.checkin_state_changed.emit(candidate)
        if is_new:
            _limitless_log(f"Check-in button: {(candidate.get('text') or '')[:60]!r} "
                           f"{(candidate.get('href') or '')[:120]} on {(candidate.get('url') or '')[:120]}")
            context = candidate.get("context") or candidate.get("text") or "A tournament on your Limitless dashboard is ready for check-in."
            if self.auto_checkin_enabled:
                self._attempt_auto_checkin(candidate, context)
            else:
                _play_limitless_notification_sound()
                overlay = self.get_overlay()
                self.alert.position_near_overlay(overlay)
                self.alert.show_message(context)

    def _end_tournament(self):
        """Stop following the last match: hide the chat, clear the flag."""
        self.chat_target_url = ""
        self.chat_poll_timer.stop()
        try:
            if self.chat_page is not None:
                self.chat_page.load(QUrl("about:blank"))
        except Exception:
            pass
        self._chat_seen = {}
        self._publish_chat_state({})

    def _handle_alert_dismissed(self):
        pass

    def _on_chat_page_load_finished(self, ok):
        if ok and self.chat_target_url and not self.chat_poll_timer.isActive():
            self.chat_poll_timer.start()

    def _chat_extract_js(self):
        # Inject the player's username so the overlay can tell their messages
        # apart from the opponent's (for left/right conversation alignment).
        try:
            from app_settings import load_username
            own_name = (load_username() or "").strip()
        except Exception:
            own_name = ""
        own_js = json.dumps(own_name)
        # Keep the match page's layout once per match (Logs, local only), so
        # the decklist reading can be checked against what Limitless shows.
        want_dump = "true" if self.chat_target_url and self.chat_target_url not in getattr(self, "_dumped_matches", set()) else "false"
        return r"""
            (() => {
                const WANT_DUMP = """ + want_dump + r""";
                const ownName = """ + own_js + r""";
                const clean = (text) => (text || '').replace(/\s+/g, ' ').trim();
                const visible = (el) => {
                    if (!el) return false;
                    const style = window.getComputedStyle(el);
                    const rect = el.getBoundingClientRect();
                    return style && style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0;
                };
                const drop = new Set(['chat', 'match chat', 'call judge', 'send', 'message', 'type a message']);
                const unique = (values) => {
                    const out = [];
                    const seen = new Set();
                    for (const value of values) {
                        const key = clean(value);
                        if (!key || seen.has(key)) continue;
                        seen.add(key);
                        out.push(key);
                    }
                    return out;
                };

                const containers = Array.from(document.querySelectorAll(
                    '[class*="chat"], [id*="chat"], [data-testid*="chat"], [data-cy*="chat"], section, article, div'
                ));

                let best = null;
                for (const node of containers) {
                    const text = clean(node.innerText);
                    if (!text) continue;
                    const lower = text.toLowerCase();
                    const score =
                        ((node.className || '').toString().toLowerCase().includes('chat') ? 6 : 0) +
                        ((node.id || '').toString().toLowerCase().includes('chat') ? 6 : 0) +
                        (lower.includes('call judge') ? 5 : 0) +
                        (lower.includes('match chat') ? 4 : 0) +
                        (node.querySelector('textarea, input[type="text"]') ? 2 : 0);
                    if (score < 4) continue;
                    if (!best || score > best.score || text.length > best.text.length) {
                        best = { node, score, text };
                    }
                }

                const pageText = clean(document.body ? document.body.innerText : '');
                const hasChat = !!best;
                let messages = [];
                let header = '';
                let subtitle = '';
                let opponent = '';

                // Detect a match check-in button on the match page. The match
                // page shows a "Check in" button when the round uses match
                // check-in and the player hasn't checked in yet. The button
                // is a plain styled element (no button/role semantics), so we
                // scan ALL elements and match the text loosely.
                let checkin = false;
                const checkinRe = /^\s*check[\s-]?in\s*$/i;
                const checkinEl = Array.from(document.querySelectorAll('*')).find(el => {
                    // Only leaf-ish elements so we don't match a huge container.
                    if (el.children.length > 2) return false;
                    if (!visible(el)) return false;
                    const t = clean(el.innerText || el.getAttribute('aria-label') || '');
                    return checkinRe.test(t);
                });
                if (checkinEl) {
                    checkin = true;
                    checkinEl.setAttribute('data-tcglive-match-checkin', '1');
                }

                // Detect the "Open as image" button on the match page. This
                // opens the opponent's decklist as an image — critical during
                // tournament rounds. We capture its href (if it's a link) so
                // the app can open it in a front tab automatically; if it's
                // a JS button with no href, the app clicks it instead.
                let openAsImageUrl = '';
                let openAsImagePresent = false;
                const openImageEl = Array.from(document.querySelectorAll('a, button, [role="button"]')).find(el => {
                    if (!visible(el)) return false;
                    const t = clean(el.innerText || el.getAttribute('aria-label') || '');
                    return /open as image/i.test(t);
                });
                if (openImageEl) {
                    openAsImagePresent = true;
                    openAsImageUrl = openImageEl.href || openImageEl.getAttribute('href') || '';
                    openImageEl.setAttribute('data-tcglive-open-image', '1');
                }

                if (best) {
                    // The match header sits outside the chat box (closest('div')
                    // was the chat box itself), so read it from the page.
                    const scope = document.querySelector('main') || document.body;
                    const headerNode = scope.querySelector('h1, h2, h3');
                    header = clean(headerNode ? headerNode.innerText : document.title || 'Limitless Match');

                    // Extract the opponent username from the match header
                    // ("Round 2 vs OpponentName" or "You are playing against").
                    const headerRaw = scope.innerText || '';
                    const headerText = clean(headerRaw);
                    // The name ends at its line: the collapsed text would run on
                    // into the next element ("vs Bob Game 1 ...").
                    const vsMatch = headerRaw.match(/\bvs\.?(?=\s)[ \t]*(?:\r?\n[ \t]*)?([^\n\r]{1,40})/i);
                    if (vsMatch && vsMatch[1]) {
                        opponent = clean(vsMatch[1]);
                    }
                    if (!opponent) {
                        // Current layout: "You are playing against" then the name.
                        const against = headerRaw.match(/playing against[ \t]*(?:\r?\n[ \t]*)*([^\n\r]{1,40})/i);
                        if (against && against[1]) opponent = clean(against[1]);
                    }
                    const roundMatch = headerText.match(/\bround\s+(\d+)\b/i);
                    if (roundMatch && roundMatch[1]) {
                        subtitle = 'Round ' + roundMatch[1];
                    }

                    // Limitless renders each chat message as its own element
                    // containing a timestamp like "08:31:35 PM". We extract
                    // each message element individually so messages stay
                    // separate instead of being concatenated into one blob.
                    // No \b in front: a name can run into the time ("Bob09:21 PM").
                    // ...and the text can run into "PM" ("09:36:43 PMKeller H has checked in").
                    const timeRe = /\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM)/i;
                    const timeReG = /\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM)/gi;
                    const rawMessages = [];
                    const rowLines = [];
                    // A message row is the LARGEST element holding exactly one
                    // timestamp: it climbs past a lone "08:31 PM" span to the
                    // whole row (name + time + text) but stops below the list.
                    const timeCount = (t) => (t.match(timeReG) || []).length;
                    const walk = (el, depth) => {
                        if (depth > 12) return;
                        for (const child of el.children) {
                            const raw = child.innerText || '';
                            const n = timeCount(raw);
                            if (!n) continue;
                            const hasInput = child.querySelector('textarea, input, [contenteditable="true"]');
                            if (n === 1 && !hasInput) {
                                rawMessages.push(clean(raw));
                                rowLines.push(raw.split(/\r?\n+/).map(clean).filter(Boolean));
                            } else {
                                walk(child, depth + 1);
                            }
                        }
                    };
                    // Limitless markup (Nov 2026): .messages holds
                    // .message[.self] {.sender, .text} and .update {.text}
                    // (check-ins, reports). Read it directly when present.
                    const list = best.node.querySelector('.messages');
                    const items = list ? Array.from(list.children).filter(el =>
                        el.classList.contains('message') || el.classList.contains('update')) : [];
                    if (items.length) {
                        for (const el of items) {
                            const textEl = el.querySelector('.text');
                            const text = clean(textEl ? textEl.innerText : '');
                            if (!text) continue;
                            if (el.classList.contains('update')) {
                                messages.push({ text, type: 'action', sender: '' });
                            } else {
                                const senderEl = el.querySelector('.sender');
                                messages.push({ text, type: 'chat', sender: clean(senderEl ? senderEl.innerText : ''),
                                                own: el.classList.contains('self') });
                            }
                        }
                    } else {
                        walk(best.node, 0);
                    }

                    // If the walk found zero or only ONE timestamped element
                    // (meaning the whole chat is one blob, not per-message
                    // elements), split the container text on timestamp
                    // boundaries so each message stays separate.
                    if (rawMessages.length === 0 && !items.length) {
                        rowLines.length = 0;
                        const blob = clean(best.node.innerText || '');
                        const parts = blob.split(/(?<=\s)(?=\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM))/i);
                        for (const part of parts) {
                            const cleaned = clean(part);
                            if (cleaned) rawMessages.push(cleaned);
                        }
                    }

                    // Clean each message and extract its sender so the overlay can align
                    // them like a conversation (mine right, theirs left).
                    // Two DOM shapes are handled:
                    //  1. Per-message element: "SenderName 08:35 PM text"
                    //  2. Blob fallback part: "08:35 PM text SenderNameOfNext"
                    // System/action messages have no sender.
                    const actionRe = /(?:has checked in|has reported game|the match has finished|has joined|has left|is now|won the|lost the|has been|check in|checked in)/i;
                    const knownNames = [ownName, opponent].filter(Boolean);
                    let pendingSender = '';
                    for (let i = 0; i < rawMessages.length; i++) {
                        const raw = rawMessages[i];
                        let sender = '';
                        let text = '';
                        let trailingSender = '';
                        // Shape 0: a row laid out on lines (name / time / text).
                        const lines = rowLines[i] || [];
                        const ti = lines.findIndex(l => timeRe.test(l));
                        if (lines.length >= 2 && ti >= 0) {
                            const tl = lines[ti];
                            const m = tl.match(timeRe);
                            const beforeT = clean(tl.slice(0, m.index));
                            const afterT = clean(tl.slice(m.index + m[0].length));
                            let who = clean([...lines.slice(0, ti), beforeT].join(' '));
                            let body = clean([afterT, ...lines.slice(ti + 1)].join(' '));
                            if (who.length > 30) { body = clean(who + ' ' + body); who = ''; }
                            if (!body && who) { body = who; who = ''; }
                            body = body.replace(/\s*\bsend$/i, '').trim();
                            if (body && body.length >= 1 && !drop.has(body.toLowerCase())) {
                                const type = (!who && actionRe.test(body)) ? 'action' : 'chat';
                                messages.push({ text: body, type: type, sender: who });
                            }
                            pendingSender = '';
                            continue;
                        }
                        // Shape 1: leading sender before the timestamp.
                        const lead = raw.match(/^([A-Za-z0-9_\- ]{1,30}?)\s+\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM)\s+(.+)$/i);
                        if (lead) {
                            sender = clean(lead[1]);
                            text = clean(lead[2]);
                        } else {
                            // Shape 2: timestamp first, possible trailing
                            // sender (the NEXT message's sender).
                            let t = raw.replace(timeRe, '').trim();
                            t = t.replace(/^(Send|Request a judge|Match chat)\b/i, '').trim();
                            t = t.replace(/\s*send$/i, '').trim();
                            // If the text ends with a known player name, that
                            // name is the NEXT message's sender.
                            for (const name of knownNames) {
                                if (name && t.length > name.length && t.toLowerCase().endsWith(name.toLowerCase())) {
                                    text = t.slice(0, t.length - name.length).trim();
                                    trailingSender = name;
                                    break;
                                }
                            }
                            if (!text) text = t;
                        }
                        const effSender = sender || pendingSender;
                        pendingSender = trailingSender;
                        // Drop pure UI-chrome leftovers.
                        if (!text || text.length < 2) continue;
                        if (drop.has(text.toLowerCase())) continue;
                        if (/^(send|request a judge|match chat)$/i.test(text)) continue;
                        const type = actionRe.test(text) ? 'action' : 'chat';
                        messages.push({ text: text, type: type, sender: effSender });
                    }
                    // Rows are separate elements, so a repeated "gg" is two
                    // messages; only the text-split fallback can double up.
                    if (!rowLines.length && !items.length) {
                        const seen = new Set();
                        messages = messages.filter(m => {
                            const key = (m.sender + '|' + clean(m.text)).toLowerCase();
                            if (seen.has(key)) return false;
                            seen.add(key);
                            return true;
                        });
                    }
                    messages = messages.slice(-30);
                }

                return JSON.stringify({
                    url: window.location.href,
                    title: clean(document.title || ''),
                    hasChat,
                    header,
                    subtitle,
                    opponent,
                    messages,
                    pageTextSnippet: pageText.slice(0, 400),
                    // The round is over: Limitless says the match finished,
                    // or both players reported every game in the chat. One
                    // side's report isn't the end: the other still has to.
                    matchDone: (() => {
                        if (messages.some(m => /the match has (?:finished|ended)|match is over/i.test(m.text || ''))) return true;
                        const opp = (opponent || '').trim().toLowerCase();
                        if (!opp) return false;
                        const sides = {};
                        for (const m of messages) {
                            const t = (m.text || '').trim();
                            const rep = t.match(/has reported game (\d+)/i);
                            const rem = t.match(/has removed game (\d+) report/i);
                            const hit = rep || rem;
                            if (!hit) continue;
                            const side = t.toLowerCase().startsWith(opp) ? 'opp' : 'me';
                            sides[hit[1]] = sides[hit[1]] || {};
                            sides[hit[1]][side] = !!rep;
                        }
                        const nums = Array.from(document.querySelectorAll('.reporting .game'))
                            .map(g => g.getAttribute('data-game')).filter(Boolean);
                        const want = nums.length ? nums : Object.keys(sides);
                        return want.length > 0 && want.every(n => sides[n] && sides[n].me && sides[n].opp);
                    })(),
                    // The opponent's Pokémon TCG Live name ("Screen name",
                    // click to copy) — often not their Limitless name.
                    screenName: (() => {
                        const box = document.querySelector('.opponent .ingame .content, .ingame .content');
                        if (box) return clean(box.textContent || '');
                        const label = Array.from(document.querySelectorAll('.label'))
                            .find(el => /^screen name$/i.test(clean(el.textContent || '')));
                        const content = label && label.parentElement && label.parentElement.querySelector('.content');
                        return content ? clean(content.textContent || '') : '';
                    })(),
                    opponentDeck: (() => {
                        // A decklist block as PTCGL export text, or ''. When
                        // the page shows both players' lists, the one near
                        // the opponent's name wins.
                        // Limitless's match page: <h2 id="decklist">Opponent's
                        // decklist</h2><div class="decklist"> with .cards blocks
                        // (.heading "Pokémon (23)", <a href=".../cards/SET/NUM">
                        // "3 Deino (SSP-117)" — trainers have no set in the text).
                        const head = document.getElementById('decklist');
                        let block = head && /opponent/i.test(head.textContent || '') ? head.nextElementSibling : null;
                        while (block && !(block.classList && block.classList.contains('decklist'))) block = block.nextElementSibling;
                        if (block) {
                            const out = [];
                            let cards = 0;
                            for (const group of block.querySelectorAll('.cards')) {
                                const h = clean((group.querySelector('.heading') || {}).textContent || '');
                                const sec = h.match(/^(Pok[eé]mon|Trainer|Energy)/i);
                                if (sec) out.push((/^pok/i.test(sec[1]) ? 'Pokémon' : sec[1][0].toUpperCase() + sec[1].slice(1).toLowerCase()) + ':');
                                for (const a of group.querySelectorAll('a')) {
                                    const t = clean(a.textContent || '');
                                    const m = t.match(/^(\d{1,2})\s+(.+?)(?:\s+\(([A-Z0-9]{2,5})-(\d{1,3}[a-z]?)\))?$/);
                                    if (!m) continue;
                                    const href = (a.getAttribute('href') || '').match(/\/cards\/([A-Za-z0-9]{2,5})\/(\d{1,3}[a-z]?)/);
                                    const set = m[3] || (href ? href[1].toUpperCase() : '');
                                    const num = m[4] || (href ? href[2] : '');
                                    out.push(`${m[1]} ${m[2]}${set && num ? ` ${set} ${num}` : ''}`);
                                    cards += 1;
                                }
                            }
                            if (cards >= 3) return out.join('\n');
                        }
                        const lineRe = /^(\d{1,2})\s+(.+?)\s+([A-Z][A-Z0-9]{1,4}(?:-[A-Z0-9]{1,3})?)\s+(\d{1,3}[a-z]?)$/;
                        const roots = Array.from(document.querySelectorAll(
                            '[class*="decklist"], [id*="decklist"], [class*="deck-list"], [class*="Decklist"]'));
                        const lists = [];
                        for (const root of roots) {
                            if (roots.some(o => o !== root && root.contains(o))) continue;  // innermost
                            const out = [];
                            let cards = 0;
                            for (const raw of (root.innerText || '').split(/\r?\n+/)) {
                                const l = clean(raw);
                                const sec = l.match(/^(Pok[eé]mon|Trainer|Energy)\b/i);
                                if (sec && !/^\d/.test(l)) {
                                    out.push((/^pok/i.test(sec[1]) ? 'Pokémon' : sec[1][0].toUpperCase() + sec[1].slice(1).toLowerCase()) + ':');
                                    continue;
                                }
                                const m = l.match(lineRe);
                                if (m) { out.push(`${m[1]} ${m[2]} ${m[3]} ${m[4]}`); cards += 1; }
                            }
                            if (cards >= 5) {
                                // Owner: climb until the first block that names a
                                // player; naming both there means "can't tell".
                                const opp = (opponent || '').toLowerCase();
                                const mine = (ownName || '').toLowerCase();
                                let near = root, owner = '';
                                for (let i = 0; i < 6 && near; i++, near = near.parentElement) {
                                    // Stop where the block holds another list too
                                    // (that's the page around both players).
                                    if (roots.filter(o => near.contains(o)).length > 1) break;
                                    const t = (near.innerText || '').toLowerCase();
                                    const hasOpp = opp && t.includes(opp), hasMine = mine && t.includes(mine);
                                    if (hasOpp || hasMine) { owner = hasOpp && hasMine ? 'both' : (hasOpp ? 'opp' : 'mine'); break; }
                                }
                                lists.push({ text: out.join('\n'), owner });
                            }
                        }
                        if (!lists.length) return '';
                        const byOpp = lists.find(l => l.owner === 'opp');
                        if (byOpp) return byOpp.text;
                        // A single list that isn't ours (only the opponent's is shown).
                        return lists.length === 1 && lists[0].owner !== 'mine' ? lists[0].text : '';
                    })(),
                    matchHtml: WANT_DUMP ? (() => {
                        const copy = document.body.cloneNode(true);
                        copy.querySelectorAll('script, style, svg, noscript').forEach(e => e.remove());
                        return copy.outerHTML.slice(0, 400000);
                    })() : '',
                    chatHtml: best ? best.node.outerHTML.slice(0, 40000) : '',
                    checkin,
                    openAsImageUrl,
                    openAsImagePresent
                });
            })();
        """

    def _handle_chat_probe_result(self, result, source):
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except Exception:
                result = None
        if not isinstance(result, dict):
            return

        url_text = result.get("url") or ""
        has_chat = bool(result.get("hasChat"))
        # Keep the real chat markup on disk (local only) so the message
        # parser can be checked against what Limitless actually renders.
        match_html = result.pop("matchHtml", "") or ""
        if match_html and "/match/" in url_text:
            dumped = getattr(self, "_dumped_matches", None)
            if dumped is None:
                dumped = self._dumped_matches = set()
            dumped.add(url_text)
            try:
                with open(os.path.join(BASE_DIR, "Logs", "limitless_match_dom.html"), "w", encoding="utf-8") as handle:
                    handle.write(match_html)
            except Exception:
                pass
        deck_text = (result.get("opponentDeck") or "").strip()
        deck_text = deck_section_totals(deck_text)
        if deck_text and "/match/" in url_text:
            self._offer_opponent_deck(url_text, result, text=deck_text)
        chat_html = result.pop("chatHtml", "") or ""
        if chat_html and chat_html != getattr(self, "_last_chat_html", ""):
            self._last_chat_html = chat_html
            try:
                with open(os.path.join(BASE_DIR, "Logs", "limitless_chat_dom.html"), "w", encoding="utf-8") as handle:
                    handle.write(chat_html)
            except Exception:
                pass

        # Auto-check-in: if the match page shows a "Check in" button and
        # auto-check-in is enabled, click it so the player doesn't get an
        # automatic loss for not checking in to the round.
        if self.auto_checkin_enabled and result.get("checkin"):
            self._attempt_match_checkin(url_text)

        # Auto "Open as image": during a tournament round (before the result
        # is reported), automatically open the opponent's decklist image in a
        # new tab brought to the very front. This is critical tournament info.
        open_image_url = result.get("openAsImageUrl") or ""
        open_image_present = bool(result.get("openAsImagePresent"))
        if open_image_present and self._is_tournament_round_active():
            if open_image_url:
                self._open_decklist_image_tab(open_image_url)
            else:
                # JS button with no href — click it on the page that found it.
                self._click_open_as_image()

        if source == "visible" and has_chat and url_text and "play.limitlesstcg.com" in url_text:
            if url_text != self.chat_target_url:
                self.chat_target_url = url_text
                try:
                    if self.chat_page is not None and self.chat_page.url().toString() != url_text:
                        self.chat_page.load(QUrl(url_text))
                except Exception:
                    pass
            self._publish_chat_state(result)
            return

        if source == "chat" and has_chat:
            self._publish_chat_state(result)
            return

        if source == "visible" and not has_chat and self.visible_view is not None:
            current_url = ""
            try:
                current_url = self.visible_view.page().url().toString()
            except Exception:
                current_url = ""
            if current_url == self.chat_target_url and self.chat_target_url:
                self.chat_target_url = ""
                self._publish_chat_state({})

    def poll_for_chat(self):
        if not WEBENGINE_AVAILABLE:
            return

        page = None
        try:
            if self.visible_view is not None:
                visible_page = self.visible_view.page()
                visible_url = visible_page.url().toString() if visible_page is not None else ""
                if self.chat_target_url and visible_url == self.chat_target_url:
                    page = visible_page
            if page is None and self.chat_page is not None and self.chat_target_url:
                current_url = self.chat_page.url().toString()
                if current_url != self.chat_target_url:
                    self.chat_page.load(QUrl(self.chat_target_url))
                    return
                page = self.chat_page
        except Exception:
            page = None

        if page is None:
            if self.last_chat_state:
                self._publish_chat_state({})
            return

        try:
            source = "chat" if page is self.chat_page else "visible"
            page.runJavaScript(
                self._chat_extract_js(),
                lambda result, source=source: self._handle_chat_probe_result(result, source),
            )
        except Exception:
            pass

    def _active_chat_page(self):
        """The page showing the current match (the visible view when it is on
        that match, else the hidden chat page), or None."""
        if not self.chat_target_url:
            return None
        try:
            if self.visible_view is not None:
                visible_page = self.visible_view.page()
                if visible_page is not None and visible_page.url().toString() == self.chat_target_url:
                    return visible_page
            if self.chat_page is not None and self.chat_page.url().toString() == self.chat_target_url:
                return self.chat_page
        except Exception:
            pass
        return None

    SEND_CHAT_JS = r"""
        ((message) => {
            const clean = (t) => (t || '').replace(/\s+/g, ' ').trim();
            const visible = (el) => {
                const r = el.getBoundingClientRect();
                const s = getComputedStyle(el);
                return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden';
            };
            const fields = Array.from(document.querySelectorAll(
                'textarea, input[type="text"], input:not([type]), [contenteditable="true"]'
            )).filter(el => visible(el) && !el.disabled && !el.readOnly);
            const sendNear = (el) => {
                let box = el;
                for (let i = 0; i < 6 && box; i++, box = box.parentElement) {
                    const hit = Array.from(box.querySelectorAll('button, [role="button"], input[type="submit"], a, span, div'))
                        .find(b => b !== el && b.children.length <= 2 && visible(b)
                              && /^send$/i.test(clean(b.innerText || b.value || b.getAttribute('aria-label') || '')));
                    if (hit) return hit;
                }
                return null;
            };
            let field = fields.find(f => /message|chat/i.test((f.placeholder || '') + ' ' + (f.name || '') + ' ' + (f.id || '')));
            if (!field) field = fields.find(f => sendNear(f));
            if (!field) field = fields[fields.length - 1];
            if (!field) return JSON.stringify({ ok: false, error: 'no chat box on the match page' });
            field.focus();
            if (field.isContentEditable) {
                field.innerText = message;
            } else {
                const proto = field.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
                Object.getOwnPropertyDescriptor(proto, 'value').set.call(field, message);
            }
            field.dispatchEvent(new Event('input', { bubbles: true }));
            field.dispatchEvent(new Event('change', { bubbles: true }));
            const button = sendNear(field);
            if (button && !button.disabled) {
                button.click();
                return JSON.stringify({ ok: true, how: 'button' });
            }
            if (field.form) {
                if (field.form.requestSubmit) field.form.requestSubmit(); else field.form.submit();
                return JSON.stringify({ ok: true, how: 'form' });
            }
            const key = { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true };
            field.dispatchEvent(new KeyboardEvent('keydown', key));
            field.dispatchEvent(new KeyboardEvent('keypress', key));
            field.dispatchEvent(new KeyboardEvent('keyup', key));
            return JSON.stringify({ ok: true, how: 'enter' });
        })(%s)
    """

    def send_chat(self, text, callback=None):
        """Type `text` into the open match's chat on Limitless and send it.
        callback(ok, message) runs on the GUI thread."""
        text = (text or "").strip()
        done = callback or (lambda ok, message: None)
        if not text:
            done(False, "Nothing to send.")
            return
        page = self._active_chat_page()
        if page is None:
            done(False, "No Limitless match chat is open.")
            return

        def finished(result):
            try:
                data = json.loads(result) if isinstance(result, str) else (result or {})
            except Exception:
                data = {}
            ok = bool(data.get("ok"))
            _limitless_log(f"Send chat ({data.get('how') or data.get('error') or 'no reply'}): {text}")
            if ok:
                # Pick the sent line up from the page quickly.
                for delay in (700, 1800, 4000):
                    QTimer.singleShot(delay, self.poll_for_chat)
            done(ok, "" if ok else f"Couldn't send: {data.get('error') or 'the page did not answer'}.")

        try:
            page.runJavaScript(self.SEND_CHAT_JS % json.dumps(text), finished)
        except Exception as exc:
            done(False, f"Couldn't send: {exc}")

    def _publish_chat_state(self, payload):
        state = dict(payload) if isinstance(payload, dict) else {}
        # The match page header doesn't always say "vs Name": fall back to the
        # dashboard's link to this same match ("R1 vs Name").
        if state and not str(state.get("opponent") or "").strip():
            known = getattr(self, "_dashboard_opponent", None)
            if known and known[0] == (state.get("url") or self.chat_target_url):
                state["opponent"] = known[1]
        # Each message is either a plain string (legacy) or a dict with
        # {text, type}. Normalize to dicts and attach a received timestamp so
        # the overlay can fade messages out over time.
        now_iso = datetime.now().isoformat(timespec="seconds")
        # First-seen time per message: re-stamping every message on each
        # change made old ones light up again whenever a new one arrived.
        seen = getattr(self, "_chat_seen", None)
        if seen is None or not state.get("messages"):
            seen = self._chat_seen = {}
        normalized_messages = []
        for msg in (state.get("messages") or []):
            if isinstance(msg, dict):
                text = str(msg.get("text") or "").strip()
                mtype = str(msg.get("type") or "chat")
                sender = str(msg.get("sender") or "").strip()
            else:
                text = str(msg).strip()
                mtype = "chat"
                sender = ""
            if not text:
                continue
            ts = seen.setdefault(f"{sender}|{text}", now_iso)
            normalized_messages.append({"text": text, "type": mtype, "sender": sender, "ts": ts,
                                        "own": bool(isinstance(msg, dict) and msg.get("own"))})
        normalized = {
            "url": state.get("url") or "",
            "title": state.get("title") or "",
            "header": state.get("header") or "Limitless Match",
            "subtitle": state.get("subtitle") or "",
            "opponent": str(state.get("opponent") or "").strip(),
            "screen_name": str(state.get("screenName") or state.get("screen_name") or "").strip(),
            "messages": normalized_messages[-30:],
            "visible": bool(normalized_messages),
            # A match page is open: the overlay shows the chat (and its
            # message box) even before anyone has written anything.
            "active": bool(state.get("url") or ""),
            "match_done": bool(state.get("matchDone")),
        }
        if normalized == self.last_chat_state:
            return
        prev = self.last_chat_state or {}
        if normalized.get("opponent") and (normalized.get("opponent"), normalized.get("screen_name")) != (prev.get("opponent"), prev.get("screen_name")):
            in_game = normalized.get("screen_name")
            in_game = f", in game {in_game}" if in_game and in_game.lower() != normalized["opponent"].lower() else ""
            _limitless_log(f"Match: {normalized.get('subtitle') or 'round ?'} vs {normalized['opponent']}{in_game} ({normalized.get('url')})")
            if not normalized["match_done"]:
                self._notify_match(normalized.get("url"), f"{normalized.get('subtitle') or 'Next round'} is up",
                                   f"vs {normalized['opponent']}")
        if normalized["match_done"] and not prev.get("match_done"):
            _limitless_log(f"Match over: {normalized.get('subtitle') or 'round ?'} ({normalized.get('url')})")
        old = {(m["sender"], m["text"]) for m in prev.get("messages") or []}
        for m in normalized_messages[-30:]:
            if (m["sender"], m["text"]) not in old:
                _limitless_log(f"Chat [{m['type']}] {m['sender'] or '-'}: {m['text']}")
        self.last_chat_state = normalized
        self.chat_state_changed.emit(normalized)
        # Persist the current match's chat (with round info) to a shared
        # capture file so AIParseBattleLog can attach it to the battle record
        # for later review.
        self._write_chat_capture(normalized)
        # If we have a tournament match with a known opponent, persist it so
        # AIParseBattleLog can match the battle-log opponent against it.
        # If the match chat is gone (no opponent), clear the tournament flag.
        if normalized.get("opponent"):
            self._update_tournament_flag(True, opponent=normalized["opponent"],
                                         screen_name=normalized.get("screen_name"))
            # Pokémon TCG Live knows them by their screen name, not their
            # Limitless name.
            url = normalized.get("url") or self.chat_target_url
            if normalized["match_done"]:
                # A finished match (the page reloading onto last round's)
                # doesn't put its opponent on the clipboard: on 25 Nov it
                # replaced the new round's name 3 s after it was copied.
                pass
            elif normalized.get("screen_name"):
                self._on_opponent_known(normalized["screen_name"], url)
            elif url and getattr(self, "_screen_name_wait", None) != url:
                # Not on the page yet: give it a moment, then fall back to
                # the Limitless name.
                self._screen_name_wait = url
                fallback = normalized["opponent"]

                def later(url=url, fallback=fallback, tries=[0]):
                    state = self.last_chat_state or {}
                    if state.get("url") != url or state.get("match_done"):
                        return  # another match by now, or this one is over
                    if state.get("screen_name"):
                        self._on_opponent_known(state["screen_name"], url)
                        return
                    tries[0] += 1
                    if tries[0] < 4:  # up to a minute for the screen name
                        QTimer.singleShot(20000, later)
                        return
                    if re.search(r"\s", fallback):
                        # PTCGL names have no spaces, so this Limitless name
                        # can't be theirs in the game (round 8 on 2026-11-22
                        # typed "Zack Guerrero-Welch"; the game knew them as
                        # zackywelchy).
                        QApplication.clipboard().setText(fallback)
                        _limitless_log(f"No screen name on the match page for {fallback}; "
                                       "not adding them as a friend (their Limitless name is on your clipboard).")
                        return
                    self._on_opponent_known(fallback, url)
                QTimer.singleShot(20000, later)
        elif self.in_tournament:
            self._update_tournament_flag(False)

    def _extract_round_number(self, subtitle):
        """Pull the round number from a subtitle like 'Round 3 vs Opponent'."""
        if not subtitle:
            return None
        match = re.search(r"\bround\s+(\d+)\b", subtitle, flags=re.IGNORECASE)
        if match:
            return int(match.group(1))
        return None

    def _write_chat_capture(self, state):
        """Write the current match chat to a shared capture file.

        The capture includes the round number (if known), the opponent, and
        the raw messages. AIParseBattleLog.py reads this file when saving a
        battle so the chat can be reviewed alongside the game data.
        """
        try:
            round_number = self._extract_round_number(state.get("subtitle") or "")
            payload = {
                "round": round_number,
                "opponent": state.get("opponent") or "",
                "messages": state.get("messages") or [],
                "captured_at": datetime.now().isoformat(timespec="seconds"),
            }
            with open(LIMITLESS_CHAT_CAPTURE_FILE, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def handle_checkin_requested(self):
        overlay = self.get_overlay()
        if overlay and hasattr(overlay, "open_stats_dashboard"):
            overlay.open_stats_dashboard()
            if overlay.stats_window:
                overlay.stats_window.open_limitless_dashboard_tab()
        self.pending_visible_checkin = True
        if self.visible_view is not None:
            self.perform_checkin_click()

    def _build_checkin_click_js(self, candidate):
        return f"""
            (() => {{
                {CHECKIN_ACTION_JS}
                const byId = document.querySelector('[data-tcglive-checkin-id="{candidate.get("id", "")}"]');
                const visible = (el) => {{
                    if (!el) return false;
                    const style = window.getComputedStyle(el);
                    const rect = el.getBoundingClientRect();
                    return style && style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0;
                }};
                let target = byId;
                if (!visible(target)) {{
                    target = Array.from(document.querySelectorAll('button, a, input[type="button"], input[type="submit"], div[role="button"]'))
                        .find(el => visible(el) && isCheckinAction(el.innerText || el.value || el.getAttribute('aria-label') || '',
                                                                   el.href || el.getAttribute('href') || ''));
                }}
                if (target) {{
                    target.click();
                    return true;
                }}
                return false;
            }})();
        """

    def _attempt_auto_checkin(self, candidate, context):
        if self.background_page is None:
            return
        self.last_status = "Auto Check-In is attempting to confirm your tournament seat."
        self.status_changed.emit(self.last_status)
        _play_limitless_notification_sound()
        self.background_page.runJavaScript(
            self._build_checkin_click_js(candidate),
            lambda clicked, context=context: self._handle_auto_checkin_result(bool(clicked), context, candidate),
        )

    def _attempt_match_checkin(self, url_text):
        """Auto-click the match check-in button on the match page.

        The match page shows a "Check in" button when the round uses match
        check-in and the player hasn't checked in yet. Clicking it prevents an
        automatic loss for not showing up to the round.
        """
        if self.auto_checkin_enabled is False:
            return
        # At most 3 tries per match, 15 s apart, and one sound: something on
        # the page can keep reading "Check in" after a successful click.
        now = time.time()
        if getattr(self, "_last_match_checkin_time", 0) and now - self._last_match_checkin_time < 15:
            return
        tries = getattr(self, "_match_checkin_tries", None)
        if tries is None:
            tries = self._match_checkin_tries = {}
        count = tries.get(url_text, 0)
        if count >= 3:
            return
        tries[url_text] = count + 1
        self._last_match_checkin_time = now
        self.last_status = "Auto Check-In is checking you into the round."
        self.status_changed.emit(self.last_status)
        if count == 0:
            _play_limitless_notification_sound()
        click_js = """
            (() => {
                const clean = (t) => (t || '').replace(/\\s+/g, ' ').trim();
                const visible = (el) => {
                    if (!el) return false;
                    const style = window.getComputedStyle(el);
                    const rect = el.getBoundingClientRect();
                    return style && style.display !== 'none' && style.visibility !== 'hidden' && rect.width > 0 && rect.height > 0;
                };
                // Prefer the element tagged by the scan; fall back to a
                // loose text match across ALL elements (the Limitless
                // check-in button is a plain styled element with no button
                // semantics).
                let target = document.querySelector('[data-tcglive-match-checkin]');
                if (!target || !visible(target)) {
                    target = Array.from(document.querySelectorAll('*')).find(el => {
                        if (el.children.length > 2) return false;
                        if (!visible(el)) return false;
                        const t = clean(el.innerText || el.getAttribute('aria-label') || '');
                        return /^\\s*check[\\s-]?in\\s*$/i.test(t);
                    });
                }
                if (target) {
                    target.click();
                    return true;
                }
                return false;
            })();
        """
        page = None
        try:
            # Prefer whichever page is actually ON the match URL — the
            # check-in button lives on the match page. The visible view is
            # usually on the dashboard, so clicking there would miss.
            if self.chat_page is not None:
                chat_url = self.chat_page.url().toString()
                if chat_url and "/match/" in chat_url:
                    page = self.chat_page
            if page is None and self.visible_view is not None:
                visible_url = self.visible_view.page().url().toString()
                if visible_url and "/match/" in visible_url:
                    page = self.visible_view.page()
        except Exception:
            page = None
        if page is not None:
            try:
                page.runJavaScript(click_js, lambda clicked, url=url_text: self._match_checkin_clicked(url, clicked))
            except Exception:
                pass

    def _match_checkin_clicked(self, url, clicked):
        if not clicked:
            return
        _limitless_log("Auto Check-In clicked Check in on the match page.")
        state = self.last_chat_state or {}
        same = state.get("url") == url
        rnd = (state.get("subtitle") if same else "") or "the round"
        opp = state.get("opponent") if same else ""
        self._notify_match(url, f"Checked in for {rnd}", f"vs {opp}" if opp else "Auto Check-In", checked_in=True)
        QTimer.singleShot(2000, self._reload_after_checkin)

    def _reload_after_checkin(self):
        """After an auto check-in click: reload the match page and the
        dashboard so they (and the next scan) show the new state."""
        _limitless_log("Reloading the Limitless pages after check-in")
        for page in (self.chat_page, getattr(self.visible_view, "page", lambda: None)() if self.visible_view else None,
                     self.background_page):
            try:
                if page is not None and "limitlesstcg.com" in page.url().toString():
                    page.triggerAction(QWebEnginePage.WebAction.Reload)
            except Exception:
                pass

    def _is_tournament_round_active(self):
        """True while a tournament match is in progress (before the result).

        A round is active when the tournament flag says we're in a match AND
        the match chat still exists (once the result is reported the match
        ends and the chat/flag clears).
        """
        # A known opponent on the followed match page is the active match;
        # once the round completes the flag is cleared by _publish_chat_state.
        # (It used to also need a chat message, so the decklist image waited
        # for someone to type.)
        return bool(self.in_tournament and self.chat_target_url)

    def _on_opponent_known(self, opponent, match_url):
        """Once per match: put the opponent's name on the clipboard and add
        them as a friend in Pokemon TCG Live (Profile > Friends > Add friend)."""
        key = f"{match_url}|{opponent}".lower()
        if key == getattr(self, "_friend_key", "") or (match_url and match_url == getattr(self, "_friend_match", None)):
            return
        self._friend_key = key
        self._friend_match = match_url
        try:
            import ptcgl_friend
            self._load_state()  # the toggle may have been flipped in another window
            ptcgl_friend.handle_new_opponent(opponent, match_url, status=self._friend_status,
                                             ask=None if self.auto_friend_request else self._ask_add_friend,
                                             shade=lambda *args: self.friend_shade.emit(args))
        except Exception as exc:
            print(f"[Limitless] Add-friend failed: {exc}")

    def _ask_add_friend(self, name):
        """Worker thread: show the popup on the UI thread, wait for the answer."""
        reply = {"event": threading.Event(), "yes": False}
        self.friend_ask.emit(name, reply)
        reply["event"].wait(75)
        return bool(reply["yes"])

    def _offer_opponent_deck(self, match_url, result, text="", image_url=""):
        """Open the opponent-decklist window once per match (and update it if
        the list arrives after its picture)."""
        path = os.path.join(BASE_DIR, ".opponent_decks_shown.json")
        shown = getattr(self, "_opp_deck_shown", None)
        if shown is None:
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    shown = json.load(handle)
            except Exception:
                shown = {}
            self._opp_deck_shown = shown
        kind = "text" if text else "image"
        quiet = False
        if shown.get(match_url) == "text" or shown.get(match_url) == kind:
            # Already opened for this match (before a HUD restart, say): load
            # it quietly so the chat's deck icon still has it.
            last = getattr(self, "_last_opp_deck", None)
            if last and last.get("url") == match_url:
                return
            quiet = True
        shown[match_url] = kind
        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(dict(list(shown.items())[-50:]), handle)
        except OSError:
            pass
        # Only a name known for THIS match (the last round's would mislabel it).
        state = self.last_chat_state or {}
        known = getattr(self, "_dashboard_opponent", None) or ("", "")
        info = {"url": match_url, "text": text, "image_url": image_url,
                "opponent": (result.get("opponent")
                             or (known[1] if known[0] == match_url else "")
                             or (state.get("opponent") if state.get("url") == match_url else "")
                             or "Opponent"),
                "round": self._extract_round_number(result.get("subtitle") or state.get("subtitle") or "")}
        if quiet:
            self.show_opponent_deck(info, show=False)
            return
        _limitless_log(f"Opponent decklist ({kind}) for {info['opponent']}")
        self.show_opponent_deck(info)

    def show_opponent_deck(self, info=None, activate=False, show=True):
        info = info or getattr(self, "_last_opp_deck", None)
        if not info:
            return False
        self._last_opp_deck = info
        try:
            window = getattr(self, "_opp_deck_window", None)
            if window is None:
                owner = getattr(self.get_overlay(), "stats_window", None)
                window = self._opp_deck_window = OpponentDeckWindow(owner)
            window.show_deck(info, activate=activate, show=show)
            return True
        except Exception as exc:
            print(f"[Limitless] opponent decklist window failed: {exc}")
            return False

    def opponent_deck_preview(self, count=3):
        """(opponent, [QPixmap]) of this match's opponent's main Pokémon (the
        ex / most-played ones), for the chat's quick-look strip; None when
        there's no list for the current match yet."""
        info = getattr(self, "_last_opp_deck", None)
        window = getattr(self, "_opp_deck_window", None)
        if not info or window is None or not window.cards:
            return None
        if self.chat_target_url and info.get("url") != self.chat_target_url:
            return None
        pokemon = [c for c in window.cards if c.get("section") == "Pokémon"] or list(window.cards)
        ranked = sorted(pokemon, key=lambda c: (" ex" not in f" {c['name'].lower()}", -c["qty"]))
        pixes = []
        for card in ranked:
            pix = window.images.get(f"{card['set']}_{card['number']}")
            if pix is not None and not pix.isNull():
                pixes.append(pix)
            if len(pixes) >= count:
                break
        return (info.get("opponent") or "Opponent", pixes)

    def hud_notifications(self):
        """Our popups that stack over the HUD (the chat moves above them)."""
        return [p for p in (self._friend_prompt, getattr(self, "_report_prompt", None)) if p is not None]

    def _on_friend_shade(self, args):
        """The deck import's dim + card while the friend request is sent."""
        try:
            op = args[0]
            if op == "show":
                import deck_link
                _, hwnd, name = args
                if self._friend_shade is not None:
                    self._friend_shade.hide()
                self._friend_shade = deck_link._toast_class()(
                    name, title="ADDING A FRIEND IN POKÉMON TCG LIVE",
                    hint="Your mouse and keyboard are paused for a moment  ·  Esc stops",
                    first_step="Opening Profile")
                self._friend_shade.show_over(hwnd)
            elif self._friend_shade is None:
                return
            elif op == "say":
                self._friend_shade.say(args[1], args[2], 260)
            elif op == "finish":
                shade = self._friend_shade
                ok, message = bool(args[1]), str(args[2] or "")
                shade.finish(ok, "Sent" if ok else message[:80], lambda: None)
        except Exception as exc:
            print(f"[Limitless] friend shade failed: {exc}")

    def _show_friend_prompt(self, name, reply):
        try:
            if self._friend_prompt is None:
                self._friend_prompt = FriendRequestPrompt()
            prompt = self._friend_prompt
            # Only the last question's handler. (A bare disconnect() with
            # nothing connected printed a RuntimeWarning every round.)
            old = getattr(prompt, "_answer_handler", None)
            if old is not None:
                try:
                    prompt.answered.disconnect(old)
                except (RuntimeError, TypeError):
                    pass

            def answered(yes, reply=reply):
                reply["yes"] = bool(yes)
                reply["event"].set()
                _limitless_log(f"Add friend {name}: {'yes' if yes else 'not now'}")
            prompt._answer_handler = answered
            prompt.answered.connect(answered)
            prompt.ask(name, self.get_overlay())
        except Exception as exc:
            print(f"[Limitless] friend prompt failed: {exc}")
            reply["event"].set()

    def _friend_status(self, message):
        # Called from the worker thread; the signal is queued to the UI thread.
        self.last_status = message
        self.status_changed.emit(message)

    def _open_decklist_image_tab(self, image_url):
        """Open the opponent's decklist image in a new front tab.

        During a tournament round this is critical info. We open the image
        URL in the default browser as a new tab brought to the front. Deduped
        per match so it only opens once per round.
        """
        if not image_url or not _is_safe_web_url(image_url):
            return
        # Dedupe: only open once per match URL.
        if getattr(self, "_last_open_image_match", "") == self.chat_target_url:
            return
        self._last_open_image_match = self.chat_target_url
        self.last_status = "Opening opponent decklist image for the tournament round."
        self.status_changed.emit(self.last_status)
        self._offer_opponent_deck(self.chat_target_url, {}, image_url=image_url)

    def _click_open_as_image(self):
        """Click the 'Open as image' button on the match page.

        Fallback for when the button is a JS button with no href. We first
        try to extract the decklist image URL directly from the page and open
        it in the browser (visible to the player); if that fails we click the
        button on the page that has it.
        """
        # Dedupe: only open once per match URL.
        if getattr(self, "_last_open_image_match", "") == self.chat_target_url:
            return
        self._last_open_image_match = self.chat_target_url

        # Prefer extracting the decklist image URL and opening it in the
        # player's browser (front tab) — clicking on the hidden chat page
        # would open the image where the player can't see it.
        extract_js = """
            (() => {
                // The decklist section usually contains an <img> or a link
                // to the rendered decklist image.
                const decklist = document.querySelector('#decklist, [id*="decklist"], [class*="decklist"]');
                if (decklist) {
                    const img = decklist.querySelector('img');
                    if (img && img.src) return img.src;
                    const link = decklist.querySelector('a[href*="image"], a[href*=".png"], a[href*=".jpg"], a[href*=".webp"]');
                    if (link && link.href) return link.href;
                }
                // Fall back to any image link on the page.
                const anyLink = document.querySelector('a[href*=".png"], a[href*=".jpg"], a[href*=".webp"]');
                if (anyLink && anyLink.href) return anyLink.href;
                return '';
            })();
        """

        def _handle_image_url(url, page_ref):
            url = str(url or "").strip()
            if url:
                self._open_decklist_image_tab(url)
                return
            # No URL found — click the button on the page as a last resort.
            click_js = """
                (() => {
                    const el = document.querySelector('[data-tcglive-open-image]') ||
                        Array.from(document.querySelectorAll('a, button, [role="button"]'))
                            .find(e => /open as image/i.test((e.innerText || '') + (e.getAttribute('aria-label') || '')));
                    if (el) { el.click(); return true; }
                    return false;
                })();
            """
            try:
                page_ref.runJavaScript(click_js)
            except Exception:
                pass

        page = None
        try:
            if self.chat_page is not None:
                chat_url = self.chat_page.url().toString()
                if chat_url and "/match/" in chat_url:
                    page = self.chat_page
            if page is None and self.visible_view is not None:
                visible_url = self.visible_view.page().url().toString()
                if visible_url and "/match/" in visible_url:
                    page = self.visible_view.page()
        except Exception:
            page = None
        if page is not None:
            try:
                page.runJavaScript(extract_js, lambda url, p=page: _handle_image_url(url, p))
            except Exception:
                pass

    # How long a dashboard check-in click may wait for a page that shows it.
    CHECKIN_CONFIRM_S = 90

    def _handle_auto_checkin_result(self, clicked, context, candidate=None):
        if clicked:
            self.last_status = "Auto Check-In clicked the Limitless dashboard."
            self.status_changed.emit(self.last_status)
            self._set_enrolled(True)
            # Announced only once a fresh load shows it (_confirm_auto_checkin):
            # a click right after a PC start-up said "Checked in to the
            # tournament" while the next load was Limitless's login page (#11).
            candidate = candidate or {}
            self._checkin_unconfirmed = {"at": time.time(), "context": context or "",
                                         "text": candidate.get("text") or "", "href": candidate.get("href") or ""}
            self.delayed_poll_timer.start(3500)
            QTimer.singleShot(2000, self._reload_after_checkin)
            return
        self.last_status = "Auto Check-In found a tournament but needs you to confirm manually."
        self.status_changed.emit(self.last_status)
        overlay = self.get_overlay()
        self.alert.position_near_overlay(overlay)
        self.alert.show_message(context)

    def _confirm_auto_checkin(self, result):
        """After a dashboard check-in click: say "Checked in" only when a page
        loaded after the click is logged in and no longer shows that button."""
        pending = getattr(self, "_checkin_unconfirmed", None)
        if not pending:
            return
        expired = time.time() - pending["at"] > self.CHECKIN_CONFIRM_S
        # A scan mid-reload sees an empty page: no button and no login link.
        if (self._background_loaded_at or 0) <= pending["at"] + 1:
            if expired:
                self._checkin_unconfirmed = None
                _limitless_log("Auto Check-In not confirmed: the dashboard didn't reload after the click.")
            return
        if not result.get("loggedIn"):
            self._checkin_unconfirmed = None
            _limitless_log(f"Auto Check-In not confirmed: Limitless shows the login page "
                           f"({(result.get('url') or '')[:120]}).")
            return
        still_there = any((c.get("text") or "") == pending["text"] and (c.get("href") or "") == pending["href"]
                          for c in result.get("candidates") or [])
        if still_there:
            if expired:
                self._checkin_unconfirmed = None
                _limitless_log("Auto Check-In not confirmed: the Check in button is still on the dashboard.")
                self.last_status = "Auto Check-In found a tournament but needs you to confirm manually."
                self.status_changed.emit(self.last_status)
                self.alert.position_near_overlay(self.get_overlay())
                self.alert.show_message(pending["context"] or "A tournament on your Limitless dashboard is ready for check-in.")
            return
        self._checkin_unconfirmed = None
        context = pending["context"]
        _limitless_log("Auto Check-In confirmed: the Check in button is gone after a reload.")
        name = context.split(" Check")[0].strip()[:60] or "Limitless"
        self._notify_match("tournament:" + context, "Checked in to the tournament", name, checked_in=True)

    def perform_checkin_click(self):
        self.pending_visible_checkin = False
        candidate = (self.last_checkin or {}).get("candidate")
        if not candidate:
            return

        if self.visible_view is not None:
            page = self.visible_view.page()
            current_url = page.url().toString()
            if not current_url or "/login" in current_url:
                self.ensure_visible_dashboard_loaded(force_login=not self.authenticated)
                QTimer.singleShot(1500, self.perform_checkin_click)
                return
            page.runJavaScript(self._build_checkin_click_js(candidate))
        elif self.background_page is not None:
            self.background_page.runJavaScript(self._build_checkin_click_js(candidate))


_limitless_dashboard_manager = None


def get_limitless_dashboard_manager():
    global _limitless_dashboard_manager
    app = QApplication.instance()
    if _limitless_dashboard_manager is None and app is not None:
        _limitless_dashboard_manager = LimitlessDashboardManager(app)
    return _limitless_dashboard_manager


class GlassFrame(QFrame):
    """The dashboard's main glass surface, painted directly.

    It contains every other widget, so styling it with a stylesheet meant
    each opacity-slider tick re-polished the whole window (the slider lag).
    Painting it makes an opacity change a single repaint.
    """

    def __init__(self):
        super().__init__()
        self.scale = 1.0

    def set_scale(self, scale):
        self.scale = scale
        self.update()

    def paintEvent(self, event):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QLinearGradient, QPainterPath

        def a(value):
            return int(255 * max(0.0, min(1.0, value * self.scale)))

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 12, 12)
        grad = QLinearGradient(0, 0, 0, self.height())
        grad.setColorAt(0.0, theme.qcolor(15, 15, 15, a(0.85)))
        grad.setColorAt(1.0, theme.qcolor(10, 10, 10, a(0.88)))
        p.fillPath(path, grad)
        p.setPen(QPen(QColor(255, 255, 255, a(0.10)), 1))
        p.drawPath(path)
        p.end()


TOOLTIP_STYLE = """
    QToolTip {
        background-color: rgb(16, 22, 32);
        color: rgba(232, 238, 246, 0.96);
        border: 1px solid rgba(74, 159, 216, 0.55);
        border-radius: 6px;
        padding: 6px 9px;
        font-family: 'Segoe UI', Arial;
        font-size: 11px;
    }
"""


def _arrow_icon(direction, color="#DCE6F4"):
    """Path to a small chevron SVG (written once to .ui_cache/). Qt style
    sheets can't draw the CSS border-triangle trick (it paints a solid box),
    so arrows need an image."""
    folder = os.path.join(BASE_DIR, ".ui_cache")
    path = os.path.join(folder, f"arrow_{direction}.svg")
    points = {"up": "2,7 6,3 10,7", "down": "2,4 6,8 10,4"}[direction]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="11" viewBox="0 0 12 11">'
           f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="1.7" '
           f'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    try:
        os.makedirs(folder, exist_ok=True)
        if not os.path.exists(path) or open(path, encoding="utf-8").read() != svg:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(svg)
    except OSError:
        pass
    return path.replace("\\", "/")


ARROW_UP, ARROW_DOWN = _arrow_icon("up"), _arrow_icon("down")

SPIN_STYLE = """
    QSpinBox, QDoubleSpinBox {
        background: rgba(255,255,255,0.06);
        border: 1px solid rgba(255,255,255,0.12);
        border-radius: 6px;
        color: #EEF4FF;
        padding: 3px 22px 3px 8px;
        font-size: 11px;
        min-height: 20px;
        selection-background-color: rgba(74,159,216,0.35);
    }
    QSpinBox:hover, QDoubleSpinBox:hover { border-color: rgba(74,159,216,0.35); }
    QSpinBox:focus, QDoubleSpinBox:focus { border-color: rgba(74,159,216,0.65); }
    QSpinBox::up-button, QDoubleSpinBox::up-button,
    QSpinBox::down-button, QDoubleSpinBox::down-button {
        subcontrol-origin: border; width: 18px; border: none;
        border-left: 1px solid rgba(255,255,255,0.08); background: transparent;
    }
    QSpinBox::up-button, QDoubleSpinBox::up-button { subcontrol-position: top right; border-top-right-radius: 6px; }
    QSpinBox::down-button, QDoubleSpinBox::down-button { subcontrol-position: bottom right; border-bottom-right-radius: 6px; }
    QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
    QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover { background: rgba(74,159,216,0.22); }
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url(__ARROW_UP__); width: 10px; height: 9px; }
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url(__ARROW_DOWN__); width: 10px; height: 9px; }
    QSpinBox::up-arrow:disabled, QSpinBox::down-arrow:disabled,
    QDoubleSpinBox::up-arrow:disabled, QDoubleSpinBox::down-arrow:disabled { image: none; }
""".replace("__ARROW_UP__", ARROW_UP).replace("__ARROW_DOWN__", ARROW_DOWN)


def _hover_animation(owner, setter, duration=160):
    """0->1 / 1->0 float animation driving `setter` (hover polish)."""
    from PySide6.QtCore import QVariantAnimation
    anim = QVariantAnimation(owner)
    anim.setDuration(duration)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.valueChanged.connect(setter)
    return anim


class HoverCard(QFrame):
    """Metric card whose border/background softly light up on hover.
    make_clickable(callback) turns it into a link (pointing cursor)."""

    clicked = Signal()

    def __init__(self, accent="#4A9FD8"):
        super().__init__()
        self.setObjectName("deckHoverCard")
        self._accent = QColor(accent)
        self._h = 0.0
        self._anim = _hover_animation(self, self._set_h)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def make_clickable(self, callback):
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(callback)
        self.clickable = True
        return self

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and getattr(self, "clickable", False):
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)



    def _set_h(self, value):
        self._h = float(value)
        self.update()

    def _animate(self, target):
        self._anim.stop()
        self._anim.setStartValue(self._h)
        self._anim.setEndValue(float(target))
        self._anim.start()

    def enterEvent(self, event):
        self._animate(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._animate(0.0)
        super().leaveEvent(event)

    def paintEvent(self, event):
        from PySide6.QtCore import QRectF
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setBrush(QColor(255, 255, 255, int(10 + 10 * self._h)))
        border = QColor(self._accent)
        border.setAlpha(int(28 + 120 * self._h))
        p.setPen(QPen(border, 1.0))
        p.drawRoundedRect(rect, 10, 10)
        if getattr(self, "clickable", False) and self._h > 0.01:
            arrow = QColor(self._accent)
            arrow.setAlpha(int(200 * self._h))
            p.setPen(QPen(arrow, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            x, y = rect.right() - 13, rect.top() + 7
            p.drawLine(QPointF(x, y + 6), QPointF(x + 6, y))
            p.drawLine(QPointF(x + 2, y), QPointF(x + 6, y))
            p.drawLine(QPointF(x + 6, y), QPointF(x + 6, y + 4))
        p.end()


class EloWeightCurve(QWidget):
    """Settings → Data Weights: how a ladder game's weight climbs from the
    Master Ball weight (1400 Elo and below) to the Limitless tournament
    weight (1800+), drawn instead of written out."""

    MARKS = (1500, 1600, 1700)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(64)
        self.setMinimumWidth(240)
        self.setMaximumWidth(360)

    @staticmethod
    def share(elo):
        from leagues import ELO_BASE, ELO_TOP
        x = (min(ELO_TOP, max(ELO_BASE, float(elo))) - ELO_BASE) / ((ELO_TOP - ELO_BASE) / 2.0)
        return (2.0 ** x - 1.0) / 3.0

    def paintEvent(self, _event):
        from PySide6.QtGui import QPainterPath
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        font = p.font()
        font.setPixelSize(9)
        p.setFont(font)
        left, right, top, bottom = 52, self.width() - 8, 8, self.height() - 14
        lo_elo, hi_elo = 1300, 1900

        def x_of(elo):
            return left + (elo - lo_elo) / (hi_elo - lo_elo) * (right - left)

        def y_of(share):
            return bottom - share * (bottom - top)

        muted = QColor(214, 225, 240, 120)
        p.setPen(QPen(QColor(255, 255, 255, 22), 1))
        p.drawLine(QPointF(left, y_of(0)), QPointF(right, y_of(0)))
        p.drawLine(QPointF(left, y_of(1)), QPointF(right, y_of(1)))
        p.setPen(muted)
        p.drawText(QRectF(0, y_of(1) - 6, left - 6, 12), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   "Limitless")
        p.drawText(QRectF(0, y_of(0) - 6, left - 6, 12), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   "Master")
        for elo in (1400, 1800):
            p.drawText(QRectF(x_of(elo) - 20, bottom + 2, 40, 12), Qt.AlignmentFlag.AlignCenter, f"{elo}")
        path = QPainterPath(QPointF(x_of(lo_elo), y_of(0)))
        for elo in range(lo_elo, hi_elo + 1, 10):
            path.lineTo(x_of(elo), y_of(self.share(elo)))
        accent = QColor("#4A9FD8")
        p.setPen(QPen(accent, 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        for elo in self.MARKS:
            share = self.share(elo)
            p.setBrush(accent)
            p.drawEllipse(QPointF(x_of(elo), y_of(share)), 2.6, 2.6)
            p.setPen(QColor(214, 225, 240, 170))
            p.drawText(QRectF(x_of(elo) - 26, y_of(share) - 15, 30, 12),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{share * 100:.0f}%")
            p.setPen(Qt.PenStyle.NoPen)
        p.end()


class FlashOverlay(QWidget):
    """A brief double pulse drawn over `rect` of `parent` (whole widget by
    default) to show where a click took you. Removes itself."""

    def __init__(self, parent, rect=None, color="#4A9FD8", duration=1600, radius=8):
        super().__init__(parent)
        from PySide6.QtCore import QVariantAnimation
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setGeometry(rect if rect is not None else parent.rect())
        self._color = QColor(color)
        self._radius = radius
        self._v = 0.0
        self._anim = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=duration)
        self._anim.valueChanged.connect(self._step)
        self._anim.finished.connect(self.deleteLater)
        self.show()
        self.raise_()
        self._anim.start()

    def _step(self, value):
        self._v = float(value)
        self.update()

    def paintEvent(self, _event):
        v = self._v
        alpha = max(0.0, math.sin(v * math.pi * 2)) * (1.0 - v) * 0.45 + (1.0 - v) * 0.10
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        fill = QColor(self._color)
        fill.setAlphaF(min(1.0, alpha))
        edge = QColor(self._color)
        edge.setAlphaF(min(1.0, alpha * 1.8))
        p.setPen(QPen(edge, 1.5))
        p.setBrush(fill)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), self._radius, self._radius)
        p.end()


class ResultStrip(QWidget):
    """Last-N results as small green/red squares (oldest left, newest right).
    Hovering a square shows that game; clicking emits its index."""

    clicked = Signal(int)

    def __init__(self, games):
        super().__init__()
        self.games = list(games)  # [(won: bool, tooltip_text)], oldest first
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(18)
        self._hover = -1

    def _cell(self, i):
        size, gap = 13, 4
        return 1 + i * (size + gap), 2, size

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for i, (won, _tip) in enumerate(self.games):
            x, y, s = self._cell(i)
            color = QColor("#66BB6A" if won else "#EF5350")
            if i != self._hover:
                color.setAlpha(200)
            p.setPen(QPen(QColor(255, 255, 255, 200), 1.2) if i == self._hover else Qt.PenStyle.NoPen)
            p.setBrush(color)
            grow = 1 if i == self._hover else 0
            p.drawRoundedRect(x - grow, y - grow, s + 2 * grow, s + 2 * grow, 3, 3)
        p.end()

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        hit = -1
        for i in range(len(self.games)):
            x, y, s = self._cell(i)
            if x <= pos.x() <= x + s and y - 2 <= pos.y() <= y + s + 2:
                hit = i
                break
        if hit != self._hover:
            self._hover = hit
            self.update()
            if hit >= 0:
                x, y, s = self._cell(hit)
                infotip.show_text(event.globalPosition().toPoint() if hasattr(event, "globalPosition") else event.globalPos(),
                                  self.games[hit][1], self, QRect(x - 2, 0, s + 4, self.height()))
            else:
                infotip.hide_text()

    def leaveEvent(self, event):
        self._hover = -1
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._hover >= 0:
            self.clicked.emit(self._hover)
            event.accept()
            return
        super().mousePressEvent(event)


class WeightScale(QWidget):
    """Reference scale for game weights (log axis 0.1-5): a tick per league /
    tournament weight from Preferences, and a marker for the chosen value."""

    LO, HI = 0.1, 5.0

    def __init__(self, marks, value=1.0):
        super().__init__()
        self.marks = sorted(marks, key=lambda m: m[1])  # [(label, weight)]
        self.value = value
        self.setFixedHeight(58)
        self.setMinimumWidth(360)

    def set_value(self, value):
        self.value = value
        self.update()

    def _x(self, w):
        w = min(self.HI, max(self.LO, w))
        span = math.log(self.HI) - math.log(self.LO)
        return 10 + (math.log(w) - math.log(self.LO)) / span * (self.width() - 20)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = p.font()
        font.setPointSizeF(7.2)
        p.setFont(font)
        fm = p.fontMetrics()
        cy = 27
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 22))
        p.drawRoundedRect(10, cy - 2, self.width() - 20, 4, 2, 2)
        # ticks: labels alternate above / below so close weights don't collide
        groups = {}
        for label, w in self.marks:
            groups.setdefault(round(w, 2), []).append(label)
        for k, (w, labels) in enumerate(sorted(groups.items())):
            x = self._x(w)
            p.setPen(QPen(QColor(255, 255, 255, 120), 1))
            p.drawLine(int(x), cy - 5, int(x), cy + 5)
            text = f"{' / '.join(labels)} {w:g}"
            tw = fm.horizontalAdvance(text)
            tx = min(max(2, x - tw / 2), self.width() - tw - 2)
            p.setPen(QColor(170, 184, 204, 210))
            p.drawText(int(tx), cy - 9 if k % 2 == 0 else cy + 9 + fm.ascent(), text)
        # the chosen weight
        x = self._x(self.value) if self.value > 0 else 10
        p.setPen(QPen(theme.qcolor(12, 16, 24), 1.5))
        p.setBrush(QColor("#4A9FD8"))
        p.drawEllipse(QPointF(x, cy), 5.5, 5.5)
        p.end()


def range_domain(values, pad=0.03, min_span=0.16, step=0.05):
    """A zoomed axis (fractions) that holds `values`: padded, at least
    `min_span` wide, snapped to 5-point steps, inside 0-100%."""
    lo, hi = min(values) - pad, max(values) + pad
    if hi - lo < min_span:
        mid = (lo + hi) / 2.0
        lo, hi = mid - min_span / 2.0, mid + min_span / 2.0
    lo = max(0.0, math.floor(lo / step + 1e-9) * step)
    hi = min(1.0, math.ceil(hi / step - 1e-9) * step)
    return lo, hi


class RangeBar(QWidget):
    """Win-rate range bar: dot = estimate, band = likely range, white tick =
    par (an even contest: 50%, lower when ties count as losses), gold tick =
    benchmark. Hover animates: band brightens, dot grows and
    the range's end values fade in (show_scale bars print a faint 0/50/100
    scale at rest)."""

    def __init__(self, low, mid, high, accent, benchmark=None, height=None,
                 show_scale=False, benchmark_label=None, level=0.9, par=0.5, domain=None, uncertain=False):
        super().__init__()
        self.low, self.mid, self.high = low, mid, high  # fractions 0..1
        self.uncertain = uncertain  # few games: band drawn hatched instead of solid
        self.par = par
        # Axis: a shared zoomed window (Meta table), or "auto" = zoomed around
        # this range, par and the benchmark (deck cards). None = 0-100%.
        if domain == "auto":
            domain = range_domain([low, high, par] + ([benchmark] if benchmark is not None else []))
        self.domain = domain or (0.0, 1.0)
        self.accent = QColor(accent)
        self.benchmark = benchmark
        self.benchmark_label = benchmark_label
        self.show_scale = show_scale
        self.setFixedHeight(height or (30 if show_scale else 16))
        self.setMinimumWidth(80)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._h = 0.0
        self._anim = _hover_animation(self, self._set_h)
        tip = f"<b>{mid * 100:.0f}%</b> &nbsp;·&nbsp; range {_pct_range(low, high)}"
        if benchmark is not None:
            tip += f"<br><span style='color:#FFD54F'>▍</span> {benchmark_label or 'Benchmark'} {benchmark * 100:.0f}%"
        self.setToolTip(tip)

    def _set_h(self, value):
        self._h = float(value)
        self.update()

    def _animate(self, target):
        self._anim.stop()
        self._anim.setStartValue(self._h)
        self._anim.setEndValue(float(target))
        self._anim.start()

    def enterEvent(self, event):
        self._animate(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._animate(0.0)
        super().leaveEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = self.width() - 12
        x0 = 6
        h = self._h
        cy = 9.0 if self.show_scale else self.height() / 2.0

        d0, d1 = self.domain

        def x(v):
            return x0 + max(0.0, min(1.0, (v - d0) / (d1 - d0))) * w

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 18))
        p.drawRoundedRect(int(x0), int(cy - 3), int(w), 6, 3, 3)
        if (d0, d1) != (0.0, 1.0):
            # zoomed: faint tick every 5 points so the scale stays readable
            p.setPen(QPen(QColor(255, 255, 255, 34), 1))
            tick = math.ceil(d0 * 20 - 1e-9) / 20.0
            while tick <= d1 + 1e-9:
                p.drawLine(int(x(tick)), int(cy + 4), int(x(tick)), int(cy + 6))
                tick += 0.05
            p.setPen(Qt.PenStyle.NoPen)
        band = QColor(self.accent)
        band_rect = (int(x(self.low)), int(cy - 3), max(3, int(x(self.high) - x(self.low))), 6)
        if self.uncertain:
            from PySide6.QtGui import QBrush
            band.setAlpha(int(40 + 40 * h))
            p.setBrush(band)
            p.drawRoundedRect(*band_rect, 3, 3)
            band.setAlpha(int(150 + 80 * h))
            p.setBrush(QBrush(band, Qt.BrushStyle.BDiagPattern))
            p.drawRoundedRect(*band_rect, 3, 3)
        else:
            band.setAlpha(int(105 + 90 * h))
            p.setBrush(band)
            p.drawRoundedRect(*band_rect, 3, 3)
        # range runs past the zoomed axis: small chevron at that edge
        for beyond, edge, sign in ((self.low < d0 - 1e-9, x0, -1), (self.high > d1 + 1e-9, x0 + w, 1)):
            if beyond:
                from PySide6.QtGui import QPainterPath
                tip = QPainterPath()
                tip.moveTo(edge + sign * 5, cy)
                tip.lineTo(edge, cy - 4)
                tip.lineTo(edge, cy + 4)
                tip.closeSubpath()
                p.drawPath(tip)
        p.setPen(QPen(QColor(255, 255, 255, 130), 1))
        p.drawLine(int(x(self.par)), int(cy - 6), int(x(self.par)), int(cy + 6))
        if self.benchmark is not None:
            p.setPen(QPen(QColor(255, 213, 79, 210), 2))
            p.drawLine(int(x(self.benchmark)), int(cy - 6), int(x(self.benchmark)), int(cy + 6))
        r = 4.0 + 1.6 * h
        p.setPen(QPen(theme.qcolor(12, 16, 24), 1.5))
        p.setBrush(self.accent)
        from PySide6.QtCore import QPointF
        p.drawEllipse(QPointF(x(self.mid), cy), r, r)

        if self.show_scale:
            font = p.font()
            font.setPointSizeF(7.0)
            p.setFont(font)
            ty = self.height() - 3
            # Rest: faint axis ends + par. Hover: the range's end values.
            rest = int(110 * (1.0 - h))
            if rest > 4:
                p.setPen(QColor(155, 168, 188, rest))
                p.drawText(int(x0), int(ty), f"{d0 * 100:.0f}")
                p.drawText(int(x(self.par) - 6), int(ty), f"{self.par * 100:.0f}")
                p.drawText(int(x0 + w - 17), int(ty), f"{d1 * 100:.0f}")
            if h > 0.02:
                p.setPen(QColor(235, 242, 250, int(230 * h)))
                lo_txt, hi_txt = f"{self.low * 100:.0f}", f"{self.high * 100:.0f}"
                p.drawText(int(max(x0, x(self.low) - 8)), int(ty), lo_txt)
                p.drawText(int(min(x0 + w - 16, x(self.high) - 6)), int(ty), hi_txt)
        p.end()


class SpriteDownloader(QObject):
    """Downloads missing Pokemon sprites on a background thread.

    Building a deck page used to download every uncached sprite on the UI
    thread (~0.45 s each), which froze the dashboard for seconds when it
    opened. Now the page shows placeholder letters at once and `downloaded`
    fires (on the UI thread) when a batch of sprites has landed in the cache.
    Names that fail are not retried this session.
    """

    downloaded = Signal(list)

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._queue = []
        self._seen = set()
        self._running = False

    def request(self, sprite_name):
        if not REQUESTS_AVAILABLE or not sprite_name:
            return
        with self._lock:
            if sprite_name in self._seen:
                return
            self._seen.add(sprite_name)
            self._queue.append(sprite_name)
            if self._running:
                return
            self._running = True
        threading.Thread(target=self._run, name="SpriteDownloader", daemon=True).start()

    def _run(self):
        session = _build_retry_session()
        fetched = []
        while True:
            with self._lock:
                if not self._queue:
                    self._running = False
                    break
                name = self._queue.pop(0)
            try:
                if _fetch_sprite_to_cache(name, session=session):
                    fetched.append(name)
            except Exception as exc:
                print(f"Sprite download failed for {name}: {exc}")
        if fetched:
            self.downloaded.emit(fetched)


class LazyDeckPage(QWidget):
    """Deck tab placeholder: the real dashboard page (cards + a matplotlib
    chart, the expensive part) is built the first time the tab is shown or
    when the background preloader reaches it - never all at once."""

    def __init__(self, analysis):
        super().__init__()
        self.analysis = analysis
        self.page = None
        self.pending_scroll = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)


class MatrixDeckPicker(QDialog):
    """Meta → Matchups → Decks…: tick the archetypes (columns and rows) and
    your own decks (extra ★ rows) shown in the matchup matrix."""

    def __init__(self, parent, archetypes, my_decks, picked_ids, picked_mine, icon_for, top_n, default_mine=()):
        super().__init__(parent)
        self.setWindowTitle("Matrix decks")
        self.setModal(True)
        self.resize(640, 560)
        self._archetypes = archetypes
        self._my_decks = my_decks
        self._top_n = top_n
        self._default_mine = set(default_mine)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(8)

        cols = QHBoxLayout()
        cols.setSpacing(12)

        mine_col = QVBoxLayout()
        mine_col.setSpacing(6)
        mine_head = QLabel("YOUR DECKS")
        mine_head.setObjectName("matrixPickHead")
        mine_col.addWidget(mine_head)
        mine_head.setToolTip("Extra ★ rows: your games vs each archetype")
        self.mine_list = QListWidget()
        self.mine_list.setObjectName("matrixPickList")
        self.mine_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.mine_list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        for m in my_decks:
            item = QListWidgetItem(icon_for(m.get("deck", ""), m.get("icons", []), size=20),
                                   f"{m.get('deck', '')}  ({m.get('raw_games', 0)})")
            item.setToolTip(f"{m.get('deck', '')} · {m.get('raw_games', 0)} games · ★ row")
            item.setData(Qt.ItemDataRole.UserRole, m.get("deck"))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if m.get("deck") in picked_mine else Qt.CheckState.Unchecked)
            self.mine_list.addItem(item)
        mine_col.addWidget(self.mine_list, stretch=1)
        cols.addLayout(mine_col, 2)

        arch_col = QVBoxLayout()
        arch_col.setSpacing(6)
        arch_head = QLabel("ARCHETYPES")
        arch_head.setObjectName("matrixPickHead")
        arch_col.addWidget(arch_head)
        self.search = QLineEdit()
        self.search.setObjectName("deckIconSearch")
        self.search.setPlaceholderText("Search archetypes…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        arch_col.addWidget(self.search)
        self.arch_list = QListWidget()
        self.arch_list.setObjectName("matrixPickList")
        self.arch_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.arch_list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        for r in archetypes:
            share = r.get("share_en") or r.get("share") or 0
            item = QListWidgetItem(icon_for(r.get("deck", ""), r.get("icons", []), size=20),
                                   f"{r.get('deck', '')}   ·  {share:.1f}%")
            item.setData(Qt.ItemDataRole.UserRole, r["id"])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if r["id"] in picked_ids else Qt.CheckState.Unchecked)
            self.arch_list.addItem(item)
        arch_col.addWidget(self.arch_list, stretch=1)
        arch_buttons = QHBoxLayout()
        arch_buttons.setSpacing(6)
        for text, handler in ((f"Top {top_n}", self._select_top), ("None", self._select_none)):
            btn = QPushButton(text)
            btn.setObjectName("limitlessBtn")
            btn.setFixedHeight(26)
            btn.clicked.connect(handler)
            arch_buttons.addWidget(btn)
        arch_buttons.addStretch()
        arch_col.addLayout(arch_buttons)
        cols.addLayout(arch_col, 3)
        layout.addLayout(cols, stretch=1)

        footer = QHBoxLayout()
        reset = QPushButton("Reset to automatic")
        reset.setObjectName("limitlessBtn")
        reset.setToolTip(f"Top {top_n} archetypes plus your ★ decks")
        reset.clicked.connect(self._reset)
        footer.addWidget(reset)
        footer.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        footer.addWidget(buttons)
        layout.addLayout(footer)
        self._reset_requested = False
        self.setStyleSheet(MATRIX_PICKER_STYLE)

    def _filter(self, text):
        needle = text.strip().casefold()
        for i in range(self.arch_list.count()):
            item = self.arch_list.item(i)
            item.setHidden(bool(needle) and needle not in item.text().casefold())

    def _set_all(self, ids):
        for i in range(self.arch_list.count()):
            item = self.arch_list.item(i)
            item.setCheckState(Qt.CheckState.Checked if item.data(Qt.ItemDataRole.UserRole) in ids
                               else Qt.CheckState.Unchecked)

    def _select_top(self):
        self._set_all({r["id"] for r in self._archetypes[:self._top_n]})

    def _select_none(self):
        self._set_all(set())

    def _reset(self):
        self._reset_requested = True
        self.accept()

    @staticmethod
    def _checked(widget):
        return [widget.item(i).data(Qt.ItemDataRole.UserRole) for i in range(widget.count())
                if widget.item(i).checkState() == Qt.CheckState.Checked]

    def selection(self):
        """(archetype ids or None = automatic top N, deck names or None = follow ★)."""
        if self._reset_requested:
            return None, None
        ids = self._checked(self.arch_list)
        top_ids = [r["id"] for r in self._archetypes[:self._top_n]]
        decks = self._checked(self.mine_list)
        return (None if ids == top_ids else ids), (None if set(decks) == self._default_mine else decks)


MATRIX_PICKER_STYLE = """
    QDialog { background: #10151E; }
    QLabel#matrixPickHead { color: rgba(220,230,244,0.85); font-size: 11px; font-weight: 700; letter-spacing: 0.6px; }
    QLabel#matrixPickHint { color: rgba(200,212,228,0.55); font-size: 10px; }
    QListWidget#matrixPickList {
        background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.08); border-radius: 6px;
        color: #E6EDF7; font-size: 11px; outline: none;
    }
    QListWidget#matrixPickList::item { padding: 3px 4px; }
    QListWidget#matrixPickList::item:hover { background: rgba(74,159,216,0.12); }
    QLineEdit#deckIconSearch {
        background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.10); border-radius: 6px;
        color: rgba(245,249,255,0.92); font-size: 11px; padding: 6px 8px;
    }
    QPushButton#limitlessBtn {
        background: rgba(74,159,216,0.16); border: 1px solid rgba(74,159,216,0.40); border-radius: 6px;
        color: #DCEBFA; font-size: 11px; padding: 3px 10px;
    }
    QPushButton#limitlessBtn:hover { background: rgba(74,159,216,0.28); }
    QDialogButtonBox QPushButton {
        background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.16); border-radius: 6px;
        color: #E6EDF7; font-size: 11px; padding: 5px 16px; min-width: 60px;
    }
    QDialogButtonBox QPushButton:hover { background: rgba(255,255,255,0.12); }
"""


class DeckIconPickerDialog(QDialog):
    """Pick up to three Pokemon icons for a deck.

    Three slot tiles (click one to select it) above ONE search box and a
    grid of sprite results. Clicking a result - or Enter for the first one -
    fills the selected slot and moves on to the next empty slot. Names that
    aren't in the list can be looked up online; the lookup runs in the
    background, so typing never stalls.

    (Rework: the old dialog had a search box plus three editable combo boxes,
    each opening its own completer popup on every keystroke, which stole the
    keyboard focus and made typing/autofill unreliable.)
    """

    MAX_RESULTS = 60
    lookup_finished = Signal(str, bool)

    def __init__(self, owner, deck_name, choices, current_icons=None, default_icons=None):
        super().__init__(owner)
        self.owner = owner
        self.deck_name = deck_name
        self.reset_requested = False
        self.default_icons = [_normalize_sprite_name(n) for n in (default_icons or []) if n][:3]
        self.slots = [None, None, None]
        for i, name in enumerate([_normalize_sprite_name(n) for n in (current_icons or []) if n][:3]):
            self.slots[i] = name
        self.active_slot = next((i for i, v in enumerate(self.slots) if v is None), 0)
        self.names = []
        seen = set()
        for name in list(self.default_icons) + [s for s in self.slots if s] + sorted(choices or []):
            norm = _normalize_sprite_name(name)
            if norm and norm not in seen:
                seen.add(norm)
                self.names.append(norm)
        self._items_by_name = {}
        self._lookups = set()

        self.setObjectName("deckIconPickerDialog")
        self.setWindowTitle(f"{deck_name} - Icons")
        self.setModal(True)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowTitleHint |
                            Qt.WindowType.WindowCloseButtonHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumSize(520, 560)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        title = QLabel(f"{deck_name}")
        title.setObjectName("deckIconPickerTitle")
        layout.addWidget(title)
        hint = QLabel("Pick up to three icons. Select a slot, then click a Pokémon below "
                      "(or press Enter for the top result).")
        hint.setObjectName("deckIconPickerBody")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        # ── slot tiles ──
        slots_row = QHBoxLayout()
        slots_row.setSpacing(10)
        self.slot_buttons = []
        self.slot_group = QButtonGroup(self)
        self.slot_group.setExclusive(True)
        for i in range(3):
            col = QVBoxLayout()
            col.setSpacing(4)
            tile = QToolButton()
            tile.setObjectName("deckIconSlot")
            tile.setCheckable(True)
            tile.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            tile.setIconSize(QSize(44, 44))
            tile.setFixedSize(132, 84)
            tile.setCursor(Qt.CursorShape.PointingHandCursor)
            tile.clicked.connect(lambda _checked=False, slot=i: self._select_slot(slot))
            self.slot_group.addButton(tile, i)
            col.addWidget(tile, alignment=Qt.AlignmentFlag.AlignHCenter)
            remove = QPushButton("Remove")
            remove.setObjectName("deckIconSlotRemove")
            remove.setCursor(Qt.CursorShape.PointingHandCursor)
            remove.clicked.connect(lambda _checked=False, slot=i: self._clear_slot(slot))
            col.addWidget(remove, alignment=Qt.AlignmentFlag.AlignHCenter)
            slots_row.addLayout(col)
            self.slot_buttons.append((tile, remove))
        slots_row.addStretch()
        layout.addLayout(slots_row)

        # ── search + results ──
        self.search_input = QLineEdit()
        self.search_input.setObjectName("deckIconSearch")
        self.search_input.setPlaceholderText("Search Pokémon (e.g. dragapult, iron hands)…")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._refresh_results)
        self.search_input.returnPressed.connect(self._pick_first_result)
        self.search_input.installEventFilter(self)
        layout.addWidget(self.search_input)

        self.results = QListWidget()
        self.results.setObjectName("deckIconResults")
        self.results.setViewMode(QListView.ViewMode.IconMode)
        self.results.setIconSize(QSize(40, 40))
        self.results.setGridSize(QSize(108, 94))  # room for a two-line name
        self.results.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.results.setResizeMode(QListView.ResizeMode.Adjust)
        self.results.setMovement(QListView.Movement.Static)
        self.results.setUniformItemSizes(True)
        self.results.setWordWrap(True)
        self.results.itemActivated.connect(self._on_result_activated)
        self.results.itemClicked.connect(self._on_result_activated)
        layout.addWidget(self.results, stretch=1)

        self.status = QLabel("")
        self.status.setObjectName("deckIconPickerHint")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        # ── buttons ──
        buttons = QHBoxLayout()
        self.default_btn = QPushButton("Use Limitless default")
        self.default_btn.setEnabled(bool(self.default_icons))
        self.default_btn.setToolTip(", ".join(self.default_icons) if self.default_icons else "No Limitless match for this deck")
        self.default_btn.clicked.connect(self._reset_to_default)
        clear_btn = QPushButton("Clear all")
        clear_btn.clicked.connect(self._clear_all)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Save")
        save_btn.setObjectName("deckIconSave")
        save_btn.clicked.connect(self.accept)
        save_btn.setAutoDefault(False)
        for b in (self.default_btn, clear_btn):
            buttons.addWidget(b)
        buttons.addStretch()
        buttons.addWidget(cancel_btn)
        buttons.addWidget(save_btn)
        layout.addLayout(buttons)

        self.setStyleSheet("""
            QDialog#deckIconPickerDialog { background: rgb(12, 17, 26); }
            QLabel#deckIconPickerTitle { color: rgba(245,249,255,0.96); font-size: 16px; font-weight: 700; }
            QLabel#deckIconPickerBody { color: rgba(168,182,204,0.85); font-size: 11px; }
            QLabel#deckIconPickerHint { color: rgba(201,218,238,0.80); font-size: 11px; min-height: 16px; }
            QToolButton#deckIconSlot {
                background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.12);
                border-radius: 10px; color: rgba(235,242,250,0.9); font-size: 11px; padding: 4px;
            }
            QToolButton#deckIconSlot:hover { background: rgba(255,255,255,0.07); }
            QToolButton#deckIconSlot:checked {
                background: rgba(74,159,216,0.16); border: 2px solid rgba(74,159,216,0.75);
            }
            QPushButton#deckIconSlotRemove {
                background: transparent; border: none; color: rgba(255,255,255,0.45); font-size: 10px; padding: 0 6px;
            }
            QPushButton#deckIconSlotRemove:hover { color: rgba(239,83,80,0.95); }
            QPushButton#deckIconSlotRemove:disabled { color: rgba(255,255,255,0.15); }
            QLineEdit#deckIconSearch {
                background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.14);
                border-radius: 8px; color: rgba(245,249,255,0.95); font-size: 12px; padding: 7px 10px;
            }
            QLineEdit#deckIconSearch:focus { border-color: rgba(74,159,216,0.6); }
            QListWidget#deckIconResults {
                background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.10);
                border-radius: 8px; color: rgba(235,242,250,0.9); font-size: 10px; outline: none; padding: 6px;
            }
            QListWidget#deckIconResults::item { border-radius: 8px; padding: 4px; }
            QListWidget#deckIconResults::item:hover { background: rgba(255,255,255,0.07); }
            QListWidget#deckIconResults::item:selected { background: rgba(74,159,216,0.28); color: white; }
            QPushButton {
                background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.12);
                border-radius: 6px; color: rgba(255,255,255,0.88); font-size: 11px; font-weight: 600;
                min-height: 28px; padding: 3px 14px;
            }
            QPushButton:hover { background: rgba(74,159,216,0.22); border-color: rgba(74,159,216,0.45); }
            QPushButton:disabled { color: rgba(255,255,255,0.3); }
            QPushButton#deckIconSave { background: rgba(74,159,216,0.35); border-color: rgba(74,159,216,0.6); }
        """)

        self.lookup_finished.connect(self._on_lookup_finished)
        try:
            owner._sprite_downloader().downloaded.connect(self._on_sprites_downloaded)
        except Exception:
            pass
        self._refresh_slots()
        self._refresh_results()
        self.search_input.setFocus()

    def showEvent(self, event):
        super().showEvent(event)
        # Re-flow the icon grid to the dialog's real width once it's shown.
        QTimer.singleShot(0, self.results.doItemsLayout)

    # ── helpers ──
    @staticmethod
    def _display(name):
        words = (name or "").replace("/", " ").replace("-", " ").split()
        if "mega" in words[1:]:  # absol-mega -> Mega Absol, charizard-mega-x -> Mega Charizard X
            words.remove("mega")
            words.insert(0, "mega")
        return " ".join(words).title()

    def _pixmap(self, name, size):
        pixmap = self.owner._load_sprite_pixmap(name, size) if name else None
        return pixmap or self.owner._build_placeholder_sprite((name or self.deck_name)[:1], size)

    def eventFilter(self, obj, event):
        # Down arrow in the search box moves into the results grid.
        if obj is self.search_input and event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Down:
            if self.results.count():
                self.results.setFocus()
                self.results.setCurrentRow(0)
            return True
        return super().eventFilter(obj, event)

    # ── slots ──
    def _select_slot(self, slot):
        self.active_slot = slot
        self._refresh_slots()
        self.search_input.setFocus()

    def _clear_slot(self, slot):
        self.slots[slot] = None
        self.active_slot = slot
        self._refresh_slots()
        self._refresh_results()

    def _clear_all(self):
        self.slots = [None, None, None]
        self.active_slot = 0
        self._refresh_slots()
        self._refresh_results()

    def _refresh_slots(self):
        for i, (tile, remove) in enumerate(self.slot_buttons):
            name = self.slots[i]
            if name:
                tile.setIcon(QIcon(self._pixmap(name, 44)))
                tile.setText(self._display(name))
            else:
                tile.setIcon(QIcon(self.owner._build_placeholder_sprite("+", 44, accent="#2E445A")))
                tile.setText(f"Slot {i + 1} - empty")
            tile.setChecked(i == self.active_slot)
            remove.setEnabled(bool(name))
        filled = sum(1 for s in self.slots if s)
        self.status.setText(f"{filled}/3 icons chosen. Selected: slot {self.active_slot + 1}.")

    # ── results ──
    def _refresh_results(self):
        query = _normalize_sprite_name(self.search_input.text())
        self.results.clear()
        self._items_by_name = {}
        if query:
            starts = [n for n in self.names if n.startswith(query)]
            contains = [n for n in self.names if query in n and not n.startswith(query)]
            matches = starts + contains
        else:
            matches = list(self.names)
        used = {s for s in self.slots if s}
        for name in matches[:self.MAX_RESULTS]:
            label = self._display(name) + ("  ✓" if name in used else "")
            item = QListWidgetItem(QIcon(self._pixmap(name, 40)), label)
            item.setData(Qt.ItemDataRole.UserRole, ("sprite", name))
            item.setToolTip(name + (" (already chosen)" if name in used else ""))
            self.results.addItem(item)
            self._items_by_name[name] = item
        # Online lookup: after the local matches (first only when nothing
        # matches locally, so Enter picks a real result whenever there is one).
        if query and query not in self.names and len(query) >= 3:
            busy = query in self._lookups
            item = QListWidgetItem(QIcon(self.owner._build_placeholder_sprite("?", 40, accent="#3B4B63")),
                                   "Searching…" if busy else f'Find "{query}" online')
            item.setData(Qt.ItemDataRole.UserRole, ("lookup", query))
            item.setToolTip("Look this Pokémon up on the sprite server")
            self.results.addItem(item)

    def _on_sprites_downloaded(self, names):
        for name in names:
            item = self._items_by_name.get(_normalize_sprite_name(name))
            if item is not None:
                item.setIcon(QIcon(self._pixmap(item.data(Qt.ItemDataRole.UserRole)[1], 40)))
        self._refresh_slots()

    def _pick_first_result(self):
        if self.results.count():
            self._on_result_activated(self.results.item(0))

    def _on_result_activated(self, item):
        if item is None:
            return
        kind, name = item.data(Qt.ItemDataRole.UserRole)
        if kind == "lookup":
            self._lookup_online(name)
        else:
            self._pick(name)

    def _pick(self, name):
        if name in self.slots:
            self.status.setText(f"{self._display(name)} is already in slot {self.slots.index(name) + 1}.")
            return
        self.slots[self.active_slot] = name
        empties = [i for i, v in enumerate(self.slots) if v is None]
        later = [i for i in empties if i > self.active_slot]
        self.active_slot = (later or empties or [self.active_slot])[0]
        self._refresh_slots()
        self._refresh_results()
        self.search_input.selectAll()
        self.search_input.setFocus()

    # ── online lookup (background) ──
    def _lookup_online(self, name):
        if name in self._lookups:
            return
        self._lookups.add(name)
        self.status.setText(f'Looking up "{name}"…')
        self._refresh_results()

        def worker():
            try:
                ok = bool(_fetch_sprite_to_cache(name))
            except Exception:
                ok = False
            self.lookup_finished.emit(name, ok)

        threading.Thread(target=worker, name="SpriteLookup", daemon=True).start()

    def _on_lookup_finished(self, name, ok):
        self._lookups.discard(name)
        if ok:
            if name not in self.names:
                self.names.append(name)
            self._pick(name)
            self.status.setText(f"Found {self._display(name)}.")
        else:
            self._refresh_results()
            self.status.setText(f'No sprite found for "{name}". Check the spelling, e.g. "iron-hands" or "charizard".')

    def _reset_to_default(self):
        self.reset_requested = True
        self.reject()

    def chosen_icons(self):
        return [s for s in self.slots if s]


class MetaTableItem(QTableWidgetItem):
    """QTableWidgetItem that sorts using an optional numeric/text payload."""

    def __lt__(self, other):
        if isinstance(other, QTableWidgetItem):
            left = self.data(Qt.ItemDataRole.UserRole)
            right = other.data(Qt.ItemDataRole.UserRole)
            if left is not None and right is not None:
                try:
                    return left < right
                except Exception:
                    return str(left) < str(right)
        return super().__lt__(other)


def _console_python():
    """python.exe (not pythonw.exe) so debug tools get a visible console."""
    exe = sys.executable or "python"
    if exe.lower().endswith("pythonw.exe"):
        candidate = exe[: -len("pythonw.exe")] + "python.exe"
        if os.path.exists(candidate):
            return candidate
    return exe


_RUNNING_THREADS = set()


class MatchupItem(QTableWidgetItem):
    """A matrix cell whose hover card is made the first time it's asked for
    (tip_maker), since each one renders a small picture."""

    tip_maker = None

    def data(self, role):
        if role == Qt.ItemDataRole.ToolTipRole and self.tip_maker is not None:
            maker, self.tip_maker = self.tip_maker, None
            self.setToolTip(maker())
        return super().data(role)


def _count_text(value):
    """A game count: whole numbers plainly (1,234), weighted ones with a decimal (0.4)."""
    value = float(value or 0)
    if 0 < value < 0.05:
        return "<0.1"
    return f"{value:,.0f}" if abs(value - round(value)) < 0.05 else f"{value:,.1f}"


def _ago(timestamp):
    """'just now', '25 min ago', '3 h ago', '2 days ago' (or '?')."""
    if not timestamp:
        return "?"
    seconds = max(0, time.time() - float(timestamp))
    if seconds < 90:
        return "just now"
    if seconds < 3600:
        return f"{seconds / 60:.0f} min ago"
    if seconds < 2 * 86400:
        return f"{seconds / 3600:.0f} h ago"
    return f"{seconds / 86400:.0f} days ago"


def _start_thread(thread, priority=None):
    """Start a QThread and keep a strong reference until it finishes.

    Fetchers used to live only on the StatsWindow; closing the window
    mid-fetch destroyed a running QThread and aborted the process (BUG-022).
    """
    _RUNNING_THREADS.add(thread)
    thread.finished.connect(lambda t=thread: _RUNNING_THREADS.discard(t))
    if priority is None:
        thread.start()
    else:
        thread.start(priority)
    return thread


class CallFetcher(QThread):
    """Run one blocking call off the UI thread; done(token, result or exception)."""
    done = Signal(int, object)

    def __init__(self, token, fn):
        super().__init__()
        self.token = token
        self.fn = fn

    def run(self):
        try:
            result = self.fn()
        except Exception as exc:  # shown in the view's status line
            result = exc
        self.done.emit(self.token, result)


class MetaFetcher(QThread):
    """Background thread for fetching meta data from web sources.
    Caches results to disk for 1 hour to avoid hammering APIs."""
    data_ready = Signal(str, object)  # (source_name, data)
    error = Signal(str, str)           # (source_name, error_message)

    CACHE_TTL = 3600  # 1 hour
    CACHE_SCHEMA_VERSION = 3  # v3 = unified meta sheet (meta_sources.py)

    def __init__(self, source, parent=None, force=False, trickle=False):
        super().__init__(parent)
        self.source = source  # 'limitless_standard', 'limitless_pocket', 'trainerhill'
        self.force = force or trickle  # skip the 1 h cache (e.g. after changing weights)
        self.trickle = trickle  # background refresh: only a few new events per run
        self.session = _build_retry_session() if REQUESTS_AVAILABLE else None

    def run(self):
        try:
            cache_file = os.path.join(BASE_DIR, f".meta_cache_{self.source}.json")
            # Use cache if fresh enough
            if os.path.exists(cache_file) and not self.force:
                age = time.time() - os.path.getmtime(cache_file)
                if age < self.CACHE_TTL:
                    with open(cache_file, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    if self._is_cache_usable(data):
                        self.data_ready.emit(self.source, data)
                        return

            if self.source == 'limitless_standard':
                # Unified, weighted sheet: online + in-person + Japan, by era.
                from meta_sources import build_meta_sheet, make_session
                data = build_meta_sheet(make_session(), trickle=self.trickle)
                try:
                    self._prefetch_sprite_icons(data.get("rows", [])[:25])
                except Exception:
                    pass
            elif self.source == 'limitless_pocket':
                data = self._fetch_limitless()
            else:
                self.error.emit(self.source, f"Unknown source: {self.source}")
                return

            # Cache result
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False)

            self.data_ready.emit(self.source, data)

        except Exception as e:
            self.error.emit(self.source, str(e))

    def _is_cache_usable(self, data):
        rows = data.get("rows", [])
        if self.source in ("limitless_standard", "limitless_pocket"):
            if int(data.get("schema_version", 0) or 0) < self.CACHE_SCHEMA_VERSION:
                return False
        return isinstance(rows, list)

    def _get_json(self, url, *, params=None, timeout=20):
        response = self.session.get(url, params=params, timeout=timeout)
        response.raise_for_status()
        return response.json()

    def _prefetch_sprite_icons(self, rows):
        os.makedirs(META_ICON_CACHE_DIR, exist_ok=True)
        seen = set()
        for row in rows:
            for sprite_name in row.get("icons", [])[:3]:
                if not sprite_name or sprite_name in seen:
                    continue
                seen.add(sprite_name)
                self._ensure_sprite_cached(sprite_name)

    def _ensure_sprite_cached(self, sprite_name):
        return _fetch_sprite_to_cache(sprite_name, self.session)

    def _parse_limitless_record_text(self, text):
        if not text:
            return None
        match = re.search(
            r"([\d,]+)\s+wins\s+\(([\d.]+)%\)\s*-\s*([\d,]+)\s+losses(?:\s*-\s*([\d,]+)\s+ties)?",
            text,
            flags=re.IGNORECASE,
        )
        if not match:
            return None
        wins = int(match.group(1).replace(",", ""))
        raw_pct = float(match.group(2))
        losses = int(match.group(3).replace(",", ""))
        ties = int((match.group(4) or "0").replace(",", ""))
        return {
            "wins": wins,
            "losses": losses,
            "ties": ties,
            "raw_page_win_pct": raw_pct,
        }

    def _fetch_limitless_deck_record(self, deck_url):
        if not deck_url:
            return None
        try:
            response = self.session.get(deck_url, timeout=20)
            response.raise_for_status()
            soup = BeautifulSoup(response.text, "html.parser") if BeautifulSoup else None
            score_text = ""
            if soup is not None:
                score_node = soup.select_one(".score")
                if score_node is not None:
                    score_text = score_node.get_text(" ", strip=True)
            if not score_text:
                match = re.search(r'<div class="score">([^<]+)</div>', response.text, flags=re.IGNORECASE)
                if match:
                    score_text = match.group(1).strip()
            return self._parse_limitless_record_text(score_text)
        except Exception:
            return None

    def _enrich_limitless_rows_with_deck_records(self, rows):
        targets = [(index, row) for index, row in enumerate(rows) if row.get("deck_url")]
        if not targets:
            return
        max_workers = max(1, min(8, len(targets)))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_map = {
                executor.submit(self._fetch_limitless_deck_record, row.get("deck_url")): (index, row)
                for index, row in targets
            }
            for future in as_completed(future_map):
                index, row = future_map[future]
                try:
                    record = future.result()
                except Exception:
                    record = None
                if not record:
                    continue
                summary = win_rate_posterior(
                    record.get("wins", 0),
                    record.get("losses", 0),
                    record.get("ties", 0),
                    prior_strength=SIMPLE_PRIOR_GAMES,
                )
                rows[index].update({
                    "wins": record.get("wins", 0),
                    "losses": record.get("losses", 0),
                    "ties": record.get("ties", 0),
                    "win_pct": round((summary.get("observed") or 0.0) * 100.0, 1),
                    "raw_page_win_pct": record.get("raw_page_win_pct", 0.0),
                    "bayes_win_pct": round(summary["mean"] * 100.0, 1),
                    "ci_low_pct": round(summary["low"] * 100.0, 1),
                    "ci_high_pct": round(summary["high"] * 100.0, 1),
                    "prob_above_even_pct": round(summary["p_above_even"] * 100.0, 1),
                    "confidence_label": confidence_tier(summary["low"], summary["high"])[1],
                    "record_source": "deck_page",
                })

    def _fetch_limitless(self):
        """Aggregate deck stats from Limitless tournament standings with icon support."""
        game = "PTCG" if self.source == "limitless_standard" else "PTCGP"
        params = {"game": game, "limit": 30}
        if game == "PTCG":
            params["format"] = "Standard"
        tournaments = self._get_json("https://play.limitlesstcg.com/api/tournaments", params=params, timeout=20)

        deck_stats = {}
        processed = 0
        total_entries = 0
        for t in tournaments[:15]:  # top 15 most recent
            tid = t.get('id')
            if not tid:
                continue
            try:
                standings = self._get_json(f"https://play.limitlesstcg.com/api/tournaments/{tid}/standings", timeout=20)
                total_entries += len(standings)
                for player in standings:
                    deck = player.get('deck', {})
                    deck_name = None
                    deck_id = None
                    deck_icons = []
                    if isinstance(deck, dict):
                        deck_name = deck.get('name') or deck.get('id')
                        deck_id = deck.get("id") or deck_name
                        deck_icons = deck.get("icons") or []
                    elif isinstance(deck, str):
                        deck_name = deck
                        deck_id = deck
                    if not deck_name:
                        continue
                    record = player.get('record', {})
                    w = int(record.get('wins', 0) if isinstance(record, dict) else 0)
                    l = int(record.get('losses', 0) if isinstance(record, dict) else 0)
                    t_draw = 0
                    if isinstance(record, dict):
                        t_draw = int(
                            record.get('ties', 0)
                            or record.get('draws', 0)
                            or record.get('tie', 0)
                        )
                    key = deck_id or deck_name
                    if key not in deck_stats:
                        deck_stats[key] = {
                            "id": deck_id,
                            "deck": deck_name,
                            "icons": deck_icons,
                            "count": 0,
                            "wins": 0,
                            "losses": 0,
                            "ties": 0,
                            "deck_url": f"https://play.limitlesstcg.com/decks/{deck_id}?game={game}" if deck_id else None,
                        }
                    deck_stats[key]["count"] += 1
                    deck_stats[key]["wins"] += w
                    deck_stats[key]["losses"] += l
                    deck_stats[key]["ties"] += t_draw
                processed += 1
            except Exception:
                continue

        total = sum(d['count'] for d in deck_stats.values()) or 1
        rows = []
        for stats in deck_stats.values():
            c = stats['count']
            w = stats['wins']
            l = stats['losses']
            t = stats.get("ties", 0)
            summary = win_rate_posterior(w, l, t, prior_strength=SIMPLE_PRIOR_GAMES)
            win_pct = round((summary.get("observed") or 0.0) * 100, 1)
            rows.append({
                'id': stats.get("id"),
                'deck': stats['deck'],
                'icons': stats.get("icons") or [],
                'count': c,
                'share': round(c / total * 100, 1),
                'wins': w,
                'losses': l,
                'ties': t,
                'win_pct': win_pct,
                'bayes_win_pct': round(summary["mean"] * 100.0, 1),
                'ci_low_pct': round(summary["low"] * 100.0, 1),
                'ci_high_pct': round(summary["high"] * 100.0, 1),
                'prob_above_even_pct': round(summary["p_above_even"] * 100.0, 1),
                'confidence_label': confidence_tier(summary["low"], summary["high"])[1],
                'deck_url': stats.get("deck_url"),
                'record_source': 'recent_tournaments',
            })
        rows.sort(key=lambda x: x['count'], reverse=True)
        self._enrich_limitless_rows_with_deck_records(rows)
        self._prefetch_sprite_icons(rows[:25])
        return {
            'schema_version': self.CACHE_SCHEMA_VERSION,
            'rows': rows,
            'tournaments_processed': processed,
            'total_entries': total_entries,
            'fetched_at': time.time(),
        }


class TitleBarButton(QPushButton):
    """Title-bar button with a painted icon (font glyphs for maximize /
    restore render as boxes on some systems)."""

    def __init__(self, kind, parent=None):
        super().__init__("", parent)
        self.kind = kind
        self.setObjectName("minBtn")
        self.setFixedSize(22, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_kind(self, kind):
        self.kind = kind
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        alpha = 240 if self.underMouse() else 185
        pen = QPen(QColor(255, 255, 255, alpha), 1.3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        c = QPointF(self.width() / 2.0, self.height() / 2.0)
        if self.kind == "max":
            painter.drawRoundedRect(QRectF(c.x() - 5, c.y() - 5, 10, 10), 2, 2)
        elif self.kind == "restore":
            painter.drawRoundedRect(QRectF(c.x() - 5, c.y() - 2.5, 7.5, 7.5), 1.6, 1.6)
            painter.drawPolyline([QPointF(c.x() - 2.5, c.y() - 4), QPointF(c.x() - 2.5, c.y() - 5.5),
                                  QPointF(c.x() + 5, c.y() - 5.5), QPointF(c.x() + 5, c.y() + 2),
                                  QPointF(c.x() + 3.5, c.y() + 2)])
        elif self.kind == "up":  # open again (from a collapsed pill)
            painter.drawPolyline([QPointF(c.x() - 4.5, c.y() + 2), QPointF(c.x(), c.y() - 2.5),
                                  QPointF(c.x() + 4.5, c.y() + 2)])
        elif self.kind == "close":
            painter.drawLine(QPointF(c.x() - 4, c.y() - 4), QPointF(c.x() + 4, c.y() + 4))
            painter.drawLine(QPointF(c.x() + 4, c.y() - 4), QPointF(c.x() - 4, c.y() + 4))
        else:  # "min": back to the overlay / collapse
            painter.drawPolyline([QPointF(c.x() - 4.5, c.y() - 2), QPointF(c.x(), c.y() + 2.5),
                                  QPointF(c.x() + 4.5, c.y() - 2)])
        painter.end()


class ResizeGhost(QWidget):
    """The outline of a window's new size while a top or left edge is dragged."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

    def paintEvent(self, _event):
        from PySide6.QtGui import QFont
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(74, 159, 216, 230), 2))
        p.setBrush(QColor(10, 14, 20, 70))
        p.drawRoundedRect(rect, 12, 12)
        font = QFont(theme.family("ui"), 10)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(230, 238, 246, 220))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, f"{self.width()} × {self.height()}")
        p.end()


class FramelessChrome(QObject):
    """Moves and resizes a frameless window.

    Drag the title bar or the empty strip beside the tabs to move; drag any
    edge or the corner grip to resize; double-click the title bar (or F11) to
    expand. Uses the OS move/resize loop when available (smooth, multi-monitor
    aware) and falls back to manual geometry updates.

    A top or left edge moves the window's corner too, and on Windows a
    translucent window redraws violently while that happens (the old picture
    lands at the new position, then everything repaints). So those edges
    drag an outline (ResizeGhost) and the window resizes once, on release."""

    EDGE = 7

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.manual = None  # ("move", offset) | ("resize", edges, start_global, start_geometry)
        self._cursor_shape = None
        self._hover_timer = QTimer(self)
        self._hover_timer.setInterval(60)
        self._hover_timer.timeout.connect(self._update_hover_cursor)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    # hover cursor: polled, because child widgets swallow mouse-move events
    def start(self):
        self._hover_timer.start()

    def stop(self):
        self._hover_timer.stop()
        self._set_cursor(None)

    def busy(self):
        return self.manual is not None

    def edges_at(self, global_pos):
        win = self.window
        edges = Qt.Edge(0)
        if getattr(win, "_expanded", False) or getattr(win, "_no_resize", False) or not win.isVisible():
            return edges
        local = win.mapFromGlobal(global_pos)
        x, y, w, h = local.x(), local.y(), win.width(), win.height()
        if not (-1 <= x <= w and -1 <= y <= h):
            return edges
        if x <= self.EDGE:
            edges |= Qt.Edge.LeftEdge
        elif x >= w - self.EDGE:
            edges |= Qt.Edge.RightEdge
        if y <= self.EDGE:
            edges |= Qt.Edge.TopEdge
        elif y >= h - self.EDGE:
            edges |= Qt.Edge.BottomEdge
        return edges

    @staticmethod
    def cursor_for(edges):
        left, right = Qt.Edge.LeftEdge in edges, Qt.Edge.RightEdge in edges
        top, bottom = Qt.Edge.TopEdge in edges, Qt.Edge.BottomEdge in edges
        if (left and top) or (right and bottom):
            return Qt.CursorShape.SizeFDiagCursor
        if (right and top) or (left and bottom):
            return Qt.CursorShape.SizeBDiagCursor
        if left or right:
            return Qt.CursorShape.SizeHorCursor
        if top or bottom:
            return Qt.CursorShape.SizeVerCursor
        return None

    def _set_cursor(self, shape):
        if shape == self._cursor_shape:
            return
        if self._cursor_shape is not None:
            QApplication.restoreOverrideCursor()
        if shape is not None:
            QApplication.setOverrideCursor(QCursor(shape))
        self._cursor_shape = shape

    def _update_hover_cursor(self):
        if self.manual is not None:
            return
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return
        app = QApplication.instance()
        if app is not None and app.activePopupWidget() is not None:
            self._set_cursor(None)
            return
        self._set_cursor(self.cursor_for(self.edges_at(QCursor.pos())))

    def is_drag_area(self, obj, pos):
        win = self.window
        if obj is getattr(win, "title_bar", None):
            return True
        tabs = getattr(win, "tab_widget", None)
        if tabs is None:
            return False
        bar = tabs.tabBar()
        if obj is tabs:  # the strip right of the last tab
            return pos.y() <= bar.geometry().bottom()
        if obj is bar:
            return bar.tabAt(pos.toPoint() if hasattr(pos, "toPoint") else pos) < 0
        return False

    def begin_move(self, global_pos):
        win = self.window
        if getattr(win, "_expanded", False):
            # Pull the window out of the expanded state under the cursor, like Windows does.
            frac = (global_pos.x() - win.x()) / max(1.0, float(win.width()))
            grab_y = global_pos.y() - win.y()
            win.set_expanded(False)
            win.move(int(global_pos.x() - frac * win.width()), int(global_pos.y() - min(grab_y, 16)))
        handle = win.windowHandle()
        if handle is not None and handle.startSystemMove():
            return
        self.manual = ("move", global_pos - win.frameGeometry().topLeft())

    def begin_resize(self, edges, global_pos):
        win = self.window
        if Qt.Edge.LeftEdge in edges or Qt.Edge.TopEdge in edges:
            self.manual = ("ghost", edges, global_pos, QRect(win.geometry()))
            ghost = getattr(self, "_ghost", None) or ResizeGhost()
            self._ghost = ghost
            ghost.setGeometry(win.geometry())
            ghost.show()
            ghost.raise_()
            return
        handle = win.windowHandle()
        if handle is not None and handle.startSystemResize(edges):
            return
        self.manual = ("resize", edges, global_pos, QRect(win.geometry()))

    def _resized_rect(self, global_pos):
        win = self.window
        _, edges, start, geo = self.manual
        delta = global_pos - start
        left, top, right, bottom = geo.left(), geo.top(), geo.right(), geo.bottom()
        if Qt.Edge.LeftEdge in edges:
            left = min(left + delta.x(), right - win.minimumWidth() + 1)
        if Qt.Edge.RightEdge in edges:
            right = max(right + delta.x(), left + win.minimumWidth() - 1)
        if Qt.Edge.TopEdge in edges:
            top = min(top + delta.y(), bottom - win.minimumHeight() + 1)
        if Qt.Edge.BottomEdge in edges:
            bottom = max(bottom + delta.y(), top + win.minimumHeight() - 1)
        return QRect(QPoint(left, top), QPoint(right, bottom))

    def _manual_update(self, global_pos):
        win = self.window
        if self.manual[0] == "move":
            win.move(global_pos - self.manual[1])
        elif self.manual[0] == "ghost":
            self._ghost.setGeometry(self._resized_rect(global_pos))
        else:
            win.setGeometry(self._resized_rect(global_pos))

    def _finish_manual(self, global_pos):
        if self.manual[0] == "ghost":
            rect = self._resized_rect(global_pos)
            self._ghost.hide()
            self.window.setGeometry(rect)  # one resize, not one per mouse move
        self.manual = None

    def eventFilter(self, obj, event):
        et = event.type()
        if et not in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove,
                      QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick):
            return False
        if self.manual is not None:
            if et == QEvent.Type.MouseMove:
                if self.manual[0] == "ghost" and not (event.buttons() & Qt.MouseButton.LeftButton):
                    self._finish_manual(event.globalPosition().toPoint())  # released outside: settle here
                    return True
                self._manual_update(event.globalPosition().toPoint())
                return True
            if et == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                self._finish_manual(event.globalPosition().toPoint())
                save = getattr(self.window, "save_window_geometry", None)
                if save is not None:
                    save()
                return True
            return False
        if not isinstance(obj, QWidget) or obj.window() is not self.window:
            return False
        if event.button() != Qt.MouseButton.LeftButton:
            return False
        global_pos = event.globalPosition().toPoint()
        if et == QEvent.Type.MouseButtonPress:
            if obj is getattr(self.window, "resize_handle", None):
                self.begin_resize(Qt.Edge.RightEdge | Qt.Edge.BottomEdge, global_pos)
                return True
            edges = self.edges_at(global_pos)
            if edges:
                self.begin_resize(edges, global_pos)
                return True
            if self.is_drag_area(obj, event.position()):
                self.begin_move(global_pos)
                return True
        elif et == QEvent.Type.MouseButtonDblClick and self.is_drag_area(obj, event.position()):
            toggle = getattr(self.window, "toggle_fullscreen", None)
            if toggle is not None:
                toggle()
                return True
        return False


class MenuRichLabel(QLabel):
    """A QMenu row with rich text (e.g. a lighter italic "beta"), styled and
    clickable like a normal item (use it in a QWidgetAction)."""

    clicked = Signal()

    def __init__(self, html, parent=None):
        super().__init__(html, parent)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setStyleSheet("QLabel { color: #E6ECF5; font-size: 11px; padding: 6px 22px 6px 14px;"
                           " background: transparent; }"
                           "QLabel:hover { background: rgba(74,159,216,0.28); }")

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)


class _RadioDot(QWidget):
    """The round selector on a ChoiceCard (painted, so it matches the app's blue)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(18, 18)
        self.on = False

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        c = QPointF(9, 9)
        p.setPen(QPen(QColor(74, 159, 216) if self.on else QColor(255, 255, 255, 90), 1.4))
        p.setBrush(QColor(74, 159, 216, 40) if self.on else Qt.BrushStyle.NoBrush)
        p.drawEllipse(c, 7.5, 7.5)
        if self.on:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(74, 159, 216))
            p.drawEllipse(c, 3.8, 3.8)
        p.end()


class ChoiceCard(QFrame):
    """One option of a choice, as a card: a radio dot, a title and a line
    saying what it does; the chosen card lights up and shows its `body`
    (the field that goes with it). Click anywhere on it to choose it."""

    picked = Signal()

    STYLE = ("QFrame#choiceCard { background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.10);"
             " border-radius: 8px; }"
             "QFrame#choiceCard:hover { background: rgba(255,255,255,0.055); }"
             "QFrame#choiceCard[on=\"true\"] { background: rgba(74,159,216,0.10);"
             " border: 1px solid rgba(74,159,216,0.70); }"
             "QLabel#choiceTitle { color: #FFFFFF; font-size: 13px; font-weight: 700; background: transparent; }"
             "QLabel#choiceSub { color: rgba(168,182,204,0.85); font-size: 11px; background: transparent; }")

    def __init__(self, title, subtitle="", parent=None):
        super().__init__(parent)
        self.setObjectName("choiceCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(self.STYLE)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(10)
        self.dot = _RadioDot()
        head.addWidget(self.dot, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(1)
        self.title = QLabel(title)
        self.title.setObjectName("choiceTitle")
        self.sub = QLabel(subtitle)
        self.sub.setObjectName("choiceSub")
        self.sub.setWordWrap(True)
        self.sub.setVisible(bool(subtitle))
        text.addWidget(self.title)
        text.addWidget(self.sub)
        head.addLayout(text, 1)
        outer.addLayout(head)
        self.body_widget = QWidget()
        self.body = QVBoxLayout(self.body_widget)
        self.body.setContentsMargins(28, 0, 0, 0)
        self.body.setSpacing(6)
        outer.addWidget(self.body_widget)
        self.body_widget.setVisible(False)
        self._on = False

    def isChecked(self):
        return self._on

    def setChecked(self, on):
        self._on = bool(on)
        self.dot.on = self._on
        self.dot.update()
        self.setProperty("on", "true" if self._on else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.body_widget.setVisible(self._on and self.body.count() > 0)

    def set_subtitle(self, text):
        self.sub.setText(text)
        self.sub.setVisible(bool(text))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled() and not self._on:
            self.picked.emit()
        super().mousePressEvent(event)


class PillLoader(QWidget):
    """The waiting pill's animation (GlassPanel.open_as_toast(loading=True)):
    a spinning arc where the dot was and a soft light sweeping along the
    pill's bottom edge, until done() turns the arc into a green check with a
    small pop. Click-through: the pill under it keeps its clicks and drag."""

    BLUE = QColor(107, 182, 232)
    GREEN = QColor(102, 187, 106)

    def __init__(self, pill, spinner_x=12):
        super().__init__(pill)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.spinner_x = spinner_x
        self._t = 0.0          # seconds since start (drives spin and sweep)
        self._done = 0.0       # 0 waiting -> 1 checked
        self._clock = QElapsedTimer()
        self._clock.start()
        self._tick = QTimer(self)
        self._tick.setInterval(16)
        self._tick.timeout.connect(self._advance)
        self._done_anim = QVariantAnimation(self)
        self._done_anim.setDuration(520)
        curve = QEasingCurve(QEasingCurve.Type.OutBack)
        curve.setOvershoot(2.2)
        self._done_anim.setEasingCurve(curve)
        self._done_anim.valueChanged.connect(self._set_done)

    def start(self):
        self._done_anim.stop()
        self._done = 0.0
        self._clock.restart()
        self._tick.start()
        self.show()
        self.raise_()

    def stop(self):
        self._tick.stop()
        self.hide()

    def done(self):
        self._done_anim.stop()
        self._done_anim.setStartValue(0.0)
        self._done_anim.setEndValue(1.0)
        self._done_anim.start()

    def _set_done(self, value):
        self._done = float(value)
        self.update()

    def _advance(self):
        self._t = self._clock.elapsed() / 1000.0
        if self._done >= 1.0 and self._done_anim.state() != QVariantAnimation.State.Running:
            self._tick.stop()
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        h = self.height()
        cx, cy, r = self.spinner_x + 6, h / 2, 6.0
        waiting = max(0.0, 1.0 - self._done)
        # sweep: a light gliding along the bottom edge (fades out once done)
        if waiting > 0.01:
            span = self.width() * 0.32
            phase = (self._t * 0.55) % 1.0
            x = -span + (self.width() + span) * (phase * phase * (3 - 2 * phase))
            grad = QLinearGradient(x, 0, x + span, 0)
            glow = QColor(self.BLUE)
            glow.setAlphaF(0.0)
            grad.setColorAt(0.0, glow)
            glow.setAlphaF(0.85 * waiting)
            grad.setColorAt(0.5, glow)
            glow.setAlphaF(0.0)
            grad.setColorAt(1.0, glow)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(14, h - 3.2, self.width() - 28, 1.8), 0.9, 0.9)
        # spinner: a faint track and an arc that breathes as it turns
        if waiting > 0.01:
            track = QColor(self.BLUE)
            track.setAlphaF(0.18 * waiting)
            p.setPen(QPen(track, 2.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), r, r)
            arc = QColor(self.BLUE)
            arc.setAlphaF(waiting)
            pen = QPen(arc, 2.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            start = -(self._t * 300.0) % 360.0
            length = 70 + 150 * (0.5 + 0.5 * math.sin(self._t * 3.2))
            p.drawArc(QRectF(cx - r, cy - r, 2 * r, 2 * r), int(start * 16), int(length * 16))
        # done: a green disc pops in with a check
        if self._done > 0.01:
            scale = self._done
            disc = QColor(self.GREEN)
            disc.setAlphaF(min(1.0, self._done))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(disc)
            p.drawEllipse(QPointF(cx, cy), 7.2 * scale, 7.2 * scale)
            check = QPen(QColor(16, 22, 30), 2.0)
            check.setCapStyle(Qt.PenCapStyle.RoundCap)
            check.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(check)
            path = QPainterPath()
            path.moveTo(cx - 3.2 * scale, cy + 0.2 * scale)
            path.lineTo(cx - 0.9 * scale, cy + 2.5 * scale)
            path.lineTo(cx + 3.4 * scale, cy - 2.6 * scale)
            p.drawPath(path)
        p.end()


class GlassPanel(QWidget):
    """A tool window that looks and behaves like the dashboard: the same glass
    surface, stylesheet and opacity slider, frameless, always on top, dragged
    by its title bar and resized from any edge. Non-modal, so the dashboard
    and the game stay usable while it's open.

    The ▾ button collapses it to a small pill that floats over the game (click
    it to bring the panel back; drag to move). `content` is the body widget.
    """

    PILL_H = 34

    def __init__(self, owner, title, size=(460, 440), pill_text="", flags=None):
        super().__init__(None, flags or (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                                         | Qt.WindowType.Tool))
        self.owner = owner
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setWindowTitle(title)
        self.setMinimumSize(320, 220)
        self._collapsed = False
        self._full_geometry = None
        self._closing_callbacks = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.container = GlassFrame()
        self.container.setObjectName("glassContainer")
        outer.addWidget(self.container)
        col = QVBoxLayout(self.container)
        col.setContentsMargins(1, 1, 1, 1)
        col.setSpacing(0)

        self.title_bar = QFrame()
        self.title_bar.setObjectName("titleBar")
        self.title_bar.setFixedHeight(32)
        bar = QHBoxLayout(self.title_bar)
        bar.setContentsMargins(14, 0, 10, 0)
        bar.setSpacing(8)
        self.title_label = QLabel(title.upper())
        self.title_label.setObjectName("panelTitle")
        bar.addWidget(self.title_label)
        bar.addStretch()
        collapse = TitleBarButton("min")
        collapse.setToolTip("Minimize to a pill (keeps working while you're in the game)")
        collapse.clicked.connect(self.collapse)
        bar.addWidget(collapse)
        close = TitleBarButton("close")
        close.setToolTip("Close (Esc)")
        close.clicked.connect(self.close)
        bar.addWidget(close)
        col.addWidget(self.title_bar)

        self.content = QWidget()
        self.content.setObjectName("panelContent")
        col.addWidget(self.content, 1)

        # collapsed state
        self.pill = QFrame(self)
        self.pill.setObjectName("panelPill")
        pill_row = QHBoxLayout(self.pill)
        pill_row.setContentsMargins(12, 0, 8, 0)
        pill_row.setSpacing(8)
        self.pill_dot = QLabel("●")
        self.pill_dot.setObjectName("pillDot")
        pill_row.addWidget(self.pill_dot)
        self.pill_label = QLabel(pill_text or title)
        self.pill_label.setObjectName("pillText")
        pill_row.addWidget(self.pill_label, 1)
        expand = TitleBarButton("up")
        expand.setToolTip("Open")
        expand.clicked.connect(self.expand)
        pill_row.addWidget(expand)
        pill_close = TitleBarButton("close")
        pill_close.setToolTip("Close")
        pill_close.clicked.connect(self.close)
        pill_row.addWidget(pill_close)
        self.pill.hide()
        for widget in (self.pill, self.pill_dot, self.pill_label):
            widget.installEventFilter(self)
        self._pill_press = None
        self._pulse = QTimer(self)
        self._pulse.setInterval(650)
        self._pulse.timeout.connect(self._pulse_dot)
        self._pulse_on = True

        self.chrome = FramelessChrome(self)
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.close)
        self.resize(*size)
        self.apply_theme()
        panels = getattr(owner, "_glass_panels", None)
        if panels is not None:
            panels.append(self)

    # ── theme: follow the dashboard (styles + opacity slider) ──
    def apply_theme(self):
        scale = getattr(self.owner, "surface_opacity_scale", 1.0)
        self.container.set_scale(scale)
        self.setStyleSheet((self.owner.styleSheet() if self.owner is not None else "") + self.PANEL_STYLE
                           + getattr(self, "extra_style", ""))

    PANEL_STYLE = """
        QLabel#panelTitle { color: rgba(236,242,252,0.78); font-size: 10px; font-weight: 700;
                            letter-spacing: 1.5px; background: transparent; }
        QWidget#panelContent { background: transparent; }
        QFrame#panelPill { background: rgba(16,20,28,0.94); border: 1px solid rgba(74,159,216,0.45);
                           border-radius: 16px; }
        QLabel#pillText { color: rgba(236,242,252,0.92); font-size: 11px; font-weight: 600; background: transparent; }
        QLabel#pillDot { color: #6BB6E8; font-size: 10px; background: transparent; }
    """

    def add_style(self, css):
        self.extra_style = getattr(self, "extra_style", "") + css
        self.apply_theme()

    # ── show / position ──
    def open_panel(self):
        self.open_panel_geometry()
        self.show()
        self.raise_()
        self.activateWindow()

    def open_as_toast(self, text, loading=False):
        """Start as the pill in the screen's bottom-right corner, without
        taking focus from the game; click it to open the panel. loading: an
        animated wait (PillLoader and cycling dots) instead of the blinking
        dot, until set_pill_text(..., found=True)."""
        self.open_panel_geometry()
        if loading:
            self._start_loading()
        overlay = self._hud_overlay()
        # Over the game: a notice above the mini HUD, in the HUD's stack
        # (hud_stack.py) with the other cards and under the chat.
        self._hud_home = overlay is not None
        self.set_pill_text(text)
        self.collapse()
        if overlay is None:
            area = self._screen_area()
            margin = 16
            self.move(area.right() - self.width() - margin + 1, area.bottom() - self.height() - margin + 1)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.show()
        self.raise_()
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        self._restack_hud()

    def _hud_overlay(self):
        """The mini HUD this dashboard lives in, when it's up over the game."""
        overlay = getattr(self.owner, "parent_overlay", None)
        try:
            if overlay is not None and overlay.isVisible() and hasattr(overlay, "restack_hud"):
                return overlay
        except RuntimeError:
            pass
        return None

    def _restack_hud(self):
        overlay = getattr(self.owner, "parent_overlay", None)
        try:
            if overlay is not None and hasattr(overlay, "restack_hud"):
                overlay.restack_hud()
        except RuntimeError:
            pass

    def reposition(self, anchor):
        """hud_stack.layout: the pill's bottom-right corner at anchor."""
        if self._collapsed:
            self.move(int(anchor[0] - self.width()), int(anchor[1] - self.height()))

    def open_panel_geometry(self):
        """Centred on the dashboard when it's open, else on the game."""
        owner = self.owner
        if owner is not None and owner.isVisible() and not owner.isMinimized():
            area = owner.geometry()
        else:
            area = self._game_area()
        self.move(area.x() + (area.width() - self.width()) // 2, area.y() + (area.height() - self.height()) // 2)

    def _game_area(self):
        from hud_stack import game_logical_rect
        return game_logical_rect() or self._screen_area()

    def _screen_area(self):
        screen = QGuiApplication.screenAt(self.geometry().center()) or QGuiApplication.primaryScreen()
        return screen.availableGeometry() if screen else QRect(0, 0, 1280, 800)

    def on_close(self, callback):
        self._closing_callbacks.append(callback)

    def _start_loading(self):
        loader = getattr(self, "_loader", None)
        if loader is None:
            self._loader = loader = PillLoader(self.pill)
            self._dots = QTimer(self)
            self._dots.setInterval(420)
            self._dots.timeout.connect(self._step_dots)
        self._dot_phase = 0
        self.pill_dot.setText("")
        self.pill_dot.setFixedWidth(14)   # the spinner sits here
        loader.setGeometry(self.pill.rect())
        loader.start()
        self._dots.start()

    def _step_dots(self):
        self._dot_phase = (getattr(self, "_dot_phase", 0) + 1) % 4
        self._render_pill_text()

    def _render_pill_text(self):
        """The text, and while loading three dots that fill in one by one (the
        empty ones stay as space, so the pill never changes width)."""
        text = getattr(self, "_pill_plain", self.pill_label.text())
        dots = getattr(self, "_dots", None)
        if dots is None or not dots.isActive():
            self.pill_label.setTextFormat(Qt.TextFormat.PlainText)
            self.pill_label.setText(text)
            return
        lit = self._dot_phase
        marks = "".join(f"<span style='color:rgba(236,242,252,{0.92 if i < lit else 0.0})'>.</span>"
                        for i in range(3))
        self.pill_label.setTextFormat(Qt.TextFormat.RichText)
        self.pill_label.setText(html.escape(text) + marks)

    def set_pill_text(self, text, found=False):
        self._pill_plain = text
        loader = getattr(self, "_loader", None)
        if found and loader is not None and self._dots.isActive():
            self._dots.stop()
            loader.done()
        self._render_pill_text()
        self._pill_found = bool(found)
        if loader is None or not loader.isVisible():
            self._pulse_dot(force_on=True)
        if self._collapsed:
            right = self.geometry().right()
            width = self._pill_width()
            self.setMinimumSize(width, self.PILL_H)
            self.setGeometry(right - width + 1, self.y(), width, self.PILL_H)
            self.pill.setGeometry(0, 0, width, self.PILL_H)
            if getattr(self, "_loader", None) is not None:
                self._loader.setGeometry(self.pill.rect())
            if getattr(self, "_hud_home", False):
                self._restack_hud()

    def _pill_width(self):
        # Fit the text (it was a fixed 280 px and long texts were cut off).
        plain = getattr(self, "_pill_plain", None) or self.pill_label.text()
        text_w = self.pill_label.fontMetrics().horizontalAdvance(plain + "...")
        return max(280, min(560, text_w + 110))

    # ── collapse to a pill ──
    def collapse(self):
        if self._collapsed:
            return
        self._collapsed = True
        self._no_resize = True
        self._full_geometry = QRect(self.geometry())
        self.container.hide()
        self.pill.show()
        width = self._pill_width()
        self.setMinimumSize(width, self.PILL_H)
        self.setGeometry(self._full_geometry.right() - width + 1, self._full_geometry.top(), width, self.PILL_H)
        self.pill.setGeometry(0, 0, width, self.PILL_H)
        if getattr(self, "_loader", None) is not None:
            self._loader.setGeometry(self.pill.rect())
        self._pulse.start()
        if getattr(self, "_hud_home", False):
            self._restack_hud()

    def expand(self):
        if not self._collapsed:
            return
        self._collapsed = False
        self._no_resize = False
        self._pulse.stop()
        self.pill.hide()
        self.container.show()
        self.setMinimumSize(320, 220)
        if getattr(self, "_hud_home", False) and self._full_geometry is not None:
            # A pill above the HUD opens in the middle of the game (or the
            # dashboard, if that's in front), not out of the corner.
            from hud_stack import center_rect
            owner = self.owner
            if owner is not None and owner.isVisible() and not owner.isMinimized():
                area = owner.geometry()
            else:
                area = self._game_area()
            self.setGeometry(center_rect(self._full_geometry.size(), area))
            self._restack_hud()
        elif self._full_geometry is not None:
            # Open where the pill now is (it may have been dragged).
            full = QRect(self._full_geometry)
            full.moveTopRight(self.geometry().topRight())
            # Keep it on screen (a pill in the bottom corner opens upward).
            area = self._screen_area()
            full.moveBottom(min(full.bottom(), area.bottom()))
            full.moveLeft(max(full.left(), area.left()))
            full.moveTop(max(full.top(), area.top()))
            self.setGeometry(full)
        self.raise_()
        self.activateWindow()

    def _pulse_dot(self, force_on=False):
        """Waiting: a slow blue blink. Found: steady green."""
        if getattr(self, "_loader", None) is not None and self._loader.isVisible():
            return  # the loader draws the state
        found = getattr(self, "_pill_found", False)
        self._pulse_on = True if (force_on or found) else not self._pulse_on
        color = QColor("#66BB6A" if found else "#6BB6E8")
        alpha = 1.0 if self._pulse_on else 0.3
        self.pill_dot.setStyleSheet(f"color: rgba({color.red()},{color.green()},{color.blue()},{alpha});")

    def eventFilter(self, obj, event):
        if self._collapsed and obj in (self.pill, self.pill_dot, self.pill_label):
            et = event.type()
            if et == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                self._pill_press = event.globalPosition().toPoint()
                return True
            if et == QEvent.Type.MouseMove and self._pill_press is not None:
                if (event.globalPosition().toPoint() - self._pill_press).manhattanLength() > 4:
                    start = self._pill_press
                    self._pill_press = None
                    if getattr(self, "_hud_home", False):
                        self._hud_home = False   # placed by hand: out of the HUD's stack
                        self._restack_hud()
                    self.chrome.begin_move(start)
                return True
            if et == QEvent.Type.MouseButtonRelease and self._pill_press is not None:
                self._pill_press = None
                self.expand()
                return True
        return super().eventFilter(obj, event)

    def showEvent(self, event):
        super().showEvent(event)
        self.chrome.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.chrome.stop()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        callback = getattr(self, "resized", None)
        if callback is not None and not self._collapsed:
            callback()

    def closeEvent(self, event):
        for callback in self._closing_callbacks:
            try:
                callback()
            except Exception:
                pass
        self._closing_callbacks = []
        panels = getattr(self.owner, "_glass_panels", None)
        if panels is not None and self in panels:
            panels.remove(self)
        self.chrome.stop()
        super().closeEvent(event)
        if getattr(self, "_hud_home", False):
            self._hud_home = False
            overlay = getattr(self.owner, "parent_overlay", None)
            if overlay is not None and hasattr(overlay, "restack_hud"):
                QTimer.singleShot(0, overlay.restack_hud)


def deck_section_totals(text):
    """Bare "Pokémon:" section headers made into PTCGL's "Pokémon: 23"."""
    blocks, current = [], None
    for line in (text or "").splitlines():
        if re.fullmatch(r"(Pokémon|Trainer|Energy):", line.strip()):
            current = [line.strip(), 0]
            blocks.append(current)
        else:
            m = re.match(r"(\d+)\s", line)
            if current is not None and m:
                current[1] += int(m.group(1))
            blocks.append(line)
    return "\n".join(f"{b[0]} {b[1]}" if isinstance(b, list) else b for b in blocks)


def _bring_to_front(widget):
    """Raise a window of ours and give it the focus, even when Windows'
    focus rules would leave it behind (it only flashes on the taskbar)."""
    try:
        if widget is None or not widget.isVisible():
            return
        if widget.isMinimized():
            widget.showNormal()
        widget.raise_()
        widget.activateWindow()
        if os.name != "nt":
            return
        import ctypes
        user32 = ctypes.windll.user32
        hwnd = int(widget.winId())
        if user32.GetForegroundWindow() == hwnd:
            return
        fg_thread = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
        own_thread = ctypes.windll.kernel32.GetCurrentThreadId()
        attached = fg_thread and fg_thread != own_thread and user32.AttachThreadInput(own_thread, fg_thread, True)
        try:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(own_thread, fg_thread, False)
    except Exception:
        pass


def _allow_browser_to_front():
    """Let the browser we hand a link to come to the front (Windows only lets
    the process the user is using pass the focus on)."""
    try:
        if os.name == "nt":
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)   # ASFW_ANY
    except Exception:
        pass


class LimitlessPopupWindow(GlassPanel):
    """A page the Limitless tab opened in a new tab (Open as Image, a card),
    in the app's own window style with its own taskbar button."""

    def __init__(self, owner, page):
        super().__init__(owner, "Limitless", size=(940, 760), pill_text="Limitless",
                         flags=Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        try:
            from PySide6.QtGui import QIcon
            icon = os.path.join(BASE_DIR, "icon.ico")
            if os.path.exists(icon):
                self.setWindowIcon(QIcon(icon))
        except Exception:
            pass
        # The dashboard's title-button look (by class, as the decklist
        # window does: the id selectors fall back to the light native face).
        self.add_style("TitleBarButton { background-color: rgba(255,255,255,0.05);"
                       " border: 1px solid rgba(255,255,255,0.1); border-radius: 6px; color: rgba(255,255,255,0.7); }"
                       "TitleBarButton:hover { background-color: rgba(255,255,255,0.12); }")
        col = QVBoxLayout(self.content)
        col.setContentsMargins(8, 4, 8, 8)
        self.view = QWebEngineView()
        page.setParent(self.view)
        self.view.setPage(page)
        col.addWidget(self.view, 1)
        page.titleChanged.connect(self._retitle)
        self._retitle(page.title())
        self.setStyleSheet(self.styleSheet() + " ")  # once every child exists (title buttons)

    def _retitle(self, title):
        title = (title or "Limitless").strip()
        if "imggen" in self.view.url().toString() or title.lower().startswith("imggen"):
            title = "Decklist image"
        self.setWindowTitle(title)
        self.title_label.setText(title.upper()[:70])

    def collapse(self):
        self.showMinimized()


class OpponentDeckWindow(GlassPanel):
    """The current round's opponent decklist: card scans with copy counts,
    hover a card to enlarge it. A normal window of its own (its own taskbar
    button, minimizes separately from the dashboard), in the app's theme.
    Shows either a parsed list or, failing that, Limitless's image of it."""

    def __init__(self, owner=None):
        # A normal window (not a tool window): its own taskbar button.
        super().__init__(owner, "Opponent decklist", size=(1000, 720), pill_text="Opponent decklist",
                         flags=Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        try:
            from PySide6.QtGui import QIcon
            icon = os.path.join(BASE_DIR, "icon.ico")
            if os.path.exists(icon):
                self.setWindowIcon(QIcon(icon))
        except Exception:
            pass
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)  # reused round to round
        # The dashboard's own title-button and scrollbar look, so the window
        # matches the theme even while the dashboard isn't open.
        # (By class: the #minBtn id selector doesn't take here and the
        # buttons fall back to the light native face.)
        self.add_style("TitleBarButton { background-color: rgba(255,255,255,0.05);"
                       " border: 1px solid rgba(255,255,255,0.1); border-radius: 6px; color: rgba(255,255,255,0.7); }"
                       "TitleBarButton:hover { background-color: rgba(255,255,255,0.12); }"
                       "QScrollBar:vertical { background-color: transparent; width: 8px; margin: 0px; }"
                       "QScrollBar::handle:vertical { background-color: rgba(255,255,255,0.1); border-radius: 4px; min-height: 20px; }"
                       "QScrollBar::handle:vertical:hover { background-color: rgba(255,255,255,0.15); }"
                       "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }"
                       "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }"
                       "QScrollArea { background: transparent; border: none; }")
        self.add_style("QLabel#deckPicture { background: transparent; }"
                       "QLabel#oppDeckHead { color: rgba(240,244,250,0.95); font-size: 15px; font-weight: 700; "
                       "background: transparent; }"
                       "QLabel#oppDeckSub { color: rgba(168,182,204,0.85); font-size: 11px; background: transparent; }"
                       "QLabel#oppDeckFade { color: rgba(168,182,204,0.75); font-size: 10px; background: transparent; }"
                       "QPushButton#oppDeckCopy { background: rgba(74,159,216,0.16); border: 1px solid rgba(74,159,216,0.40);"
                       " border-radius: 6px; color: #DCEBFA; font-size: 11px; padding: 3px 10px; }"
                       "QPushButton#oppDeckCopy:hover { background: rgba(74,159,216,0.28); }"
                       "QPushButton#oppDeckCopy:disabled { color: rgba(220,235,250,0.55); }"
                       "QFrame#footerBar { background: transparent; border: none; }"
                       "QSlider#opacitySlider { background: transparent; }"
                       "QSlider#opacitySlider::groove:horizontal { height: 4px; background: rgba(255,255,255,0.10); border-radius: 2px; }"
                       "QSlider#opacitySlider::sub-page:horizontal { background: rgba(74,159,216,0.34); border-radius: 2px; }"
                       "QSlider#opacitySlider::handle:horizontal { width: 9px; margin: -4px 0; border-radius: 4px;"
                       " background: rgba(235,243,252,0.68); border: 1px solid rgba(255,255,255,0.16); }"
                       "QSlider#opacitySlider::handle:horizontal:hover { background: rgba(255,255,255,0.86);"
                       " border-color: rgba(74,159,216,0.38); }"
                       "QFrame#windowSizeHandle { background: transparent; border: none; border-radius: 4px; }"
                       "QFrame#windowSizeHandle:hover { background: rgba(74,159,216,0.12); }")
        col = QVBoxLayout(self.content)
        col.setContentsMargins(14, 8, 14, 12)
        col.setSpacing(6)
        # Toolbar: card count, see-through slider, copy as a Limitless image.
        bar = QHBoxLayout()
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(8)
        self.sub = QLabel("")
        self.sub.setObjectName("oppDeckSub")
        bar.addWidget(self.sub, 1)
        self.copy_btn = QPushButton("Copy image")
        self.copy_btn.setObjectName("oppDeckCopy")
        self.copy_btn.setFixedHeight(26)
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.setToolTip("Copy the list as Limitless's picture, every card in its regular printing "
                                 "(Limitless ImgGen)")
        self.copy_btn.clicked.connect(self._copy_image)
        bar.addWidget(self.copy_btn)
        col.addLayout(bar)
        self.deck_text = ""
        self._copy = {"busy": False, "data": None, "error": None, "text": None}
        self.picture_tip = ""
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
            "QScrollBar:vertical { background: transparent; width: 8px; margin: 0px; }"
            "QScrollBar::handle:vertical { background-color: rgba(255,255,255,0.14); border-radius: 4px; min-height: 24px; }"
            "QScrollBar::handle:vertical:hover { background-color: rgba(255,255,255,0.22); }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }"
            "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }")
        self.scroll.viewport().setAutoFillBackground(False)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.picture = QLabel()
        self.picture.setObjectName("deckPicture")
        self.picture.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(self.picture)
        col.addWidget(self.scroll, 1)
        self.container.layout().addWidget(self._make_footer())
        from PySide6.QtNetwork import QNetworkAccessManager
        self.net = QNetworkAccessManager(self)
        self.cache_dir = os.path.join(BASE_DIR, ".card_image_cache")
        os.makedirs(self.cache_dir, exist_ok=True)
        self.state = {"pixmap": None, "mode": "prints", "rects": []}
        self.cards, self.images, self.entry = [], {}, {}
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(120)
        self._debounce.timeout.connect(self._render)
        self.resized = self._debounce.start
        StatsWindow._attach_card_zoom(StatsWindow, self, self.picture, self.state, self.net, self.cache_dir,
                                      fixed_height=self.ZOOM_H)
        self.key = None
        # Set once more now that every child exists: the first pass leaves
        # the title buttons on the light native face.
        self.setStyleSheet(self.styleSheet() + " ")

    # Cards show at this share of the picture's own size (a bit bigger than
    # the old fixed 1000 px window gave), the picture is drawn RES times over
    # so that stays sharp at 150 % display scaling, and every hovered card
    # zooms to ZOOM_H px tall.
    PREVIEW_SCALE = 0.76
    RES = 2.0
    ZOOM_H = 440

    # The title bar's minimize: a real minimize (taskbar), not the pill.
    def collapse(self):
        self.showMinimized()

    # ── reopens where it was left (position and size), on any round ──
    GEOMETRY_KEY = "opponent_deck_geometry"

    def _saved_geometry(self):
        try:
            x, y, w, h = (int(v) for v in load_app_settings().get(self.GEOMETRY_KEY) or ())
        except (TypeError, ValueError):
            return None
        rect = QRect(x, y, max(w, self.minimumWidth()), max(h, self.minimumHeight()))
        # Only if its title bar is still on a screen (a monitor may be gone).
        bar = QPoint(rect.center().x(), rect.top() + 16)
        return rect if any(sc.availableGeometry().contains(bar) for sc in QGuiApplication.screens()) else None

    def open_panel_geometry(self):
        rect = self._saved_geometry()
        self._restored = rect is not None
        if rect is None:
            super().open_panel_geometry()
            return
        self.setGeometry(rect)

    def _geometry_changed(self):
        if not self.isVisible() or self.isMinimized() or getattr(self, "_collapsed", False):
            return
        timer = getattr(self, "_save_geometry", None)
        if timer is None:
            timer = self._save_geometry = QTimer(self)
            timer.setSingleShot(True)
            timer.setInterval(600)
            timer.timeout.connect(self._store_geometry)
        timer.start()

    def _store_geometry(self):
        if not self.isVisible() or self.isMinimized() or getattr(self, "_collapsed", False):
            return
        try:
            from app_settings import save_app_settings
            settings = load_app_settings()
            geo = self.geometry()
            settings[self.GEOMETRY_KEY] = [geo.x(), geo.y(), geo.width(), geo.height()]
            save_app_settings(settings)
        except Exception:
            pass

    def moveEvent(self, event):
        super().moveEvent(event)
        self._geometry_changed()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._geometry_changed()

    # ── see-through background: the dashboard's slider, in the same spot ──
    # Only the glass behind the cards fades (as on the dashboard); the cards,
    # text and buttons stay solid. It used to fade the whole window.
    SURFACE_MIN, SURFACE_MAX, SURFACE_DEFAULT = 30, 125, 75   # starts at 75 %, like the dashboard

    def _surface_value(self):
        try:
            value = load_app_settings().get("opponent_deck_surface")
            if value is None:
                value = self.SURFACE_DEFAULT
            return max(self.SURFACE_MIN, min(self.SURFACE_MAX, int(value)))
        except (TypeError, ValueError):
            return 100

    def _make_footer(self):
        footer = QFrame()
        footer.setObjectName("footerBar")
        footer.setFixedHeight(26)
        row = QHBoxLayout(footer)
        row.setContentsMargins(10, 0, 10, 4)
        row.setSpacing(8)
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setObjectName("opacitySlider")
        self.opacity_slider.setRange(self.SURFACE_MIN, self.SURFACE_MAX)
        self.opacity_slider.setValue(self._surface)
        self.opacity_slider.setFixedWidth(96)
        self.opacity_slider.setFixedHeight(14)
        self.opacity_slider.setToolTip("Adjust surface transparency")
        self.opacity_slider.valueChanged.connect(self._set_surface)
        row.addWidget(self.opacity_slider, alignment=Qt.AlignmentFlag.AlignVCenter)
        row.addStretch()
        grip = WindowResizeHandle(footer)
        grip.setToolTip("Drag to resize")
        grip.resize_started.connect(self._grip_start)
        grip.resize_delta.connect(self._grip_move)
        row.addWidget(grip, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        self._save_surface = QTimer(self)
        self._save_surface.setSingleShot(True)
        self._save_surface.setInterval(500)
        self._save_surface.timeout.connect(self._store_surface)
        return footer

    def _grip_start(self, pos):
        self._grip_from = (pos, self.size())

    def _grip_move(self, pos):
        start, size = getattr(self, "_grip_from", (pos, self.size()))
        self.resize(max(self.minimumWidth(), size.width() + pos.x() - start.x()),
                    max(self.minimumHeight(), size.height() + pos.y() - start.y()))

    def apply_theme(self):
        super().apply_theme()
        if not hasattr(self, "_surface"):
            self._surface = self._surface_value()
        self.container.set_scale(self._surface / 100)

    def _set_surface(self, value):
        self._surface = max(self.SURFACE_MIN, min(self.SURFACE_MAX, int(value)))
        self.container.set_scale(self._surface / 100)
        if self.cards:
            self._debounce.start()  # the panel behind the cards fades too
        self._save_surface.start()

    def _store_surface(self):
        try:
            from app_settings import save_app_settings
            settings = load_app_settings()
            settings["opponent_deck_surface"] = int(self._surface)
            settings.pop("opponent_deck_opacity", None)
            save_app_settings(settings)
        except Exception:
            pass

    def _cols(self):
        """Cards per row: 10, or fewer when no section has that many."""
        from collections import Counter
        widest = max(Counter(c["section"] for c in self.cards).values(), default=StatsWindow.CARD_COLS)
        return max(4, min(StatsWindow.CARD_COLS, widest))

    def _fit_to_deck(self, recenter):
        """Size the window to the picture at PREVIEW_SCALE (taller lists get
        a taller window, up to 90 % of the screen, then it scrolls)."""
        pixmap = self.state.get("pixmap")
        if pixmap is None or pixmap.isNull() or self.isMinimized():
            return
        res = self.RES if self.cards else 1.0
        want_w = pixmap.width() / res * self.PREVIEW_SCALE
        want_h = pixmap.height() / res * self.PREVIEW_SCALE
        if not self.cards:  # Limitless's own picture: 1000 px wide
            want_h = want_h * 1000 / max(1.0, want_w)
            want_w = 1000
        self.layout().activate()
        self.content.layout().activate()
        view = self.scroll.viewport().size()
        extra_w = self.width() - view.width() + 4
        extra_h = self.height() - view.height() + 2
        area = self._screen_area()
        height = int(want_h + extra_h)
        width = int(want_w + extra_w)
        if height > area.height() * 0.9:
            height = int(area.height() * 0.9)
            width += 10  # room for the scrollbar
        width = min(width, area.width() - 40)
        old = self.geometry()
        self.resize(width, height)
        if recenter:
            self.open_panel_geometry()
        else:
            geo = self.geometry()
            geo.moveTopLeft(old.topLeft())
            geo.moveRight(min(geo.right(), area.right()))
            geo.moveBottom(min(geo.bottom(), area.bottom()))
            geo.moveLeft(max(geo.left(), area.left()))
            geo.moveTop(max(geo.top(), area.top()))
            self.move(geo.topLeft())

    def _copy_image(self):
        """Limitless ImgGen's normalized picture of the list (as the Decks
        tab's Copy image does), fetched once per list, then on the clipboard."""
        if self._copy["busy"] or not self.deck_text:
            return
        if self._copy["data"] and self._copy["text"] == self.deck_text:
            self._copy_done()
            return
        text = self.deck_text
        self._copy.update(busy=True, data=None, error=None, text=text)
        self.copy_btn.setEnabled(False)
        self.copy_btn.setText("Copying…")

        def work():
            from decklists import limitless_picture
            try:
                self._copy["data"] = limitless_picture(text, normalized=True)
            except Exception as exc:
                self._copy["error"] = str(exc) or type(exc).__name__
            self._copy["busy"] = False

        threading.Thread(target=work, daemon=True).start()
        waiter = QTimer(self)
        waiter.setInterval(200)

        def check():
            if self._copy["busy"]:
                return
            waiter.stop()
            waiter.deleteLater()
            self._copy_done()
        waiter.timeout.connect(check)
        waiter.start()

    def _copy_done(self):
        self.copy_btn.setEnabled(True)
        pix = QPixmap()
        if self._copy["data"] and pix.loadFromData(self._copy["data"]):
            QApplication.clipboard().setPixmap(pix)
            self.copy_btn.setText("Copied")
        else:
            self._copy["data"] = None
            self.copy_btn.setText("Copy failed")
            self.copy_btn.setToolTip(f"Limitless ImgGen: {self._copy.get('error') or 'no picture came back'}")
        QTimer.singleShot(1800, lambda: self.copy_btn.setText("Copy image"))

    def show_deck(self, info, activate=False, show=True):
        """info: {url, opponent, round, text?, image_url?}. show=False loads
        it without opening the window (the chat's deck icon opens it)."""
        from decklists import list_lines
        opponent = info.get("opponent") or "Opponent"
        rnd = info.get("round")
        self.setWindowTitle(f"{opponent}'s deck")
        self.title_label.setText((f"ROUND {rnd} · " if rnd else "") + f"{opponent}'s deck".upper())
        new_deck = info.get("url") != self.key or (info.get("text") or "") != self.deck_text
        self.key = info.get("url")
        self.deck_text = info.get("text") or ""
        self.cards = list_lines(self.deck_text)
        self.entry = {"name": f"{opponent}'s deck"}
        self.images = {}
        self.copy_btn.setVisible(bool(self.cards))
        if self.cards:
            self.sub.setText("")  # the cards speak for themselves; no count line
            self.picture.setToolTip("")
            self._fetch_images()
        elif info.get("image_url"):
            self.sub.setText("Limitless's picture of the list")
            self.picture.setToolTip("Limitless's picture of the list")
            self._fetch_list_image(info["image_url"])
        self._render()
        if new_deck and self.isVisible() and self._saved_geometry() is None:
            self._fit_to_deck(recenter=False)
        if not show:
            return
        if self.isMinimized():
            self.showNormal()
        if not self.isVisible():
            self.open_panel_geometry()
            if not activate:
                self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            self.show()
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
            # Measured once shown: a hidden window's layout has no real sizes.
            # A window put back where it was keeps the size it was left at.
            if not getattr(self, "_restored", False):
                self._fit_to_deck(recenter=True)
            self._render()
        self.raise_()
        if activate:
            self.activateWindow()
        else:
            self._above_game()

    def _above_game(self):
        """Opened without the focus (the game keeps it), raise_() can't lift
        it over the game: Windows won't let a background app put a window over
        the one in front, so it opened behind and you had to minimize the game
        to see it. Slot it in right above the game instead, as the HUD does."""
        try:
            import game_window
            game = game_window.find_game_hwnd()
            if game and not game_window.is_above(int(self.winId()), game):
                game_window.keep_above_game([int(self.winId())], game, own=False)
        except Exception:
            pass

    def _fetch_images(self):
        from PySide6.QtNetwork import QNetworkRequest
        from decklists import card_image_url
        for card in self.cards:
            k = f"{card['set']}_{card['number']}"
            path = os.path.join(self.cache_dir, f"{k}.png")
            if os.path.exists(path):
                pix = QPixmap(path)
                if not pix.isNull():
                    self.images[k] = pix
                    continue
            reply = self.net.get(QNetworkRequest(QUrl(card_image_url(card["set"], card["number"]))))

            def done(reply=reply, k=k, path=path):
                data = bytes(reply.readAll())
                reply.deleteLater()
                pix = QPixmap()
                if data and pix.loadFromData(data):
                    self.images[k] = pix
                    try:
                        with open(path, "wb") as handle:
                            handle.write(data)
                    except OSError:
                        pass
                else:
                    self.images[k] = None
                self._debounce.start()
            reply.finished.connect(done)

    def _fetch_list_image(self, url):
        from PySide6.QtNetwork import QNetworkRequest
        reply = self.net.get(QNetworkRequest(QUrl(url)))

        def done():
            data = bytes(reply.readAll())
            reply.deleteLater()
            pix = QPixmap()
            if data and pix.loadFromData(data):
                self.state["image"] = pix
                self._render()
                if self.isVisible():
                    self._fit_to_deck(recenter=False)
        reply.finished.connect(done)

    def _render(self):
        if self.cards:
            rects = []
            pixmap = StatsWindow._render_deck_picture(StatsWindow, self.entry, self.cards, self.images, rects,
                                                      cols=self._cols(), res=self.RES,
                                                      surface=getattr(self, "_surface", 100) / 100,
                                                      count_line=False, panel=False)
            self.state["rects"] = rects
            self.state["mode"] = "prints"
        else:
            pixmap = self.state.get("image")
            self.state["rects"] = []
            self.state["mode"] = "image"
        self.state["pixmap"] = pixmap
        if pixmap is None or pixmap.isNull():
            self.picture.setText("Loading the decklist…")
            return
        dpr = max(1.0, self.picture.devicePixelRatioF())
        width = int(max(200, self.scroll.viewport().width() - 4) * dpr)
        shown = pixmap.scaledToWidth(min(width, pixmap.width()), Qt.TransformationMode.SmoothTransformation)
        shown.setDevicePixelRatio(dpr)
        self.picture.setPixmap(shown)


class StatsWindow(QWidget):
    """Modern sleek stats dashboard - minimizes to mini overlay"""
    
    def __init__(self, parent_overlay=None):
        super().__init__()
        self.db = BattleDatabase()
        self.parent_overlay = parent_overlay
        self.limitless_manager = get_limitless_dashboard_manager()
        app = QApplication.instance()
        if app is not None and "QToolTip" not in (app.styleSheet() or ""):
            app.setStyleSheet((app.styleSheet() or "") + TOOLTIP_STYLE)  # dark, rounded hover tips
        infotip.install(app)  # two-stage hover tips (summary first, details on a longer rest)
        self.is_minimized = False
        self.console_hidden = False  # Track console visibility state
        self.monitor_console_hwnd = None  # Handle to monitor's console window
        
        # For dragging and all-edge resizing
        self.dragging = False
        self.drag_position = None
        self.resizing = False
        self.resize_start_global = None
        self.resize_start_size = None
        self.resize_start_geometry = None
        self._resize_edges = (False, False, False, False)
        self._glass_panels = []         # open GlassPanels (themed with this window)
        self._expanded = False          # filling the screen's work area
        self._normal_geometry = None    # what to go back to (and what gets saved)
        self._restore_expanded = False
        self.limitless_row_links = []
        self.deck_tab_lookup = {}
        self.deck_analyses = []
        self.pinned_decks = self._load_pinned_decks()
        self.starred_decks, self.ignored_decks = self._load_deck_flags()
        self.deck_icon_overrides = self._load_deck_icon_overrides()
        self.limitless_standard_meta = self._load_meta_cache("limitless_standard")
        # In-memory pixmap cache keyed by (sprite_name, size) to avoid re-reading
        # and re-scaling sprite PNGs from disk on every UI refresh.
        self._sprite_pixmap_cache = {}
        self._deck_icon_choices_cache = None
        self.surface_opacity_scale = 0.75   # a first install starts at 75 %
        self._protected_interaction_depth = 0
        self._deck_dashboards_dirty = True
        self._stats_scroll_restore_pending = None
        self.app_settings = load_app_settings()
        self.replay_pending_log_path = None
        self._replay_request_token = 0
        self._window_focus_protection_active = False
        self._replay_tab_visible = False
        self.chart_range = self.app_settings.get("dashboard_chart_range", "auto")
        if self.chart_range not in {key for key, _label, _tip in self.CHART_RANGES}:
            self.chart_range = "auto"
        try:
            self.winrate_window = int(self.app_settings.get("dashboard_winrate_window", 10))
        except (TypeError, ValueError):
            self.winrate_window = 10
        
        self.init_ui()
        self.load_stats()
        
        # Auto-refresh every 15 seconds
        self.refresh_timer = QTimer()
        self.refresh_timer.timeout.connect(self._refresh_if_changed)
        self.refresh_timer.start(15000)
    
    def init_ui(self):
        """Initialize modern UI with glass-morphism design"""
        # Window properties - transparent, frameless, always on top
        self.setWindowTitle("TCG Stats")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | 
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        
        # Main container with glass effect
        self.container = GlassFrame()
        self.container.setObjectName("glassContainer")
        
        # Layout
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(self.container)
        
        # Container layout
        layout = QVBoxLayout(self.container)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(0)
        
        # Title bar
        title_bar = self.create_title_bar()
        layout.addWidget(title_bar)
        
        # Tab widget
        self.tab_widget = QTabWidget()
        self.tab_widget.setObjectName("mainTabs")
        
        # Stats Tab
        stats_tab = self.create_stats_tab()
        self.tab_widget.addTab(stats_tab, "Stats")

        # Deck Dashboards Tab
        decks_tab = self.create_decks_tab()
        self.tab_widget.addTab(decks_tab, "Decks")

        # Unified meta (online + in-person + Japan, preference-weighted)
        self.tab_widget.addTab(self.create_meta_tab(), "Meta")

        # In-person play tools (event finder, homies, decklist printing)
        self.tab_widget.addTab(self.create_in_person_tab(), "In Person")

        # Limitless Dashboard Tab
        limitless_dashboard_tab = self.create_limitless_dashboard_tab()
        self.tab_widget.addTab(limitless_dashboard_tab, "Limitless Dashboard")

        # Replay Tab
        replay_tab = self.create_replay_tab()
        self.tab_widget.addTab(replay_tab, "Replay")
        self._set_replay_tab_visible(False)
        
        # TrainerHill Tab
        trainerhill_tab = self.create_trainerhill_tab()
        self.tab_widget.addTab(trainerhill_tab, "TrainerHill")
        
        # Japan City League Tab
        japan_tab = self.create_japan_tab()
        self.tab_widget.addTab(japan_tab, "Japan Data")
        
        # PokeData Tab
        pokedata_tab = self.create_pokedata_tab()
        self.tab_widget.addTab(pokedata_tab, "PokeData")
        
        # Settings Tab
        settings_tab = self.create_settings_tab()
        self.tab_widget.addTab(settings_tab, SETTINGS_TAB)
        
        # Donate Tab
        support_tab = self.create_support_tab()
        self.tab_widget.addTab(support_tab, "Donate")
        
        main_bar = self.tab_widget.tabBar()
        main_bar.setMovable(True)            # drag tabs to reorder; the order is remembered
        main_bar.setUsesScrollButtons(True)  # narrow window: arrows instead of squashed tabs
        main_bar.setElideMode(Qt.TextElideMode.ElideNone)
        main_bar.setExpanding(False)
        self._apply_main_tab_order()
        main_bar.tabMoved.connect(lambda *_: self._save_main_tab_order())

        layout.addWidget(self.tab_widget)
        layout.addWidget(self.create_footer_bar())
        
        # Apply modern styling
        self.apply_modern_style()
        
        self.tab_widget.currentChanged.connect(self.handle_tab_changed)

        # Start resizable and restore the user's preferred popup size if available.
        # The first-run size comes from the screen: 1100x760 is bigger than a
        # 1080p screen at 150 % scaling (about 1280x690 to Qt), which used to put
        # the resize corner off the screen.
        self.setGeometry(self._default_rect(self._screen_area()))
        self.chrome = FramelessChrome(self)
        self.restore_window_geometry()
        self._apply_window_opacity(self.surface_opacity_scale)
        QShortcut(QKeySequence(Qt.Key.Key_F11), self, activated=self.toggle_fullscreen)

        if self.limitless_manager:
            self.limitless_manager.set_overlay(self.parent_overlay)
            self.limitless_manager.status_changed.connect(self._update_limitless_dashboard_status)
            self.limitless_manager.auth_state_changed.connect(self._update_limitless_dashboard_auth)
            self.limitless_manager.checkin_state_changed.connect(self._update_limitless_checkin_summary)
            self._update_limitless_dashboard_status(self.limitless_manager.last_status)
            self._update_limitless_dashboard_auth(self.limitless_manager.authenticated)

        if REQUESTS_AVAILABLE:
            # The saved sheet shows at once (whatever its age); new events
            # then trickle in on a low-priority thread (_run_meta_trickle).
            # Only a first run with nothing saved downloads everything.
            self._meta_trickle_timer = QTimer(self)
            self._meta_trickle_timer.setSingleShot(True)
            self._meta_trickle_timer.timeout.connect(self._run_meta_trickle)
            if self._top_limitless_rows():
                saved = self.limitless_standard_meta or {}
                age = time.time() - float(saved.get("fetched_at") or 0)
                if "trend_events" not in saved:  # saved by an older version: rebuild it soon
                    self._schedule_meta_trickle(10)
                elif int(saved.get("pending") or 0):  # events still waiting: catch up now, not in 90 min
                    self._schedule_meta_trickle(self.META_TRICKLE_FIRST_S)
                else:
                    self._schedule_meta_trickle(max(self.META_TRICKLE_FIRST_S, self.META_TRICKLE_IDLE_S - age))
            else:
                QTimer.singleShot(1200, self._refresh_decks_meta)

        app = QApplication.instance()
        if app is not None:
            try:
                app.focusChanged.connect(self._on_app_focus_changed)
            except Exception:
                pass
    
    def create_title_bar(self):
        """Create modern title bar with fullscreen/minimize buttons"""
        title_bar = QFrame()
        title_bar.setObjectName("titleBar")
        title_bar.setFixedHeight(32)  # Smaller title bar
        title_bar.setToolTip("Drag to move · double-click to fill the screen")
        self.title_bar = title_bar
        
        layout = QHBoxLayout(title_bar)
        layout.setContentsMargins(16, 0, 12, 0)
        layout.setSpacing(12)
        
        # Empty title area - clean minimal design
        layout.addStretch()
        
        # Expand / restore button
        self.fullscreen_btn = TitleBarButton("max")
        self.fullscreen_btn.clicked.connect(self.toggle_fullscreen)
        self.fullscreen_btn.setToolTip("Fill the screen (F11)")
        layout.addWidget(self.fullscreen_btn)

        # Back to the mini overlay
        min_btn = TitleBarButton("min")
        min_btn.clicked.connect(self.minimize_to_overlay)
        min_btn.setToolTip("Minimize to overlay")
        layout.addWidget(min_btn)
        
        return title_bar

    def toggle_fullscreen(self):
        """Fill the screen's work area, or go back to the normal window."""
        self.set_expanded(not self._expanded)

    def _screen_area(self, point=None):
        screen = QGuiApplication.screenAt(point) if point is not None else None
        if screen is None:
            screen = self.screen() or QGuiApplication.primaryScreen()
        return screen.availableGeometry()

    MIN_SIZE = (900, 520)

    def _default_rect(self, area):
        """A first-run (or reset) window sized to the screen: about 72 % of
        its width and 82 % of its height, so it's the same share of a 1080p
        laptop as of a 1440p monitor, centred. Never past the screen."""
        self._fit_minimum(area)
        w = max(self.minimumWidth(), min(area.width(), min(1760, int(area.width() * 0.72))))
        h = max(self.minimumHeight(), min(area.height(), min(1100, int(area.height() * 0.82))))
        w = max(self.minimumWidth(), min(w, int(h * 1.7)))   # an ultrawide gets a normal shape, not a strip
        return QRect(area.x() + (area.width() - w) // 2, area.y() + (area.height() - h) // 2, w, h)

    def _fit_minimum(self, area):
        """The smallest size the window can be dragged to, never bigger than
        the screen (a small or heavily scaled screen)."""
        self.setMinimumSize(min(self.MIN_SIZE[0], max(480, area.width() - 40)),
                            min(self.MIN_SIZE[1], max(320, area.height() - 40)))

    def _fit_to_screen(self, rect):
        """Clamp a normal-window rect onto a screen. A rect that fills the whole
        screen (an old saved fullscreen size) becomes a comfortable default."""
        area = self._screen_area(rect.center())
        self._fit_minimum(area)
        if rect.width() >= area.width() - 8 and rect.height() >= area.height() - 8:
            return self._default_rect(area)
        w = min(max(rect.width(), self.minimumWidth()), area.width())
        h = min(max(rect.height(), self.minimumHeight()), area.height())
        x = min(max(rect.x(), area.left()), area.right() - w + 1)
        y = min(max(rect.y(), area.top()), area.bottom() - h + 1)
        return QRect(x, y, w, h)

    def set_expanded(self, expanded):
        expanded = bool(expanded)
        if expanded == self._expanded:
            return
        if expanded:
            self._normal_geometry = QRect(self.geometry())
            self._expanded = True
            self.setGeometry(self._screen_area(self.geometry().center()))
        else:
            self._expanded = False
            base = self._normal_geometry or self._default_rect(self._screen_area(self.geometry().center()))
            self.setGeometry(self._fit_to_screen(base))
        self._sync_window_chrome()
        self.save_window_geometry()

    def _sync_window_chrome(self):
        if hasattr(self, "fullscreen_btn"):
            self.fullscreen_btn.set_kind("restore" if self._expanded else "max")
            self.fullscreen_btn.setToolTip("Restore size (F11)" if self._expanded else "Fill the screen (F11)")
        if hasattr(self, "resize_handle"):
            self.resize_handle.setVisible(not self._expanded)

    def _apply_main_tab_order(self):
        order = self.app_settings.get("main_tab_order") if isinstance(getattr(self, "app_settings", None), dict) else None
        if not isinstance(order, list):
            return
        bar = self.tab_widget.tabBar()
        target = 0
        for name in order:
            index = self._main_tab_index(name)
            if index < 0:
                continue
            if index != target:
                bar.moveTab(index, target)
            target += 1

    def _save_main_tab_order(self):
        names = [self.tab_widget.tabText(i) for i in range(self.tab_widget.count())]
        self._save_app_setting("main_tab_order", names)

    def _main_tab_index(self, name):
        name = TAB_ALIASES.get(name, name)
        tabs = getattr(self, "tab_widget", None)
        if tabs is None:
            return -1
        for i in range(tabs.count()):
            if tabs.tabText(i) == name:
                return i
        return -1

    decks_tab_index = property(lambda self: self._main_tab_index("Decks"))
    meta_tab_index = property(lambda self: self._main_tab_index("Meta"))
    in_person_tab_index = property(lambda self: self._main_tab_index("In Person"))
    limitless_dashboard_tab_index = property(lambda self: self._main_tab_index("Limitless Dashboard"))
    replay_tab_index = property(lambda self: self._main_tab_index("Replay"))

    def create_footer_bar(self):
        """Create a minimal footer that only exposes a resize grip."""
        footer = QFrame()
        footer.setObjectName("footerBar")
        footer.setFixedHeight(26)

        layout = QHBoxLayout(footer)
        layout.setContentsMargins(10, 0, 10, 4)
        layout.setSpacing(8)

        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setObjectName("opacitySlider")
        self.opacity_slider.setRange(70, 125)
        self.opacity_slider.setValue(int(round(self.surface_opacity_scale * 100)))
        self.opacity_slider.setFixedWidth(96)
        self.opacity_slider.setFixedHeight(14)
        self.opacity_slider.setToolTip("Adjust surface transparency")
        self.opacity_slider.valueChanged.connect(self._on_opacity_slider_changed)
        layout.addWidget(self.opacity_slider, alignment=Qt.AlignmentFlag.AlignVCenter)

        layout.addStretch()

        self.resize_handle = WindowResizeHandle(footer)
        self.resize_handle.setToolTip("Drag to resize")
        layout.addWidget(self.resize_handle, alignment=Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        return footer

    def _create_standard_scroll_area(self):
        return PageScrollArea()

    def _restore_scroll_value(self, scroll, value):
        if scroll is None or value is None:
            return
        try:
            scroll.verticalScrollBar().setValue(int(value))
        except Exception:
            pass

    def _apply_window_opacity(self, opacity_value):
        self.surface_opacity_scale = max(0.70, min(1.25, float(opacity_value)))
        self.apply_modern_style()
        for panel in list(getattr(self, "_glass_panels", [])):
            try:
                panel.apply_theme()
            except RuntimeError:
                pass

    def _on_opacity_slider_changed(self, value):
        self._apply_window_opacity(value / 100.0)
        # Save once the slider settles, not on every tick (disk write each step).
        if not hasattr(self, "_opacity_save_timer"):
            self._opacity_save_timer = QTimer(self)
            self._opacity_save_timer.setSingleShot(True)
            self._opacity_save_timer.timeout.connect(self.save_window_geometry)
        self._opacity_save_timer.start(500)

    def save_window_geometry(self):
        """Save the *normal* geometry (never the expanded one) plus the mode."""
        try:
            rect = self._normal_geometry if self._expanded else self.geometry()
            if rect is None:
                return
            payload = {
                "x": rect.x(),
                "y": rect.y(),
                "width": rect.width(),
                "height": rect.height(),
                "expanded": bool(self._expanded),
                "surface_opacity": round(self.surface_opacity_scale, 3),
            }
            with open(STATS_WINDOW_STATE_FILE, "w", encoding="utf-8") as handle:
                json.dump(payload, handle)
        except Exception:
            pass

    def restore_window_geometry(self):
        try:
            if not os.path.exists(STATS_WINDOW_STATE_FILE):
                return
            with open(STATS_WINDOW_STATE_FILE, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
            rect = QRect(int(payload.get("x", self.x())), int(payload.get("y", self.y())),
                         int(payload.get("width", self.width())), int(payload.get("height", self.height())))
            self._normal_geometry = self._fit_to_screen(rect)
            self.setGeometry(self._normal_geometry)
            self._restore_expanded = bool(payload.get("expanded", False))
            self.surface_opacity_scale = max(0.70, min(1.25, float(payload.get("surface_opacity", self.surface_opacity_scale))))
            if hasattr(self, "opacity_slider"):
                self.opacity_slider.setValue(int(round(self.surface_opacity_scale * 100)))
        except Exception:
            pass

    def _schedule_geometry_save(self):
        """Debounced: write geometry once movement/resizing pauses (BUG-028)."""
        timer = getattr(self, "_geometry_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self.save_window_geometry)
            self._geometry_timer = timer
        timer.start(400)

    def _track_normal_geometry(self):
        if not self._expanded and self.isVisible():
            self._normal_geometry = QRect(self.geometry())
        self._schedule_geometry_save()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._track_normal_geometry()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._track_normal_geometry()

    def showEvent(self, event):
        super().showEvent(event)
        self.chrome.start()
        if not self._expanded and not self._restore_expanded:
            # Never open bigger than the screen or hanging off it.
            area = self._screen_area(self.geometry().center())
            if not area.contains(self.geometry()):
                QTimer.singleShot(0, lambda: self.setGeometry(self._fit_to_screen(QRect(self.geometry()))))
        if self._restore_expanded:
            self._restore_expanded = False
            QTimer.singleShot(0, lambda: self.set_expanded(True))
        elif self._expanded:
            # Screen layout may have changed while hidden (monitor unplugged, taskbar moved).
            QTimer.singleShot(0, lambda: self.setGeometry(self._screen_area(self.geometry().center())))

    def hideEvent(self, event):
        super().hideEvent(event)
        self.chrome.stop()

    def closeEvent(self, event):
        if self.parent_overlay is not None and not getattr(self, "_really_close", False):
            # Owned by the mini hub: hide instead of destroying, so reopening
            # is instant (rebuilding the whole window on every open was the
            # "not responding" freeze when opening from the hub).
            self._update_window_interaction_state(force_release=True)
            while self.is_protected_interaction_active():
                self.end_protected_interaction()
            try:
                self.parent_overlay.arrow_label.setText("▲")
            except Exception:
                pass
            self.hide()
            event.ignore()
            return
        try:
            app = QApplication.instance()
            if app is not None:
                try:
                    app.focusChanged.disconnect(self._on_app_focus_changed)
                except Exception:
                    pass
            self._update_window_interaction_state(force_release=True)
            while self.is_protected_interaction_active():
                self.end_protected_interaction()
            if self.parent_overlay and getattr(self.parent_overlay, "stats_window", None) is self:
                self.parent_overlay.stats_window = None
                self.parent_overlay.arrow_label.setText("▲")
            if self.limitless_manager:
                try:
                    self.limitless_manager.status_changed.disconnect(self._update_limitless_dashboard_status)
                except Exception:
                    pass
                try:
                    self.limitless_manager.auth_state_changed.disconnect(self._update_limitless_dashboard_auth)
                except Exception:
                    pass
                try:
                    self.limitless_manager.checkin_state_changed.disconnect(self._update_limitless_checkin_summary)
                except Exception:
                    pass
        finally:
            super().closeEvent(event)

    def event(self, event):
        if event.type() in (QEvent.Type.WindowActivate, QEvent.Type.WindowDeactivate, QEvent.Type.Show, QEvent.Type.Hide):
            QTimer.singleShot(0, self._update_window_interaction_state)
        if event.type() == QEvent.Type.Show and hasattr(self, "refresh_timer"):
            # The 15 s refresh skips while hidden: catch up on reopen.
            QTimer.singleShot(0, self._refresh_if_changed)
        return super().event(event)

    def _owns_widget(self, widget):
        current = widget
        while current is not None:
            if current is self:
                return True
            current = current.parentWidget() if hasattr(current, "parentWidget") else None
        return False

    def _on_app_focus_changed(self, _old, _new):
        QTimer.singleShot(0, self._update_window_interaction_state)

    def _update_window_interaction_state(self, force_release=False):
        should_protect = False
        if not force_release and self.isVisible():
            app = QApplication.instance()
            if app is not None:
                focus_widget = app.focusWidget()
                active_popup = app.activePopupWidget()
                active_modal = app.activeModalWidget()
                should_protect = (
                    self.isActiveWindow()
                    or self._owns_widget(focus_widget)
                    or self._owns_widget(active_popup)
                    or self._owns_widget(active_modal)
                )

        if should_protect and not self._window_focus_protection_active:
            self._window_focus_protection_active = True
            self.begin_protected_interaction()
        elif not should_protect and self._window_focus_protection_active:
            self._window_focus_protection_active = False
            self.end_protected_interaction()
    
    def _create_data_transfer_card(self):
        """Settings → Back Up & Move: one .zip to back up, move to a new PC, restore."""
        import datatransfer
        card = self.create_card("Back Up & Move")
        body = QVBoxLayout()
        body.setContentsMargins(12, 4, 12, 12)
        body.setSpacing(8)
        desc = QLabel("Back up everything, or move it to a new PC.")
        desc.setToolTip("One file with your battles, settings, decklists, HUD buddy, window layout, screen "
                        "calibration and battle logs.")
        desc.setObjectName("settingsDesc")
        desc.setWordWrap(True)
        body.addWidget(desc)
        self._data_status = QLabel("")
        self._data_status.setObjectName("settingsDesc")
        self._data_status.setWordWrap(True)
        self._data_status.setTextFormat(Qt.TextFormat.RichText)

        row = QHBoxLayout()
        row.setSpacing(8)

        def button(text, tip, slot):
            b = QPushButton(text)
            b.setObjectName("eloScaleBtn")
            b.setFixedHeight(28)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            row.addWidget(b)
            return b

        button("Export…", "Save a backup .zip (default: your Downloads folder).", self._export_data)
        button("Import…", "Restore a backup .zip. What's here now is copied to Backups\\ first.", self._import_data)
        clouds = datatransfer.cloud_folders()
        for label, folder in clouds:
            button(f"Save to {label}", f"Export straight into your synced {label} folder:\n{folder}",
                   lambda _c=False, f=folder, n=label: self._export_data(folder=f, cloud=n))
        synced = {label for label, _ in clouds}
        for label, url in datatransfer.CLOUD_UPLOAD_PAGES:
            if label not in synced:
                button(f"Upload to {label} ↗", f"Export to Downloads, then open {label} to upload the file "
                                                "(it's selected in Explorer for dragging in).",
                       lambda _c=False, n=label, u=url: self._export_data(upload_page=u, cloud=n))
        row.addStretch()
        body.addLayout(row)
        body.addWidget(self._data_status)
        card.layout().addLayout(body)
        return card

    def _export_data(self, folder=None, upload_page=None, cloud=None):
        import datatransfer
        from PySide6.QtWidgets import QFileDialog
        name = datatransfer.default_export_name()
        if folder:
            path = os.path.join(folder, name)
        elif upload_page:
            path = os.path.join(os.path.expanduser("~"), "Downloads", name)
        else:
            self.begin_protected_interaction()
            try:
                path, _ = QFileDialog.getSaveFileName(self, "Export your data",
                                                      os.path.join(os.path.expanduser("~"), "Downloads", name),
                                                      "Backup (*.zip)")
            finally:
                self.end_protected_interaction()
            if not path:
                return
        try:
            result = datatransfer.export_data(path)
        except Exception as exc:
            self._data_status.setText(f"<span style='color:#EF9A9A'>Export failed: {exc}</span>")
            return
        where = f"your {cloud} folder" if folder else os.path.dirname(path)
        self._data_status.setText(f"<span style='color:#81C784'>Exported {result['battles']} battles and "
                                  f"{result['logs']} battle logs</span> to {where}: <b>{os.path.basename(path)}</b>. "
                                  "Your OpenAI key isn't included.")
        if upload_page:
            webbrowser.open(upload_page)
        if upload_page or not folder:
            try:
                subprocess.Popen(["explorer", f"/select,{os.path.normpath(path)}"])
            except Exception:
                pass

    def _import_data(self):
        import datatransfer
        from PySide6.QtWidgets import QFileDialog
        self.begin_protected_interaction()
        try:
            path, _ = QFileDialog.getOpenFileName(self, "Import a backup", os.path.join(os.path.expanduser("~"), "Downloads"),
                                                  "Backup (*.zip)")
            if not path:
                return
            try:
                manifest = datatransfer.read_manifest(path)
            except ValueError as exc:
                QMessageBox.warning(self, "Import", str(exc))
                return
            answer = QMessageBox.question(
                self, "Import your data",
                f"Restore {manifest.get('battles', 0)} battles and your settings from this backup "
                f"(made {str(manifest.get('created', ''))[:16].replace('T', ' ')}, v{manifest.get('version', '?')})?\n\n"
                "Your current data is copied to the Backups folder first.")
        finally:
            self.end_protected_interaction()
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            result = datatransfer.import_data(path)
        except Exception as exc:
            self._data_status.setText(f"<span style='color:#EF9A9A'>Import failed: {exc}</span>")
            return
        self._data_status.setText(f"<span style='color:#81C784'>Restored {result['battles']} battles "
                                  f"({result['files']} files).</span> Restart the app to load everything. "
                                  f"Your previous data is in {result['backup']}.")
        self._deck_dashboards_dirty = True
        QTimer.singleShot(0, self.load_stats)

    def _check_updates_now(self):
        """The overlay shows the result in its update card; without an overlay
        (dashboard started on its own) a message box does."""
        overlay = self.parent_overlay
        if overlay is not None and hasattr(overlay, "check_for_updates"):
            overlay.check_for_updates()
            return
        import updater
        from version import APP_VERSION
        release = updater.update_available({})
        if release:
            QMessageBox.information(self, "Update available",
                                    f"Version {release['version']} is out (you have {APP_VERSION}).\n"
                                    "Start the app from its shortcut to install it with one click, "
                                    f"or download it from:\n{release['page']}")
        else:
            QMessageBox.information(self, "Up to date", f"You have the latest version ({APP_VERSION}).")

    def show_api_key_setting(self):
        """Settings tab, scrolled to the OpenAI key field, focused and pulsed
        (the manual-mode notice and the deck card link here)."""
        index = self._main_tab_index(SETTINGS_TAB)
        if index < 0 or not hasattr(self, "api_key_input"):
            return
        self.tab_widget.setCurrentIndex(index)
        combo = getattr(self, "ai_provider_combo", None)
        if combo is not None and combo.currentData() not in ("auto", "openai", "compatible"):
            # Off / Built-in AI have no key field: switch to the one that does.
            combo.setCurrentIndex(max(0, combo.findData("auto")))
        compat = combo is not None and combo.currentData() == "compatible"
        field = self.ai_base_url_input if compat else self.api_key_input

        def focus():
            try:
                self.settings_scroll.ensureWidgetVisible(field, 40, 120)
                field.setFocus()
                card = getattr(self, "parser_card", None) or field.parentWidget()
                FlashOverlay(card if card is not None else field, radius=10, color="#F0B43C")
            except Exception:
                pass
        QTimer.singleShot(120, focus)

    def start_tutorial(self):
        """Settings -> Startup -> Show the tutorial again (and the first run
        of the dashboard on its own)."""
        import tutorial
        overlay = self.parent_overlay
        if overlay is not None and overlay.isVisible():
            # Over the game: fold the dashboard away and start at the HUD's arrow.
            self.minimize_to_overlay()
            tutorial.start(overlay=overlay, window=self, start_at_hud=True)
        else:
            tutorial.start(overlay=overlay, window=self, start_at_hud=False)

    def minimize_to_overlay(self):
        """Minimize stats window back to mini overlay"""
        self.is_minimized = True
        self.hide()
        if self.parent_overlay:
            self.parent_overlay.arrow_label.setText("▲")  # Flip arrow back up

    def _restore_dashboard(self):
        """Undo minimize_to_overlay (e.g. once a decklist export is linked)."""
        self.is_minimized = False
        self.show()
        self.raise_()
        self.activateWindow()
        if self.parent_overlay:
            self.parent_overlay.arrow_label.setText("▼")

    def create_stats_tab(self):
        """Create stats tab with all statistics"""
        scroll = self._create_standard_scroll_area()
        self.stats_scroll = scroll
        
        content_widget = QWidget()
        content_widget.setObjectName("contentWidget")
        content_layout = QVBoxLayout(content_widget)
        content_layout.setSpacing(8)
        content_layout.setContentsMargins(12, 8, 12, 20)  # Added bottom padding
        
        # Stats cards
        self.stats_summary = self.create_stats_cards()
        content_layout.addWidget(self.stats_summary)
        
        # Graphs section
        content_layout.addWidget(self.create_graphs_section())
        
        # Deck usage section
        self.deck_usage_widget = self.create_deck_section()
        content_layout.addWidget(self.deck_usage_widget)
        
        # Recent battles
        self.recent_battles_widget = self.create_battles_section()
        content_layout.addWidget(self.recent_battles_widget)
        
        content_layout.addStretch()
        
        scroll.setWidget(content_widget)
        return scroll

    def create_decks_tab(self):
        """Create per-deck dashboards with streamlined navigation."""
        outer = QWidget()
        outer.setObjectName("contentWidget")
        vlayout = QVBoxLayout(outer)
        vlayout.setContentsMargins(12, 8, 12, 12)
        vlayout.setSpacing(0)

        self.deck_tabs = QTabWidget()
        self.deck_tab_bar = DeckTabBar()
        self.deck_tabs.setTabBar(self.deck_tab_bar)
        self.deck_tabs.setObjectName("deckTabs")
        self.deck_tabs.setDocumentMode(True)
        self.deck_tabs.setMovable(True)
        self.deck_tabs.setUsesScrollButtons(True)
        self.deck_tabs.setCornerWidget(self._create_deck_search_widget(), Qt.Corner.TopRightCorner)
        self.deck_tab_bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.deck_tab_bar.customContextMenuRequested.connect(self._deck_tab_menu)
        vlayout.addWidget(self.deck_tabs, stretch=1)

        return outer

    def _deck_tab_menu(self, pos):
        """Right-click a deck's tab: delete it (same as the trash button on its page)."""
        from PySide6.QtWidgets import QMenu
        idx = self.deck_tab_bar.tabAt(pos)
        name = self.deck_tab_bar.tabToolTip(idx) if idx >= 0 else ""
        if not name or name not in self.deck_tab_lookup:
            return
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background: #121823; color: #E6ECF5; border: 1px solid rgba(255,255,255,0.10);"
            " border-radius: 8px; padding: 6px 0; }"
            "QMenu::item { padding: 6px 22px 6px 16px; font-size: 11px; }"
            "QMenu::item:selected { background: rgba(232,90,90,0.30); }")
        menu.addAction(f"Delete {name}…", lambda: self._delete_deck(name))
        menu.exec(self.deck_tab_bar.mapToGlobal(pos))

    def _create_deck_search_widget(self):
        container = QWidget()
        layout = QHBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        import_btn = QPushButton("＋ Import decklist")
        import_btn.setObjectName("limitlessBtn")
        import_btn.setFixedHeight(26)
        import_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        import_btn.setToolTip("Add a decklist: paste one, or export it in Pokémon TCG Live and it's picked up")
        import_btn.clicked.connect(lambda: self._import_decklist_dialog(None))
        self._deck_import_btn = import_btn
        layout.addWidget(import_btn)

        self.deck_search_input = QLineEdit()
        self.deck_search_input.setObjectName("deckSearchInput")
        self.deck_search_input.setPlaceholderText("Find deck")
        self.deck_search_input.setFixedWidth(150)
        self.deck_search_input.hide()
        self.deck_search_input.textChanged.connect(self._filter_deck_tabs)
        self.deck_search_input.returnPressed.connect(self._focus_current_deck_match)
        layout.addWidget(self.deck_search_input)

        self.deck_search_btn = QToolButton()
        self.deck_search_btn.setObjectName("deckSearchBtn")
        self.deck_search_btn.setText("⌕")
        self.deck_search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.deck_search_btn.setToolTip("Find a deck tab")
        self.deck_search_btn.clicked.connect(self._toggle_deck_search)
        layout.addWidget(self.deck_search_btn)

        return container

    def _toggle_deck_search(self):
        if not hasattr(self, "deck_search_input"):
            return
        visible = self.deck_search_input.isVisible()
        self.deck_search_input.setVisible(not visible)
        if visible:
            self.deck_search_input.clear()
        else:
            self.deck_search_input.setFocus()
            self.deck_search_input.selectAll()

    def _filter_deck_tabs(self, text):
        text = (text or "").strip().lower()
        if not text:
            return
        for idx in range(self.deck_tabs.count()):
            full_name = self.deck_tabs.tabBar().tabToolTip(idx) or self.deck_tabs.tabText(idx)
            if text in full_name.lower():
                self.deck_tabs.setCurrentIndex(idx)
                break

    def _focus_current_deck_match(self):
        if hasattr(self, "deck_search_input"):
            self._filter_deck_tabs(self.deck_search_input.text())

    def _choose_deck_icon(self, deck_name):
        choices = self._deck_icon_choices()

        matched_meta = self._match_limitless_row(deck_name)
        default_icons = []
        if matched_meta:
            default_icons = list((matched_meta.get("row") or {}).get("icons", [])[:3])
        current_icons = self.deck_icon_overrides.get(deck_name) or self._resolved_deck_icons(deck_name, default_icons)

        dialog = DeckIconPickerDialog(
            self,
            deck_name,
            choices,
            current_icons=current_icons,
            default_icons=default_icons,
        )
        self.begin_protected_interaction()
        try:
            result = dialog.exec()
        finally:
            self.end_protected_interaction()
        if dialog.reset_requested:
            self.deck_icon_overrides.pop(deck_name, None)
            self._save_deck_icon_overrides()
            self._apply_deck_icon_change(deck_name, default_icons)
            return
        if result != QDialog.DialogCode.Accepted:
            return

        chosen = dialog.chosen_icons()[:3]
        for sprite_name in chosen:
            if self._ensure_sprite_cached_local(sprite_name) is None:
                QMessageBox.warning(
                    self,
                    "Icon Not Found",
                    f"Couldn't load a sprite for '{sprite_name}'. Try another Pokemon name.",
                )
                return

        normalized_default = list(default_icons[:3])
        if not chosen or chosen == normalized_default:
            self.deck_icon_overrides.pop(deck_name, None)
        else:
            self.deck_icon_overrides[deck_name] = chosen
        self._save_deck_icon_overrides()
        self._apply_deck_icon_change(deck_name, default_icons)

    def _apply_deck_icon_change(self, deck_name, default_icons):
        # Each analysis caches its icons when the dashboard loads; update it
        # so the deck tab, deck page and usage list redraw with the new icons.
        icons = self._resolved_deck_icons(deck_name, default_icons)
        for analysis in self.deck_analyses or []:
            if analysis.get("deck_name") == deck_name:
                analysis["deck_icons"] = list(icons)
        self._refresh_deck_dashboards()
        self.update_deck_usage(self.deck_analyses)

    def _create_dashboard_card(self, title):
        card = QFrame()
        card.setObjectName("deckDashboardCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        title_label = QLabel(title)
        title_label.setObjectName("sectionHeader")
        layout.addWidget(title_label)
        return card, layout

    def _set_mouse_passthrough(self, widget):
        if widget is None:
            return
        widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        for child in widget.findChildren(QWidget):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def begin_protected_interaction(self):
        # The refresh timer keeps running: _refresh_if_changed itself skips
        # while a dialog, popup, drag or mouse press is in progress (BUG-028:
        # it used to stop whenever the window was focused).
        self._protected_interaction_depth += 1
        if self._protected_interaction_depth == 1:
            if self.parent_overlay and hasattr(self.parent_overlay, "suspend_stats_window_tracking"):
                self.parent_overlay.suspend_stats_window_tracking()

    def end_protected_interaction(self):
        if self._protected_interaction_depth <= 0:
            return
        self._protected_interaction_depth -= 1
        if self._protected_interaction_depth == 0:
            if self.parent_overlay and hasattr(self.parent_overlay, "resume_stats_window_tracking"):
                self.parent_overlay.resume_stats_window_tracking()

    def is_protected_interaction_active(self):
        return self._protected_interaction_depth > 0

    # One colour rule for the whole deck page, based on how sure we are the
    # deck wins more than it loses (P(win rate > 50%)) - not on raw cut-offs.
    WINNING, UNCLEAR, LOSING, NEUTRAL = "#66BB6A", "#F9A825", "#EF5350", "#6BB6E8"
    VERDICT_GAMES = 15           # deck verdict: effective games (or a range clear of par)
    MATCHUP_VERDICT_GAMES = 10   # matchup verdict: games (or a range clear of par)

    def _confidence_accent(self, p_above_even):
        if p_above_even is None:
            return self.NEUTRAL
        if p_above_even >= 0.7:
            return self.WINNING
        if p_above_even <= 0.3:
            return self.LOSING
        return self.UNCLEAR

    def _card_label(self, text, style):
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setStyleSheet(f"background: transparent; border: none; {style}")
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        return label

    def _create_estimate_card(self, title, headline, accent, low, mid, high, caption, tooltip,
                              benchmark=None, tag=None, benchmark_label=None, par=0.5):
        """Headline card: title, big number, range bar, one short caption.
        Everything else lives in the (styled) hover tooltip."""
        card = HoverCard(accent)
        card.setToolTip(tooltip)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(4)
        layout.addWidget(self._card_label(title, "color: rgba(168,182,204,0.75); font-size: 9px; font-weight: 700; letter-spacing: 1px;"))
        tag_html = f" <span style='font-size:10px; font-weight:500; color:#8A97AA'>{tag}</span>" if tag else ""
        layout.addWidget(self._card_label(f"{headline}{tag_html}", f"color: {accent}; font-size: 24px; font-weight: 700;"))
        if mid is not None:
            # One axis on every deck card (20-80%, wider only if a range needs
            # it): an auto-zoomed axis per card made bars incomparable.
            span = [v for v in (low, high, benchmark) if v is not None]
            domain = (min([0.2] + [math.floor((v - 0.02) * 20) / 20 for v in span]),
                      max([0.8] + [math.ceil((v + 0.02) * 20) / 20 for v in span]))
            layout.addWidget(RangeBar(low, mid, high, accent, benchmark=benchmark, show_scale=True,
                                      benchmark_label=benchmark_label, par=par,
                                      domain=(max(0.0, domain[0]), min(1.0, domain[1]))))
        if caption:
            layout.addWidget(self._card_label(caption, "color: rgba(200,212,228,0.72); font-size: 10px;"))
        layout.addStretch()
        return card

    def _create_mini_stat(self, title, value_text, accent, tooltip, extra_widget=None, caption=None):
        card = HoverCard(accent)
        card.setToolTip(tooltip)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(3)
        layout.addWidget(self._card_label(title, "color: rgba(168,182,204,0.75); font-size: 9px; font-weight: 700; letter-spacing: 1px;"))
        if value_text:
            layout.addWidget(self._card_label(value_text, f"color: {accent}; font-size: 15px; font-weight: 700;"))
        if caption:
            layout.addWidget(self._card_label(caption, "color: rgba(168,182,204,0.70); font-size: 9px;"))
        if extra_widget is not None:
            layout.addWidget(extra_widget)
        return card

    def _create_deck_visual_metrics(self, analysis):
        """Three headline cards (win rate / vs the meta / verdict) plus a row
        of compact stats. Visual first; details on hover."""
        post = analysis.get("posterior") or {}
        meta_adj = analysis.get("meta_adjusted")
        rank_summary = analysis.get("rank_summary", {})
        games = int(analysis.get("games") or 0)  # real games (estimate uses the weighted sample)
        # "Actual" = your real record; the estimate uses the weighted record.
        raw_games = analysis.get("games") or 0
        observed = (analysis.get("wins", 0) / raw_games) if raw_games else None
        limitless_wr = analysis.get("limitless_wr")

        container = QWidget()
        outer = QVBoxLayout(container)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(8)
        top = QGridLayout()
        top.setHorizontalSpacing(8)
        outer.addLayout(top)

        # 1. Win rate
        est = post.get("mean", 0.5) * 100.0
        deck_accent = self._confidence_accent(post.get("p_above_even") if games else None)
        level = int(round(post.get("level", 0.9) * 100))
        details = (f"Range {_pct_range(post.get('low', 0), post.get('high', 1))} · "
                   f"{post.get('games', 0):.1f} weighted games<br>"
                   f"{formulas.DIM}{RANGE_EXPLAINED.format(level=level)}{formulas.END}")
        if limitless_wr is not None:
            details += f"<br><span style='color:#FFD54F'>▍</span> Limitless average: {limitless_wr * 100:.1f}%"
        if post.get("alpha"):
            details += "<br>" + formulas.estimate(post)
        tip = infotip.tip(f"<b>Adjusted {est:.0f}%</b> · actual {analysis.get('record')} "
                          f"({(observed or 0) * 100:.0f}%)", details)
        # Adjusted, not your raw record: games weighted (format, league) and
        # pulled toward even while there are few of them.
        top.addWidget(self._create_estimate_card(
            "ADJUSTED WIN RATE", f"{est:.0f}%" if games else "--", deck_accent,
            post.get("low", 0), post.get("mean", 0.5), post.get("high", 1),
            ("Older format: not counted" if post.get("games", 0) <= 0 else None) if games else "No games yet",
            tip, benchmark=limitless_wr, benchmark_label="Limitless", par=post.get("par", 0.5),
        ), 0, 0)

        # 2. Meta Score (deck_score.py) - same number as the Meta tab
        scores, score_info = self._deck_scores()
        score = scores.get(f"you:{analysis.get('deck_name', '')}")
        if score and score.get("eff_games", 0) > 0:
            sc = score["score"] * 100.0
            ranked = score_info.get("ranked", 0)
            caption = f"{self._rank_text(score, with_range=False)} of {ranked}" if score.get("rank") else None
            meta_card = self._create_estimate_card(
                "META SCORE · EXPECTED WIN %", f"{sc:.0f}", self._confidence_accent(score["p_above_even"]),
                score["low"], score["score"], score["high"], caption,
                self._score_tooltip(analysis.get("deck_name", ""), score, score_info, True),
                par=score.get("par", 0.5),
            )
            meta_card.make_clickable(lambda d=analysis.get("deck_name", ""): self._show_deck_in_meta(d, "blended"))
            top.addWidget(meta_card, 0, 1)
        elif meta_adj:
            adj = meta_adj["mean"] * 100.0
            diff = (observed or 0) * 100.0 - adj
            mix = ("Your opponents matched the meta mix."
                   if abs(diff) < 2 else
                   f"Your opponents were {'easier' if diff > 0 else 'tougher'} than the meta "
                   f"({(observed or 0) * 100:.0f}% raw → {adj:.0f}%).")
            tip = infotip.tip(
                f"<b>{adj:.0f}% expected vs today's meta</b>",
                f"Range {_pct_range(meta_adj['low'], meta_adj['high'])} · {mix}<br>"
                f"{formulas.DIM}Your matchups weighted by how common each deck is on Limitless; "
                f"unfaced decks count at your overall rate.{formulas.END}")
            top.addWidget(self._create_estimate_card(
                "EXPECTED WIN % VS META", f"{adj:.0f}%", self._confidence_accent(meta_adj.get("p_above_even")),
                meta_adj["low"], meta_adj["mean"], meta_adj["high"], None, tip,
            ), 0, 1)
        else:
            top.addWidget(self._create_estimate_card(
                "EXPECTED WIN % VS META", "--", "#AAB7CB", 0, None, 0, "Needs meta data",
                "Open the Meta tab once to load it."), 0, 1)

        # 3. Verdict
        p_even = post.get("p_above_even", 0.5)
        verdict = verdict_from_probability(p_even) if games else "No games"
        # A verdict needs enough games or a range that already excludes par;
        # before that the words over-read noise (Stats Review §3.8).
        n_eff = post.get("games", 0) or 0
        decided = post.get("low", 0) > post.get("par", 0.5) or post.get("high", 1) < post.get("par", 0.5)
        early = bool(games) and n_eff < self.VERDICT_GAMES and not decided
        if early:
            verdict = "Too early"
        par_text = _par_text(post.get("par", 0.5))
        details = (f"{analysis.get('confidence_note', '')}<br>" + formulas.verdict(p_even, post.get("par", 0.5)))
        if analysis.get("p_beats_limitless") is not None:
            details += (f"<br>{analysis['p_beats_limitless'] * 100:.0f}% chance you beat the Limitless average "
                        f"({limitless_wr * 100:.1f}%)")
        if early:
            tip = infotip.tip(f"<b>Too early</b> · {n_eff:.0f} of {self.VERDICT_GAMES} weighted games",
                              f"The range still includes {par_text}. A verdict comes at {self.VERDICT_GAMES} games, "
                              f"or sooner once the range clears it.<br>{details}")
        else:
            tip = infotip.tip(f"<b>{p_even * 100:.0f}% chance</b> it's above {par_text}", details)
        top.addWidget(self._create_estimate_card(
            "VERDICT", verdict, self._confidence_accent(p_even if games and not early else None), 0, None, 0,
            (f"{self.VERDICT_GAMES - n_eff:.0f} more games" if early else
             f"{p_even * 100:.0f}% above {par_text}") if games else "", tip), 0, 2)
        for col in range(3):
            top.setColumnStretch(col, 1)

        # Compact row
        adv = QGridLayout()
        adv.setHorizontalSpacing(8)
        outer.addLayout(adv)
        own = (score or {}).get("own")
        if own and score.get("eff_games", 0) > 0:
            caption = (f"{self._rank_text(own, with_range=False)} of {score_info.get('ranked', 0)}"
                       if own.get("rank") else None)
            own_card = self._create_mini_stat(
                "META SCORE · OWN GAMES ONLY", f"{own['score'] * 100:.0f} ±{(own['high'] - own['low']) * 50:.1f}", "#B39DDB",
                infotip.tip(f"<b>{own['score'] * 100:.1f}</b> from your games only"
                            + (f" · {self._rank_text(own)} of {score_info.get('ranked', 0)}" if own.get("rank") else ""),
                            f"Range {_pct_range(own['low'], own['high'])}<br>" + formulas.own_score(own, score_info)),
                caption=caption)
            own_card.make_clickable(lambda d=analysis.get("deck_name", ""): self._show_deck_in_meta(d, "own"))
            adv.addWidget(own_card, 0, 0)
        else:
            rw = rank_summary.get("weighted_winrate", 0.0) * 100.0
            adv.addWidget(self._create_mini_stat(
                "RANK-WEIGHTED WIN RATE", f"{rw:.0f}%" if games else "--", self.NEUTRAL,
                "Higher-rank games count more"
                + (f" · avg rank {rank_summary['avg_rank']:.0f}" if rank_summary.get("avg_rank") is not None else "")), 0, 0)
        form = analysis.get("recent_form") or {}
        strip = ResultStrip(form.get("games_list", [])) if form.get("games") else None
        if strip is not None:
            count = len(strip.games)
            strip.clicked.connect(lambda i, s=strip, n=count: self._jump_to_recent_game(s, n - 1 - i))
        adv.addWidget(self._create_mini_stat(
            f"LAST {form.get('games', 0)}" if form.get("games") else "RECENT",
            f"{form['wins']}-{form['games'] - form['wins']}" if form.get("games") else "--",
            self.NEUTRAL, "", extra_widget=strip), 0, 1)
        if limitless_wr is not None:
            edge = est - limitless_wr * 100.0
            p_beat = analysis.get("p_beats_limitless")
            lo_edge = (post.get("low", 0) - limitless_wr) * 100.0
            hi_edge = (post.get("high", 0) - limitless_wr) * 100.0
            # Coloured only when the difference is likely real (P >= 70% / <= 30%).
            adv.addWidget(self._create_mini_stat(
                "ADJUSTED VS LIMITLESS AVG", f"{edge:+.0f} pts", self._confidence_accent(p_beat),
                infotip.tip(
                    f"<b>{edge:+.0f} pts</b>: your adjusted win rate vs the Limitless average ({limitless_wr * 100:.1f}%)",
                    f"Likely {lo_edge:+.0f} to {hi_edge:+.0f} pts"
                    + (f" · {p_beat * 100:.0f}% chance you're above it" if p_beat is not None else "")
                    + f"<br>{formulas.DIM}Limitless is mostly best-of-three, the ladder best-of-one: "
                      f"small gaps are noise.{formulas.END}")), 0, 2)
        else:
            adv.addWidget(self._create_mini_stat("ADJUSTED VS LIMITLESS AVG", "--", "#AAB7CB",
                                                 "No Limitless archetype matches this deck name"), 0, 2)
        faced = self._create_mini_stat(
            "META SHARE FACED", f"{(meta_adj or {}).get('coverage', 0) * 100:.0f}%", self.NEUTRAL,
            "Share of the meta you've faced with this deck")
        faced.make_clickable(lambda c=faced: self._scroll_to_matchups(c))
        adv.addWidget(faced, 0, 3)
        for col in range(4):
            adv.setColumnStretch(col, 1)
        return container

    def _deck_trend_points(self, deck_name):
        """SeriesChart points for a deck page: the weighted estimate after
        each game with its 90% range (same maths as the Adjusted win rate card and
        the dashboard chart), the raw win % so far dashed."""
        battles = [b for b in self.db.get_deck_battles_detailed(deck_name) if not b.get("imported")]
        expansions = cached_expansions("en")
        points = []
        total = sq = ws = ls = ts = 0.0
        raw = {"W": 0, "L": 0, "T": 0}
        win_c, loss_c, tie_c = "#66BB6A", "#EF5350", "#9AA5B1"
        for i, b in enumerate(battles):
            try:
                when = datetime.fromisoformat(str(b["timestamp"]))
            except Exception:
                continue
            kind = self._result_kind(b["result"])
            raw[kind] += 1
            weight = battle_weight(b, expansions)
            if weight > 0:
                total += weight
                sq += weight * weight
                if kind == "W":
                    ws += weight
                elif kind == "L":
                    ls += weight
                else:
                    ts += weight
            scale = total / sq if sq else 0.0  # rescale to Kish's effective sample
            post = win_rate_posterior(ws * scale, ls * scale, ts * scale)
            actual = result_rate(raw["W"], raw["L"], raw["T"])
            color = {"W": win_c, "L": loss_c, "T": tie_c}[kind]
            label = {"W": "Win", "L": "Loss", "T": "Tie"}[kind]
            record = f"{raw['W']}-{raw['L']}" + (f"-{raw['T']}" if raw["T"] else "")
            short = {"W": "W", "L": "L", "T": "T"}[kind]
            tip = [f"{post['mean'] * 100:.0f}%   range {_pct_range(post['low'], post['high'])}",
                   f"Game {len(points) + 1} · {short} vs {b['opponent']}" if b.get("opponent")
                   else f"Game {len(points) + 1} · {label}",
                   f"{_short_day(when)} · {_clock(when)}",
                   f"Actual so far: {actual * 100:.0f}% ({record})" if actual is not None else record]
            if weight <= 0:
                tip.append("Older format, not counted")
            elif abs(weight - 1.0) >= 0.005:
                tip.append(f"Counts ×{weight:.2f} · {post['games']:.1f} weighted games")
            points.append({"y": post["mean"] * 100, "lo": post["low"] * 100, "hi": post["high"] * 100,
                           "alt": actual * 100 if actual is not None else None, "t": when,
                           "dot": color, "strip": color, "tip": tip})
        return points

    def _create_deck_trend_card(self, analysis):
        card, layout = self._create_dashboard_card("ADJUSTED WIN RATE OVER TIME")
        points = self._deck_trend_points(analysis.get("deck_name", ""))
        if not points:
            empty = QLabel("No battle history is available for this deck yet.")
            empty.setObjectName("deckMetricNote")
            layout.addWidget(empty)
            return card
        chart = SeriesChart("#6BB6E8")
        chart.y_format = lambda v: f"{v:.0f}%"
        chart.y_clamp = (0, 100)
        chart.y_include = (50,)
        chart.y_min_pad = 5
        chart.setMinimumHeight(250)
        chart.set_data(points, animate=False)
        layout.addWidget(chart)
        legend = QLabel(
            "<span style='color:#6BB6E8'>━●</span> adjusted &nbsp;&nbsp;"
            "<span style='color:rgba(255,255,255,0.55)'>┅</span> actual so far &nbsp;&nbsp;"
            "<span style='color:#6BB6E8'>▒</span> range")
        legend.setToolTip(infotip.tip(
            "Adjusted vs actual win rate per game",
            "Adjusted is weighted like the Adjusted win rate card (format age × league). Actual is your raw win % so far. "
            "Early swings are mostly noise.<br>" + RANGE_EXPLAINED.format(level=90)))
        legend.setTextFormat(Qt.TextFormat.RichText)
        legend.setObjectName("deckMetricNote")
        legend.setWordWrap(True)
        layout.addWidget(legend)
        return card

    def _create_deck_rank_card(self, analysis):
        """Compact ladder rank over this deck's games (charts.deck_rank_points).
        None when no game has a rank; a one-line note for a single game."""
        battles = [b for b in self.db.get_deck_battles_detailed(analysis.get("deck_name", ""))
                   if not b.get("imported")]
        points = deck_rank_points(battles)
        if not points:
            return None
        card, layout = self._create_dashboard_card("RANK WITH THIS DECK")
        if len(points) < 2:
            only = points[0]
            note = QLabel("Chart appears after your next ranked game.")
            note.setToolTip(f"Rank {only['y']:,} ({league_name(only['y'])}), {only['tip'][2]}")
            note.setObjectName("deckMetricNote")
            note.setWordWrap(True)
            layout.addWidget(note)
            return card
        layout.addWidget(make_deck_rank_chart(points))
        legend = QLabel(
            f"<span style='color:{WIN_COLOR}'>●</span> win &nbsp;"
            f"<span style='color:{LOSS_COLOR}'>●</span> loss &nbsp;&nbsp;"
            f"{deck_rank_summary(points)}")
        legend.setToolTip(infotip.tip(
            "Your ladder rank after each game with this deck",
            "Games with other decks in between aren't shown, so a step can include them."))
        legend.setTextFormat(Qt.TextFormat.RichText)
        legend.setObjectName("deckMetricNote")
        legend.setWordWrap(True)
        layout.addWidget(legend)
        return card

    def _load_meta_cache(self, source):
        cache_file = os.path.join(BASE_DIR, f".meta_cache_{source}.json")
        if not os.path.exists(cache_file):
            return None
        try:
            with open(cache_file, "r", encoding="utf-8") as handle:
                return json.load(handle)
        except Exception:
            return None

    def _load_deck_icon_overrides(self):
        if not os.path.exists(DECK_ICON_OVERRIDE_FILE):
            return {}
        try:
            with open(DECK_ICON_OVERRIDE_FILE, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_deck_icon_overrides(self):
        try:
            with open(DECK_ICON_OVERRIDE_FILE, "w", encoding="utf-8") as handle:
                json.dump(self.deck_icon_overrides, handle, ensure_ascii=False, indent=2)
        except Exception:
            pass
        # Invalidate the cached icon choices since overrides changed.
        self._deck_icon_choices_cache = None

    def _deck_icon_choices(self):
        # Cache the computed choices so opening the icon picker repeatedly
        # doesn't re-scan the cache directory and re-iterate meta rows each time.
        if getattr(self, "_deck_icon_choices_cache", None) is not None:
            return self._deck_icon_choices_cache
        choices = set()
        for row in self._top_limitless_rows():
            for sprite_name in row.get("icons", []) or []:
                if sprite_name:
                    choices.add(sprite_name)
        if os.path.isdir(META_ICON_CACHE_DIR):
            for file_name in os.listdir(META_ICON_CACHE_DIR):
                if file_name.lower().endswith(".png"):
                    choices.add(file_name[:-4].replace("_", "/"))
        for icons in self.deck_icon_overrides.values():
            for sprite_name in icons or []:
                if sprite_name:
                    choices.add(sprite_name)
        self._deck_icon_choices_cache = sorted(choices)
        return self._deck_icon_choices_cache

    def _ensure_sprite_cached_local(self, sprite_name):
        return _fetch_sprite_to_cache(sprite_name)

    def _resolved_deck_icons(self, deck_name, matched_icons=None):
        override_icons = list((self.deck_icon_overrides.get(deck_name) or [])[:3])
        if override_icons:
            return override_icons
        icons = []
        seen = set()
        for sprite_name in (matched_icons or [])[:3]:
            if sprite_name and sprite_name not in seen:
                icons.append(sprite_name)
                seen.add(sprite_name)
        return icons

    def _top_limitless_rows(self, limit=None):
        rows = []
        if self.limitless_standard_meta:
            rows = list(self.limitless_standard_meta.get("rows", []))
        return rows[:limit] if limit else rows

    def _match_limitless_row(self, deck_name):
        """Cached: fuzzy-matching a name against every Limitless row
        (difflib) was most of a refresh (BUG-028). The only other inputs are
        the meta data object and the base-archetype file."""
        meta = self.limitless_standard_meta
        signature = deck_archetypes_signature()
        cache = getattr(self, "_meta_match_cache", None)
        if cache is None or cache[0] is not meta or cache[1] != signature:
            cache = (meta, signature, {})
            self._meta_match_cache = cache
        key = deck_name or ""
        if key not in cache[2]:
            cache[2][key] = match_meta_row(deck_name, self._top_limitless_rows())
        hit = cache[2][key]
        return dict(hit) if hit else hit

    def _field_benchmark_winrate(self, limit=10):
        rows = self._top_limitless_rows(limit)
        weight_total = sum(max(1, int(row.get("count", 0) or 0)) for row in rows)
        if not rows or weight_total <= 0:
            return None
        weighted = sum((float(row.get("win_pct", 0) or 0) / 100.0) * max(1, int(row.get("count", 0) or 0)) for row in rows)
        return (weighted / weight_total) * 100.0

    def _format_record_text(self, wins=0, losses=0, ties=0):
        wins = int(wins or 0)
        losses = int(losses or 0)
        ties = int(ties or 0)
        if ties > 0:
            return f"{wins}-{losses}-{ties}"
        return f"{wins}-{losses}"

    def _percent_accent(self, pct):
        if pct >= 55:
            return "#66BB6A"
        if pct >= 50:
            return "#4A9FD8"
        return "#EF5350"

    def _deck_tab_label(self, deck_name):
        return deck_name if len(deck_name) <= 22 else f"{deck_name[:19]}..."

    def _icon_for_deck(self, deck_name, icons=None, size=20):
        return QIcon(self._deck_sprite(deck_name, icons, size))

    def _deck_sprite(self, deck_name, icons=None, size=20):
        """The deck's first sprite (sharp, screen resolution) or its placeholder."""
        if self._deck_initial(deck_name) == "?":
            icons = []  # catch-all bucket: pixel "?" icon
        for sprite_name in (icons or [])[:2]:
            pixmap = self._load_sprite_pixmap(sprite_name, size)
            if pixmap is not None:
                return pixmap
        return self._build_placeholder_sprite(self._deck_initial(deck_name), size)

    def _build_top_meta_matrix(self, matchup_entries, limit=8):
        aggregate = {}
        for entry in matchup_entries:
            meta_match = entry.get("matched_meta")
            if not meta_match or meta_match.get("rank", 999) > limit:
                continue
            meta_row = meta_match.get("row", {})
            key = meta_row.get("id") or meta_row.get("deck")
            if key not in aggregate:
                aggregate[key] = {
                    "games": 0,
                    "wins": 0,
                    "losses": 0,
                    "ties": 0,
                }
            aggregate[key]["games"] += entry.get("games", 0)
            aggregate[key]["wins"] += entry.get("wins", 0)
            aggregate[key]["losses"] += entry.get("losses", 0)
            aggregate[key]["ties"] += entry.get("ties", 0)

        rows = []
        for meta_row in self._top_limitless_rows(limit):
            key = meta_row.get("id") or meta_row.get("deck")
            local = aggregate.get(key, {"games": 0, "wins": 0, "losses": 0, "ties": 0})
            summary = win_rate_posterior(local["wins"], local["losses"], local["ties"], prior_strength=SIMPLE_PRIOR_GAMES)
            rows.append({
                "meta_row": meta_row,
                "games": local["games"],
                "wins": local["wins"],
                "losses": local["losses"],
                "ties": local["ties"],
                "summary": summary,
            })
        return rows

    def _build_deck_analysis(self, deck_name, games, wins, losses, ties=0, last_played=None):
        summary = win_rate_posterior(wins, losses, ties, prior_strength=SIMPLE_PRIOR_GAMES)
        # Rank-weighted Elo win rate: weights each battle by the rank it was
        # played at, so high-rank results count more and sub-Masterball games
        # are heavily discounted.
        rank_battles = self.db.get_deck_battles_with_rank(deck_name)
        rank_summary = rank_weighted_winrate(rank_battles)
        matched_meta = self._match_limitless_row(deck_name)
        opponent_rows = self.db.get_deck_matchups(deck_name)
        matchup_entries = []
        for opponent_name, opp_games, opp_wins, opp_losses, opp_ties in opponent_rows:
            opp_summary = win_rate_posterior(opp_wins, opp_losses, opp_ties, prior_strength=SIMPLE_PRIOR_GAMES)
            opp_meta = self._match_limitless_row(opponent_name)
            matchup_entries.append({
                "deck": opponent_name,
                "games": opp_games,
                "wins": opp_wins,
                "losses": opp_losses,
                "ties": opp_ties,
                "summary": opp_summary,
                "matched_meta": opp_meta,
            })

        top_meta_games = sum(
            entry["games"]
            for entry in matchup_entries
            if entry.get("matched_meta") and entry["matched_meta"].get("rank", 999) <= 10
        )
        field_benchmark = self._field_benchmark_winrate()
        matched_row = matched_meta.get("row") if matched_meta else None
        bayes_pct = summary["mean"] * 100.0
        delta_vs_meta = None
        if matched_row:
            delta_vs_meta = bayes_pct - float(matched_row.get("win_pct", 0) or 0)
        elif field_benchmark is not None:
            delta_vs_meta = bayes_pct - field_benchmark

        recent_battles = self.db.get_deck_recent_battles(deck_name, limit=10)  # = the Last 10 strip
        deck_icons = self._resolved_deck_icons(deck_name, (matched_row or {}).get("icons", []))
        if not deck_icons:
            # A name that matches no meta deck: guess from the deck's list.
            from decklists import decklist_for_deck
            deck_icons = self._icons_from_list(deck_name, (decklist_for_deck(deck_name) or {}).get("text") or "")

        # ── v2.4.1 statistics (see deck_analytics) ──
        # Your games are weighted (expansion era x tournament / league; adjustable
        # in Settings → Data Weights) and rescaled to the effective sample size.
        detailed = self.db.get_deck_battles_detailed(deck_name)
        expansions = cached_expansions("en")
        ww, wl, wt = weighted_record(detailed, expansions)
        posterior = win_rate_posterior(ww, wl, wt)
        by_opponent = {}
        for battle in detailed:
            by_opponent.setdefault(battle.get("opponent"), []).append(battle)
        for entry in matchup_entries:
            entry["w_record"] = weighted_record(by_opponent.get(entry.get("deck"), []), expansions)
        confidence_label = confidence_tier(posterior["low"], posterior["high"])[1]
        confidence_note = confidence_text(posterior["low"], posterior["high"], posterior["games"])
        # Every meta archetype (not just the top 8), with your record against
        # it. Opponents that match no archetype count toward "Other".
        meta_rows = self._top_limitless_rows()
        field = []
        field_index = {}
        for meta_row in meta_rows:
            key = meta_row.get("id") or meta_row.get("deck")
            # English-legal field only: Japan-only decks (cards not released
            # in English yet) can't be faced on the ladder.
            share = meta_row.get("share_en", meta_row.get("share", 0))
            if not share:
                continue
            field_index[key] = len(field)
            field.append({"key": key, "deck": meta_row.get("deck", ""), "share": share,
                          "meta_row": meta_row, "wins": 0, "losses": 0, "ties": 0})
        other_index = next((i for i, f in enumerate(field) if str(f["deck"]).strip().lower() == "other"), None)
        for entry in matchup_entries:
            opp_meta = entry.get("matched_meta")
            idx = field_index.get((opp_meta.get("row", {}).get("id") or opp_meta.get("row", {}).get("deck"))) if opp_meta else None
            if idx is None:
                idx = other_index
            entry["field_index"] = idx
            if idx is None:
                continue
            for k in ("wins", "losses", "ties"):
                field[idx]["raw_" + k] = field[idx].get("raw_" + k, 0) + (entry.get(k, 0) or 0)  # display
        # Statistics: each game split between its label and the card read
        # (label_dist), weighted per game, so a doubtful label counts partly.
        label_index = {}

        def field_key(deck):
            if deck not in label_index:
                hit = self._match_limitless_row(deck)
                row = (hit or {}).get("row") or {}
                label_index[deck] = field_index.get(row.get("id") or row.get("deck")) if hit else None
                if label_index[deck] is None:
                    label_index[deck] = other_index
            return label_index[deck]
        groups = self._split_by_archetype(detailed, meta_rows, field_key)
        for idx, rec in self._scaled_group_records(detailed, groups, expansions).items():
            for k, v in zip(("wins", "losses", "ties"), rec):
                field[idx][k] += v
        meta_adjusted = meta_adjusted_winrate(posterior, field) if field and games else None
        # Matchup estimates pooled toward the deck's own win rate.
        for entry in matchup_entries:
            entry["posterior"] = win_rate_posterior(*(entry.get("w_record") or (0, 0, 0)),
                                                    prior_mean=posterior["mean"], prior_strength=6.0)
        # In-person / Japan-only archetypes have placements but no W/L record.
        limitless_wr = (result_rate(matched_row.get("wins"), matched_row.get("losses"), matched_row.get("ties"))
                        if matched_row and (matched_row.get("wins") or matched_row.get("losses")) else None)
        p_beats_limitless = probability_above(posterior, limitless_wr) if limitless_wr else None
        form_rows = self.db.get_deck_recent_battles(deck_name, limit=10)
        form_wins = sum(1 for r in form_rows if str(r[3]).lower() == "win")
        recent_form = {
            "games": len(form_rows),
            "wins": form_wins,
            # oldest first: (won, tooltip)
            "games_list": [
                (str(r[3]).lower() == "win",
                 f"<b>{'Win' if str(r[3]).lower() == 'win' else 'Loss'}</b> vs {r[2]}<br>"
                 f"<span style='color:#8A97AA'>{str(r[0])[:16]}</span>")
                for r in reversed(form_rows)
            ],
        }

        return {
            "posterior": posterior,
            "confidence_label": confidence_label,
            "confidence_note": confidence_note,
            "meta_adjusted": meta_adjusted,
            "limitless_wr": limitless_wr,
            "p_beats_limitless": p_beats_limitless,
            "recent_form": recent_form,
            "deck_name": deck_name,
            "games": games,
            "wins": wins,
            "losses": losses,
            "ties": ties,
            "last_played": last_played,
            "record": self._format_record_text(wins, losses, ties),
            "summary": summary,
            "rank_summary": rank_summary,
            "matchups": matchup_entries,
            "matched_meta": matched_meta,
            "deck_icons": deck_icons,
            "top_meta_matrix": self._build_top_meta_matrix(matchup_entries),
            "recent_battles": recent_battles,
            "field_benchmark": field_benchmark,
            "meta_exposure": (top_meta_games / games * 100.0) if games else 0.0,
            "delta_vs_meta": delta_vs_meta,
        }

    def _deck_summary_text(self, analysis):
        """Plain-language read-out of the deck's numbers (2-3 sentences)."""
        post = analysis.get("posterior") or {}
        games = int(analysis.get("games") or 0)  # real games (estimate uses the weighted sample)
        if not games:
            return "No games logged with this deck yet."
        parts = []
        meta_adj = analysis.get("meta_adjusted")
        observed = (analysis.get("wins", 0) / analysis["games"] * 100.0) if analysis.get("games") else 0.0
        verdict = verdict_from_probability(post.get("p_above_even", 0.5)).lower()
        if meta_adj:
            parts.append(f"{analysis.get('record')} ({observed:.0f}%). Against today's meta this projects to about "
                         f"{meta_adj['mean'] * 100:.0f}% (range {_pct_range(meta_adj['low'], meta_adj['high'])}) - {verdict}.")
            swing = max((r for r in meta_adj["rows"] if r.get("posterior")), key=lambda r: abs(r["impact"]), default=None)
            if swing and abs(swing["impact"]) >= 0.3:
                parts.append(f"Biggest swing matchup: {swing['deck']} ({float(swing.get('share') or 0):.1f}% of the meta, "
                             f"{self._format_record_text(swing.get('raw_wins', 0), swing.get('raw_losses', 0), swing.get('raw_ties', 0))}, "
                             f"{swing['impact']:+.1f} pts).")
        else:
            parts.append(f"{analysis.get('record')} ({observed:.0f}%), estimated true win rate {post.get('mean', 0.5) * 100:.0f}% - {verdict}.")
        matched_meta = analysis.get("matched_meta")
        if matched_meta and analysis.get("limitless_wr") is not None:
            parts.append(f"Matched to Limitless archetype {matched_meta['row'].get('deck')} "
                         f"(#{matched_meta.get('rank')}, {analysis['limitless_wr'] * 100:.1f}% WR there).")
        else:
            parts.append("No Limitless archetype matched this deck name.")
        parts.append(analysis.get("confidence_note", ""))
        return " ".join(p for p in parts if p)

    def _create_matchup_overview_table(self, analysis, max_rows=14):
        """One table for "how does this deck do against the meta".

        Rows: every archetype you've faced plus the biggest ones you haven't,
        sorted by meta share. Estimates are pooled toward the deck's own win
        rate; Impact = how many points the matchup adds to / removes from the
        meta-adjusted win rate (share x edge), so the matchups that actually
        matter stand out.
        """
        table = self._make_meta_table(
            ["Opponent", "Meta share", "Your record", "Adjusted win %", "Range", "Limitless win %", "Verdict", "Impact"],
            [None, 76, 82, 72, 130, 64, 120, 70],
        )
        # This archetype's matchup records across Limitless online games
        # (weighted, from round pairings) - the benchmark for each row.
        my_row = (analysis.get("matched_meta") or {}).get("row") or {}
        field_matchups = my_row.get("matchups") or {}
        table.setRowCount(0)
        meta_adj = analysis.get("meta_adjusted")
        rows = []
        if meta_adj:
            names_by_index = {}
            for entry in analysis.get("matchups", []):
                if entry.get("field_index") is not None:
                    names_by_index.setdefault(entry["field_index"], []).append(entry.get("deck", ""))
            for idx, r in enumerate(meta_adj["rows"]):
                r = dict(r, opponents=names_by_index.get(idx, []))
                rows.append(r)
            faced = [r for r in rows if r.get("posterior")]
            unfaced = [r for r in rows if not r.get("posterior") and str(r.get("deck", "")).lower() != "other"]
            unfaced.sort(key=lambda r: -float(r.get("share") or 0))
            rows = faced + unfaced[:max(0, max_rows - len(faced))]
            rows.sort(key=lambda r: -float(r.get("share") or 0))
        else:
            for entry in analysis.get("matchups", []):
                rows.append({"deck": entry.get("deck", ""), "share": None, "meta_row": {},
                             "wins": entry.get("wins", 0), "losses": entry.get("losses", 0), "ties": entry.get("ties", 0),
                             "posterior": entry.get("posterior"), "impact": None, "opponents": []})

        row_links = []
        for i, r in enumerate(rows[:max_rows]):
            post = r.get("posterior")
            meta_row = r.get("meta_row") or {}
            table.insertRow(i)
            table.setRowHeight(i, 42)
            subtitle = f"{int(meta_row.get('count', 0) or 0)} Limitless finishes" if meta_row.get("count") else ""
            if r.get("opponents") and str(r.get("deck", "")).lower() == "other":
                subtitle = "Decks outside the listed archetypes"
            cell = self._create_deck_cell_widget(r.get("deck", ""), meta_row.get("icons", []), subtitle=subtitle)
            if r.get("opponents"):
                cell.setToolTip("Your logged opponents counted here:\n" + "\n".join(sorted(set(r["opponents"]))))
            table.setCellWidget(i, 0, cell)
            share = r.get("share")
            self._set_meta_item(table, i, 1, f"{float(share):.1f}%" if share is not None else "--", muted=share is None)
            raw = [r.get("raw_" + k, r.get(k)) or 0 for k in ("wins", "losses", "ties")]
            games = sum(raw)
            self._set_meta_item(table, i, 2, self._format_record_text(*raw) if games else "", muted=not games)
            if post:
                est = post["mean"] * 100.0
                accent = self._confidence_accent(post["p_above_even"])
                few = games < 3
                decided = post["low"] > post.get("par", 0.5) or post["high"] < post.get("par", 0.5)
                early = not few and games < self.MATCHUP_VERDICT_GAMES and not decided
                if early:
                    accent = self.NEUTRAL
                self._set_meta_item(table, i, 3, f"{est:.0f}%", accent=self.NEUTRAL if few else accent)
                item = table.item(i, 3)
                if item is not None:
                    if few:
                        head_text = "Too few games · uses your overall rate"
                    elif early:
                        head_text = f"Even so far · {int(games)} games"
                    else:
                        head_text = f"<b>{est:.0f}%</b> vs {r.get('deck', '')} · {post['p_above_even'] * 100:.0f}% favoured"
                    item.setToolTip(infotip.tip(
                        head_text,
                        f"{est:.0f}% vs {r.get('deck', '')} · range {_pct_range(post['low'], post['high'])}<br>"
                        + formulas.pooled_matchup(post, (analysis.get("posterior") or {}).get("mean", 0.5))))
                bar_wrap = QWidget()
                bar_layout = QHBoxLayout(bar_wrap)
                bar_layout.setContentsMargins(6, 0, 6, 0)
                bar_layout.addWidget(RangeBar(post["low"], post["mean"], post["high"],
                                              self.NEUTRAL if few else accent, height=14))
                table.setCellWidget(i, 4, bar_wrap)
                if few:
                    # One or two games can't support a verdict: the estimate is
                    # still mostly this deck's overall rate.
                    self._set_meta_item(table, i, 6, "Too few games", muted=True)
                    item = table.item(i, 6)
                    if item is not None:
                        item.setToolTip(infotip.tip(
                            "Too few games · uses your overall rate",
                            f"Only {int(games)} game{'s' if games != 1 else ''}. A verdict needs 3+."))
                elif early:
                    # Many small matchups: some look lopsided by chance alone
                    # (8 even matchups of 5 games show a "Leaning" 98% of the time).
                    self._set_meta_item(table, i, 6, f"Too early · {int(games)}/{self.MATCHUP_VERDICT_GAMES}", muted=True)
                    item = table.item(i, 6)
                    if item is not None:
                        item.setToolTip(infotip.tip(
                            f"Even so far · {int(games)} games",
                            f"The range still includes an even matchup. Verdicts start at "
                            f"{self.MATCHUP_VERDICT_GAMES} games or once the range clears 50%."))
                else:
                    self._set_meta_item(table, i, 6, verdict_from_probability(post["p_above_even"]), accent=accent)
            else:
                self._set_meta_item(table, i, 3, "", muted=True)
                self._set_meta_item(table, i, 4, "", muted=True)
                self._set_meta_item(table, i, 6, "Not faced", muted=True)
                item = table.item(i, 6)
                if item is not None:
                    item.setToolTip(infotip.tip("Not played yet", "Counts at this deck's overall win rate."))
            impact = r.get("impact")
            if impact is not None and post and abs(impact) >= 0.05:
                arrow = "▲" if impact > 0 else "▼"
                self._set_meta_item(table, i, 7, f"{arrow} {abs(impact):.1f}",
                                    accent=self.WINNING if impact > 0 else self.LOSING)
            else:
                self._set_meta_item(table, i, 7, "", muted=True)
            # Field benchmark: this archetype vs that one across Limitless.
            fm = field_matchups.get(r.get("key")) if r.get("key") else None
            fm_games = sum(fm) if fm else 0
            if fm and fm_games >= 10:
                fm_post = win_rate_posterior(*fm)
                fm_pct = fm_post["mean"] * 100.0
                self._set_meta_item(table, i, 5, f"{fm_pct:.0f}%", accent=self._confidence_accent(fm_post["p_above_even"]))
                item = table.item(i, 5)
                if item is not None:
                    item.setToolTip(infotip.tip(
                        f"<b>{fm_pct:.0f}%</b> on Limitless",
                        f"{my_row.get('deck', 'This archetype')} vs {r.get('deck')} over ~{fm_games:.0f} weighted games"))
            else:
                self._set_meta_item(table, i, 5, "", muted=True)
            row_links.append(meta_row.get("deck_url"))

        header_tips = [
            infotip.tip("Opposing archetype", "'Other' = decks outside the listed ones. Double-click to open on Limitless."),
            "Share of today's Limitless meta",
            "Your wins-losses vs this deck",
            infotip.tip("Adjusted win rate in this matchup",
                        "Your weighted record here, leaning on your overall rate until there are a few games."),
            "90% range · tick = even",
            "Your archetype's win rate vs this deck on Limitless (weighted)",
            "Verdict needs 3+ games",
            "▲ helps / ▼ hurts vs the meta",
        ]
        for col, tip in enumerate(header_tips):
            header_item = table.horizontalHeaderItem(col)
            if header_item is not None:
                header_item.setToolTip(tip)

        # Show every row (the page scrolls, not a tiny box inside it).
        table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        table.setFixedHeight(table.horizontalHeader().sizeHint().height() + 42 * table.rowCount() + 6)
        table.cellDoubleClicked.connect(lambda row, col, links=row_links: self._open_row_link(links, row))
        return table

    def _create_recent_deck_battles_card(self, analysis):
        card, layout = self._create_dashboard_card("RECENT WITH THIS DECK")
        recent = analysis.get("recent_battles", [])
        if not recent:
            empty = QLabel("No recent battles logged with this deck yet.")
            empty.setStyleSheet("color: rgba(255,255,255,0.35); font-size: 10px; font-style: italic;")
            layout.addWidget(empty)
            return card

        for timestamp, my_deck, opp_deck, result, my_rank, log_file, is_tournament in recent:
            row = QFrame()
            row.setObjectName("deckRecentBattleRow")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(10, 6, 10, 6)
            row_layout.setSpacing(10)

            indicator = QFrame()
            indicator.setFixedSize(5, 20)
            color = "#66BB6A" if result == "Win" else "#EF5350"
            indicator.setStyleSheet(f"background-color: {color}; border-radius: 2px;")
            row_layout.addWidget(indicator)

            info = QVBoxLayout()
            info.setContentsMargins(0, 0, 0, 0)
            info.setSpacing(1)

            title = QLabel(f"vs {opp_deck}")
            title.setStyleSheet("color: rgba(255,255,255,0.92); font-size: 11px; font-weight: 600;")
            info.addWidget(title)

            stamp = QLabel(f"{timestamp} • {result}")
            stamp.setStyleSheet("color: rgba(168,182,204,0.78); font-size: 9px;")
            info.addWidget(stamp)

            row_layout.addLayout(info)
            if is_tournament:
                tourney_tag = QLabel("Limitless Tournament")
                tourney_tag.setStyleSheet("""
                    QLabel {
                        color: #FFD54F;
                        background-color: rgba(255, 213, 79, 0.12);
                        border: 1px solid rgba(255, 213, 79, 0.45);
                        border-radius: 3px;
                        font-size: 8px;
                        font-weight: 600;
                        padding: 1px 5px;
                    }
                """)
                row_layout.addWidget(tourney_tag)
            row_layout.addStretch()
            for label, tip, callback in (
                    ("Replay", "Open this battle in the Replay tab",
                     (lambda _c=False, lf=log_file: self.open_battle_replay(lf)) if log_file else None),
                    ("Cards played", "Every card you and your opponent showed in this game",
                     (lambda _c=False, lf=log_file, o=opp_deck: self.show_cards_played(lf, o)) if log_file else None),
                    ("Deck archetype", f"TrainerHill deck profile (pick {opp_deck} there)",
                     lambda _c=False: self.open_trainerhill_tool("dashboards/deck-profile/"))):
                button = QPushButton(label)
                button.setObjectName("battleMgmtReplayBtn")
                button.setToolTip(tip if callback else "No battle log saved for this game")
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setFixedHeight(24)
                button.setStyleSheet("padding: 0px 9px; font-size: 10px;")
                button.setEnabled(callback is not None)
                if callback is not None:
                    button.clicked.connect(callback)
                row_layout.addWidget(button)
            layout.addWidget(row)

        return card

    def _scroll_to_matchups(self, source):
        """META FACED → scroll the deck page to its matchups and flash them."""
        page = source
        while page is not None and not isinstance(page, QScrollArea):
            page = page.parentWidget()
        if page is None:
            return
        card = next((f for f in page.findChildren(QFrame) if f.property("deckMatchups")), None)
        if card is None:
            return
        page.verticalScrollBar().setValue(max(0, card.mapTo(page.widget(), QPoint(0, 0)).y() - 12))
        FlashOverlay(card, radius=10)

    def _show_deck_in_meta(self, deck_name, basis="blended"):
        """Meta tab → Archetypes with this deck's ★ row shown (even when not
        starred), scored the way the clicked card was, then highlighted."""
        self._meta_focus_deck = deck_name
        index = next((i for i in range(self.tab_widget.count()) if self.tab_widget.tabText(i) == "Meta"), None)
        if index is None:
            return
        if self._meta_sources() == ("japan",):  # Japan alone has no records: show everything
            self._set_meta_sources(ALL_META_SOURCES)
        views = getattr(self, "meta_views", None)
        if views is not None:
            views.setCurrentIndex(0)
        if hasattr(self, "meta_mine_basis"):
            self.meta_mine_basis.blockSignals(True)
            self.meta_mine_basis.setCurrentIndex(max(0, self.meta_mine_basis.findData(basis)))
            self.meta_mine_basis.blockSignals(False)
        if not self.meta_include_mine.isChecked():
            self.meta_include_mine.blockSignals(True)
            self.meta_include_mine.setChecked(True)
            self.meta_include_mine.blockSignals(False)
            self.meta_mine_basis.setVisible(True)
        self.tab_widget.setCurrentIndex(index)
        self._populate_meta_tab()
        self._highlight_meta_deck(deck_name, tries=20)

    def _highlight_meta_deck(self, deck_name, tries=0):
        table = self.meta_arch_table
        key = deck_name.lower()
        for row in range(table.rowCount()):
            mine = table.item(row, 0)
            name = table.item(row, 1)
            if mine is not None and name is not None and mine.data(MINE_ROLE) \
                    and name.data(Qt.ItemDataRole.UserRole) == key:
                table.scrollToItem(name, QAbstractItemView.ScrollHint.PositionAtCenter)
                table.selectRow(row)

                def flash(r=row):
                    top = table.rowViewportPosition(r)
                    FlashOverlay(table.viewport(), QRect(0, top, table.viewport().width(), table.rowHeight(r)),
                                 color="#B39DDB", radius=6)
                QTimer.singleShot(60, flash)
                return
        if tries > 0:  # the table may still be building
            QTimer.singleShot(150, lambda: self._highlight_meta_deck(deck_name, tries - 1))

    def _jump_to_recent_game(self, source, index):
        """Last-10 square → scroll to that game in "Recent with this deck" and flash it."""
        page = source
        while page is not None and page.parentWidget() is not None and not isinstance(page, QScrollArea):
            page = page.parentWidget()
        if page is None:
            return
        rows = page.findChildren(QFrame, "deckRecentBattleRow")
        if not 0 <= index < len(rows):
            return
        from PySide6.QtCore import QVariantAnimation
        row = rows[index]
        if isinstance(page, QScrollArea):
            page.ensureWidgetVisible(row, 0, 120)
        anim = QVariantAnimation(row)
        anim.setDuration(1400)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)

        def paint(value):
            v = float(value)
            # two soft pulses fading out
            alpha = max(0.0, math.sin(v * math.pi * 2)) * (1.0 - v) * 0.55 + (1.0 - v) * 0.10
            row.setStyleSheet(f"QFrame#deckRecentBattleRow {{ background: rgba(74,159,216,{alpha:.3f}); "
                              f"border: 1px solid rgba(74,159,216,{min(0.9, alpha * 1.6):.3f}); border-radius: 6px; }}")
        anim.valueChanged.connect(paint)
        anim.finished.connect(lambda: row.setStyleSheet(""))
        anim.start()

    def show_cards_played(self, log_file, opponent_deck=""):
        """Panel: every card each player showed in one battle (copies seen)."""
        from app_settings import load_username
        import card_usage
        path = self._resolve_log_file_path(log_file)
        try:
            with open(path, "rb") as handle:
                raw = handle.read()
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                text = raw.decode("cp1252", errors="replace")
        except Exception as exc:
            QMessageBox.warning(self, "Cards played", f"Couldn't read the battle log:\n{exc}")
            return
        username = load_username() or ""
        try:
            from AIParseBattleLog import load_meta_rows, parse_opponent_from_log
            rows = load_meta_rows()
            card_usage.set_known_cards(c["name"] for r in rows for c in r.get("cards") or [])
            opponent = parse_opponent_from_log(text, username) or "Opponent"
        except Exception:
            opponent = "Opponent"
        mine = card_usage.log_card_counts(text, username, opponent)
        theirs = card_usage.log_card_counts(text, opponent, username)

        dialog = GlassPanel(self, "Cards played", size=(620, 560),
                            pill_text="Cards played" + (f" · vs {opponent_deck}" if opponent_deck else ""))
        dialog.add_style("QLabel { color: rgba(236,242,252,0.92); background: transparent; }")
        outer = QVBoxLayout(dialog.content)
        outer.setContentsMargins(14, 12, 14, 12)
        head = QLabel(f"<b>{os.path.basename(path)}</b>"
                      + (f" · vs {opponent_deck}" if opponent_deck else ""))
        outer.addWidget(head)
        columns = QHBoxLayout()
        for title, counts in ((f"You ({username or 'you'})", mine), (opponent, theirs)):
            table = self._make_meta_table([title, "Seen"], None, sortable=False, stretch_last=False)
            table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
            table.setColumnWidth(1, 52)
            seen_head = table.horizontalHeaderItem(1)
            if seen_head is not None:
                seen_head.setToolTip(infotip.tip("Copies seen", "How many times a card was played or shown (a lower bound, max 4)."))
            items = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
            table.setRowCount(len(items))
            for r, (name, n) in enumerate(items):
                table.setItem(r, 0, QTableWidgetItem(name))
                cell = QTableWidgetItem(str(n))
                cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                table.setItem(r, 1, cell)
            columns.addWidget(table)
        outer.addLayout(columns)
        dialog.open_panel()

    def _create_deck_dashboard_page(self, analysis):
        scroll = PageScrollArea()

        content = QWidget()
        content.setObjectName("contentWidget")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 10)
        layout.setSpacing(8)

        matched_meta = analysis.get("matched_meta")
        matched_row = matched_meta.get("row") if matched_meta else {}
        deck_icons = analysis.get("deck_icons", [])

        hero_card, hero_layout = self._create_dashboard_card("DECK SNAPSHOT")
        hero_top = QHBoxLayout()
        hero_top.setContentsMargins(0, 0, 0, 0)
        hero_top.setSpacing(10)
        title_wrap = QWidget()
        title_layout = QHBoxLayout(title_wrap)
        title_layout.setContentsMargins(0, 0, 0, 0)
        title_layout.setSpacing(10)

        icon_column = QWidget()
        icon_column_layout = QVBoxLayout(icon_column)
        icon_column_layout.setContentsMargins(0, 0, 0, 0)
        icon_column_layout.setSpacing(2)

        icon_row_wrap = QWidget()
        icon_row_layout = QHBoxLayout(icon_row_wrap)
        icon_row_layout.setContentsMargins(0, 0, 0, 0)
        icon_row_layout.setSpacing(3)
        for sprite_name in deck_icons[:3]:
            icon_label = QLabel()
            icon_pixmap = self._load_sprite_pixmap(sprite_name, 38)
            if icon_pixmap is None:
                icon_pixmap = self._build_placeholder_sprite(sprite_name[:1] or analysis.get("deck_name", "")[:1], 38)
            icon_label.setPixmap(icon_pixmap)
            icon_label.setFixedSize(40, 40)
            icon_row_layout.addWidget(icon_label)
        if icon_row_layout.count() == 0:
            fallback = QLabel()
            fallback.setPixmap(self._build_placeholder_sprite(analysis.get("deck_name", "")[:1], 38))
            fallback.setFixedSize(40, 40)
            icon_row_layout.addWidget(fallback)
        icon_column_layout.addWidget(icon_row_wrap, alignment=Qt.AlignmentFlag.AlignLeft)

        icon_btn = QToolButton()
        icon_btn.setObjectName("deckIconArrowBtn")
        icon_btn.setText("▾")
        icon_btn.setToolTip("Choose deck icons")
        icon_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        icon_btn.clicked.connect(lambda checked=False, deck_name=analysis.get("deck_name", ""): self._choose_deck_icon(deck_name))
        icon_column_layout.addWidget(icon_btn, alignment=Qt.AlignmentFlag.AlignHCenter)
        title_layout.addWidget(icon_column)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        # The name renames in place: double-click it, Enter saves.
        title_name = analysis.get("deck_name", "")
        deck_title = DeckTitle(title_name, self.db.get_known_deck_names())
        deck_title.rename_requested.connect(lambda new, merge, old=title_name: self._rename_deck(old, new, merge))
        text_col.addWidget(deck_title)

        record_label = QLabel(f"{analysis.get('record')} across {analysis.get('games')} games")
        record_label.setObjectName("deckPageSubtitle")
        text_col.addWidget(record_label)
        text_col.addWidget(self._create_base_archetype_field(analysis))
        title_layout.addLayout(text_col)
        hero_top.addWidget(title_wrap)
        hero_top.addStretch()

        self._add_deck_header_actions(hero_top, analysis.get("deck_name", ""), matched_row)
        hero_layout.addLayout(hero_top)

        hero_layout.addWidget(self._create_deck_visual_metrics(analysis))
        layout.addWidget(hero_card)

        layout.addWidget(self._create_deck_trend_card(analysis))
        rank_card = self._create_deck_rank_card(analysis)
        if rank_card is not None:
            layout.addWidget(rank_card)

        matchup_card, matchup_layout = self._create_dashboard_card("MATCHUPS VS THE META")
        matchup_card.setProperty("deckMatchups", True)
        matchup_layout.addWidget(self._create_matchup_overview_table(analysis))
        layout.addWidget(matchup_card)

        layout.addWidget(self._create_recent_deck_battles_card(analysis))
        layout.addStretch()

        scroll.setWidget(content)
        return scroll

    def _add_deck_header_actions(self, row, deck_name, matched_row):
        """The right end of a deck page's snapshot: pin · star · hide, then
        Decklist ▾ (Delete deck is at its end), Share (when it has a list) and
        Limitless ↗. Played and imported decks get the same row."""
        flag_group = QWidget()
        flag_row = QHBoxLayout(flag_group)
        flag_row.setContentsMargins(0, 0, 4, 0)
        flag_row.setSpacing(0)
        for kind, active in (("pin", deck_name in self.pinned_decks),
                             ("star", deck_name in self.starred_decks),
                             ("ignore", deck_name in self.ignored_decks)):
            flag_btn = DeckFlagButton(kind, checked=active)
            flag_btn.toggled.connect(lambda on, k=kind, name=deck_name: self._set_deck_flag(k, name, on))
            flag_row.addWidget(flag_btn)
        row.addWidget(flag_group)
        row.addWidget(self._create_decklist_button(deck_name, matched_row))
        from decklists import decklist_for_deck
        list_entry = decklist_for_deck(deck_name)
        if list_entry is not None:
            share_btn = QPushButton("Share")
            share_btn.setObjectName("limitlessBtn")
            share_btn.setFixedHeight(30)
            share_btn.setMinimumWidth(78)  # room for "Copied!" without the row shifting
            share_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            share_btn.setToolTip("Copy a link to this list")
            share_btn.clicked.connect(lambda checked=False, e=list_entry, name=deck_name, b=share_btn:
                                      self._copy_share_link(e, name, b))
            row.addWidget(share_btn)
        if (matched_row or {}).get("deck_url"):
            open_btn = QPushButton("Limitless ↗")
            open_btn.setObjectName("limitlessBtn")
            open_btn.setFixedHeight(30)
            open_btn.clicked.connect(lambda checked=False, url=matched_row.get("deck_url"):
                                     _is_safe_web_url(url) and webbrowser.open(url))
            row.addWidget(open_btn)

    # ── Deck Snapshot: decklist ──
    def _create_decklist_button(self, deck_name, matched_row):
        """"＋ Import decklist" when the deck has no list; otherwise a menu of
        the tools a full list unlocks."""
        from PySide6.QtWidgets import QMenu, QWidgetAction
        from decklists import decklist_for_deck
        entry = decklist_for_deck(deck_name)
        button = QToolButton()
        button.setObjectName("deckListBtn")
        button.setFixedHeight(30)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setStyleSheet(
            "QToolButton#deckListBtn { background: rgba(74,159,216,0.22); border: 1px solid rgba(74,159,216,0.40);"
            " border-radius: 6px; color: rgba(255,255,255,0.95); font-size: 11px; font-weight: 600; padding: 0 12px; }"
            "QToolButton#deckListBtn:hover { background: rgba(74,159,216,0.34); }"
            "QToolButton#deckListBtn::menu-indicator { image: none; width: 0; }")
        menu_style = (
            "QMenu { background: #121823; color: #E6ECF5; border: 1px solid rgba(255,255,255,0.10);"
            " border-radius: 8px; padding: 6px 0; }"
            "QMenu::item { padding: 6px 22px 6px 16px; font-size: 11px; }"
            "QMenu::item:selected { background: rgba(74,159,216,0.28); }"
            "QMenu::separator { height: 1px; background: rgba(255,255,255,0.08); margin: 5px 10px; }")
        if entry is None:
            # Same button as a deck with a list: its menu imports one, or deletes the deck.
            button.setText("Decklist  ▾")
            button.setToolTip("Import this deck's list to unlock card suggestions and list tools.")
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            small = QMenu(button)
            small.setStyleSheet(menu_style)
            small.addAction("Import decklist…", lambda: self._import_decklist_dialog(deck_name))
            small.addSeparator()
            small.addAction("Delete deck…", lambda: self._delete_deck(deck_name))
            button.setMenu(small)
            return button
        button.setText("Decklist  ▾")
        button.setToolTip(entry["name"])
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(button)
        menu.setStyleSheet(
            "QMenu { background: #121823; color: #E6ECF5; border: 1px solid rgba(255,255,255,0.10);"
            " border-radius: 8px; padding: 6px 0; }"
            "QMenu::item { padding: 6px 22px 6px 16px; font-size: 11px; }"
            "QMenu::item:selected { background: rgba(74,159,216,0.28); }"
            "QMenu::separator { height: 1px; background: rgba(255,255,255,0.08); margin: 5px 10px; }")

        def copy_then(path, fill=False):
            QApplication.clipboard().setText(entry.get("text") or "")
            self.open_trainerhill_tool(path, decklist=(entry.get("text"), deck_name) if fill else None)

        # The everyday things first; the rest under More tools. Share has its
        # own button beside this one.
        menu.addAction("View cards", lambda: self._view_decklist_picture(entry, deck_name))
        menu.addAction("Copy list", lambda: (QApplication.clipboard().setText(entry.get("text") or ""),
                                             self._flash_button(button, "Copied!")))
        menu.addAction("Print decklist", lambda: self._print_decklist(entry, deck_name))
        menu.addSeparator()
        menu.addAction("Card suggestions", lambda: self._show_card_suggestions(deck_name, matched_row, entry))
        menu.addAction("Compare with the meta", lambda: self._open_cards_compare(entry["id"]))
        more = menu.addMenu("More tools")
        more.setStyleSheet(menu.styleSheet())
        more.addAction("Buy on TCGplayer (beta)", lambda: self._buy_on_tcgplayer(entry, deck_name))
        more.addSeparator()
        more.addAction("TrainerHill deck diff", lambda: copy_then("dashboards/deck-diff/", fill=True))
        more.addAction("TrainerHill card usage", lambda: copy_then("dashboards/card-usage/"))
        more.addAction("TrainerHill deck profile", lambda: copy_then("dashboards/deck-profile/"))
        menu.addSeparator()
        menu.addAction("Update list…", lambda: self._import_decklist_dialog(deck_name, update=True))
        menu.addAction("Unlink list", lambda: self._link_decklist(deck_name, None))
        menu.addSeparator()
        menu.addAction("Delete deck…", lambda: self._delete_deck(deck_name))
        button.setMenu(menu)
        return button

    def _copy_share_link(self, entry, deck_name, anchor):
        """Copy a link that holds the whole list (deck_share): it opens the
        app for anyone who has it, and the web page shows the list otherwise.
        The button itself says "Copied!"; hover tips stay quiet for a moment
        so the cursor (often left over the buttons below a menu) can't cover it."""
        import deck_share
        infotip.quiet(2.5)
        try:
            link = deck_share.share_url(entry.get("text") or "", deck_name)
        except deck_share.ShareError as exc:
            self._flash_button(anchor, "Can't share")
            infotip.show_text(QCursor.pos(), f"Can't share this list: {exc}", anchor)
            return
        deck_share.remember_own(link)
        QApplication.clipboard().setText(link)
        self._flash_button(anchor, "Copied!" if isinstance(anchor, QPushButton) else "Link copied!")

    def _flash_button(self, button, text, ms=1800):
        """Show `text` on the button for a moment, then its own label again."""
        try:
            original = button.property("flashOriginal") or button.text()
            button.setProperty("flashOriginal", original)
            button.setText(text)
        except RuntimeError:
            return
        timer = getattr(button, "_flash_timer", None)
        if timer is None:
            timer = QTimer(button)
            timer.setSingleShot(True)

            def restore(b=button):
                try:
                    b.setText(b.property("flashOriginal"))
                    b.setProperty("flashOriginal", None)
                except RuntimeError:
                    pass
            timer.timeout.connect(restore)
            button._flash_timer = timer
        timer.start(ms)

    def _link_decklist(self, deck_name, lid):
        from decklists import link_decklist
        link_decklist(deck_name, lid)
        self._deck_dashboards_dirty = True
        QTimer.singleShot(0, self._refresh_deck_dashboards)

    def _import_decklist_dialog(self, deck_name, update=False, preset_text=None):
        """Bring in a decklist. One list at a time: it waits for an export (a
        corner pill while you're in the game) or takes the one you copied, shows
        it, and asks one thing - a new deck, or an update of one of yours (the
        closest preselected, with what would change shown before you press it).

        deck_name: for that deck (its page's Import decklist); update=True with
        it: Decklist ▾ → Update list (the animated pill; the update is made the
        moment the new export arrives). preset_text: a list to start with (the
        HUD's "Update a deck…")."""
        from PySide6.QtWidgets import QButtonGroup, QPlainTextEdit
        from decklists import (GAME_NAME_MAX, auto_name, closest_deck, decklist_for_deck, decks_with_lists,
                               game_deck_name, import_decklist, is_ptcgl_decklist, list_changes, list_id,
                               list_lines, spelled_name)

        existing = getattr(self, "_decklist_panel", None)
        if existing is not None:
            try:
                if existing.isVisible():
                    existing.expand()
                    existing.raise_()
                    existing.activateWindow()
                    return
            except RuntimeError:
                pass
        current = decklist_for_deck(deck_name) if (update and deck_name) else None
        update = current is not None
        fixed = bool(deck_name)          # the deck is decided: no choice to show
        dialog = GlassPanel(self, "Update decklist" if update else "Import decklist",
                            size=(430, 280) if fixed else (440, 470),
                            pill_text="Waiting for the new list on your clipboard…" if update
                            else "Waiting for a decklist on your clipboard…")
        self._decklist_panel = dialog
        dialog.add_style(
            "QLabel { color: rgba(236,242,252,0.90); background: transparent; }"
            "QLabel#listName { font-size: 16px; font-weight: 700; color: #FFFFFF; }"
            "QLabel#muted { color: rgba(168,182,204,0.80); font-size: 11px; }"
            "QPlainTextEdit { background: rgba(255,255,255,0.04); color: #E6ECF5; border: 1px solid"
            " rgba(255,255,255,0.10); border-radius: 6px; font-family: Consolas; font-size: 10px; }"
            "QLineEdit { background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.12);"
            " border-radius: 6px; color: white; padding: 6px 9px; font-size: 13px; }"
            "QLineEdit:focus { border-color: rgba(74,159,216,0.7); }"
            "QPushButton#ghost { background: transparent; border: none; color: rgba(168,182,204,0.85);"
            " font-size: 10px; text-align: left; padding: 2px 0; }"
            "QPushButton#ghost:hover { color: #FFFFFF; }"
            "QPushButton#seg { background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.12);"
            " color: rgba(220,228,240,0.80); padding: 7px 14px; font-size: 12px; font-weight: 600; }"
            "QPushButton#seg:checked { background: rgba(74,159,216,0.28); border-color: rgba(74,159,216,0.75);"
            " color: #FFFFFF; }"
            "QPushButton#seg:hover:!checked { background: rgba(255,255,255,0.08); }"
            "QPushButton#segLeft { border-top-right-radius: 0; border-bottom-right-radius: 0; }"
            "QPushButton#primary { background: rgba(74,159,216,0.85); border: none; border-radius: 6px;"
            " color: white; font-weight: 700; padding: 7px 18px; }"
            "QPushButton#primary:disabled { background: rgba(255,255,255,0.08); color: rgba(255,255,255,0.35); }"
            "QPushButton#secondary { background: transparent; border: 1px solid rgba(255,255,255,0.16);"
            " border-radius: 6px; color: #D6DAE0; padding: 7px 16px; }"
            "QPushButton#secondary:hover { border-color: rgba(255,255,255,0.32); color: #FFFFFF; }"
            "QCheckBox { color: rgba(235,242,250,0.88); font-size: 12px; spacing: 8px; background: transparent; }"
            "QCheckBox:disabled { color: rgba(235,242,250,0.38); }"
            "QCheckBox::indicator { width: 14px; height: 14px; border-radius: 4px;"
            " border: 1px solid rgba(255,255,255,0.18); background: rgba(255,255,255,0.05); }"
            "QCheckBox::indicator:checked { background: rgba(74,159,216,0.75); border-color: rgba(74,159,216,0.85); }")
        col = QVBoxLayout(dialog.content)
        col.setContentsMargins(18, 12, 18, 14)
        col.setSpacing(10)

        # ── the list ──
        list_name = QLabel()
        list_name.setObjectName("listName")
        list_meta = QLabel()
        list_meta.setObjectName("muted")
        col.addWidget(list_name)
        col.addWidget(list_meta)
        size_warning = QLabel()
        size_warning.setWordWrap(True)
        size_warning.setStyleSheet("color: #EF9A9A; font-size: 11px; background: transparent;")
        size_warning.setVisible(False)
        col.addWidget(size_warning)
        status = QLabel()
        status.setWordWrap(True)
        status.setTextFormat(Qt.TextFormat.RichText)
        col.addWidget(status)

        # ── what to do with it: a new deck, or an update of one of yours ──
        choice = QWidget()
        choice_col = QVBoxLayout(choice)
        choice_col.setContentsMargins(0, 2, 0, 0)
        choice_col.setSpacing(8)
        new_btn = ChoiceCard("New deck", "Adds it to your Decks tab")
        upd_btn = ChoiceCard("Update one of your decks", "Its old list stays saved; your games stay with it")
        name_edit = QLineEdit()
        name_edit.setMaxLength(GAME_NAME_MAX)
        name_edit.setPlaceholderText("Deck name (as in Pokémon TCG Live)")
        new_btn.body.addWidget(name_edit)
        deck_combo = QComboBox()
        deck_combo.setObjectName("metaCombo")
        try:
            known_names = list(self.db.get_known_deck_names())
        except Exception:
            known_names = []
        for known in list(dict.fromkeys(decks_with_lists(known_names) + known_names)):
            deck_combo.addItem(known, known)
        upd_btn.body.addWidget(deck_combo)
        preview = QLabel()
        preview.setWordWrap(True)
        preview.setTextFormat(Qt.TextFormat.RichText)
        upd_btn.body.addWidget(preview)
        choice_col.addWidget(new_btn)
        choice_col.addWidget(upd_btn)
        # Where it goes: the game, the app, or both (as in the shared-deck box).
        import game_window
        from edition import APP_NAME
        game_open = bool(game_window.find_game_hwnd())
        to_game = QCheckBox("Add it to Pokémon TCG Live")
        to_game.setChecked(game_open)
        to_game.setEnabled(game_open)
        to_game.setToolTip("" if game_open else "Open Pokémon TCG Live to add it there too")
        to_app = QCheckBox(f"Add it to {APP_NAME}")
        to_app.setChecked(True)
        choice_col.addSpacing(2)
        choice_col.addWidget(to_game)
        choice_col.addWidget(to_app)

        def pick(card):
            for c in (new_btn, upd_btn):
                c.setChecked(c is card)
            refresh()
        new_btn.picked.connect(lambda: pick(new_btn))
        upd_btn.picked.connect(lambda: pick(upd_btn))
        col.addWidget(choice)
        choice.setVisible(False)
        if not deck_combo.count():
            upd_btn.setEnabled(False)

        # ── while waiting: paste instead, or bring in several ──
        manual_btn = QPushButton("▸ Paste a list or link instead")
        manual_btn.setObjectName("ghost")
        manual_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        col.addWidget(manual_btn)
        edit = QPlainTextEdit()
        edit.setPlaceholderText("Pokémon: 15\n4 Dreepy TWM 128\n…")
        edit.setVisible(False)
        edit.setFixedHeight(120)
        col.addWidget(edit)
        several_btn = QPushButton("▸ Import several decks at once")
        several_btn.setObjectName("ghost")
        several_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        several_btn.clicked.connect(lambda: (dialog.close(), self._start_deck_import_mode()))
        several_btn.setVisible(not fixed)
        col.addWidget(several_btn)
        col.addStretch(1)

        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setObjectName("secondary")
        primary = QPushButton("Import")
        primary.setObjectName("primary")
        primary.setEnabled(False)
        for b in (cancel, primary):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(b)
        col.addLayout(row)

        state = {"text": None, "done": False}

        def show_waiting():
            title = deck_name if fixed else "No list yet"
            list_name.setText(html.escape(title))
            list_meta.setText("Update its list" if update else ("Import its list" if fixed else ""))
            list_meta.setVisible(fixed)
            how = "<b>Decks → this deck → Export → Copy to clipboard</b>" if fixed else \
                "<b>Decks → a deck → Export → Copy to clipboard</b>, or copy a list from any site"
            status.setText(f"<span style='color:#6BB6E8'>●</span> In Pokémon TCG Live: {how}. "
                           f"It shows up here by itself.")

        def changes_html(changes):
            if not changes:
                return "<span style='color:#8A97AA'>Same cards, other prints.</span>"
            parts = []
            for name, delta in changes[:10]:
                color = "#66BB6A" if delta > 0 else "#EF9A9A"
                sign = "+" if delta > 0 else "−"
                parts.append(f"<span style='color:{color};font-weight:700'>{sign}{abs(delta)}</span> "
                             f"{html.escape(name)}")
            more = f"  <span style='color:#8A97AA'>and {len(changes) - 10} more</span>" if len(changes) > 10 else ""
            return " &nbsp;·&nbsp; ".join(parts) + more

        def set_list(text):
            """A list to bring in: show it, then the one choice."""
            state["text"] = text
            lines = list_lines(text)
            pokemon = sorted((l for l in lines if l["section"] == "Pokémon"), key=lambda l: -l["qty"])
            top = []
            for line in pokemon:
                name = spelled_name(line["name"])
                if name not in top:
                    top.append(name)
                if len(top) == 3:
                    break
            list_name.setText(html.escape(auto_name(text)))
            list_meta.setText(f"{sum(l['qty'] for l in lines)} cards" + (f"  ·  {', '.join(top)}" if top else ""))
            list_meta.setVisible(True)
            from decklists import card_count_warning
            warning = card_count_warning(text)
            size_warning.setText(warning)
            size_warning.setVisible(bool(warning))
            status.setText("")
            status.setVisible(False)
            for widget in (manual_btn, edit, several_btn):
                widget.setVisible(False)
            if not fixed:
                if not name_edit.text():
                    name_edit.setText(game_deck_name(auto_name(text)))
                close = closest_deck(text, known_names)
                if close:
                    # Offered, not chosen: Import stays the default.
                    i = deck_combo.findData(close[0])
                    if i > 0:
                        deck_combo.removeItem(i)
                        deck_combo.insertItem(0, close[0], close[0])
                    deck_combo.setCurrentIndex(0)
                    upd_btn.set_subtitle(f"{close[0]} looks like the closest match")
                choice.setVisible(True)
            dialog.set_pill_text(auto_name(text), found=True)
            refresh()

        def target():
            if fixed:
                return deck_name
            return deck_combo.currentData() if upd_btn.isChecked() else None

        def refresh(*_):
            if state["done"]:
                return
            text = state["text"]
            updating = upd_btn.isChecked() and not fixed
            name_edit.setVisible(not updating and not fixed)
            deck_combo.setVisible(updating)
            to_game.setText("Add the new version to Pokémon TCG Live" if updating else "Add it to Pokémon TCG Live")
            to_app.setText(f"Update it in {APP_NAME}" if updating else f"Add it to {APP_NAME}")
            preview.setText("")
            if not text:
                primary.setEnabled(False)
                return
            if not fixed and not to_app.isChecked() and not (to_game.isChecked() and to_game.isEnabled()):
                primary.setEnabled(False)   # nowhere to put it
                return
            deck = target()
            old = decklist_for_deck(deck) if deck else None
            if old is not None:
                primary.setText("Update")
                if list_id(text) == old.get("id"):
                    preview.setText("<span style='color:#8A97AA'>That's the list this deck already has.</span>")
                    primary.setEnabled(False)
                    return
                preview.setText(changes_html(list_changes(old.get("text") or "", text)))
            else:
                primary.setText("Import" if not updating else "Add list")
            primary.setEnabled(bool(deck) or bool(" ".join(name_edit.text().split())))

        def finish(title, body):
            """Done: what happened, and one button to close."""
            state["done"] = True
            choice.setVisible(False)
            status.setText(f"<span style='color:#66BB6A;font-weight:700'>{html.escape(title)}</span>"
                           + (f"<br>{body}" if body else ""))
            dialog.set_pill_text(title, found=True)
            status.setVisible(True)
            cancel.setVisible(False)
            primary.setText("Done")
            primary.setEnabled(True)
            self._deck_dashboards_dirty = True
            QTimer.singleShot(0, self._refresh_deck_dashboards)

            def open_up():
                try:
                    dialog.expand()
                except RuntimeError:
                    pass  # closed meanwhile
            # On the pill, let its check pop land before the panel opens.
            QTimer.singleShot(750 if dialog._collapsed else 0, open_up)

        def to_the_game(text, name):
            """Add it to Pokémon TCG Live: the shared-deck importer drives the
            game; the panel and the dashboard step out of its way."""
            import subprocess
            import deck_link
            import deck_share
            link = deck_share.share_url(text, name, web=False)
            subprocess.Popen([deck_link._gui_python(), os.path.join(BASE_DIR, "deck_link.py"), link, "--to-game"],
                             cwd=BASE_DIR)
            dialog.close()
            self.minimize_to_overlay()

        def accept():
            if state["done"]:
                dialog.close()
                return
            text = state["text"]
            if not text:
                return
            deck = target()
            game = (not fixed) and to_game.isChecked() and to_game.isEnabled()
            if not fixed and not to_app.isChecked():
                if game:   # only the game
                    to_the_game(text, deck or game_deck_name(name_edit.text()) or game_deck_name(auto_name(text)))
                return
            if game:
                name = deck or game_deck_name(name_edit.text()) or game_deck_name(auto_name(text))
                if deck and decklist_for_deck(deck) is not None:
                    import_decklist(text, deck)
                else:
                    import_decklist(text, name)
                self._deck_dashboards_dirty = True
                QTimer.singleShot(0, self._refresh_deck_dashboards)
                to_the_game(text, name)
                return
            old = decklist_for_deck(deck) if deck else None
            if old is not None:
                if list_id(text) == old.get("id"):
                    refresh()
                    dialog.expand()
                    return
                changes = list_changes(old.get("text") or "", text)
                import_decklist(text, deck)
                finish(f"{deck} updated", changes_html(changes))
            elif deck:
                import_decklist(text, deck)
                finish(f"List added to {deck}", "")
            else:
                name = game_deck_name(name_edit.text()) or game_deck_name(auto_name(text))
                import_decklist(text, name)
                finish(f"{name} imported", "<span style='color:#8A97AA'>It's on your Decks tab.</span>")

        def check_clipboard(arrived=True):
            if state["done"]:
                return
            text = _list_or_link(QApplication.clipboard().text())
            if not is_ptcgl_decklist(text):
                return
            set_list(text)
            if fixed and arrived:
                accept()          # the deck is decided: nothing to ask
            else:
                dialog.expand()

        def paste_changed():
            text = _list_or_link(edit.toPlainText())
            if is_ptcgl_decklist(text):
                set_list(text)

        def toggle_manual():
            show = not edit.isVisible()
            edit.setVisible(show)
            manual_btn.setText(("▾ " if show else "▸ ") + "Paste a list or link instead")
            if show:
                dialog.expand()
                edit.setFocus()

        def stop_watching():
            try:
                clipboard.dataChanged.disconnect(check_clipboard)
            except (RuntimeError, TypeError):
                pass

        clipboard = QApplication.clipboard()
        clipboard.dataChanged.connect(check_clipboard)
        deck_combo.currentIndexChanged.connect(refresh)
        name_edit.textChanged.connect(refresh)
        to_game.toggled.connect(refresh)
        to_app.toggled.connect(refresh)
        edit.textChanged.connect(paste_changed)
        manual_btn.clicked.connect(toggle_manual)
        cancel.clicked.connect(dialog.close)
        primary.clicked.connect(accept)
        name_edit.returnPressed.connect(lambda: primary.isEnabled() and primary.click())
        dialog.on_close(stop_watching)
        # While this is open it handles copied lists itself (the HUD's
        # "Import this decklist?" card stays quiet).
        self._decklist_dialog_open = True
        dialog.on_close(lambda: setattr(self, "_decklist_dialog_open", False))
        dialog.on_close(lambda: getattr(self, "_decklist_hid_dashboard", False) and (
            setattr(self, "_decklist_hid_dashboard", False), self._restore_dashboard()))

        show_waiting()
        pick(new_btn)
        if preset_text and is_ptcgl_decklist(preset_text):
            set_list(preset_text)
        elif not update:
            check_clipboard(arrived=False)   # (an update waits for a new export)

        if state["text"]:
            dialog.open_panel()
            return
        # Nothing yet: a corner pill instead of a panel, and the dashboard steps
        # aside so the game is free for the export.
        if update:
            dialog.open_as_toast("Awaiting decklist update", loading=True)
            dialog.pill.setToolTip(infotip.tip(
                f"Waiting for {deck_name}'s new list",
                "In Pokémon TCG Live: Decks → this deck → Export → Copy to clipboard. "
                "Click this to paste a list instead."))
        else:
            dialog.open_as_toast("Awaiting decklist", loading=True)
            dialog.pill.setToolTip(infotip.tip("Paste a list, or export one from PTCGL",
                                               "In PTCGL: Decks → a deck → Export → Copy to clipboard. "
                                               "It opens here by itself."))
        self._decklist_hid_dashboard = self.isVisible()
        if self._decklist_hid_dashboard:
            self.minimize_to_overlay()

    # ── import mode: bring in every deck from PTCGL at once (onboarding) ──
    def _start_deck_import_mode(self, onboarding=False):
        """Collect every deck you export in Pokémon TCG Live (Decks → a deck →
        Export → Copy to clipboard), one after another, without a question
        each time; then pick which ones to keep and name them. The kept ones
        become decks on the Decks tab right away, before you've played them."""
        from PySide6.QtWidgets import QCheckBox, QStackedWidget
        from decklists import auto_name, import_decklist, is_ptcgl_decklist, list_id, rename_decklist

        existing = getattr(self, "_import_mode_panel", None)
        if existing is not None:
            try:
                if existing.isVisible():
                    existing.expand()
                    existing.raise_()
                    return
            except RuntimeError:
                pass
        old = getattr(self, "_decklist_panel", None)
        try:
            if old is not None and old.isVisible():
                old.close()
        except RuntimeError:
            pass

        dialog = GlassPanel(self, "Import your decks", size=(500, 560), pill_text="Import mode")
        self._import_mode_panel = dialog
        dialog.add_style(
            "QLabel { color: rgba(236,242,252,0.90); background: transparent; }"
            "QListWidget { background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.08);"
            " border-radius: 8px; color: #E6ECF5; font-size: 12px; outline: none; padding: 4px; }"
            "QListWidget::item { padding: 7px 8px; border-radius: 6px; }"
            "QLineEdit { background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.12);"
            " border-radius: 6px; color: #F0F4FA; padding: 5px 8px; font-size: 12px; }"
            "QLineEdit:disabled { color: rgba(240,244,250,0.35); }"
            "QCheckBox { color: #E6ECF5; }"
            "QPushButton#primary { background: rgba(74,159,216,0.85); border: none; border-radius: 6px;"
            " color: white; font-weight: 700; padding: 7px 18px; }"
            "QPushButton#primary:disabled { background: rgba(255,255,255,0.08); color: rgba(255,255,255,0.35); }"
            "QPushButton#secondary { background: transparent; border: 1px solid rgba(255,255,255,0.16);"
            " border-radius: 6px; color: #D6DAE0; padding: 7px 16px; }"
            "QPushButton#secondary:hover { border-color: rgba(255,255,255,0.32); color: #FFFFFF; }")
        stack = QStackedWidget()
        outer = QVBoxLayout(dialog.content)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(stack)
        collected = []   # [(list id, text)] in the order they arrived

        def buttons_row(*buttons):
            row = QHBoxLayout()
            row.addStretch()
            for b in buttons:
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                row.addWidget(b)
            return row

        # Step 1: collect
        page1 = QWidget()
        col = QVBoxLayout(page1)
        col.setContentsMargins(18, 12, 18, 14)
        col.setSpacing(10)
        intro = QLabel(
            ("<b style='font-size:14px'>Let's bring your decks in.</b><br>" if onboarding else "")
            + "In Pokémon TCG Live, go to <b>Decks</b>. For each deck you play, open it, press "
              "<b>Export</b>, then <b>Copy to clipboard</b>. Each one lands in this list by itself, "
              "and you choose which to keep at the end.")
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        col.addWidget(intro)
        got = QListWidget()
        col.addWidget(got, 1)
        count = QLabel()
        count.setWordWrap(True)
        count.setStyleSheet("color: rgba(168,182,204,0.85); font-size: 11px;")
        col.addWidget(count)
        cancel1 = QPushButton("Skip" if onboarding else "Cancel")
        cancel1.setObjectName("secondary")
        hide_btn = QPushButton("Hide this while I export")
        hide_btn.setObjectName("secondary")
        done_btn = QPushButton("Done")
        done_btn.setObjectName("primary")
        col.addLayout(buttons_row(cancel1, hide_btn, done_btn))
        stack.addWidget(page1)

        # Step 2: choose and name
        page2 = QWidget()
        col2 = QVBoxLayout(page2)
        col2.setContentsMargins(18, 12, 18, 14)
        col2.setSpacing(8)
        pick_intro = QLabel("<b style='font-size:14px'>Which decks do you want in the app?</b><br>"
                            "<span style='color:rgba(168,182,204,0.85)'>Name each one the way it's named in "
                            "Pokémon TCG Live, so your games join up with it.</span>")
        pick_intro.setWordWrap(True)
        pick_intro.setTextFormat(Qt.TextFormat.RichText)
        col2.addWidget(pick_intro)
        rows_scroll = QScrollArea()
        rows_scroll.setWidgetResizable(True)
        rows_scroll.setFrameShape(QFrame.Shape.NoFrame)
        rows_scroll.setStyleSheet("QScrollArea { background: transparent; }")
        rows_host = QWidget()
        rows_host.setStyleSheet("background: transparent;")
        rows_layout = QVBoxLayout(rows_host)
        rows_layout.setContentsMargins(0, 0, 0, 0)
        rows_layout.setSpacing(6)
        rows_scroll.setWidget(rows_host)
        col2.addWidget(rows_scroll, 1)
        back_btn = QPushButton("Back")
        back_btn.setObjectName("secondary")
        import_btn = QPushButton("Import")
        import_btn.setObjectName("primary")
        col2.addLayout(buttons_row(back_btn, import_btn))
        stack.addWidget(page2)
        picks = []   # [(checkbox, name edit, text)]

        def refresh_count():
            n = len(collected)
            count.setText("Nothing yet. Export a deck in the game and it shows up here." if not n
                          else f"{n} deck{'s' if n != 1 else ''} so far. Keep going, or press Done.")
            done_btn.setEnabled(n > 0)
            done_btn.setText(f"Done ({n})" if n else "Done")
            dialog.set_pill_text(f"Import mode · {n} deck{'s' if n != 1 else ''}" if n
                                 else "Import mode · export a deck in the game", found=n > 0)

        def on_clipboard():
            text = _list_or_link(QApplication.clipboard().text())
            if not is_ptcgl_decklist(text):
                return
            lid = list_id(text)
            if any(c[0] == lid for c in collected):
                return
            collected.append((lid, text))
            got.addItem(QListWidgetItem(f"✓  {auto_name(text)}"))
            got.scrollToBottom()
            refresh_count()

        def update_import():
            n = sum(1 for box, _e, _t in picks if box.isChecked())
            import_btn.setEnabled(n > 0)
            import_btn.setText(f"Import {n} deck{'s' if n != 1 else ''}" if n else "Import")

        def to_choose():
            while rows_layout.count():
                item = rows_layout.takeAt(0)
                if item.widget() is not None:
                    item.widget().deleteLater()
            picks.clear()
            for _lid, text in collected:
                row = QWidget()
                line = QHBoxLayout(row)
                line.setContentsMargins(0, 0, 0, 0)
                box = QCheckBox()
                box.setChecked(True)
                from decklists import GAME_NAME_MAX, game_deck_name
                name = QLineEdit(game_deck_name(auto_name(text)))
                name.setMaxLength(GAME_NAME_MAX)   # the game's own limit
                name.setToolTip("The deck's name in Pokémon TCG Live")
                box.toggled.connect(name.setEnabled)
                box.toggled.connect(lambda *_: update_import())
                line.addWidget(box)
                line.addWidget(name, 1)
                rows_layout.addWidget(row)
                picks.append((box, name, text))
            rows_layout.addStretch()
            update_import()
            stack.setCurrentIndex(1)
            dialog.expand()

        def do_import():
            first = None
            used = set()
            for box, name_edit, text in picks:
                if not box.isChecked():
                    continue
                from decklists import GAME_NAME_MAX, game_deck_name
                name = game_deck_name(name_edit.text() or auto_name(text))
                base, n = name, 2
                while name.lower() in used:
                    tail = f" ({n})"
                    name, n = base[:GAME_NAME_MAX - len(tail)].rstrip() + tail, n + 1
                used.add(name.lower())
                entry = import_decklist(text, name)
                rename_decklist(entry["id"], name)
                first = first or name
            dialog.close()
            self._deck_dashboards_dirty = True
            decks_index = self._main_tab_index("Decks")
            if decks_index is not None:
                self.tab_widget.setCurrentIndex(decks_index)
            self._refresh_deck_dashboards()
            idx = getattr(self, "deck_tab_lookup", {}).get(first)
            if idx is not None:
                self.deck_tabs.setCurrentIndex(idx)

        def hide_for_game():
            dialog.collapse()
            self._decklist_hid_dashboard = self.isVisible()
            if self._decklist_hid_dashboard:
                self.minimize_to_overlay()

        clipboard = QApplication.clipboard()
        clipboard.dataChanged.connect(on_clipboard)
        self._decklist_dialog_open = True   # the HUD's "Import this decklist?" card stays quiet

        def finished():
            try:
                clipboard.dataChanged.disconnect(on_clipboard)
            except (RuntimeError, TypeError):
                pass
            self._decklist_dialog_open = False
            if getattr(self, "_decklist_hid_dashboard", False):
                self._decklist_hid_dashboard = False
                self._restore_dashboard()
        dialog.on_close(finished)
        cancel1.clicked.connect(dialog.close)
        hide_btn.clicked.connect(hide_for_game)
        done_btn.clicked.connect(to_choose)
        back_btn.clicked.connect(lambda: stack.setCurrentIndex(0))
        import_btn.clicked.connect(do_import)
        refresh_count()
        dialog.open_panel()

    def _maybe_offer_deck_import(self):
        """First visit to the Decks tab with no games and no decklists:
        start import mode (once; Skip ends it for good)."""
        try:
            if load_app_settings().get("deck_import_offered"):
                return
            from decklists import all_decklists
            if self.db.get_known_deck_names() or all_decklists():
                self._save_app_setting("deck_import_offered", True)
                return
            import tutorial
            if tutorial.is_running():
                return   # the tour's example deck is showing; ask after it
        except Exception:
            return
        self._save_app_setting("deck_import_offered", True)
        QTimer.singleShot(350, lambda: self._start_deck_import_mode(onboarding=True))

    def _imported_deck_icons(self, deck_name, entry):
        """Sprites for a deck you haven't played: the meta deck's (or the ones
        you picked), else its most-played Pokémon."""
        from decklists import list_lines
        matched = self._match_limitless_row(deck_name)
        matched_row = (matched or {}).get("row") or {}
        icons = list(self._resolved_deck_icons(deck_name, list(matched_row.get("icons", [])[:3])) or [])
        if icons:
            return icons
        icons = self._icons_from_list(deck_name, (entry or {}).get("text") or "")
        if icons:
            return icons
        lines = list_lines((entry or {}).get("text") or "")
        for line in sorted((l for l in lines if l["section"] == "Pokémon"), key=lambda l: -l["qty"]):
            words = line["name"].lower().replace(" ex", "").split()
            sprite = words[-1] if words and words[0] == "mega" else (words[0] if words else "")
            if sprite and sprite not in icons and self._load_sprite_pixmap(sprite, 38) is not None:
                icons.append(sprite)
            if len(icons) == 2:
                break
        return icons

    ICON_LIST_MATCH = 0.45   # a Limitless deck's typical list shares this much of yours

    def _icons_from_list(self, deck_name, text):
        """Icons for a deck whose name matches nothing, from its cards: your
        own deck with nearly the same list (its icons, picked or matched),
        else the Limitless deck whose public lists are most like it. [] when
        neither is close enough. Cached per list."""
        if not text:
            return []
        from AIParseBattleLog import load_meta_rows
        from decklists import UPDATE_SUGGEST_MIN, decklist_for_deck, decks_with_lists, list_id, list_similarity
        cache = getattr(self, "_list_icon_cache", None)
        meta = self.limitless_standard_meta
        if cache is None or cache[0] is not meta:
            cache = self._list_icon_cache = (meta, {})
        key = (deck_name, list_id(text))
        if key in cache[1]:
            return list(cache[1][key])
        icons = []
        try:
            close = None
            for name in decks_with_lists():
                if name == deck_name:
                    continue
                share = list_similarity((decklist_for_deck(name) or {}).get("text") or "", text)
                if share >= UPDATE_SUGGEST_MIN and (close is None or share > close[1]):
                    close = (name, share)
            if close:
                other = self._match_limitless_row(close[0])
                icons = list(self._resolved_deck_icons(
                    close[0], list(((other or {}).get("row") or {}).get("icons", [])[:3])) or [])
            if not icons:
                rows = [r for r in load_meta_rows() if r.get("cards") and r.get("icons")]
                row = card_usage.best_archetype(rows, card_usage.parse_list(text), minimum=self.ICON_LIST_MATCH)
                icons = list((row or {}).get("icons") or [])[:2]
        except Exception as exc:
            print(f"[Decks] icon guess for {deck_name!r} failed: {exc}")
            icons = []
        cache[1][key] = list(icons)
        return icons

    def _create_imported_deck_page(self, deck_name, entry):
        """A deck you imported but haven't played yet: the same snapshot as a
        played deck (icons, name, pin/star/hide/delete, Decklist ▾, Share)
        and its cards by section. Stats fill in once you play it."""
        from decklists import list_lines, spelled_name
        scroll = PageScrollArea()
        content = QWidget()
        content.setObjectName("contentWidget")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 10)
        layout.setSpacing(8)

        matched = self._match_limitless_row(deck_name)
        matched_row = (matched or {}).get("row") or {}
        lines = list_lines(entry.get("text") or "")
        icons = self._imported_deck_icons(deck_name, entry)

        hero_card, hero_layout = self._create_dashboard_card("DECK SNAPSHOT")
        hero_top = QHBoxLayout()
        hero_top.setContentsMargins(0, 0, 0, 0)
        hero_top.setSpacing(10)
        icon_column = QWidget()
        icon_column_layout = QVBoxLayout(icon_column)
        icon_column_layout.setContentsMargins(0, 0, 0, 0)
        icon_column_layout.setSpacing(2)
        icon_row_wrap = QWidget()
        icon_row_layout = QHBoxLayout(icon_row_wrap)
        icon_row_layout.setContentsMargins(0, 0, 0, 0)
        icon_row_layout.setSpacing(3)
        for sprite_name in (icons or [None])[:3]:
            pixmap = self._load_sprite_pixmap(sprite_name, 38) if sprite_name else None
            label = QLabel()
            label.setPixmap(pixmap or self._build_placeholder_sprite(deck_name[:1], 38))
            label.setFixedSize(40, 40)
            icon_row_layout.addWidget(label)
        icon_column_layout.addWidget(icon_row_wrap, alignment=Qt.AlignmentFlag.AlignLeft)
        icon_btn = QToolButton()
        icon_btn.setObjectName("deckIconArrowBtn")
        icon_btn.setText("▾")
        icon_btn.setToolTip("Choose deck icons")
        icon_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        icon_btn.clicked.connect(lambda checked=False: self._choose_deck_icon(deck_name))
        icon_column_layout.addWidget(icon_btn, alignment=Qt.AlignmentFlag.AlignHCenter)
        hero_top.addWidget(icon_column)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)
        title = DeckTitle(deck_name, self.db.get_known_deck_names())
        title.rename_requested.connect(lambda new, merge, old=deck_name: self._rename_deck(old, new, merge))
        text_col.addWidget(title)
        total = sum(l["qty"] for l in lines)
        subtitle = QLabel(f"Imported · {total} cards · no games yet")
        subtitle.setObjectName("deckPageSubtitle")
        text_col.addWidget(subtitle)
        hero_top.addLayout(text_col)
        hero_top.addStretch()
        self._add_deck_header_actions(hero_top, deck_name, matched_row)
        hero_layout.addLayout(hero_top)
        hint = QLabel("Play it in Pokémon TCG Live and its stats, matchups and rank show up here. "
                      "Double-click the name if it isn't the deck's name in the game.")
        hint.setWordWrap(True)
        hint.setObjectName("deckPageSubtitle")
        hero_layout.addWidget(hint)
        layout.addWidget(hero_card)

        list_card, list_layout = self._create_dashboard_card("DECKLIST")
        columns = QHBoxLayout()
        columns.setContentsMargins(0, 0, 0, 0)
        columns.setSpacing(18)
        for section in ("Pokémon", "Trainer", "Energy"):
            rows = [l for l in lines if l["section"] == section]
            if not rows:
                continue
            col = QVBoxLayout()
            col.setContentsMargins(0, 0, 0, 0)
            col.setSpacing(3)
            head = QLabel(f"{section.upper()}  ·  {sum(l['qty'] for l in rows)}")
            head.setStyleSheet("color: rgba(168,182,204,0.75); font-size: 10px; font-weight: 700;"
                               " letter-spacing: 1px; background: transparent; padding-bottom: 4px;")
            col.addWidget(head)
            for line in rows:
                item = QLabel(f"<span style='color:#4A9FD8; font-weight:700'>{line['qty']}</span>&nbsp;&nbsp;"
                              f"{html.escape(spelled_name(line['name']))}"
                              f"&nbsp;&nbsp;<span style='color:rgba(200,212,230,0.40); font-size:10px'>"
                              f"{html.escape(line['set'])} {html.escape(line['number'])}</span>")
                item.setStyleSheet("color: rgba(236,242,252,0.92); font-size: 12px; background: transparent;")
                item.setTextFormat(Qt.TextFormat.RichText)
                col.addWidget(item)
            col.addStretch()
            columns.addLayout(col, 1)
        list_layout.addLayout(columns)
        view_btn = QPushButton("View cards")
        view_btn.setObjectName("limitlessBtn")
        view_btn.setFixedHeight(28)
        view_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        view_btn.clicked.connect(lambda: self._view_decklist_picture(entry, deck_name))
        list_layout.addWidget(view_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(list_card)
        layout.addStretch()
        scroll.setWidget(content)
        return scroll

    def _view_decklist(self, entry, deck_name=None):
        from PySide6.QtWidgets import QPlainTextEdit
        title = deck_name or entry.get("name") or "Decklist"
        dialog = GlassPanel(self, title, size=(420, 620), pill_text=title)
        dialog.add_style("QPlainTextEdit { background: rgba(255,255,255,0.04); color: #E6ECF5; border: 1px solid "
                         "rgba(255,255,255,0.08); border-radius: 8px; font-family: Consolas; padding: 6px; }")
        col = QVBoxLayout(dialog.content)
        col.setContentsMargins(14, 12, 14, 14)
        view = QPlainTextEdit(entry.get("text") or "")
        view.setReadOnly(True)
        col.addWidget(view)
        copy = QPushButton("Copy list")
        copy.setObjectName("settingsBtn")
        copy.clicked.connect(lambda: (QApplication.clipboard().setText(entry.get("text") or ""), copy.setText("Copied")))
        col.addWidget(copy)
        dialog.open_panel()

    # ── decklist: print / picture / buy ──
    def _print_decklist(self, entry, deck_name=None):
        """In Person → Print your decklist (pokedata.ovh sheet), this list picked."""
        self._print_deck_name = (entry.get("id"), deck_name)
        index = self._main_tab_index("In Person")
        if index < 0:
            return
        self.tab_widget.setCurrentIndex(index)
        self._refresh_decklist_choices()
        combo = self.in_person_deck_combo
        found = combo.findData(entry.get("id"))
        if found >= 0:
            combo.setCurrentIndex(found)
        self._open_in_person("print")

    CARD_W, CARD_H, CARD_GAP, CARD_COLS = 126, 176, 8, 10

    def _view_decklist_picture(self, entry, deck_name=None, mode="prints"):
        """The list as one image of its cards (Limitless card scans, cached in
        .card_image_cache/), with copy counts. Save as PNG or copy it."""
        from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
        from decklists import card_image_url, list_lines
        cards = list_lines(entry.get("text") or "")
        if not cards:
            QMessageBox.information(self, "Decklist", "This list has no card lines to draw.")
            return
        cache_dir = os.path.join(BASE_DIR, ".card_image_cache")
        os.makedirs(cache_dir, exist_ok=True)
        images = {}
        title = deck_name or entry.get("name") or "Decklist"
        entry = dict(entry, name=title)  # the picture's title and file name: your deck's name
        panel = GlassPanel(self, title, size=(1000, 760), pill_text=f"{title} · picture")
        panel.add_style("QLabel#deckPicture { background: transparent; }"
                        "QLabel#pictureStatus { color: rgba(168,182,204,0.85); font-size: 10px; background: transparent; }")
        col = QVBoxLayout(panel.content)
        col.setContentsMargins(12, 10, 12, 12)
        col.setSpacing(8)
        top = QHBoxLayout()
        mode_btns = {}
        for mode, text, tip in (("prints", "Your prints", "The exact printings in your list (card scans from Limitless)."),
                                ("normalized", "Normalized", "Every card in its regular printing, rendered by Limitless "
                                                             "ImgGen (limitlesstcg.com/tools/imggen).")):
            b = QPushButton(text)
            b.setObjectName("eloScaleBtn")
            b.setCheckable(True)
            b.setFixedHeight(28)
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            top.addWidget(b)
            mode_btns[mode] = b
        top.addSpacing(8)
        status = QLabel("Loading card images…")
        status.setObjectName("pictureStatus")
        top.addWidget(status, 1)
        save_btn = QPushButton("Save PNG…")
        copy_btn = QPushButton("Copy image")
        for b in (save_btn, copy_btn):
            b.setObjectName("limitlessBtn")
            b.setFixedHeight(28)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            top.addWidget(b)
        col.addLayout(top)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        label = QLabel()
        label.setObjectName("deckPicture")
        label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(label)
        col.addWidget(scroll, 1)
        state = {"pixmap": None, "mode": "prints", "limitless": None, "limitless_error": None, "fetching": False}

        def key(card):
            return f"{card['set']}_{card['number']}"

        def show(pixmap):
            state["pixmap"] = pixmap
            # Scale in device pixels and tag the ratio, or Windows display
            # scaling stretches the preview (blurry at 150%).
            dpr = max(1.0, label.devicePixelRatioF())
            width = int(max(200, scroll.viewport().width() - 4) * dpr)
            shown = pixmap.scaledToWidth(min(width, pixmap.width()), Qt.TransformationMode.SmoothTransformation)
            shown.setDevicePixelRatio(dpr)
            label.setPixmap(shown)

        def render():
            for mode, b in mode_btns.items():
                b.setChecked(mode == state["mode"])
            total = sum(c["qty"] for c in cards)
            if state["mode"] == "normalized":
                if state["limitless"] is not None:
                    show(state["limitless"])
                    status.setText(f"{total} cards · normalized by Limitless ImgGen")
                elif state["limitless_error"]:
                    status.setText(f"Limitless ImgGen failed: {state['limitless_error']}")
                else:
                    status.setText("Generating the normalized picture with Limitless…")
                return
            rects = []
            show(self._render_deck_picture(entry, cards, images, rects))
            state["rects"] = rects
            loaded = sum(1 for c in cards if key(c) in images)
            status.setText(f"{total} cards · {len(cards)} different"
                           + ("" if loaded == len(cards) else f" · loading images {loaded}/{len(cards)}…"))

        def fetch_limitless():
            from decklists import limitless_picture
            try:
                state["limitless_bytes"] = limitless_picture(entry.get("text") or "", normalized=True)
            except Exception as exc:
                state["limitless_error"] = str(exc) or type(exc).__name__
            state["fetching"] = False

        limitless_wait = QTimer(panel)
        limitless_wait.setInterval(200)

        def limitless_ready():
            if state["fetching"]:
                return
            limitless_wait.stop()
            data = state.pop("limitless_bytes", None)
            if data:
                pix = QPixmap()
                if pix.loadFromData(data):
                    state["limitless"] = pix
                else:
                    state["limitless_error"] = "unreadable image"
            render()
        limitless_wait.timeout.connect(limitless_ready)

        def set_mode(mode):
            state["mode"] = mode
            getattr(panel, "_hide_card_zoom", lambda: None)()
            if mode == "normalized" and state["limitless"] is None and not state["fetching"]:
                state["limitless_error"] = None
                state["fetching"] = True
                threading.Thread(target=fetch_limitless, daemon=True).start()
                limitless_wait.start()
            render()

        for mode, b in mode_btns.items():
            b.clicked.connect(lambda _c=False, m=mode: set_mode(m))

        debounce = QTimer(panel)
        debounce.setSingleShot(True)
        debounce.setInterval(120)
        debounce.timeout.connect(render)

        net = QNetworkAccessManager(panel)
        for card in cards:
            k = key(card)
            path = os.path.join(cache_dir, f"{k}.png")
            if os.path.exists(path):
                pix = QPixmap(path)
                if not pix.isNull():
                    images[k] = pix
                    continue
            reply = net.get(QNetworkRequest(QUrl(card_image_url(card["set"], card["number"]))))

            def done(reply=reply, k=k, path=path):
                data = bytes(reply.readAll())
                reply.deleteLater()
                pix = QPixmap()
                if data and pix.loadFromData(data):
                    images[k] = pix
                    try:
                        with open(path, "wb") as handle:
                            handle.write(data)
                    except OSError:
                        pass
                else:
                    images[k] = None  # no scan: drawn as a name tile
                debounce.start()
            reply.finished.connect(done)

        def save():
            from PySide6.QtWidgets import QFileDialog
            if state["pixmap"] is None:
                return
            name = re.sub(r'[\\/:*?"<>|]+', "_", entry.get("name") or "decklist")
            if state["mode"] == "normalized":
                name += " (normalized)"
            default = os.path.join(os.path.expanduser("~"), "Downloads", f"{name}.png")
            path, _ = QFileDialog.getSaveFileName(panel, "Save decklist picture", default, "PNG image (*.png)")
            if path:
                state["pixmap"].save(path, "PNG")
                status.setText(f"Saved to {path}")

        def copy():
            if state["pixmap"] is not None:
                QApplication.clipboard().setPixmap(state["pixmap"])
                copy_btn.setText("Copied")
                QTimer.singleShot(1600, lambda: copy_btn.setText("Copy image"))

        save_btn.clicked.connect(save)
        copy_btn.clicked.connect(copy)
        panel.resized = debounce.start
        self._attach_card_zoom(panel, label, state, net, cache_dir)
        if mode == "normalized":
            set_mode("normalized")
        else:
            render()
        panel.open_panel()
        QTimer.singleShot(0, render)

    def _attach_card_zoom(self, panel, label, state, net, cache_dir, fixed_height=None):
        """Hover a card in the picture: it pops out bigger, in high resolution
        (Limitless _LG scan, cached), growing smoothly from where it sits.
        fixed_height: every card zooms to this height whatever the window's
        size, in a window of its own over the panel (so it can stick out of
        a small panel and stays opaque when the panel is see-through)."""
        from PySide6.QtCore import QVariantAnimation, QEasingCurve
        from PySide6.QtNetwork import QNetworkRequest
        from PySide6.QtGui import QPainterPath
        from PySide6.QtWidgets import QGraphicsDropShadowEffect
        from decklists import card_image_url

        floating = bool(fixed_height)
        if floating:
            pop = QLabel(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowTransparentForInput)
            pop.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            pop.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
            pop.setStyleSheet("background: transparent;")
            panel.destroyed.connect(pop.deleteLater)
        else:
            pop = QLabel(panel)
        pop.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        pop.setScaledContents(True)
        pop.hide()
        if not floating:  # a shadow would be cut off at a window's edge
            shadow = QGraphicsDropShadowEffect(pop)
            shadow.setBlurRadius(28)
            shadow.setOffset(0, 8)
            shadow.setColor(QColor(0, 0, 0, 170))
            pop.setGraphicsEffect(shadow)
        large = {}
        zoom = {"card": None, "start": None, "end": None}
        anim = QVariantAnimation(panel)
        anim.setDuration(170)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        def lerp(a, b, t):
            return QRect(int(a.x() + (b.x() - a.x()) * t), int(a.y() + (b.y() - a.y()) * t),
                         int(a.width() + (b.width() - a.width()) * t), int(a.height() + (b.height() - a.height()) * t))

        anim.valueChanged.connect(lambda t: zoom["start"] and pop.setGeometry(lerp(zoom["start"], zoom["end"], float(t))))

        def rounded(pix, width, height):
            out = QPixmap(width, height)
            out.fill(Qt.GlobalColor.transparent)
            painter = QPainter(out)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            path = QPainterPath()
            path.addRoundedRect(QRectF(0, 0, width, height), width * 0.045, width * 0.045)
            painter.setClipPath(path)
            painter.drawPixmap(0, 0, pix.scaled(width, height, Qt.AspectRatioMode.IgnoreAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation))
            painter.end()
            return out

        def card_key(card):
            return f"{card['set']}_{card['number']}"

        def set_image(card):
            k = card_key(card)
            pix = large.get(k)
            if pix is None:
                small = os.path.join(cache_dir, f"{k}.png")
                pix = QPixmap(small) if os.path.exists(small) else QPixmap()
                fetch_large(card)
            if not pix.isNull():
                pop.setPixmap(rounded(pix, 360, 502))

        def fetch_large(card):
            k = card_key(card)
            path = os.path.join(cache_dir, f"{k}_LG.png")
            if os.path.exists(path):
                pix = QPixmap(path)
                if not pix.isNull():
                    large[k] = pix
                    return
            if large.get(k, "") is None or k in zoom.setdefault("loading", set()):
                return
            zoom["loading"].add(k)
            url = card_image_url(card["set"], card["number"]).replace("_SM.png", "_LG.png")
            reply = net.get(QNetworkRequest(QUrl(url)))

            def done():
                data = bytes(reply.readAll())
                reply.deleteLater()
                zoom["loading"].discard(k)
                pix = QPixmap()
                if data and pix.loadFromData(data):
                    large[k] = pix
                    try:
                        with open(path, "wb") as handle:
                            handle.write(data)
                    except OSError:
                        pass
                    if zoom["card"] is card:
                        pop.setPixmap(rounded(pix, 360, 502))
            reply.finished.connect(done)

        def card_at(pos):
            shown = label.pixmap()
            full = state.get("pixmap")
            if state.get("mode") != "prints" or shown is None or shown.isNull() or full is None:
                return None, None
            shown_w = shown.width() / shown.devicePixelRatio()  # logical pixels
            scale = shown_w / max(1, full.width())
            offset_x = (label.width() - shown_w) / 2
            for rect, card in state.get("rects") or []:
                r = QRectF(offset_x + rect.x() * scale, rect.y() * scale, rect.width() * scale, rect.height() * scale)
                if r.contains(QPointF(pos)):
                    return r, card
            return None, None

        def show_zoom(rect, card):
            if zoom["card"] is card:
                return
            zoom["card"] = card
            set_image(card)
            if floating:
                top_left = label.mapToGlobal(QPoint(int(rect.x()), int(rect.y())))
                screen = QGuiApplication.screenAt(top_left) or QGuiApplication.primaryScreen()
                area = screen.availableGeometry()
                height = min(int(fixed_height), area.height() - 24)
            else:
                top_left = label.mapTo(panel, QPoint(int(rect.x()), int(rect.y())))
                height = min(int(panel.height() * 0.78), 470)
            start = QRect(top_left, QSize(int(rect.width()), int(rect.height())))
            width = int(height * 63 / 88)
            end = QRect(0, 0, width, height)
            end.moveCenter(start.center())
            bounds = area.adjusted(12, 12, -12, -12) if floating else panel.rect().adjusted(12, 44, -12, -12)
            end.moveLeft(max(bounds.left(), min(end.left(), bounds.right() - width)))
            end.moveTop(max(bounds.top(), min(end.top(), bounds.bottom() - height)))
            zoom["start"], zoom["end"] = start, end
            pop.setGeometry(start)
            pop.show()
            pop.raise_()
            anim.stop()
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.start()

        def hide_zoom():
            zoom["card"] = None
            anim.stop()
            pop.hide()

        class Hover(QObject):
            def eventFilter(self, obj, event):
                et = event.type()
                if et in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress):
                    rect, card = card_at(event.position())
                    if card is None:
                        hide_zoom()
                    else:
                        show_zoom(rect, card)
                elif et in (QEvent.Type.Leave, QEvent.Type.Hide, QEvent.Type.Wheel):
                    hide_zoom()
                return False

        label.setMouseTracking(True)
        hover = Hover(label)
        label.installEventFilter(hover)
        label._zoom_filter = hover  # keep a reference
        label.setCursor(Qt.CursorShape.PointingHandCursor)
        panel._hide_card_zoom = hide_zoom

    def _render_deck_picture(self, entry, cards, images, rects_out=None, cols=None, res=1.0, surface=1.0,
                             count_line=True, panel=True):
        """Paint the list: title, then a grid per section, copy counts as badges.
        rects_out (a list) receives (QRectF in picture pixels, card) per card.
        cols: cards per row (default CARD_COLS); res: the picture is drawn
        that many times bigger, for a sharp preview on scaled displays.
        surface: how solid the panel behind the cards is (the see-through
        slider; the cards themselves are always solid). count_line=False
        leaves out the "60 cards" line under the title. panel=False: only
        the cards on a transparent picture (no panel, no title), for a window
        that already has its own surface."""
        from PySide6.QtGui import QFont, QLinearGradient, QPainterPath
        w, h, gap = self.CARD_W, self.CARD_H, self.CARD_GAP
        cols = max(1, int(cols or self.CARD_COLS))
        margin, head_h, section_h = 22, (54 if count_line else 36), 30
        if not panel:
            margin, head_h = 4, 0
        sections = []
        for card in cards:
            if not sections or sections[-1][0] != card["section"]:
                sections.append((card["section"], []))
            sections[-1][1].append(card)
        height = margin + head_h
        for _name, group in sections:
            rows = (len(group) + cols - 1) // cols
            height += section_h + rows * (h + gap)
        height += margin - gap
        width = margin * 2 + cols * w + (cols - 1) * gap
        pixmap = QPixmap(int(round(width * res)), int(round(height * res)))
        pixmap.fill(Qt.GlobalColor.transparent)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.scale(res, res)
        if panel:
            bg = QLinearGradient(0, 0, 0, height)
            panel_alpha = int(255 * max(0.0, min(1.0, surface)))
            bg.setColorAt(0, theme.qcolor(18, 23, 33, panel_alpha))
            bg.setColorAt(1, theme.qcolor(11, 14, 20, panel_alpha))
            p.setPen(QPen(QColor(255, 255, 255, 28), 1))
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(0.5, 0.5, width - 1, height - 1), 14, 14)

            title = QFont(theme.family("ui"), 18)
            title.setBold(True)
            p.setFont(title)
            p.setPen(QColor(240, 244, 250))
            p.drawText(QRectF(margin, margin - 4, width - 2 * margin, 30), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       entry.get("name") or "Decklist")
            if count_line:
                small = QFont(theme.family("ui"), 9)
                p.setFont(small)
                p.setPen(QColor(150, 162, 180))
                total = sum(c["qty"] for c in cards)
                stamp = (entry.get("captured_at") or "")[:10]
                p.drawText(QRectF(margin, margin + 24, width - 2 * margin, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                           f"{total} cards" + (f"  ·  exported {stamp}" if stamp else ""))

        y = margin + head_h
        section_font = QFont(theme.family("ui"), 9)
        section_font.setBold(True)
        section_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
        badge_font = QFont(theme.family("ui"), 10)
        badge_font.setBold(True)
        tile_font = QFont(theme.family("ui"), 8)
        for name, group in sections:
            p.setFont(section_font)
            p.setPen(QColor(120, 182, 236))
            p.drawText(QRectF(margin, y, width, section_h - 6), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
                       f"{name.upper()}  ·  {sum(c['qty'] for c in group)}")
            y += section_h
            for i, card in enumerate(group):
                x = margin + (i % cols) * (w + gap)
                cy = y + (i // cols) * (h + gap)
                rect = QRectF(x, cy, w, h)
                if rects_out is not None:
                    rects_out.append((QRectF(x * res, cy * res, w * res, h * res), card))
                pix = images.get(f"{card['set']}_{card['number']}")
                path = QPainterPath()
                path.addRoundedRect(rect, 6, 6)
                if pix:
                    p.save()
                    p.setClipPath(path)
                    # Scaled in real pixels (w*res), drawn back at w x h.
                    sw, sh = int(round(w * res)), int(round(h * res))
                    scaled = pix.scaled(sw, sh, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                        Qt.TransformationMode.SmoothTransformation)
                    p.drawPixmap(QRectF(x - (scaled.width() / res - w) / 2, cy - (scaled.height() / res - h) / 2,
                                        scaled.width() / res, scaled.height() / res), scaled,
                                 QRectF(0, 0, scaled.width(), scaled.height()))
                    p.restore()
                else:
                    p.setPen(QPen(QColor(255, 255, 255, 40), 1))
                    p.setBrush(QColor(255, 255, 255, 14))
                    p.drawPath(path)
                    p.setFont(tile_font)
                    p.setPen(QColor(220, 228, 238))
                    p.drawText(rect.adjusted(8, 8, -8, -8), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                               f"{card['name']}\n{card['set']} {card['number']}")
                # copy-count badge
                badge = QRectF(x + w - 34, cy + h - 30, 28, 24)
                p.setPen(QPen(QColor(255, 255, 255, 70), 1))
                p.setBrush(theme.qcolor(12, 16, 24, 225))
                p.drawRoundedRect(badge, 7, 7)
                p.setFont(badge_font)
                p.setPen(QColor(255, 255, 255))
                p.drawText(badge, Qt.AlignmentFlag.AlignCenter, f"{card['qty']}")
            y += ((len(group) + cols - 1) // cols) * (h + gap)
        p.end()
        return pixmap

    # Presses Add to Cart in TCGplayer's Mass Entry: the "Item Options" dialog
    # that opens with a pre-filled list has its own Add to Cart; without the
    # dialog, the form's button. Status in window.__ptcglAdd for polling.
    TCGPLAYER_ADD_JS = """
    (function () {
      if (window.__ptcglAdd) return window.__ptcglAdd;
      window.__ptcglAdd = 'waiting';
      var start = Date.now(), mainClicked = 0;
      function isAdd(b) { return /^\\s*add to cart\\s*$/i.test(b.innerText || '') && !b.disabled && b.offsetParent !== null; }
      var timer = setInterval(function () {
        var dialog = Array.prototype.find.call(document.querySelectorAll('[role=dialog]'), function (d) {
          return d.offsetParent !== null && /item options/i.test(d.innerText || '');
        });
        if (dialog) {
          var b = Array.prototype.find.call(dialog.querySelectorAll('button'), isAdd);
          if (b) { b.click(); window.__ptcglAdd = 'clicked'; clearInterval(timer); return; }
        } else if (!mainClicked && Date.now() - start > 2500) {
          var main = Array.prototype.find.call(document.querySelectorAll('button'), function (b) {
            return isAdd(b) && !b.closest('[role=dialog]');
          });
          if (main) { main.click(); mainClicked = Date.now(); }
        } else if (mainClicked && Date.now() - mainClicked > 5000) {
          window.__ptcglAdd = 'clicked'; clearInterval(timer); return;
        }
        if (Date.now() - start > 25000) { window.__ptcglAdd = 'timeout'; clearInterval(timer); }
      }, 400);
      return 'started';
    })();
    """

    def _tcgplayer_profile(self):
        """Own persistent web profile, so a TCGplayer sign-in and cart stay."""
        if getattr(self, "_tcg_profile", None) is None:
            folder = os.path.join(BASE_DIR, ".tcgplayer_web_profile")
            os.makedirs(folder, exist_ok=True)
            profile = QWebEngineProfile("tcgplayer-cart", self)
            adblock.install(profile)
            profile.setPersistentStoragePath(folder)
            profile.setCachePath(os.path.join(folder, "cache"))
            profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies)
            self._tcg_profile = profile
        return self._tcg_profile

    def _buy_on_tcgplayer(self, entry, deck_name=None):
        """TCGplayer Mass Entry with Pokemon picked and the list filled in as
        exact products (qty-productId via tcgcsv); Add to Cart is pressed for
        you. Optimize and check out in the same panel (or your browser)."""
        import decklists
        text = entry.get("text") or ""
        cards = decklists.list_lines(text)
        if not cards:
            QMessageBox.information(self, "TCGplayer", "This list has no card lines to buy.")
            return
        affiliate = bool(decklists.TCGPLAYER_AFFILIATE_BASE.strip())
        panel = GlassPanel(self, f"Buy on TCGplayer · {deck_name or entry.get('name') or 'Decklist'}", size=(1120, 820),
                           pill_text="TCGplayer cart")
        panel.add_style("QLabel#buyStatus { color: rgba(236,242,252,0.88); font-size: 11px; background: transparent; }"
                        "QLabel#buyNote { color: rgba(168,182,204,0.70); font-size: 9px; background: transparent; }")
        col = QVBoxLayout(panel.content)
        col.setContentsMargins(10, 8, 10, 10)
        col.setSpacing(6)
        top = QHBoxLayout()
        status = QLabel("Looking up the exact TCGplayer products for your list…")
        status.setObjectName("buyStatus")
        top.addWidget(status, 1)
        external = QPushButton("Open in browser ↗")
        external.setObjectName("limitlessBtn")
        external.setFixedHeight(28)
        external.setEnabled(False)
        external.setToolTip("The same pre-filled Mass Entry page in your own browser (press Add to Cart there).")
        top.addWidget(external)
        col.addLayout(top)
        if affiliate:
            note = QLabel("Affiliate link · supports the app at no cost to you.")
            note.setObjectName("buyNote")
            col.addWidget(note)
        view = QWebEngineView() if WEBENGINE_AVAILABLE else None
        page = None
        if view is not None:
            page = QWebEnginePage(self._tcgplayer_profile(), view)
            view.setPage(page)
            col.addWidget(view, 1)
        else:
            col.addStretch()
        state = {"started": False, "polls": 0, "url": None, "result": None, "count": len(cards)}

        def lookup():
            try:
                state["result"] = decklists.tcgplayer_product_ids(text)
            except Exception:
                state["result"] = {}
        threading.Thread(target=lookup, daemon=True).start()

        poll = QTimer(panel)
        poll.setInterval(700)
        wait = QTimer(panel)
        wait.setInterval(150)

        def on_status(value):
            if value == "clicked":
                poll.stop()
                status.setText(f"Your {state['count']} cards are in the cart - optimize and check out below "
                               "(sign in once; it's remembered).")
            elif value == "timeout" or state["polls"] > 45:
                poll.stop()
                status.setText("Couldn't press Add to Cart automatically - click it on the page below.")

        def check():
            state["polls"] += 1
            if "/cart" in view.url().toString():  # Add to Cart navigates to the cart
                on_status("clicked")
                return
            page.runJavaScript("window.__ptcglAdd || ''", on_status)

        poll.timeout.connect(check)

        def ready():
            if state["result"] is None:
                return
            wait.stop()
            ids = state["result"]
            url = decklists.tcgplayer_url(text, ids)
            state["url"] = url
            external.setEnabled(True)
            exact = sum(1 for c in cards if (c["set"], c["number"]) in ids)
            missing = len(cards) - exact
            detail = "" if not missing else f" ({missing} matched by name - check those)"
            if view is None:
                status.setText(f"Opened in your browser{detail}.")
                webbrowser.open(url)
                return
            status.setText(f"Opening TCGplayer Mass Entry with {len(cards)} cards{detail}…")
            view.load(QUrl(url))

        wait.timeout.connect(ready)
        wait.start()
        external.clicked.connect(lambda: state["url"] and webbrowser.open(state["url"]))

        if view is not None:
            def loaded(ok):
                if not ok or state["started"] or "massentry" not in view.url().toString():
                    return
                state["started"] = True
                status.setText(f"Pokémon selected, {state['count']} cards filled in - adding them to your cart…")
                page.runJavaScript(self.TCGPLAYER_ADD_JS)
                poll.start()
            view.loadFinished.connect(loaded)
        panel.on_close(poll.stop)
        panel.on_close(wait.stop)
        panel.open_panel()

    def _open_cards_compare(self, lid):
        """Meta → Cards with this list chosen (it jumps to the closest archetype)."""
        index = next((i for i in range(self.tab_widget.count()) if self.tab_widget.tabText(i) == "Meta"), None)
        if index is None:
            return
        self.tab_widget.setCurrentIndex(index)
        views = getattr(self, "meta_views", None)
        if views is not None:
            views.setCurrentIndex(next((i for i in range(views.count()) if views.tabText(i) == "Cards"), 0))

        def pick():
            combo = getattr(self, "cards_list_combo", None)
            if combo is not None and combo.findData(lid) >= 0:
                combo.setCurrentIndex(combo.findData(lid))
        QTimer.singleShot(150, pick)

    def _show_card_suggestions(self, deck_name, matched_row, entry):
        """Cards most lists of the archetype play that yours doesn't (or plays
        fewer of), and your rare picks."""
        from AIParseBattleLog import load_meta_rows
        mine = card_usage.parse_list(entry.get("text"))
        rows = [r for r in load_meta_rows() if r.get("cards")]
        row = next((r for r in rows if r.get("id") == (matched_row or {}).get("id")), None)
        if row is None:
            row = card_usage.best_archetype(rows, mine)
        if row is None:
            QMessageBox.information(self, "Card suggestions", "No archetype card data matches this list yet "
                                                              "(Meta → Cards → ↻ Refresh).")
            return
        compared = card_usage.compare(row["cards"], mine)
        missing = [c for c in compared if c["mine"] == 0 and c["incl"] >= 25.0]
        fewer = [c for c in compared if c["mine"] and c["typical"] and c["mine"] < c["typical"]]
        rare = [c for c in compared if c["mine"] and c["incl"] < 10.0]
        lines = []
        for title, items, fmt in (
                ("Played by most lists, not in yours", missing,
                 lambda c: f"{c['typical'] or max(1, round(c['avg']))}× {c['name']}", ),
                ("You play fewer than usual", fewer, lambda c: f"{c['name']}: {c['mine']} → usually {c['typical']}"),
                ("Your rare picks (< 10% of lists)", rare, lambda c: f"{c['mine']}× {c['name']}")):
            lines.append(f"<h4 style='color:#9EC9F0;margin:10px 0 4px'>{title}</h4>")
            if not items:
                lines.append("<span style='color:#8A97AA'>None.</span>")
            for c in sorted(items, key=lambda c: -c["incl"])[:10]:
                lines.append(f"{fmt(c)} <span style='color:#8A97AA'>· in {c['incl']:.0f}% of lists</span><br>")
        dialog = GlassPanel(self, f"Card suggestions · {deck_name}", size=(520, 600),
                            pill_text=f"Card suggestions · {deck_name}")
        dialog.add_style("QLabel { color: rgba(236,242,252,0.92); font-size: 11px; background: transparent; }")
        col = QVBoxLayout(dialog.content)
        col.setContentsMargins(14, 12, 14, 14)
        summary = card_usage.summary(compared)
        head = QLabel(f"<b>{entry.get('name')}</b> vs <b>{row['deck']}</b> · {row.get('lists', 0):,} public lists · "
                      f"{card_usage.similarity(row['cards'], mine) * 100:.0f}% like the typical list · "
                      f"missing {len(summary['missing_core'])} core card(s)")
        head.setWordWrap(True)
        col.addWidget(head)
        body = QLabel("".join(lines))
        body.setWordWrap(True)
        body.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(body)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        col.addWidget(scroll, 1)
        more = QPushButton("Full comparison in Meta → Cards")
        more.setObjectName("settingsBtn")
        more.clicked.connect(lambda: (dialog.close(), self._open_cards_compare(entry["id"])))
        col.addWidget(more)
        dialog.open_panel()

    def _create_base_archetype_field(self, analysis):
        """'Base archetype' field under the deck title: the Limitless archetype
        this deck is a version of, typed with autocomplete. Empty = matched by
        name automatically."""
        deck_name = analysis.get("deck_name", "")
        matched = analysis.get("matched_meta") or {}
        auto_name = (matched.get("row") or {}).get("deck") if not matched.get("override") else None
        override = deck_archetypes().get(deck_name, "")

        wrap = QWidget()
        row = QHBoxLayout(wrap)
        row.setContentsMargins(0, 4, 0, 0)
        row.setSpacing(6)
        caption = QLabel("Base archetype")
        caption.setObjectName("baseArchetypeCaption")
        row.addWidget(caption)

        field = QLineEdit(override)
        field.setObjectName("baseArchetypeInput")
        field.setFixedWidth(230)
        field.setClearButtonEnabled(True)
        if auto_name:
            field.setPlaceholderText(f"Auto: {auto_name}")
        else:
            field.setPlaceholderText("No match - type an archetype")
        names = [r.get("deck") for r in self._top_limitless_rows()
                 if r.get("deck") and str(r.get("deck")).lower() != "other"]
        completer = QCompleter(names, field)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setMaxVisibleItems(10)
        completer.popup().setObjectName("baseArchetypePopup")
        field.setCompleter(completer)
        field.setToolTip(infotip.tip(
            "Limitless archetype this deck is based on",
            "Its Meta Score, Limitless matchups, icons and link start from it. "
            "Leave empty to match by deck name" + (f" (now: {auto_name})." if auto_name else " (no match now).")))

        committed = []

        def set_invalid(on):
            field.setProperty("invalid", on)
            field.style().unpolish(field)
            field.style().polish(field)

        def commit():
            if committed:
                return
            try:
                text = " ".join(field.text().split())
            except RuntimeError:  # page already rebuilt
                return
            if text == override:
                return
            if text:
                exact = next((n for n in names if n.casefold() == text.casefold()), None)
                if exact is None:
                    hit = match_meta_row(text, self._top_limitless_rows())
                    exact = (hit or {}).get("row", {}).get("deck")
                if not exact:
                    set_invalid(True)
                    field.setToolTip(f"No Limitless archetype called \"{text}\". Pick one from the list.")
                    return
                text = exact
            committed.append(text)
            set_deck_archetype(deck_name, text)
            # Rebuild after the field's signal has returned (the page is replaced).
            QTimer.singleShot(0, lambda: self._apply_base_archetype(deck_name))

        completer.activated.connect(lambda _text: QTimer.singleShot(0, commit))
        field.returnPressed.connect(commit)
        field.textEdited.connect(lambda _t: field.property("invalid") and set_invalid(False))
        field.editingFinished.connect(lambda: field.text().strip() == "" and commit())
        row.addWidget(field)
        row.addStretch()
        return wrap

    def _apply_base_archetype(self, deck_name):
        """A deck's base archetype changed: rebuild its analysis and page in
        place; scores (cache keyed on the archetypes file) and the Meta tab
        recompute on next use."""
        for i, a in enumerate(self.deck_analyses or []):
            if a.get("deck_name") == deck_name:
                self.deck_analyses[i] = self._build_deck_analysis(
                    deck_name, a["games"], a["wins"], a["losses"], a["ties"], a.get("last_played"))
                break
        self.update_deck_usage(self.deck_analyses)
        self._meta_tab_dirty = True
        if hasattr(self, "deck_tabs"):
            bar = self.deck_tabs.tabBar()
            index = next((i for i in range(bar.count()) if bar.tabToolTip(i) == deck_name), None)
            holder = self.deck_tabs.widget(index) if index is not None else None
            if isinstance(holder, LazyDeckPage):
                analysis = next((a for a in self.deck_analyses if a.get("deck_name") == deck_name), holder.analysis)
                if holder.page is not None:
                    holder.layout().removeWidget(holder.page)
                    holder.page.deleteLater()
                    holder.page = None
                holder.analysis = analysis
                self._ensure_deck_page(index)

    def _load_pinned_decks(self):
        if not os.path.exists(PINNED_DECKS_FILE):
            return []
        try:
            with open(PINNED_DECKS_FILE, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            return [str(v) for v in data] if isinstance(data, list) else []
        except Exception:
            return []

    def _save_pinned_decks(self):
        try:
            with open(PINNED_DECKS_FILE, "w", encoding="utf-8") as handle:
                json.dump(self.pinned_decks, handle, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _load_deck_flags(self):
        """(starred, ignored) deck name lists. First run: the decks that were
        starred under the old single star/pin button start out starred."""
        try:
            with open(DECK_FLAGS_FILE, "r", encoding="utf-8") as handle:
                data = json.load(handle) or {}
            return ([str(v) for v in data.get("starred", [])],
                    [str(v) for v in data.get("ignored", [])])
        except FileNotFoundError:
            return list(self.pinned_decks), []
        except Exception:
            return [], []

    def _save_deck_flags(self):
        try:
            with open(DECK_FLAGS_FILE, "w", encoding="utf-8") as handle:
                json.dump({"starred": self.starred_decks, "ignored": self.ignored_decks},
                          handle, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _set_deck_flag(self, kind, deck_name, on):
        """Pin / star / ignore toggled on a deck page. Applied in place (tabs
        reordered, dashboard refreshed) so the page and its button animation
        aren't rebuilt."""
        target = {"pin": self.pinned_decks, "star": self.starred_decks, "ignore": self.ignored_decks}[kind]
        if on and deck_name not in target:
            target.insert(0, deck_name)  # newest pin first
        elif not on and deck_name in target:
            target.remove(deck_name)
        if kind == "pin":
            self._save_pinned_decks()
        else:
            self._save_deck_flags()
        if kind in ("pin", "ignore"):
            self._reorder_deck_tabs()
        if kind == "ignore":
            self._refresh_dashboard_summary()
        if kind in ("star", "ignore"):
            self._meta_tab_dirty = True
            if hasattr(self, "tab_widget") and self.tab_widget.tabText(self.tab_widget.currentIndex()) == "Meta":
                self._populate_meta_tab()

    def _rename_deck(self, old, new, merge=False):
        """Rename a deck from its page title (DeckTitle). merge: `new` is
        another deck's name, so this deck's battles move into it and this
        deck is gone (the title already showed that before Enter)."""
        if not new or new == old:
            return
        try:
            self.db.rename_deck(old, new)
            from decklists import move_deck_links
            move_deck_links(old, new)
            # Pin / star / ignore and the base archetype follow the new name.
            changed = False
            for flags in (self.pinned_decks, self.starred_decks, self.ignored_decks):
                if old in flags:
                    flags.remove(old)
                    if new not in flags:
                        flags.append(new)
                    changed = True
            if changed:
                self._save_pinned_decks()
                self._save_deck_flags()
            archetype = deck_archetypes().get(old)
            if archetype:
                if not deck_archetypes().get(new):
                    set_deck_archetype(new, archetype)
                set_deck_archetype(old, "")
        except Exception as exc:
            QMessageBox.warning(self, "Merge decks" if merge else "Rename deck", f"Could not update the deck: {exc}")
            return
        self._deck_dashboards_dirty = True
        self._meta_tab_dirty = True
        self.load_stats()

    def _delete_deck(self, name):
        """Delete a deck and its battles (asked first; a copy of the database
        goes to Backups\ before anything is removed)."""
        if not name:
            return
        try:
            count = self.db.count_deck_battles(name)
        except Exception:
            count = 0
        self._confirm_delete_deck(name, count, lambda: self._do_delete_deck(name))

    def _confirm_delete_deck(self, name, count, then):
        """The warning before a deck goes: what's lost, and the deck's name
        typed in before Delete turns on."""
        games = f"{count} battle{'s' if count != 1 else ''}"
        dialog = GlassPanel(self, "Delete deck", size=(440, 250), pill_text=f"Delete {name}?")
        dialog.add_style(
            "QLabel { color: rgba(236,242,252,0.90); background: transparent; }"
            "QLineEdit { background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.14);"
            " border-radius: 6px; color: white; padding: 7px 9px; font-size: 13px; }"
            "QLineEdit:focus { border-color: rgba(232,90,90,0.75); }"
            "QPushButton#danger { background: rgba(232,90,90,0.85); border: none; border-radius: 6px;"
            " color: white; font-weight: 700; padding: 7px 18px; }"
            "QPushButton#danger:disabled { background: rgba(255,255,255,0.08); color: rgba(255,255,255,0.35); }"
            "QPushButton#secondary { background: transparent; border: 1px solid rgba(255,255,255,0.16);"
            " border-radius: 6px; color: #D6DAE0; padding: 7px 16px; }"
            "QPushButton#secondary:hover { border-color: rgba(255,255,255,0.32); color: #FFFFFF; }")
        col = QVBoxLayout(dialog.content)
        col.setContentsMargins(18, 12, 18, 14)
        col.setSpacing(10)
        if count:
            what = (f"<span style='color:#EF9A9A;font-weight:700'>This deletes {html.escape(name)} and its "
                    f"{games}.</span><br>They come out of your stats, charts, matchups and history. "
                    f"<span style='color:#8A97AA'>A copy of your data goes to the Backups folder first.</span>")
        else:
            what = (f"<span style='color:#EF9A9A;font-weight:700'>This removes {html.escape(name)} from your "
                    f"decks.</span><br><span style='color:#8A97AA'>Its decklist stays in your saved decklists "
                    f"(In Person tab).</span>")
        warning = QLabel(what)
        warning.setWordWrap(True)
        warning.setTextFormat(Qt.TextFormat.RichText)
        col.addWidget(warning)
        col.addWidget(QLabel("<span style='color:#8A97AA;font-size:11px'>Type the deck's name to confirm</span>"))
        field = QLineEdit()
        field.setPlaceholderText(name)
        col.addWidget(field)
        col.addStretch()
        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setObjectName("secondary")
        delete = QPushButton("Delete deck")
        delete.setObjectName("danger")
        delete.setEnabled(False)
        for b in (cancel, delete):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(b)
        col.addLayout(row)
        matches = lambda: " ".join(field.text().split()).casefold() == " ".join(name.split()).casefold()
        field.textChanged.connect(lambda *_: delete.setEnabled(matches()))
        field.returnPressed.connect(lambda: matches() and delete.click())
        cancel.clicked.connect(dialog.close)
        delete.clicked.connect(lambda: (dialog.close(), then()))
        self._delete_deck_panel = dialog
        dialog.open_panel()
        field.setFocus()

    def _do_delete_deck(self, name):
        try:
            import shutil
            stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            folder = os.path.join(BASE_DIR, "Backups", f"pre-delete-deck-{stamp}")
            os.makedirs(folder, exist_ok=True)
            shutil.copy2(self.db.db_path, os.path.join(folder, os.path.basename(self.db.db_path)))
        except Exception as exc:
            QMessageBox.warning(self, "Delete deck", f"Couldn't back up your data first, so nothing was deleted: {exc}")
            return
        try:
            self.db.delete_deck(name)
            from decklists import link_decklist
            link_decklist(name, None)
            changed = False
            for flags in (self.pinned_decks, self.starred_decks, self.ignored_decks):
                if name in flags:
                    flags.remove(name)
                    changed = True
            if changed:
                self._save_pinned_decks()
                self._save_deck_flags()
            if deck_archetypes().get(name):
                set_deck_archetype(name, "")
        except Exception as exc:
            QMessageBox.warning(self, "Delete deck", f"Could not delete the deck: {exc}")
            return
        self._deck_dashboards_dirty = True
        self._meta_tab_dirty = True
        self.load_stats()

    def _reorder_deck_tabs(self):
        """Move tabs into sort order without rebuilding any page."""
        if not hasattr(self, "deck_tabs"):
            return
        bar = self.deck_tabs.tabBar()
        order = [a.get("deck_name", "") for a in self._sort_deck_analyses(self.deck_analyses or [])]
        for target, name in enumerate(order):
            current = next((i for i in range(bar.count()) if bar.tabToolTip(i) == name), None)
            if current is not None and current != target:
                bar.moveTab(current, target)
        self.deck_tab_lookup = {bar.tabToolTip(i): i for i in range(bar.count())}
        self._update_deck_tab_flags()

    def _update_deck_tab_flags(self):
        bar = getattr(self, "deck_tab_bar", None)
        if bar is not None:
            bar.set_flags(self.pinned_decks, self.ignored_decks)

    def _refresh_dashboard_summary(self):
        """Stats tab pieces that depend on which decks are ignored."""
        try:
            self._timeline = self._load_timeline()
            self._update_headline_cards(*self._timeline)
            self.update_elo_graph()
            self.update_winrate_graph()
            self.update_deck_usage(self.deck_analyses)
            self.update_recent_battles()
        except Exception as e:
            print(f"Error refreshing dashboard: {e}")

    def _sort_deck_analyses(self, analyses):
        """Pinned first (newest pin first), ignored last, else by last played."""
        def sort_key(analysis):
            name = analysis.get("deck_name", "")
            if name in self.pinned_decks:
                return (0, self.pinned_decks.index(name))
            last = analysis.get("last_played") or ""
            # Descending by last_played: invert the string for sort().
            return (2 if name in self.ignored_decks else 1, _invert_str(last))
        return sorted(analyses, key=sort_key)

    def _refresh_deck_dashboards(self, deck_analyses=None):
        if not hasattr(self, "deck_tabs"):
            return

        deck_analyses = deck_analyses if deck_analyses is not None else self.deck_analyses
        current_name = None
        prior_scrolls = {}
        if self.deck_tabs.count() and self.deck_tabs.currentIndex() >= 0:
            current_name = self.deck_tabs.tabBar().tabToolTip(self.deck_tabs.currentIndex()) or self.deck_tabs.tabText(self.deck_tabs.currentIndex())
            for index in range(self.deck_tabs.count()):
                deck_name = self.deck_tabs.tabBar().tabToolTip(index) or self.deck_tabs.tabText(index)
                widget = self.deck_tabs.widget(index)
                if isinstance(widget, LazyDeckPage):
                    if widget.page is not None:
                        widget = widget.page
                    elif widget.pending_scroll is not None and deck_name:
                        prior_scrolls[deck_name] = widget.pending_scroll
                        continue
                if deck_name and widget is not None and hasattr(widget, "verticalScrollBar"):
                    try:
                        prior_scrolls[deck_name] = widget.verticalScrollBar().value()
                    except Exception:
                        pass

        # Removing / adding tabs moves the current index; without this guard
        # each move built the (about to be deleted) page that became current.
        self._deck_tabs_rebuilding = True
        try:
            self._replace_deck_tabs(deck_analyses, current_name, prior_scrolls)
        finally:
            self._deck_tabs_rebuilding = False
        if deck_analyses:
            self._after_deck_tabs_rebuilt()

    def _replace_deck_tabs(self, deck_analyses, current_name, prior_scrolls):
        while self.deck_tabs.count():
            widget = self.deck_tabs.widget(0)
            self.deck_tabs.removeTab(0)
            if widget is not None:
                widget.deleteLater()

        self.deck_tab_lookup = {}

        # Decks you imported but haven't played yet get a page too.
        try:
            from decklists import linked_decks
            played = {(a.get("deck_name") or "").lower() for a in deck_analyses or []}
            imported = [(name, entry) for name, entry in linked_decks().items()
                        if name and name.lower() not in played and name not in self.ignored_decks]
        except Exception:
            imported = []

        if not deck_analyses and not imported:
            placeholder = QWidget()
            placeholder_layout = QVBoxLayout(placeholder)
            placeholder_layout.setContentsMargins(16, 16, 16, 16)
            placeholder_layout.setSpacing(10)
            label = QLabel("No decks yet. Bring yours in from Pokémon TCG Live, or play a match and the deck "
                           "you played shows up here.")
            label.setStyleSheet("color: rgba(255,255,255,0.6); font-size: 12px;")
            label.setWordWrap(True)
            placeholder_layout.addWidget(label)
            start = QPushButton("Import your decks from Pokémon TCG Live")
            start.setObjectName("limitlessBtn")
            start.setFixedHeight(34)
            start.setCursor(Qt.CursorShape.PointingHandCursor)
            start.clicked.connect(lambda: self._start_deck_import_mode())
            placeholder_layout.addWidget(start, alignment=Qt.AlignmentFlag.AlignLeft)
            placeholder_layout.addStretch()
            self.deck_tabs.addTab(placeholder, "No Data")
            return

        def add_imported_tabs():
            for name, entry in imported:
                page = self._create_imported_deck_page(name, entry)
                idx = self.deck_tabs.addTab(page, self._icon_for_deck(name, self._imported_deck_icons(name, entry), size=18),
                                            self._deck_tab_label(name))
                self.deck_tabs.tabBar().setTabToolTip(idx, name)
                self.deck_tab_lookup[name] = idx

        if not deck_analyses:
            add_imported_tabs()
            self._deck_dashboards_dirty = False
            if current_name in self.deck_tab_lookup:
                self.deck_tabs.setCurrentIndex(self.deck_tab_lookup[current_name])
            return

        self._deck_preload_generation = getattr(self, "_deck_preload_generation", 0) + 1
        if not getattr(self, "_lazy_deck_tabs_connected", False):
            self.deck_tabs.currentChanged.connect(self._ensure_deck_page)
            self._lazy_deck_tabs_connected = True

        for analysis in self._sort_deck_analyses(deck_analyses):
            page = LazyDeckPage(analysis)
            icon = self._icon_for_deck(analysis.get("deck_name", ""), analysis.get("deck_icons", []), size=18)
            deck_name = analysis.get("deck_name", "")
            label = self._deck_tab_label(deck_name)
            idx = self.deck_tabs.addTab(page, icon, label)
            self.deck_tabs.tabBar().setTabToolTip(idx, deck_name)
            self.deck_tab_lookup[deck_name] = idx
        add_imported_tabs()

        self._update_deck_tab_flags()
        for deck_name, scroll_value in prior_scrolls.items():
            idx = self.deck_tab_lookup.get(deck_name)
            widget = self.deck_tabs.widget(idx) if idx is not None else None
            if isinstance(widget, LazyDeckPage):
                widget.pending_scroll = scroll_value  # applied when the page is built
        if current_name in self.deck_tab_lookup:
            self.deck_tabs.setCurrentIndex(self.deck_tab_lookup[current_name])

    def _after_deck_tabs_rebuilt(self):
        self._deck_dashboards_dirty = False
        # Build the visible deck now. The first time, the rest follow one by
        # one in the background; after that each page is rebuilt when it's
        # opened (rebuilding every page on every refresh was BUG-028).
        self._ensure_deck_page(self.deck_tabs.currentIndex())
        if not getattr(self, "_deck_pages_prebuilt", False):
            self._deck_pages_prebuilt = True
            generation = self._deck_preload_generation
            QTimer.singleShot(250, lambda g=generation: self._preload_next_deck_page(g))

    def _prebuild_deck_dashboards(self):
        if getattr(self, "_deck_dashboards_dirty", False):
            self._refresh_deck_dashboards()

    def _ensure_deck_page(self, index):
        """Build the real dashboard page behind a deck tab (once)."""
        if getattr(self, "_deck_tabs_rebuilding", False):
            return
        if not hasattr(self, "deck_tabs") or index is None or index < 0:
            return
        holder = self.deck_tabs.widget(index)
        if not isinstance(holder, LazyDeckPage) or holder.page is not None:
            return
        try:
            holder.page = self._create_deck_dashboard_page(holder.analysis)
        except Exception as exc:
            print(f"Deck page build failed for {holder.analysis.get('deck_name')}: {exc}")
            holder.page = QLabel("Could not build this deck's dashboard.")
        holder.layout().addWidget(holder.page)
        if holder.pending_scroll is not None and hasattr(holder.page, "verticalScrollBar"):
            value = holder.pending_scroll
            holder.pending_scroll = None
            QTimer.singleShot(0, lambda w=holder.page, v=value: self._restore_scroll_value(w, v))

    def _preload_next_deck_page(self, generation):
        """Build one not-yet-built deck page, then schedule the next.

        One page per tick keeps every step short, so the UI stays responsive
        while all decks become instant to open. A newer refresh (new
        generation) cancels this chain.
        """
        if generation != getattr(self, "_deck_preload_generation", None) or not hasattr(self, "deck_tabs"):
            return
        for index in range(self.deck_tabs.count()):
            holder = self.deck_tabs.widget(index)
            if isinstance(holder, LazyDeckPage) and holder.page is None:
                self._ensure_deck_page(index)
                QTimer.singleShot(120, lambda g=generation: self._preload_next_deck_page(g))
                return

    def _refresh_decks_meta(self, force=False):
        if not REQUESTS_AVAILABLE:
            return
        if hasattr(self, "_decks_meta_fetcher") and self._decks_meta_fetcher.isRunning():
            return

        self._decks_meta_fetcher = MetaFetcher("limitless_standard")
        # Same follow-up as a background refresh: keep trickling in what the
        # first build left (a fresh install gets only ~50 online events), and
        # retry after an error instead of waiting for the next launch.
        self._decks_meta_fetcher.data_ready.connect(self._on_meta_trickle_data)
        self._decks_meta_fetcher.error.connect(self._on_decks_meta_error)
        _start_thread(self._decks_meta_fetcher)

    # Background refresh: a few new events per run (meta_sources.TRICKLE_NEW),
    # sooner while there's a backlog, rarely once caught up.
    META_TRICKLE_FIRST_S = 120         # after launch, once the window has settled
    META_TRICKLE_BACKLOG_S = 10 * 60   # while events are still waiting
    META_TRICKLE_IDLE_S = 90 * 60      # caught up: look for new events now and then
    META_TRICKLE_RETRY_S = 20 * 60     # after an error / offline
    META_TRICKLE_BUSY_S = 5 * 60       # another meta build is running, or a tournament match is on

    def _schedule_meta_trickle(self, seconds):
        timer = getattr(self, "_meta_trickle_timer", None)
        if timer is not None:
            timer.start(int(max(30, seconds) * 1000))

    def _meta_build_running(self):
        return any(getattr(self, name, None) is not None and getattr(self, name).isRunning()
                   for name in ("_decks_meta_fetcher", "_meta_fetcher", "_weights_fetcher", "_meta_trickle"))

    def _in_tournament_match(self):
        try:
            return time.time() - os.path.getmtime(LIMITLESS_TOURNAMENT_FLAG_FILE) < 4 * 3600
        except OSError:
            return False

    def _run_meta_trickle(self):
        if self._meta_build_running() or self._in_tournament_match():
            self._schedule_meta_trickle(self.META_TRICKLE_BUSY_S)
            return
        fetcher = MetaFetcher("limitless_standard", trickle=True)
        fetcher.data_ready.connect(self._on_meta_trickle_data)
        fetcher.error.connect(lambda _s, msg: (print(f"Background meta refresh failed: {msg}"),
                                               self._schedule_meta_trickle(self.META_TRICKLE_RETRY_S)))
        self._meta_trickle = fetcher
        _start_thread(fetcher, QThread.Priority.LowestPriority)

    def _on_meta_trickle_data(self, source, data):
        self._on_decks_meta_data(source, data)
        backlog = int(data.get("pending") or 0)
        self._schedule_meta_trickle(self.META_TRICKLE_BACKLOG_S if backlog else self.META_TRICKLE_IDLE_S)

    def _on_decks_meta_data(self, source, data):
        self.limitless_standard_meta = data
        if getattr(self, "_trend_loaded", False):
            self._trend_fetch()
        self._deck_dashboards_dirty = True
        self._meta_tab_dirty = True
        if hasattr(self, "tab_widget") and self.tab_widget.currentIndex() == getattr(self, "meta_tab_index", -1):
            self._populate_meta_tab()
        if hasattr(self, "tab_widget") and self.tab_widget.currentIndex() == getattr(self, "decks_tab_index", -1):
            self._refresh_deck_dashboards()

    def _on_decks_meta_error(self, source, message):
        print(f"Deck meta refresh failed: {message}")
        self._schedule_meta_trickle(self.META_TRICKLE_RETRY_S)

    def open_deck_dashboard(self, deck_name):
        if not hasattr(self, "deck_tabs"):
            return
        if self._deck_dashboards_dirty:
            self._refresh_deck_dashboards()  # deck_tab_lookup must be current
        if deck_name not in self.deck_tab_lookup:
            return
        if hasattr(self, "decks_tab_index"):
            self.tab_widget.setCurrentIndex(self.decks_tab_index)
        self.deck_tabs.setCurrentIndex(self.deck_tab_lookup[deck_name])

    def create_replay_tab(self):
        outer = QWidget()
        outer.setObjectName("contentWidget")
        vlayout = QVBoxLayout(outer)
        vlayout.setContentsMargins(12, 12, 12, 12)
        vlayout.setSpacing(10)

        self.replay_header = QWidget()
        header_row = QHBoxLayout(self.replay_header)
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)

        title = QLabel("PTCGL REPLAY")
        title.setObjectName("sectionHeader")
        header_row.addWidget(title)

        header_row.addStretch()

        self.replay_status_label = QLabel("Click any battle row to load its log here.")
        self.replay_status_label.setStyleSheet("color: rgba(255,255,255,0.42); font-size: 10px;")
        header_row.addWidget(self.replay_status_label)

        open_browser_btn = QPushButton("Replay ↗")
        open_browser_btn.setObjectName("limitlessBtn")
        open_browser_btn.setFixedHeight(30)
        open_browser_btn.clicked.connect(self.open_replay_in_browser)
        header_row.addWidget(open_browser_btn)

        vlayout.addWidget(self.replay_header)

        self.replay_view = None
        self.replay_profile = None
        self.replay_page = None
        if WEBENGINE_AVAILABLE:
            # Built (and loaded) on first view of the tab or first replay
            # request: _ensure_replay_view (BUG-028).
            self._replay_host = vlayout
        else:
            fallback = QLabel("Qt WebEngine is not available. Replay loading will fall back to your browser.")
            fallback.setStyleSheet("color: rgba(255,255,255,0.5); font-size: 11px; font-style: italic;")
            fallback.setWordWrap(True)
            vlayout.addWidget(fallback)
            vlayout.addStretch()

        return outer

    def _ensure_replay_view(self):
        if not WEBENGINE_AVAILABLE or self.replay_view is not None:
            return self.replay_view
        self.replay_view = QWebEngineView()
        self.replay_view.setMinimumHeight(420)
        self._rebuild_replay_page()
        self._replay_host.addWidget(self.replay_view, stretch=1)

        # The wide timeline under the site (replay_timeline.py), hidden until
        # a replay is loaded.
        from replay_timeline import ReplayTimeline
        self.replay_timeline = ReplayTimeline()
        self.replay_timeline.seek.connect(self._replay_seek)
        self.replay_timeline.hide()
        self.replay_focus_btn = self.replay_timeline.add_button("", "", self._toggle_replay_board_focus)
        self._sync_replay_focus_button()
        self.replay_timeline.add_button("Open in browser ↗", "Open this replay on ptcglreplay.com, at this action",
                                        self.open_replay_in_browser)
        self._replay_host.addWidget(self.replay_timeline)
        self._replay_actions_max = -1
        self._replay_poll_busy = False
        self.replay_poll_timer = QTimer(self)
        self.replay_poll_timer.setInterval(200)
        self.replay_poll_timer.timeout.connect(self._poll_replay_state)
        self.replay_poll_timer.start()

        # Fit the site to the view (it lays out for about 1280 x 840 CSS px
        # and otherwise scrolls in a small window or floats small in a big one).
        self._replay_zoom_timer = QTimer(self)
        self._replay_zoom_timer.setSingleShot(True)
        self._replay_zoom_timer.setInterval(150)
        self._replay_zoom_timer.timeout.connect(lambda: self._fit_replay_zoom(0))
        self._replay_resize_filter = _ResizeWatcher(self._replay_zoom_timer.start, self.replay_view)
        self.replay_view.installEventFilter(self._replay_resize_filter)
        return self.replay_view

    # ── fit to the window ──
    # The site lays out for about 1280 x 760 CSS px: its three columns are
    # as tall as the window, and below 1024 px wide it stacks them in one
    # column. Zoom so it sees roughly that size whatever the window, and
    # never narrow enough to stack.
    REPLAY_DESIGN = (1280, 760)
    REPLAY_MAX_W = 1600         # the site's own max width: wider is empty sides
    REPLAY_MIN_H = 640          # the board needs about this much CSS height
    REPLAY_STACK_W = 1100
    REPLAY_ZOOM_RANGE = (0.6, 2.0)
    _replay_page_js = None

    @classmethod
    def _replay_script(cls):
        """replay_page.js: the full-board layout, no stray page scrollbar,
        image retries (injected into the site; see the file)."""
        if cls._replay_page_js is None:
            try:
                with open(os.path.join(BASE_DIR, "replay_page.js"), "r", encoding="utf-8") as handle:
                    cls._replay_page_js = handle.read()
            except OSError:
                cls._replay_page_js = ""
        return cls._replay_page_js

    def _replay_board_focus(self):
        return bool(load_app_settings().get("replay_board_focus", True))

    def _fit_replay_zoom(self, _rounds=0):
        view = getattr(self, "replay_view", None)
        page = getattr(self, "replay_page", None)
        if view is None or page is None or view.width() < 50 or view.height() < 50:
            return
        # The custom layout gave up on this game (the site changed under
        # it): show the site as the site draws it.
        broken = getattr(self, "_replay_layout_broken", False)
        focus = self._replay_board_focus() and not broken
        if focus:
            zoom = 1.0   # the page script sizes the board itself
        else:
            lo, hi = self.REPLAY_ZOOM_RANGE
            design_w, design_h = self.REPLAY_DESIGN
            fit = min(view.width() / design_w, view.height() / design_h)
            fill = view.width() / self.REPLAY_MAX_W
            cap = min(view.width() / self.REPLAY_STACK_W, view.height() / self.REPLAY_MIN_H)
            zoom = max(lo, min(hi, min(max(fit, fill), cap)))
        if abs(page.zoomFactor() - zoom) > 0.005:
            page.setZoomFactor(zoom)
        try:
            if "ptcglreplay.com" in page.url().toString() and self._replay_script():
                page.runJavaScript(self._replay_script())
                if not broken:
                    page.runJavaScript(f"window.__tlm && window.__tlm.setFocus({'true' if focus else 'false'})")
        except Exception:
            pass

    def _toggle_replay_board_focus(self):
        self._save_app_setting("replay_board_focus", not self._replay_board_focus())
        self._sync_replay_focus_button()
        self._fit_replay_zoom()

    def _sync_replay_focus_button(self):
        btn = getattr(self, "replay_focus_btn", None)
        if btn is not None:
            btn.setEnabled(not getattr(self, "_replay_layout_broken", False))
            focus = self._replay_board_focus()
            btn.setText("Side panels" if focus else "Full board")
            btn.setToolTip("Show the site's controls, card detail and action log beside the board" if focus
                           else "Hide the side panels and draw the board as big as it fits, with bigger cards")

    # ── the timeline ──
    REPLAY_STATE_JS = """(() => {
        const r = document.querySelector('input[type="range"]');
        if (!r) return JSON.stringify({ok: false});
        const out = {ok: true, value: Number(r.value), max: Number(r.max),
                     broken: !!(window.__tlm && window.__tlm.broken)};
        if (%s) {
            // Text by its leaf elements, not innerText: the log is hidden in
            // the full-board layout, and hidden text has no line breaks.
            out.actions = Array.from(document.querySelectorAll('button.border-l-4')).map(b => {
                const parts = Array.from(b.querySelectorAll('*')).filter(e => !e.children.length)
                    .map(e => (e.textContent || '').replace(/\\s+/g, ' ').trim()).filter(Boolean);
                if (!parts.length || !/^\\d+$/.test(parts[0])) return null;
                return [Number(parts[0]), parts.slice(1).join(' ')];
            }).filter(Boolean);
        }
        return JSON.stringify(out);
    })()"""

    def _poll_replay_state(self):
        view = getattr(self, "replay_view", None)
        page = getattr(self, "replay_page", None)
        if view is None or page is None or not view.isVisible() or self._replay_poll_busy:
            return
        want_actions = "true" if not self.replay_timeline.has_actions() or self._replay_actions_max < 0 else "false"
        self._replay_poll_busy = True
        try:
            page.runJavaScript(self.REPLAY_STATE_JS % want_actions, self._on_replay_state)
        except Exception:
            self._replay_poll_busy = False

    def _on_replay_state(self, result):
        self._replay_poll_busy = False
        try:
            d = json.loads(result) if isinstance(result, str) else {}
        except Exception:
            d = {}
        timeline = self.replay_timeline
        if not d.get("ok"):
            # The upload page (or "New"): no replay to scrub.
            if timeline.isVisible():
                timeline.hide()
                self.replay_header.show()
                self._replay_zoom_timer.start()
            self._replay_actions_max = -1
            timeline.set_actions([])
            if getattr(self, "_replay_layout_broken", False):
                self._replay_layout_broken = False   # the next game gets the custom layout again
                self._sync_replay_focus_button()
            return
        if d.get("broken") and not getattr(self, "_replay_layout_broken", False):
            print("[Replay] custom board layout didn't fit the site; showing the site's own layout")
            self._replay_layout_broken = True
            self._sync_replay_focus_button()
            self._replay_zoom_timer.start()
        if d.get("max") != self._replay_actions_max:
            self._replay_actions_max = -1   # a new game: read its actions again
        if "actions" in d:
            try:
                from app_settings import load_username
                me = load_username() or ""
            except Exception:
                me = ""
            timeline.set_actions([(n, t) for n, t in d["actions"]], me)
            self._replay_actions_max = d.get("max", -1)
        timeline.set_position(d.get("value", 0), d.get("max", 0))
        if not timeline.isVisible():
            timeline.show()
            self.replay_header.hide()   # more room for the board
            self._replay_zoom_timer.start()

    def _replay_seek(self, n):
        page = getattr(self, "replay_page", None)
        if page is None:
            return
        js = """(() => { const r = document.querySelector('input[type="range"]'); if (!r) return -1;
            const v = String(Math.max(Number(r.min) || 0, Math.min(Number(r.max), %d)));
            Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(r, v);
            r.dispatchEvent(new Event('input', {bubbles: true}));
            r.dispatchEvent(new Event('change', {bubbles: true}));
            return Number(r.value); })()""" % int(n)
        # Move the playhead now; the next poll confirms where the site is.
        self.replay_timeline.set_position(int(n), self.replay_timeline.track.max)
        try:
            page.runJavaScript(js)
        except Exception:
            pass

    def _create_replay_profile(self):
        profile = QWebEngineProfile(self)
        adblock.install(profile)
        try:
            profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.MemoryHttpCache)
        except Exception:
            pass
        try:
            profile.setPersistentCookiesPolicy(
                QWebEngineProfile.PersistentCookiesPolicy.NoPersistentCookies
            )
        except Exception:
            pass
        try:
            profile.setHttpUserAgent("TCGLiveMonitor/2.3 Replay")
        except Exception:
            pass
        return profile

    def _rebuild_replay_page(self):
        if not WEBENGINE_AVAILABLE or getattr(self, "replay_view", None) is None:
            return

        old_page = getattr(self, "replay_page", None)
        old_profile = getattr(self, "replay_profile", None)

        try:
            self.replay_view.stop()
        except Exception:
            pass

        if old_page is not None:
            try:
                old_page.loadFinished.disconnect(self._on_replay_page_load_finished)
            except Exception:
                pass
            try:
                old_page.upload_requested.disconnect(self._on_replay_upload_requested)
            except Exception:
                pass

        self.replay_profile = self._create_replay_profile()
        self.replay_page = ReplayWebPage(self.replay_profile, self.replay_view)
        try:
            self.replay_page.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
            self.replay_page.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        except Exception:
            pass
        self.replay_page.loadFinished.connect(self._on_replay_page_load_finished)
        self.replay_page.upload_requested.connect(self._on_replay_upload_requested)
        self.replay_view.setPage(self.replay_page)

        if old_page is not None:
            try:
                old_page.deleteLater()
            except Exception:
                pass
        if old_profile is not None:
            try:
                old_profile.deleteLater()
            except Exception:
                pass

    def _on_replay_upload_requested(self, chosen_path):
        if chosen_path:
            self.replay_status_label.setText(f"Supplying {os.path.basename(chosen_path)} to replay…")
        else:
            self.replay_status_label.setText("Replay requested a file chooser, but no queued battle log was available.")

    def _on_replay_page_load_finished(self, ok):
        if self.sender() is not self.replay_page:
            return
        if ok and getattr(self, "_replay_zoom_timer", None) is not None:
            self._replay_zoom_timer.start()
        if not ok or not self.replay_pending_log_path or not self.replay_page:
            return
        current_url = self.replay_page.url().toString()
        if "ptcglreplay.com" not in current_url:
            return
        self.replay_page.queue_upload(self.replay_pending_log_path)
        self._inject_replay_log_via_dom(self.replay_pending_log_path, self._replay_request_token)

    def _inject_replay_log_via_dom(self, log_file_path, request_token=None):
        if not self.replay_page or not log_file_path:
            return
        if request_token is not None and request_token != self._replay_request_token:
            return
        try:
            with open(log_file_path, "r", encoding="utf-8", errors="replace") as handle:
                log_text = handle.read()
        except Exception as e:
            self.replay_status_label.setText(f"Could not read battle log: {e}")
            return

        payload_json = json.dumps(
            {
                "fileName": os.path.basename(log_file_path),
                "fileContent": log_text,
            },
            ensure_ascii=False,
        )
        self.replay_status_label.setText(f"Injecting {os.path.basename(log_file_path)} into replay…")
        js = f"""
            (() => {{
                const payload = {payload_json};
                const input = document.querySelector('input[type="file"][accept=".txt"]');
                if (!input) {{
                    return JSON.stringify({{ status: "missing-input" }});
                }}
                const zone = input.parentElement?.closest('[class*="cursor-pointer"]') || input.parentElement;
                try {{
                    const file = new File([payload.fileContent], payload.fileName, {{ type: "text/plain" }});
                    const dt = new DataTransfer();
                    dt.items.add(file);
                    let assigned = false;
                    try {{
                        input.files = dt.files;
                        assigned = !!(input.files && input.files.length);
                    }} catch (assignError) {{}}
                    input.dispatchEvent(new Event('change', {{ bubbles: true }}));
                    if (zone) {{
                        try {{
                            zone.dispatchEvent(new DragEvent('drop', {{
                                bubbles: true,
                                cancelable: true,
                                dataTransfer: dt
                            }}));
                        }} catch (dropError) {{}}
                    }}
                    return JSON.stringify({{
                        status: "injected",
                        assigned,
                        fileCount: input.files ? input.files.length : -1,
                        fileSize: file.size
                    }});
                }} catch (error) {{
                    return JSON.stringify({{
                        status: "error",
                        message: String(error)
                    }});
                }}
            }})();
        """
        self.replay_page.runJavaScript(
            js,
            lambda result, token=request_token: self._handle_replay_dom_injection_result(result, token),
        )

    def _handle_replay_dom_injection_result(self, result, request_token=None):
        if request_token is not None and request_token != self._replay_request_token:
            return
        payload = None
        if isinstance(result, str):
            try:
                payload = json.loads(result)
            except Exception:
                payload = {"status": "raw", "value": result}
        elif isinstance(result, dict):
            payload = result
        else:
            payload = {"status": "invalid", "value": str(result)}

        status = payload.get("status")
        if status == "missing-input":
            self.replay_status_label.setText("Replay page loaded, but its upload input was not found.")
            return
        if status == "error":
            self.replay_status_label.setText(f"Replay import injection failed: {payload.get('message', 'unknown error')}")
            return
        if status != "injected":
            self.replay_status_label.setText(f"Replay import did not complete ({payload.get('value', status)}).")
            return

        file_name = os.path.basename(self.replay_pending_log_path) if self.replay_pending_log_path else "battle log"
        assigned = bool(payload.get("assigned"))
        self.replay_status_label.setText(
            f"Injected {file_name} into replay{' (input populated)' if assigned else ''}."
        )
        QTimer.singleShot(1200, lambda token=request_token: self._verify_replay_loaded(token))

    def _verify_replay_loaded(self, request_token=None):
        if request_token is not None and request_token != self._replay_request_token:
            return
        if not self.replay_page:
            return
        js = """
            (() => JSON.stringify({
                hasActionLog: document.body.innerText.includes("ACTION LOG"),
                hasUploadPrompt: document.body.innerText.includes("drag and drop your battle log")
            }))();
        """
        self.replay_page.runJavaScript(
            js,
            lambda result, token=request_token: self._handle_replay_loaded_check(result, token),
        )

    def _handle_replay_loaded_check(self, result, request_token=None):
        if request_token is not None and request_token != self._replay_request_token:
            return
        payload = {}
        if isinstance(result, str):
            try:
                payload = json.loads(result)
            except Exception:
                payload = {}
        elif isinstance(result, dict):
            payload = result
        if payload.get("hasActionLog"):
            file_name = os.path.basename(self.replay_pending_log_path) if self.replay_pending_log_path else "battle log"
            self.replay_status_label.setText(f"Replay loaded successfully for {file_name}.")
        elif payload.get("hasUploadPrompt"):
            self.replay_status_label.setText("Replay import was attempted, but the site still shows the upload prompt.")

    def open_replay_in_browser(self):
        current_log_path = self.replay_pending_log_path
        if not current_log_path or not os.path.exists(current_log_path):
            webbrowser.open(PTCGL_REPLAY_URL)
            return

        if self.replay_page:
            js = """
                (() => JSON.stringify((() => {
                    const text = document.body.innerText || "";
                    const match = text.match(/ACTION\\s+(\\d+)/);
                    return {
                        actionIndex: match ? Number(match[1]) : 0,
                        hasActionLog: text.includes("ACTION LOG")
                    };
                })()))();
            """
            self.replay_page.runJavaScript(
                js,
                lambda result, path=current_log_path: self._open_replay_in_browser_with_state(path, result),
            )
            return

        self._open_replay_in_browser_with_state(current_log_path, None)

    def _open_replay_in_browser_with_state(self, log_file_path, state_result):
        action_index = 0
        if isinstance(state_result, str):
            try:
                payload = json.loads(state_result)
            except Exception:
                payload = {}
        elif isinstance(state_result, dict):
            payload = state_result
        else:
            payload = {}

        try:
            action_index = max(0, int(payload.get("actionIndex", 0) or 0))
        except Exception:
            action_index = 0

        self.replay_status_label.setText(
            f"Opening browser replay from {os.path.basename(log_file_path)} at action {action_index}."
        )

        def worker():
            try:
                self._launch_ptcgl_replay_browser(log_file_path, headless=False, action_index=action_index)
            except Exception as e:
                print(f"Error opening browser replay with preserved state: {e}")
                self._open_replay_manually(log_file_path)

        threading.Thread(target=worker, daemon=True).start()
    
    def _create_weights_card(self):
        """Settings → Data Weights: data weights for the meta sheet and your games."""
        from PySide6.QtWidgets import QDoubleSpinBox
        card = self.create_card("Data Weights")
        body = QVBoxLayout()
        body.setContentsMargins(12, 8, 12, 12)
        body.setSpacing(10)
        columns = QHBoxLayout()
        columns.setSpacing(24)
        self._weight_spins = {}
        current = load_weights()
        for group, title in (("meta", "TOURNAMENT DATA"), ("ladder", "YOUR GAMES"),
                             ("strength", "DECK SCORE · LADDER VS TOURNAMENT")):
            col = QGridLayout()
            col.setHorizontalSpacing(10)
            col.setVerticalSpacing(6)
            header = QLabel(title)
            header.setObjectName("metaStatTitle")
            col.addWidget(header, 0, 0, 1, 3)
            for row, (key, (label_text, tip)) in enumerate(WEIGHT_LABELS[group].items(), start=1):
                label = QLabel(label_text)
                label.setStyleSheet("color: rgba(235,242,250,0.85); font-size: 11px;")
                spin = QDoubleSpinBox()
                is_gap = key in ("ladder_gap", "rank_margin")
                spin.setRange(1.0 if key == "rank_margin" else 0.0, 30.0 if key == "rank_margin" else 15.0 if is_gap else 5.0)
                spin.setSingleStep(0.5 if is_gap else 0.05)
                spin.setDecimals(1 if is_gap else 2)
                spin.setSuffix(" pts" if is_gap else "×")
                spin.setFixedWidth(104 if is_gap else 84)  # room for "15.0 pts"
                spin.setValue(float(current[group][key]))
                default = DEFAULT_WEIGHTS[group][key]
                label.setToolTip(tip or "")
                spin.setToolTip(tip or "")
                spin.setStyleSheet(SPIN_STYLE)
                reset = QToolButton()
                reset.setObjectName("weightReset")
                reset.setText("↺")
                reset.setFixedSize(18, 18)
                reset.setCursor(Qt.CursorShape.PointingHandCursor)
                reset.setToolTip(f"Reset to {default:g}{' pts' if is_gap else '×'}")
                reset.setStyleSheet("QToolButton#weightReset { color: rgba(214,225,240,0.55); background: transparent; "
                                    "border: none; font-size: 12px; } "
                                    "QToolButton#weightReset:hover { color: #4A9FD8; }")
                reset.clicked.connect(lambda _c=False, s=spin, d=default: s.setValue(d))
                keep = reset.sizePolicy()
                keep.setRetainSizeWhenHidden(True)  # rows don't shift when it appears
                reset.setSizePolicy(keep)
                spin.valueChanged.connect(lambda v, b=reset, d=default: b.setVisible(abs(v - d) > 1e-9))
                reset.setVisible(abs(spin.value() - default) > 1e-9)
                col.addWidget(label, row, 0)
                col.addWidget(spin, row, 1)
                col.addWidget(reset, row, 2)
                self._weight_spins[(group, key)] = spin
            col.setRowStretch(len(WEIGHT_LABELS[group]) + 1, 1)
            columns.addLayout(col)
        columns.addStretch()
        body.addLayout(columns)

        tie_row = QHBoxLayout()
        tie_label = QLabel("Ties count as")
        tie_label.setStyleSheet("color: rgba(235,242,250,0.85); font-size: 11px;")
        tie_row.addWidget(tie_label)
        self.prefs_tie_combo = QComboBox()
        self.prefs_tie_combo.setObjectName("metaCombo")
        for key, (name, formula) in TIE_MODES.items():
            self.prefs_tie_combo.addItem(f"{name}   {formula}", key)
        self.prefs_tie_combo.setCurrentIndex(list(TIE_MODES).index(tie_mode()))
        self.prefs_tie_combo.setToolTip("Applies at once to the meta, matchups and your decks")
        # Same setting as the Meta tab's selector: keep the two in step.
        self.prefs_tie_combo.currentIndexChanged.connect(
            lambda idx: hasattr(self, "meta_tie_combo") and self.meta_tie_combo.setCurrentIndex(idx))
        tie_row.addWidget(self.prefs_tie_combo)
        tie_row.addStretch()
        body.addLayout(tie_row)

        curve = EloWeightCurve()
        curve.setToolTip(infotip.tip(
            "Ladder games gain weight above 1400 Elo, full at 1800",
            f"{formulas.F}weight = Master + (Limitless − Master) × (2^((Elo − 1400) / 200) − 1) / 3{formulas.END}<br>"
            f"{formulas.DIM}Expansion multipliers apply to both columns; data older than two expansions is ignored. "
            f"Weights change how much a game counts, never how many games there are.{formulas.END}"))
        body.addWidget(curve)

        buttons = QHBoxLayout()
        reset_btn = QPushButton("Reset to defaults")
        reset_btn.setObjectName("settingsBtn")
        reset_btn.setFixedHeight(32)
        reset_btn.clicked.connect(self._reset_weight_spins)
        apply_btn = QPushButton("Apply")
        apply_btn.setObjectName("settingsBtn")
        apply_btn.setFixedHeight(32)
        apply_btn.clicked.connect(self._apply_weights)
        self._weights_status = QLabel("")
        self._weights_status.setObjectName("settingsDesc")
        buttons.addWidget(reset_btn)
        buttons.addWidget(apply_btn)
        buttons.addWidget(self._weights_status, 1)
        body.addLayout(buttons)
        card.layout().addLayout(body)
        return card

    def _reset_weight_spins(self):
        for (group, key), spin in self._weight_spins.items():
            spin.setValue(DEFAULT_WEIGHTS[group][key])
        self._weights_status.setText("Defaults restored - press Apply to use them.")

    def _apply_weights(self):
        weights = {group: {} for group in DEFAULT_WEIGHTS}
        for (group, key), spin in self._weight_spins.items():
            weights[group][key] = spin.value()
        try:
            save_weights(weights)
        except Exception as exc:
            self._weights_status.setText(f"Could not save: {exc}")
            return
        self._weights_status.setText("Saved. Recalculating…")
        # Your games: recompute every deck analysis now.
        QTimer.singleShot(0, self.load_stats)
        # Meta sheet: rebuild from cached events (a few seconds, no re-download).
        if REQUESTS_AVAILABLE:
            fetcher = MetaFetcher("limitless_standard", force=True)
            fetcher.data_ready.connect(self._on_decks_meta_data)
            fetcher.data_ready.connect(lambda *_: self._weights_status.setText("Applied to your stats and the meta sheet."))
            fetcher.error.connect(lambda _s, msg: self._weights_status.setText(f"Meta rebuild failed: {msg}"))
            self._weights_fetcher = fetcher
            _start_thread(fetcher)
        else:
            self._weights_status.setText("Applied to your stats.")

    def create_settings_tab(self):
        """Settings: the cards in six sections, most-used first, with a
        section list on the left that jumps to (and follows) the page."""
        scroll = self._create_standard_scroll_area()
        self.settings_scroll = scroll

        content = QWidget()
        content.setObjectName("contentWidget")
        layout = QVBoxLayout(content)
        layout.setSpacing(12)
        layout.setContentsMargins(12, 12, 12, 12)

        weights_card = self._create_weights_card()
        appearance_card = self._create_appearance_prefs_card()
        overlay_card = self._create_overlay_prefs_card()
        sound_card = self._create_sound_prefs_card()
        import_card = self._create_import_card()
        transfer_card = self._create_data_transfer_card()

        export_card, capture_layout = self._settings_card("Auto-export")
        self.export_card = export_card  # the tutorial points at it
        ocr_card, ocr_layout = self._settings_card("OCR Bounding Box Debug")

        # Tools (troubleshooting)
        debug_card = self.create_card("Tools")
        debug_layout = QVBoxLayout()
        debug_layout.setSpacing(8)
        debug_layout.setContentsMargins(12, 8, 12, 12)
        
        # Hide/Show Console button
        self.console_btn = QPushButton("Hide Console Window")
        self.console_btn.setObjectName("settingsBtn")
        self.console_btn.setFixedHeight(40)
        self.console_btn.clicked.connect(self.toggle_console)

        refresh_console_btn = QPushButton("Re-scan Monitor Console")
        refresh_console_btn.setObjectName("settingsBtn")
        refresh_console_btn.setFixedHeight(36)
        refresh_console_btn.clicked.connect(self.check_console_availability)
        
        # OCR Test Window button
        ocr_test_btn = QPushButton("Open OCR Test Window")
        ocr_test_btn.setObjectName("settingsBtn")
        ocr_test_btn.setFixedHeight(40)
        ocr_test_btn.clicked.connect(self.launch_ocr_test)
        
        # Run AI Parse button
        ai_parse_btn = QPushButton("Run AI Battle Log Parser")
        ai_parse_btn.setObjectName("settingsBtn")
        ai_parse_btn.setFixedHeight(40)
        ai_parse_btn.clicked.connect(self.launch_ai_parser)

        open_logs_btn = QPushButton("Open Logs Folder")
        open_logs_btn.setObjectName("settingsBtn")
        open_logs_btn.setFixedHeight(36)
        open_logs_btn.clicked.connect(self.open_logs_folder)

        tools = QGridLayout()
        tools.setSpacing(8)
        for i, btn in enumerate((ocr_test_btn, open_logs_btn, ai_parse_btn,
                                 self.console_btn, refresh_console_btn)):
            btn.setFixedHeight(34)
            tools.addWidget(btn, i // 3, i % 3)
        debug_layout.addLayout(tools)

        # Tester mode: a ⚑ on the HUD that reports a bug the moment it happens.
        tester_row = QHBoxLayout()
        tester_row.setSpacing(10)
        self.tester_mode_checkbox = QCheckBox("Tester mode: a ⚑ Report a bug button on the HUD")
        self.tester_mode_checkbox.setObjectName("settingsCheck")
        self.tester_mode_checkbox.setToolTip(infotip.tip(
            "Report a bug the moment it happens",
            "Click the ⚑ next to the HUD's arrow: the app sends its logs, your last battle logs and a "
            "picture of the game to the developer, with a note if you want, and checks the logs "
            "for known problems. Shows within a few seconds."))
        self.tester_mode_checkbox.setChecked(bool(self.app_settings.get("tester_mode", False)))
        self.tester_mode_checkbox.toggled.connect(
            lambda checked: self._save_app_setting("tester_mode", bool(checked)))
        tester_row.addWidget(self.tester_mode_checkbox, 1)
        report_btn = QPushButton("Report a bug")
        report_btn.setObjectName("settingsBtn")
        report_btn.setFixedHeight(34)
        report_btn.setToolTip("Send the logs and a picture of the game to the developer")
        report_btn.clicked.connect(self._report_bug)
        tester_row.addWidget(report_btn)
        debug_layout.addLayout(tester_row)

        self.debug_status_label = QLabel("")
        self.debug_status_label.setObjectName("settingsDesc")
        self.debug_status_label.setWordWrap(True)
        debug_layout.addWidget(self.debug_status_label)

        # Check console availability on startup
        self.check_console_availability()
        
        debug_card.layout().addLayout(debug_layout)

        # Meta data: optional Limitless API key (raises the 50 requests / 5 min limit)
        meta_card = self.create_card("Meta Data")
        meta_layout = QVBoxLayout()
        meta_layout.setSpacing(8)
        meta_layout.setContentsMargins(12, 8, 12, 12)
        self.limitless_key_input = QLineEdit()
        self.limitless_key_input.setObjectName("metaSearch")
        self.limitless_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.limitless_key_input.setPlaceholderText("Limitless API key (optional)")
        self.limitless_key_input.setText(self.app_settings.get("limitless_api_key") or "")
        self.limitless_key_input.editingFinished.connect(self._save_limitless_key)
        meta_layout.addWidget(self.limitless_key_input)
        self.limitless_key_input.setToolTip(infotip.tip(
            "Optional · raises the Limitless download limit",
            "Without a key the Limitless API allows 50 requests per 5 minutes. Events are cached for good, "
            "so the full window fills in over a few refreshes (biggest events first)."))
        meta_desc = QLabel(
            "Optional · raises the Limitless download limit. "
            "<a href='https://play.limitlesstcg.com/account/settings/api' style='color:#6BB6E8'>Get a key ↗</a>")
        meta_desc.setObjectName("settingsDesc")
        meta_desc.setWordWrap(True)
        meta_desc.setTextFormat(Qt.TextFormat.RichText)
        meta_desc.setOpenExternalLinks(True)
        meta_layout.addWidget(meta_desc)
        meta_card.layout().addLayout(meta_layout)

        # AI / Local Parsing Section
        parser_card = self.create_card("Deck Detection (AI)")
        parser_layout = QVBoxLayout()
        parser_layout.setSpacing(8)
        parser_layout.setContentsMargins(12, 8, 12, 12)

        self.ai_provider_combo = QComboBox()
        self.ai_provider_combo.setObjectName("metaCombo")
        self.ai_provider_combo.setFixedHeight(30)
        for key in ai_provider.PROVIDERS:
            if key == "hosted" and not ai_provider.hosted_available():
                continue
            self.ai_provider_combo.addItem(ai_provider.LABELS[key], key)
        parser_layout.addWidget(self.ai_provider_combo)

        # Own OpenAI key (Automatic / My OpenAI key)
        self.ai_openai_box = QWidget()
        openai_layout = QVBoxLayout(self.ai_openai_box)
        openai_layout.setContentsMargins(0, 0, 0, 0)
        openai_layout.setSpacing(8)
        self.api_key_input = QLineEdit()
        self.api_key_input.setObjectName("metaSearch")
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_input.setPlaceholderText("OpenAI API key")
        self.api_key_input.setText(load_api_key() or "")
        openai_layout.addWidget(self.api_key_input)

        self.show_api_key_toggle = QCheckBox("Show API key")
        self.show_api_key_toggle.setObjectName("settingsCheck")
        self.show_api_key_toggle.toggled.connect(
            lambda checked: self.api_key_input.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        openai_layout.addWidget(self.show_api_key_toggle)
        parser_layout.addWidget(self.ai_openai_box)

        # Local model or another OpenAI-compatible provider
        self.ai_compat_box = QWidget()
        compat_layout = QVBoxLayout(self.ai_compat_box)
        compat_layout.setContentsMargins(0, 0, 0, 0)
        compat_layout.setSpacing(8)
        self.ai_preset_combo = QComboBox()
        self.ai_preset_combo.setObjectName("metaCombo")
        self.ai_preset_combo.setFixedHeight(30)
        self.ai_preset_combo.addItem("Fill in a preset...", "")
        for name, url in self.AI_PRESETS:
            self.ai_preset_combo.addItem(name, url)
        self.ai_preset_combo.activated.connect(self._apply_ai_preset)
        compat_layout.addWidget(self.ai_preset_combo)
        self.ai_base_url_input = QLineEdit()
        self.ai_base_url_input.setObjectName("metaSearch")
        self.ai_base_url_input.setPlaceholderText("Base URL, e.g. http://localhost:11434/v1")
        self.ai_base_url_input.setText(self.app_settings.get("ai_base_url") or "")
        compat_layout.addWidget(self.ai_base_url_input)
        self.ai_model_input = QLineEdit()
        self.ai_model_input.setObjectName("metaSearch")
        self.ai_model_input.setPlaceholderText("Model name, e.g. llama3.1")
        self.ai_model_input.setText(self.app_settings.get("ai_model") or "")
        compat_layout.addWidget(self.ai_model_input)
        self.ai_compat_key_input = QLineEdit()
        self.ai_compat_key_input.setObjectName("metaSearch")
        self.ai_compat_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.ai_compat_key_input.setPlaceholderText("API key (optional for local models)")
        try:
            self.ai_compat_key_input.setText(ai_provider.load_compat_key() or "")
        except Exception:
            pass
        compat_layout.addWidget(self.ai_compat_key_input)
        self.ai_compat_show_toggle = QCheckBox("Show API key")
        self.ai_compat_show_toggle.setObjectName("settingsCheck")
        self.ai_compat_show_toggle.toggled.connect(
            lambda checked: self.ai_compat_key_input.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        compat_layout.addWidget(self.ai_compat_show_toggle)
        parser_layout.addWidget(self.ai_compat_box)

        self.local_only_checkbox = QCheckBox("Enable local-only parsing fallback")
        self.local_only_checkbox.setObjectName("settingsCheck")
        parser_layout.addWidget(self.local_only_checkbox)

        saved_provider = "none" if self.app_settings.get("local_only_mode", False) else (
            self.app_settings.get("ai_provider") or "auto")
        index = self.ai_provider_combo.findData(saved_provider)
        self.ai_provider_combo.setCurrentIndex(index if index >= 0 else max(0, self.ai_provider_combo.findData("auto")))
        self.local_only_checkbox.setChecked(self.ai_provider_combo.currentData() == "none")
        self.ai_provider_combo.currentIndexChanged.connect(self._on_ai_provider_changed)
        self.local_only_checkbox.toggled.connect(self._on_local_only_toggled)
        self._update_ai_provider_fields()

        # SEC-09: say plainly what leaves the machine, and offer to strip names.
        self.privacy_notice_label = QLabel("Battle logs go to the chosen AI to name the decks.")
        self.privacy_notice_label.setToolTip(
            "Unless detection is off. Replay uploads the log to ptcglreplay.com. "
            "Limitless match chat is saved locally with each battle.")
        self.privacy_notice_label.setObjectName("settingsDesc")
        self.privacy_notice_label.setWordWrap(True)
        parser_layout.addWidget(self.privacy_notice_label)

        self.ai_anonymize_checkbox = QCheckBox("Hide both usernames from the AI (sent as Player / Opponent)")
        self.ai_anonymize_checkbox.setObjectName("settingsCheck")
        self.ai_anonymize_checkbox.setToolTip(infotip.tip(
            "Sends Player / Opponent instead of real names",
            "Replaces both names in the log before it is sent to the AI. "
            "Local parsing and the saved log keep the real names."))
        self.ai_anonymize_checkbox.setChecked(bool(self.app_settings.get("ai_anonymize_names", True)))
        self.ai_anonymize_checkbox.toggled.connect(
            lambda checked: self._save_app_setting("ai_anonymize_names", bool(checked)))
        parser_layout.addWidget(self.ai_anonymize_checkbox)

        self.auto_export_checkbox = QCheckBox("Auto-export the battle log at the end of each battle")
        self.auto_export_checkbox.setObjectName("settingsCheck")
        self.auto_export_checkbox.setToolTip(infotip.tip(
            "Exports the log for you when a battle ends",
            "Clicks BATTLE LOG and export, only while the game window is focused. "
            "Takes effect within a few seconds."))
        self.auto_export_checkbox.setChecked(bool(self.app_settings.get("auto_export_battle_log", True)))
        self.auto_export_checkbox.toggled.connect(self._save_auto_export_setting)
        capture_layout.addWidget(self.auto_export_checkbox)

        self.ocr_debug_checkbox = QCheckBox("Show the boxes the app reads, over the game")
        self.ocr_debug_checkbox.setObjectName("settingsCheck")
        self.ocr_debug_checkbox.setToolTip(infotip.tip(
            "Shows the areas the app reads on the game screen",
            "Semi-transparent boxes over the game, live: green found what it looks for, "
            "red found nothing, blue is text OCR read (shown on the box). "
            "Also saves the end of each battle as pictures in Logs/end_screens (the last 5)."))
        self.ocr_debug_checkbox.setChecked(bool(self.app_settings.get("debug_mode", False)))
        ocr_layout.addWidget(self.ocr_debug_checkbox)

        self.ocr_edit_checkbox = QCheckBox("Edit boxes: drag the OCR boxes over the game")
        self.ocr_edit_checkbox.setObjectName("settingsCheck")
        self.ocr_edit_checkbox.setToolTip(infotip.tip(
            "Move or resize where rank, deck name and menu text are read",
            "Drag a corner to resize, the middle to move. Saved when you let go; "
            "the original boxes are kept in screen_regions.before_debug.json."))
        self.ocr_edit_checkbox.setChecked(bool(self.app_settings.get("ocr_box_edit", False)))
        self.ocr_edit_checkbox.setEnabled(self.ocr_debug_checkbox.isChecked())
        self.ocr_edit_checkbox.toggled.connect(
            lambda checked: self._save_app_setting("ocr_box_edit", bool(checked)))
        ocr_layout.addWidget(self.ocr_edit_checkbox)
        end_screens_btn = QPushButton("Open end-of-battle pictures")
        end_screens_btn.setObjectName("settingsBtn")
        end_screens_btn.setFixedHeight(34)
        end_screens_btn.setToolTip("Logs/end_screens: the last 5 battle endings recorded while the boxes are on.")
        end_screens_btn.clicked.connect(self._open_end_screens_folder)
        ocr_layout.addWidget(end_screens_btn, 0, Qt.AlignmentFlag.AlignLeft)

        def debug_toggled(checked):
            self._save_app_setting("debug_mode", bool(checked))
            self.ocr_edit_checkbox.setEnabled(checked)
            if not checked:
                self.ocr_edit_checkbox.setChecked(False)
        self.ocr_debug_checkbox.toggled.connect(debug_toggled)

        parser_btn_row = QHBoxLayout()
        parser_btn_row.setSpacing(8)

        save_parser_btn = QPushButton("Save Parser Settings")
        save_parser_btn.setObjectName("settingsBtn")
        save_parser_btn.setFixedHeight(38)
        save_parser_btn.clicked.connect(self.save_parser_settings)
        parser_btn_row.addWidget(save_parser_btn)

        self.clear_key_btn = QPushButton("Clear OpenAI Key")
        self.clear_key_btn.setObjectName("settingsBtn")
        self.clear_key_btn.setFixedHeight(38)
        self.clear_key_btn.clicked.connect(self.clear_parser_api_key)
        parser_btn_row.addWidget(self.clear_key_btn)

        parser_layout.addLayout(parser_btn_row)

        self.parser_mode_status_label = QLabel("")
        self.parser_mode_status_label.setObjectName("settingsDesc")
        self.parser_mode_status_label.setWordWrap(True)
        parser_layout.addWidget(self.parser_mode_status_label)

        parser_card.layout().addLayout(parser_layout)
        self.parser_card = parser_card
        self._update_ai_provider_fields()
        self.refresh_parser_mode_status()
        
        # AutoRun Section
        autorun_card = self.create_card("Startup")
        autorun_layout = QVBoxLayout()
        autorun_layout.setSpacing(8)
        autorun_layout.setContentsMargins(12, 8, 12, 12)
        
        add_autorun_btn = QPushButton("Add to Windows Startup")
        add_autorun_btn.setObjectName("settingsBtn")
        add_autorun_btn.setFixedHeight(34)
        add_autorun_btn.clicked.connect(self.add_autorun)

        remove_autorun_btn = QPushButton("Remove from Windows Startup")
        remove_autorun_btn.setObjectName("settingsBtn")
        remove_autorun_btn.setFixedHeight(34)
        remove_autorun_btn.clicked.connect(self.remove_autorun)
        startup_row = QHBoxLayout()
        startup_row.setSpacing(8)
        startup_row.addWidget(add_autorun_btn)
        startup_row.addWidget(remove_autorun_btn)
        autorun_layout.addLayout(startup_row)

        tutorial_btn = QPushButton("Show the tutorial again")
        tutorial_btn.setObjectName("settingsBtn")
        tutorial_btn.setFixedHeight(34)
        tutorial_btn.setToolTip("A short tour of the app, with an example deck that's removed afterwards")
        tutorial_btn.clicked.connect(self.start_tutorial)
        autorun_layout.addWidget(tutorial_btn)
        
        autorun_card.layout().addLayout(autorun_layout)
        
        # Battle Management Section
        battle_mgmt_card = self.create_card("Battle Database")
        battle_mgmt_layout = QVBoxLayout()
        battle_mgmt_layout.setSpacing(8)
        battle_mgmt_layout.setContentsMargins(12, 8, 12, 12)
        
        battles_label = QLabel(f"Last {BATTLE_MGMT_LIMIT} battles")
        battles_label.setToolTip("Times in gold are tournament games")
        battles_label.setObjectName("settingsDesc")
        battles_label.setWordWrap(True)
        battle_mgmt_layout.addWidget(battles_label)

        self.battle_mgmt_table = self._make_meta_table(
            ["Time", "My Deck", "Opponent", "Result", "Rank", "Conf.", "Source", ""],
            None,
            sortable=False,
            stretch_last=False,
        )
        self.battle_mgmt_table.setFixedHeight(380)
        self.battle_mgmt_table.setEditTriggers(
            QTableWidget.EditTrigger.CurrentChanged
            | QTableWidget.EditTrigger.SelectedClicked
            | QTableWidget.EditTrigger.EditKeyPressed
        )
        self.battle_mgmt_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectItems)
        self.battle_mgmt_table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.battle_mgmt_table.setMouseTracking(True)
        self.battle_mgmt_table.setItemDelegate(EditHintDelegate(self.battle_mgmt_table))  # pencil on hover
        # Fixed widths everywhere except the two deck names, so the action
        # buttons always get their room (ResizeToContents squeezed them).
        header = self.battle_mgmt_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for column, width in ((0, 124), (3, 64), (4, 58), (5, 54), (6, 76), (7, 214)):
            self.battle_mgmt_table.setColumnWidth(column, width)
        self.battle_mgmt_table.verticalHeader().setDefaultSectionSize(38)
        self.battle_mgmt_table.cellClicked.connect(self._handle_battle_mgmt_cell_clicked)
        self.battle_mgmt_table.itemChanged.connect(self._handle_battle_mgmt_item_changed)
        battle_mgmt_layout.addWidget(self.battle_mgmt_table)
        
        self.battle_mgmt_status_label = QLabel("")
        self.battle_mgmt_status_label.setObjectName("settingsDesc")
        self.battle_mgmt_status_label.setWordWrap(True)
        battle_mgmt_layout.addWidget(self.battle_mgmt_status_label)
        
        battle_mgmt_card.layout().addLayout(battle_mgmt_layout)
        
        # Load initial battles
        self.refresh_battle_management()
        
        # Application Control Section
        app_control_card = self.create_card("Application")
        app_control_layout = QVBoxLayout()
        app_control_layout.setSpacing(8)
        app_control_layout.setContentsMargins(12, 8, 12, 12)
        
        # Close Application button
        close_app_btn = QPushButton("Close Application")
        close_app_btn.setObjectName("closeAppBtn")
        close_app_btn.setFixedHeight(45)
        close_app_btn.setStyleSheet("""
            QPushButton#closeAppBtn {
                background-color: rgba(239, 83, 80, 0.15);
                color: #EF5350;
                border: 1px solid rgba(239, 83, 80, 0.3);
                border-radius: 6px;
                font-size: 12px;
                font-weight: 600;
            }
            QPushButton#closeAppBtn:hover {
                background-color: rgba(239, 83, 80, 0.25);
                border: 1px solid rgba(239, 83, 80, 0.5);
            }
            QPushButton#closeAppBtn:pressed {
                background-color: rgba(239, 83, 80, 0.35);
            }
        """)
        close_app_btn.clicked.connect(self.close_application)
        app_control_layout.addWidget(close_app_btn)
        
        
        app_control_card.layout().addLayout(app_control_layout)

        updates_card = self._create_updates_card()
        background_updates_card = self._create_advanced_updates_card()
        sections = [
            ("General", (appearance_card, overlay_card, sound_card, self._create_ptcgl_import_prefs_card())),
            ("Battle tracking", (export_card, parser_card)),
            ("Startup && updates", (autorun_card, updates_card)),  # && shows one & on a button
            ("Your data", (import_card, transfer_card, battle_mgmt_card)),
            ("Stats && meta", (weights_card, meta_card)),
            ("Advanced", (background_updates_card, ocr_card, debug_card, app_control_card)),
        ]
        headers = []
        for title, cards in sections:
            header = QLabel(title.replace("&&", "&").upper())
            header.setObjectName("settingsSection")
            layout.addWidget(header)
            headers.append(header)
            for card in cards:
                layout.addWidget(card)
        layout.addStretch()
        scroll.setWidget(content)
        return self._settings_with_nav(scroll, [t for t, _ in sections], headers)

    def _settings_card(self, title):
        """A settings card and the padded layout its controls go in."""
        card = self.create_card(title)
        body = QVBoxLayout()
        body.setSpacing(8)
        body.setContentsMargins(12, 8, 12, 12)
        card.layout().addLayout(body)
        return card, body

    def _settings_with_nav(self, scroll, titles, headers):
        """The section list beside the page: a click scrolls to the section,
        and scrolling highlights the section in view."""
        page = QWidget()
        page.setObjectName("contentWidget")
        row = QHBoxLayout(page)
        row.setContentsMargins(12, 12, 0, 0)
        row.setSpacing(4)
        nav = QVBoxLayout()
        nav.setSpacing(2)
        nav.setContentsMargins(0, 0, 0, 0)
        group = QButtonGroup(page)
        group.setExclusive(True)
        buttons = []
        bar = scroll.verticalScrollBar()
        state = {"clicked": None}

        def jump(index):
            state["clicked"] = index
            bar.setValue(max(0, headers[index].y() - 12))
            buttons[index].setChecked(True)

        def follow(value):
            if value >= bar.maximum() and state["clicked"] is not None:
                return  # the last sections can't reach the top: keep the clicked one
            state["clicked"] = None
            current = 0
            for i, header in enumerate(headers):
                if header.y() - 24 <= value:
                    current = i
            buttons[current].setChecked(True)

        for i, title in enumerate(titles):
            btn = QPushButton(title)
            btn.setObjectName("settingsNavBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, i=i: jump(i))
            group.addButton(btn)
            nav.addWidget(btn)
            buttons.append(btn)
        buttons[0].setChecked(True)
        nav.addStretch()
        nav_box = QWidget()
        nav_box.setFixedWidth(150)
        nav_box.setLayout(nav)
        bar.valueChanged.connect(follow)
        row.addWidget(nav_box)
        row.addWidget(scroll, 1)
        self.settings_nav_buttons = buttons
        return page

    def _open_end_screens_folder(self):
        import ocr_debug
        os.makedirs(ocr_debug.END_SCREEN_DIR, exist_ok=True)
        try:
            os.startfile(ocr_debug.END_SCREEN_DIR)
        except Exception as exc:
            print(f"Could not open {ocr_debug.END_SCREEN_DIR}: {exc}")
    
    def create_support_tab(self):
        """Create support tab with Buy Me a Coffee"""
        content = QWidget()
        content.setObjectName("contentWidget")
        layout = QVBoxLayout(content)
        layout.setSpacing(16)
        layout.setContentsMargins(12, 12, 12, 12)
        
        layout.addStretch()
        
        # Support header
        header = QLabel("Support Development")
        header.setStyleSheet("color: rgba(255, 255, 255, 0.95); font-size: 24px; font-weight: 600;")
        header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(header)
        
        # Description
        desc = QLabel("Enjoying the app? Buy me a coffee.")
        desc.setStyleSheet("color: rgba(255, 255, 255, 0.7); font-size: 13px; line-height: 1.5;")
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setWordWrap(True)
        layout.addWidget(desc)
        
        # Buy Me a Coffee button
        coffee_btn = QPushButton("Buy Me a Coffee")
        coffee_btn.setObjectName("coffeeBtn")
        coffee_btn.setFixedHeight(50)
        coffee_btn.setFixedWidth(250)
        coffee_btn.clicked.connect(lambda: webbrowser.open("https://www.buymeacoffee.com/lavahawk"))
        layout.addWidget(coffee_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        
        # Thank you message
        thanks = QLabel("Thank you for your support! 💙")
        thanks.setStyleSheet("color: rgba(255, 255, 255, 0.5); font-size: 12px; font-style: italic;")
        thanks.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(thanks)

        layout.addSpacing(8)
        layout.addWidget(self._create_credits_card())

        layout.addStretch()

        scroll = self._create_standard_scroll_area()
        scroll.setWidget(content)
        return scroll

    # The people and projects the app is built on. The Replay tab hides the
    # replay site's own credits line (it took room from the board), so the
    # thanks and its links live here.
    CREDITS = (
        ("Limitless TCG", "built by Robin Schulz",
         "Robin writes the site and keeps its database going, and David Hochmann handles the Japanese "
         "cards and results. They've been at it since 2017. Online tournaments, decklists, meta numbers, "
         "card images and the whole Limitless Dashboard tab (check-in, match chat, your opponent's list) "
         "all come from them.",
         (("limitlesstcg.com", "https://limitlesstcg.com/"),
          ("Robin on X", "https://x.com/limitless_robin"),
          ("@limitlesstcg", "https://x.com/limitlesstcg"),
          ("Patreon", "https://www.patreon.com/limitlesstcg"))),
        ("PTCGL Replay", "by serukaizen",
         "When you rewatch a game in the Replay tab you're using serukaizen's viewer; the board, the log "
         "and the card art are theirs. The app just adds the timeline under it.",
         (("ptcglreplay.com", "https://www.ptcglreplay.com/"),
          ("Buy them a rare candy 🍬", "https://ko-fi.com/serukaizen"))),
        ("TrainerHill", "by Brad",
         "Brad, a lifelong Pokémon fan and tournament player, has run TrainerHill on his own since "
         "December 2020. The meta trends and deck tools in the TrainerHill tab are his.",
         (("trainerhill.com", "https://www.trainerhill.com/"),
          ("@Trainer_Hill", "https://x.com/Trainer_Hill"),
          ("Patreon", "https://www.patreon.com/trainerhill"),
          ("Buy Me a Coffee", "https://buymeacoffee.com/trainerhill"))),
        ("TCGCSV", "by CptSpaceToaster",
         "A one-person hobby project that republishes TCGplayer's prices every day. Every price you see "
         "on a decklist here is pulled from it.",
         (("tcgcsv.com", "https://tcgcsv.com/"),
          ("Patreon", "https://www.patreon.com/TCGCSV"),
          ("GitHub", "https://github.com/CptSpaceToaster/tcgcsv"))),
        ("TCGdex", "led by Avior",
         "An open source card database that Avior and a crowd of volunteers add every new set to. "
         "It supplies the card pictures inside the replay viewer.",
         (("tcgdex.dev", "https://tcgdex.dev/"),
          ("GitHub", "https://github.com/tcgdex/cards-database"),
          ("Sponsor", "https://github.com/sponsors/tcgdex"))),
        ("PokeData", "",
         "Reads RK9 pairings while an in-person event is still running and turns them into live standings. "
         "That's where the PokeData and In Person tabs get their results.",
         (("pokedata.ovh", "https://www.pokedata.ovh/"),)),
        ("Pokecabook & pokemon-card.com", "",
         "Pokecabook posts the decks from Japanese tournaments, and pokemon-card.com is the official "
         "Japanese card site. Between them they fill the Japan Data tab.",
         (("pokecabook.com", "https://pokecabook.com/"), ("pokemon-card.com", "https://www.pokemon-card.com/"))),
        ("PokeSprite & PokeAPI", "",
         "Michiel Sikma started the PokeSprite collection years ago; the little Pokémon next to deck names "
         "come from Bradley Erickson's fork of it, and PokeAPI covers the Pokémon data behind them.",
         (("PokeSprite", "https://github.com/msikma/pokesprite"),
          ("the fork we use", "https://github.com/bradley-erickson/pokesprite"),
          ("pokeapi.co", "https://pokeapi.co/"))),
        ("Tesseract OCR", "UB Mannheim build",
         "Reads your rank and deck name off the game screen.",
         (("tesseract-ocr", "https://github.com/tesseract-ocr/tesseract"),)),
        ("Qt for Python", "PySide6",
         "Every window in the app, plus the browser inside it.",
         (("qt.io", "https://www.qt.io/qt-for-python"),)),
        ("Fonts", "Geist, Geist Mono, JetBrains Mono, Mona Sans",
         "Under the SIL Open Font License.",
         (("Geist", "https://vercel.com/font"), ("JetBrains Mono", "https://www.jetbrains.com/lp/mono/"),
          ("Mona Sans", "https://github.com/github/mona-sans"))),
    )

    def _create_credits_card(self):
        card = self.create_card("Thanks to")
        body = QVBoxLayout()
        body.setContentsMargins(16, 4, 16, 14)
        body.setSpacing(0)
        intro = QLabel("Most of what you see in this app comes from people who build Pokémon tools in their spare time, "
                       "usually for free. If one of them saves you an hour before a tournament, a follow or a couple "
                       "of bucks goes a long way.")
        intro.setWordWrap(True)
        intro.setStyleSheet("color: rgba(235,242,250,0.7); font-size: 12px; padding-bottom: 8px;")
        body.addWidget(intro)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(12)
        for i, (name, by, what, links) in enumerate(self.CREDITS):
            link_html = " &nbsp;·&nbsp; ".join(
                f"<a href='{html.escape(url)}' style='color:#6BB6E8; text-decoration:none;'>{html.escape(text)}</a>"
                for text, url in links)
            label = QLabel(
                f"<b style='color:rgba(240,244,250,0.96); font-size:13px;'>{html.escape(name)}</b>"
                + (f" <span style='color:rgba(168,182,204,0.8); font-size:11px;'>{html.escape(by)}</span>" if by else "")
                + f"<br><span style='color:rgba(220,230,242,0.78); font-size:12px;'>{html.escape(what)}</span>"
                + f"<br><span style='font-size:11px;'>{link_html}</span>")
            label.setTextFormat(Qt.TextFormat.RichText)
            label.setWordWrap(True)
            label.setOpenExternalLinks(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
            grid.addWidget(label, i // 2, i % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        body.addLayout(grid)
        note = QLabel("Pokémon TCG Live Monitor is a fan project, not affiliated with Nintendo, Creatures Inc., "
                      "GAME FREAK or The Pokémon Company.")
        note.setWordWrap(True)
        note.setStyleSheet("color: rgba(168,182,204,0.6); font-size: 10px; padding-top: 12px;")
        body.addWidget(note)
        card.layout().addLayout(body)
        return card
    
    # ─── META ANALYSIS TABS ─────────────────────────────────────────────────

    def _make_meta_table(self, columns, col_widths=None, *, sortable=False, stretch_last=True):
        """Helper: build a styled QTableWidget for meta data."""
        table = QTableWidget()
        table.setColumnCount(len(columns))
        table.setHorizontalHeaderLabels(columns)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.verticalHeader().setVisible(False)
        table.setShowGrid(False)
        table.setAlternatingRowColors(False)
        table.horizontalHeader().setStretchLastSection(stretch_last)
        # Center the column headings for a cleaner look.
        table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
        # Default: fit every column to its content so names are never cut off.
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        table.setWordWrap(False)
        table.setSortingEnabled(sortable)
        if col_widths:
            for i, w in enumerate(col_widths):
                if w:
                    table.setColumnWidth(i, w)
        table.setStyleSheet("""
            QTableWidget {
                background-color: rgba(7, 11, 18, 0.88);
                alternate-background-color: rgba(9, 14, 22, 0.88);
                color: rgba(236,242,252,0.92);
                font-size: 11px;
                border: 1px solid rgba(255,255,255,0.06);
                border-radius: 8px;
                gridline-color: transparent;
                selection-background-color: rgba(74,159,216,0.18);
            }
            QTableWidget::item {
                padding: 6px 8px;
                border-bottom: 1px solid rgba(255,255,255,0.04);
                background-color: transparent;
            }
            QTableWidget::item:selected {
                background-color: rgba(74,159,216,0.18);
                color: white;
            }
            QHeaderView::section {
                background-color: rgba(16, 24, 36, 0.98);
                color: rgba(214,225,240,0.76);
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 1px;
                padding: 8px 10px;
                border: none;
                border-bottom: 1px solid rgba(255,255,255,0.08);
            }
        """)
        return table

    def _create_meta_stats_bar(self, metrics):
        bar = QFrame()
        bar.setObjectName("metaStatsBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        value_labels = {}
        for key, title in metrics:
            card = QFrame()
            card.setObjectName("metaStatCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(10, 8, 10, 8)
            card_layout.setSpacing(2)

            value = QLabel("--")
            value.setObjectName("metaStatValue")
            label = QLabel(title)
            label.setObjectName("metaStatTitle")

            card_layout.addWidget(value)
            card_layout.addWidget(label)
            layout.addWidget(card)
            value_labels[key] = value

        return bar, value_labels

    def _sprite_downloader(self):
        downloader = getattr(self, "_sprites_bg", None)
        if downloader is None:
            downloader = self._sprites_bg = SpriteDownloader()
            downloader.downloaded.connect(self._on_sprites_downloaded)
        return downloader

    def _on_sprites_downloaded(self, names):
        """Show freshly downloaded sprites: one debounced refresh per batch."""
        if not hasattr(self, "_sprite_refresh_timer"):
            self._sprite_refresh_timer = QTimer(self)
            self._sprite_refresh_timer.setSingleShot(True)
            self._sprite_refresh_timer.timeout.connect(self.load_stats)
        self._sprite_refresh_timer.start(800)

    def _load_sprite_pixmap(self, sprite_name, size=24):
        if not sprite_name:
            return None
        dpr = max(1.0, self.devicePixelRatioF())
        cache_key = (sprite_name, size, dpr)
        cached = self._sprite_pixmap_cache.get(cache_key)
        if cached is not None:
            return cached
        cache_path = _find_cached_sprite_path(sprite_name)
        if cache_path is None:
            # Never download on the UI thread: callers draw a placeholder now
            # and the page refreshes when the background download lands.
            self._sprite_downloader().request(sprite_name)
            return None
        if not os.path.exists(cache_path):
            return None
        pixmap = QPixmap(cache_path)
        if pixmap.isNull():
            return None
        scaled = _pixel_art_pixmap(pixmap, size, dpr)
        # Bound the cache so it can't grow unboundedly across many decks/sizes.
        if len(self._sprite_pixmap_cache) > 512:
            self._sprite_pixmap_cache.clear()
        self._sprite_pixmap_cache[cache_key] = scaled
        return scaled

    # 5x7 pixel-art question mark (1 = filled), matching the 8-bit sprite style.
    _PIXEL_QUESTION = ("01110", "10001", "00001", "00110", "00100", "00000", "00100")

    @staticmethod
    def _deck_initial(deck_name):
        """Placeholder label for a deck: '?' for the catch-all 'Other' bucket."""
        name = (deck_name or "").strip()
        return "?" if not name or name.lower() == "other" else name[:1]

    def _build_placeholder_sprite(self, label_text, size=24, accent="#4A9FD8"):
        dpr = max(1.0, self.devicePixelRatioF())  # drawn at screen resolution, not stretched
        pixmap = QPixmap(round(size * dpr), round(size * dpr))
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        if (label_text or "?") == "?":
            # Pixel-art "?" on a dark slate tile (unknown / catch-all decks).
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#2E3A4E"))
            painter.drawRoundedRect(0, 0, size, size, max(2, size // 6), max(2, size // 6))
            cell = max(1, size // 9)
            ox = (size - 5 * cell) // 2
            oy = (size - 7 * cell) // 2
            painter.setBrush(QColor("#FFD54F"))
            for r, row in enumerate(self._PIXEL_QUESTION):
                for c, bit in enumerate(row):
                    if bit == "1":
                        painter.drawRect(ox + c * cell, oy + r * cell, cell, cell)
            painter.end()
            return pixmap
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(accent))
        painter.drawRoundedRect(0, 0, size, size, 6, 6)
        painter.setPen(QColor("#F4F7FB"))
        font = painter.font()
        font.setBold(True)
        font.setPointSize(max(8, size // 2 - 2))
        painter.setFont(font)
        painter.drawText(QRect(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, (label_text or "?")[:1].upper())
        painter.end()
        return pixmap

    def _create_deck_cell_widget(self, deck_name, icons=None, subtitle=None, icon_size=24, mine=False):
        container = QWidget()
        container.setStyleSheet("background: transparent;")
        layout = QHBoxLayout(container)
        layout.setContentsMargins(6, 2, 6, 2)
        layout.setSpacing(6)

        icon_wrap = QWidget()
        icon_wrap.setStyleSheet("background: transparent;")
        icon_row = QHBoxLayout(icon_wrap)
        icon_row.setContentsMargins(0, 0, 0, 0)
        icon_row.setSpacing(2)

        if self._deck_initial(deck_name) == "?":
            icons = []  # the catch-all bucket always uses the pixel "?" icon
        for sprite_name in (icons or [])[:3]:
            icon_label = QLabel()
            pixmap = self._load_sprite_pixmap(sprite_name, icon_size)
            if pixmap is None:
                pixmap = self._build_placeholder_sprite(sprite_name[:1] or deck_name[:1], icon_size)
            icon_label.setPixmap(pixmap)
            icon_label.setFixedSize(icon_size + 2, icon_size + 2)
            icon_row.addWidget(icon_label)

        if icon_row.count() == 0:
            fallback = QLabel()
            fallback.setPixmap(self._build_placeholder_sprite(self._deck_initial(deck_name), icon_size))
            fallback.setFixedSize(icon_size + 2, icon_size + 2)
            icon_row.addWidget(fallback)

        layout.addWidget(icon_wrap)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)

        title = QLabel(deck_name)
        title.setStyleSheet(("color: #E4D9FF; font-size: 11px; font-weight: 800;" if mine else
                             "color: rgba(242,247,255,0.96); font-size: 11px; font-weight: 600;")
                            + " background: transparent;")
        # Ensure the label reports its full text width so the column is wide
        # enough to show the whole deck name (never cut off).
        title.setMinimumWidth(title.fontMetrics().horizontalAdvance(deck_name) + 4)
        text_col.addWidget(title)

        if mine:
            badge = QLabel(f"<span style='background:#B39DDB; color:#14101F; font-weight:800;'>&nbsp;YOUR DECK&nbsp;</span>"
                           f"<span style='color:#B39DDB;'>&nbsp; {subtitle or ''}</span>")
            badge.setTextFormat(Qt.TextFormat.RichText)
            badge.setStyleSheet("font-size: 8px; background: transparent;")
            text_col.addWidget(badge)
        elif subtitle:
            sub = QLabel(subtitle)
            sub.setStyleSheet("color: rgba(168,182,204,0.78); font-size: 9px; background: transparent;")
            text_col.addWidget(sub)

        layout.addLayout(text_col)
        layout.addStretch()
        return container

    def _set_meta_item(self, table, row, col, value, *, accent=None, muted=False, align=Qt.AlignmentFlag.AlignCenter, sort_value=None, link=None):
        item = MetaTableItem(value)
        item.setTextAlignment(align)
        if sort_value is not None:
            item.setData(Qt.ItemDataRole.UserRole, sort_value)
        if link:
            item.setData(Qt.ItemDataRole.UserRole + 1, link)
        fg = QColor(accent or "#EEF4FF")
        if muted:
            fg = QColor("#9BA8BC")
        item.setForeground(fg)
        bg = theme.qcolor(18, 25, 36, 225) if row % 2 == 0 else theme.qcolor(12, 18, 28, 225)
        item.setBackground(bg)
        table.setItem(row, col, item)

    def _set_meta_deck_cell(self, table, row, col, deck_name, icons=None, subtitle=None, *, sort_value=None, link=None,
                            mine=False):
        self._set_meta_item(
            table,
            row,
            col,
            "",
            align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            sort_value=sort_value if sort_value is not None else deck_name.lower(),
            link=link,
        )
        table.setCellWidget(
            row,
            col,
            self._create_deck_cell_widget(deck_name, icons, subtitle=subtitle, mine=mine),
        )

    def _open_table_row_link(self, table, row):
        if row < 0:
            return
        for col in range(table.columnCount()):
            item = table.item(row, col)
            if item is None:
                continue
            link = item.data(Qt.ItemDataRole.UserRole + 1)
            if link:
                if _is_safe_web_url(link):
                    webbrowser.open(link)
                return

    def _open_row_link(self, links, row):
        if 0 <= row < len(links) and links[row] and _is_safe_web_url(links[row]):
            webbrowser.open(links[row])

    def handle_tab_changed(self, index):
        tab_name = self.tab_widget.tabText(index)
        if tab_name == "In Person":
            self._ensure_in_person_view()
            self._refresh_decklist_choices()
        elif tab_name == "Meta":
            if not self._top_limitless_rows():
                self._refresh_decks_meta()
            elif getattr(self, "_meta_tab_dirty", True):
                self._populate_meta_tab()
            if hasattr(self, "meta_search"):
                self.meta_search.setFocus()  # just start typing to search
        elif tab_name == "Decks":
            if not self._top_limitless_rows():
                self._refresh_decks_meta()
            if self._deck_dashboards_dirty:
                self._refresh_deck_dashboards()
            self._maybe_offer_deck_import()
        elif tab_name == "Limitless Dashboard":
            if self.limitless_manager:
                self.limitless_manager.enable_background_mode()
                self.limitless_manager.ensure_visible_dashboard_loaded()
        elif tab_name == "Replay":
            view = self._ensure_replay_view()
            if view is not None and view.url().isEmpty():
                view.load(QUrl(PTCGL_REPLAY_URL))
        elif tab_name == "PokeData":
            view = self._ensure_pokedata_view()
            if view is not None and view.url().isEmpty():
                view.load(QUrl(self._pokedata_home_url))
        elif tab_name == "TrainerHill":
            self._ensure_trainerhill_view()
        elif tab_name == "Japan Data":
            self._render_japan_table()
        elif tab_name == SETTINGS_TAB:
            self._refresh_battle_mgmt_if_stale()

    # ── In Person tab ────────────────────────────────────────────────────
    IN_PERSON_LINKS = {
        "events": "https://www.seagrovetcg.com/event-finder",
        "homies": "https://www.seagrovetcg.com/homies",
        "print": "https://www.pokedata.ovh/paper/",
    }

    def create_in_person_tab(self):
        outer = QWidget()
        outer.setObjectName("contentWidget")
        vlayout = QVBoxLayout(outer)
        vlayout.setContentsMargins(12, 10, 12, 12)
        vlayout.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(8)
        title = QLabel("IN PERSON")
        title.setObjectName("sectionHeader")
        row.addWidget(title)
        row.addSpacing(8)
        self._in_person_buttons = {}
        for key, text, tip in (
                ("events", "Event finder", "Find Pokémon TCG events near you (Seagrove TCG)."),
                ("homies", "Track your homies", "Follow your friends' tournament results (Seagrove TCG)."),
                ("print", "Print your decklist", "Tournament decklist sheet (pokedata.ovh), pre-filled with your "
                                                   "deck exported from Pokémon TCG Live.")):
            btn = QPushButton(text)
            btn.setObjectName("limitlessBtn")
            btn.setCheckable(True)
            btn.setFixedHeight(32)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _checked=False, k=key: self._open_in_person(k))
            row.addWidget(btn)
            self._in_person_buttons[key] = btn
        row.addSpacing(10)
        self.in_person_deck_combo = QComboBox()
        self.in_person_deck_combo.setObjectName("metaCombo")
        self.in_person_deck_combo.setFixedHeight(30)
        self.in_person_deck_combo.setMinimumWidth(200)
        self.in_person_deck_combo.setToolTip("Which exported decklist to print. Every different list you export "
                                             "from Pokémon TCG Live is kept here, newest first.")
        self.in_person_deck_combo.currentIndexChanged.connect(lambda *_: self._fill_decklist_if_open())
        row.addWidget(self.in_person_deck_combo)
        self._decklist_btns = []
        for text, tip, slot in (("Rename", "Rename this decklist", self._rename_decklist),
                                ("Delete", "Remove this decklist from the list", self._delete_decklist)):
            btn = QPushButton(text)
            btn.setObjectName("eloScaleBtn")
            btn.setFixedHeight(28)
            btn.setToolTip(tip)
            btn.clicked.connect(slot)
            row.addWidget(btn)
            self._decklist_btns.append(btn)
        row.addStretch()
        self._print_btns = []
        for text, tip, slot in (("Save PDF", "Make the PDF (pokedata's Generate PDF) and save it to Downloads",
                                 lambda: self._generate_decklist_pdf(print_after=False)),
                                ("Print…", "Make the PDF and open your printer's print dialog",
                                 lambda: self._generate_decklist_pdf(print_after=True))):
            btn = QPushButton(text)
            btn.setObjectName("limitlessBtn")
            btn.setFixedHeight(32)
            btn.setToolTip(tip)
            btn.clicked.connect(slot)
            btn.setVisible(False)
            row.addWidget(btn)
            self._print_btns.append(btn)
        open_ext = QPushButton("Open in browser ↗")
        open_ext.setObjectName("limitlessBtn")
        open_ext.setFixedHeight(32)
        open_ext.clicked.connect(lambda: webbrowser.open(self.IN_PERSON_LINKS.get(getattr(self, "_in_person_current", "events"))))
        row.addWidget(open_ext)
        vlayout.addLayout(row)

        self.in_person_status = QLabel("")
        self.in_person_status.setStyleSheet("color: rgba(255,255,255,0.5); font-size: 10px;")
        self.in_person_status.setWordWrap(True)
        vlayout.addWidget(self.in_person_status)

        # Shown once a decklist PDF is saved: print it / open it / show it.
        self._pdf_bar = QFrame()
        self._pdf_bar.setStyleSheet("QFrame { background: rgba(102,187,106,0.12); border: 1px solid "
                                    "rgba(102,187,106,0.35); border-radius: 8px; }"
                                    "QLabel { background: transparent; border: none; color: #CFEFD2; font-size: 11px; }")
        bar = QHBoxLayout(self._pdf_bar)
        bar.setContentsMargins(10, 4, 6, 4)
        self._pdf_label = QLabel()
        bar.addWidget(self._pdf_label, 1)
        for text, slot in (("Print…", lambda: self._print_pdf(self._last_pdf)),
                           ("Open PDF", lambda: os.startfile(self._last_pdf)),  # type: ignore[attr-defined]
                           ("Show in folder", lambda: subprocess.Popen(["explorer", f"/select,{os.path.normpath(self._last_pdf)}"]))):
            btn = QPushButton(text)
            btn.setObjectName("eloScaleBtn")
            btn.setFixedHeight(26)
            btn.clicked.connect(slot)
            bar.addWidget(btn)
        self._pdf_bar.setVisible(False)
        self._last_pdf = None
        vlayout.addWidget(self._pdf_bar)

        self.in_person_view = None
        if WEBENGINE_AVAILABLE:
            self._in_person_host = vlayout  # view built on first visit (_ensure_in_person_view)
        else:
            vlayout.addStretch()
        self._refresh_decklist_choices()
        # The monitor saves exports in its own process: pick new ones up
        # while this tab is open.
        self._decklist_mtime = None
        self._decklist_timer = QTimer(self)
        self._decklist_timer.setInterval(2000)
        self._decklist_timer.timeout.connect(self._poll_decklists)
        self._decklist_timer.start()
        return outer

    def _ensure_in_person_view(self):
        if not WEBENGINE_AVAILABLE or self.in_person_view is not None:
            return self.in_person_view
        adblock.install()  # default profile
        profile = QWebEngineProfile.defaultProfile()
        if not getattr(self, "_in_person_downloads_hooked", False):
            profile.downloadRequested.connect(self._on_in_person_download)
            self._in_person_downloads_hooked = True
        self.in_person_view = QWebEngineView()
        self.in_person_view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.in_person_view.loadFinished.connect(self._on_in_person_loaded)
        self._in_person_host.addWidget(self.in_person_view, stretch=1)
        return self.in_person_view

    def _poll_decklists(self):
        """The monitor and shared-deck imports save lists in their own
        processes: pick changes up for the deck pages and the In Person tab."""
        if not hasattr(self, "tab_widget"):
            return
        try:
            from decklists import store_mtime
            mtime = store_mtime()
        except Exception:
            return
        if mtime == self._decklist_mtime:
            return
        first = self._decklist_mtime is None
        self._decklist_mtime = mtime
        if first:
            return
        self._deck_dashboards_dirty = True
        current = self.tab_widget.currentIndex()
        if current == getattr(self, "decks_tab_index", -1):
            self._refresh_deck_dashboards()
        elif current == getattr(self, "in_person_tab_index", -1):
            self._refresh_decklist_choices(select_newest=True)
            self._fill_decklist_if_open()

    def _refresh_decklist_choices(self, select_newest=False):
        try:
            from decklists import all_decklists
            lists = all_decklists()
        except Exception:
            lists = []
        combo = self.in_person_deck_combo
        current = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        for entry in lists:
            stamp = str(entry.get("captured_at", ""))
            when = stamp[5:16].replace("-", "/") if len(stamp) >= 16 else stamp
            combo.addItem(f"{entry['name']} · {entry.get('cards', '?')} cards · {when}", entry["id"])
            combo.setItemData(combo.count() - 1, entry.get("text", "")[:2000], Qt.ItemDataRole.ToolTipRole)
        if not select_newest and current is not None and combo.findData(current) >= 0:
            combo.setCurrentIndex(combo.findData(current))
        elif combo.count():
            combo.setCurrentIndex(0)
        combo.blockSignals(False)
        combo.setVisible(combo.count() > 0)
        for btn in getattr(self, "_decklist_btns", []):
            btn.setVisible(combo.count() > 0)
        if lists:
            newest = lists[0]
            self.in_person_status.setText(
                f"{len(lists)} decklist{'s' if len(lists) != 1 else ''} saved · newest: {newest['name']} "
                f"({newest['cards']} cards, exported {newest['captured_at']}). Export more from Pokémon TCG Live "
                "(Decks → a deck → Export → Copy to clipboard) and they appear here automatically.")
        else:
            self.in_person_status.setText(
                "No decklist captured yet - in Pokémon TCG Live open Decks → your deck → Export → Copy to clipboard "
                "while the monitor is running, and it's saved here automatically. Export as many as you like.")

    def _selected_decklist(self):
        try:
            from decklists import all_decklists
            lists = all_decklists()
        except Exception:
            return None
        lid = self.in_person_deck_combo.currentData()
        return next((e for e in lists if e["id"] == lid), lists[0] if lists else None)

    def _selected_decklist_text(self):
        return (self._selected_decklist() or {}).get("text")

    def _rename_decklist(self):
        entry = self._selected_decklist()
        if not entry:
            return
        from PySide6.QtWidgets import QInputDialog
        self.begin_protected_interaction()
        try:
            name, ok = QInputDialog.getText(self, "Rename decklist", "Name:", text=entry["name"])
        finally:
            self.end_protected_interaction()
        if ok and name.strip():
            from decklists import rename_decklist
            rename_decklist(entry["id"], name)
            self._refresh_decklist_choices()

    def _delete_decklist(self):
        entry = self._selected_decklist()
        if not entry:
            return
        self.begin_protected_interaction()
        try:
            answer = QMessageBox.question(self, "Delete decklist", f"Remove \"{entry['name']}\" from your saved decklists?")
        finally:
            self.end_protected_interaction()
        if answer == QMessageBox.StandardButton.Yes:
            from decklists import delete_decklist
            delete_decklist(entry["id"])
            self._refresh_decklist_choices()
            self._fill_decklist_if_open()

    def _open_in_person(self, key):
        self._in_person_current = key
        for k, btn in self._in_person_buttons.items():
            btn.setChecked(k == key)
        for btn in getattr(self, "_print_btns", []):
            btn.setVisible(key == "print" and WEBENGINE_AVAILABLE)
        if key == "print":
            self._refresh_decklist_choices()
        self._ensure_in_person_view()
        if self.in_person_view is None:
            webbrowser.open(self.IN_PERSON_LINKS[key])
            return
        self.in_person_view.load(QUrl(self.IN_PERSON_LINKS[key]))

    def _on_in_person_loaded(self, ok):
        if ok and getattr(self, "_in_person_current", None) == "print":
            self._fill_decklist_if_open()

    def _fill_decklist_if_open(self):
        """Put the captured decklist into pokedata's paper tool (its own
        'Paste Decklist' reads the clipboard; we hand the text over directly)."""
        if getattr(self, "_in_person_current", None) != "print" or self.in_person_view is None:
            return
        text = self._selected_decklist_text()
        if not text:
            return
        # pokedata reads card lines only; PTCGL's section headers
        # ("Pokémon: 12", "Total Cards: 60") would show as "not found".
        text = "\n".join(line for line in text.splitlines()
                         if line.strip() and not re.match(r"^\s*(Pok[eé]mon|Trainer|Energy|Total Cards)\s*:", line, re.I))
        script = ("(function(){var el=document.getElementById('data');"
                  "if(!el||typeof translateDecklist!=='function')return false;"
                  f"el.textContent={json.dumps(text)};translateDecklist();return true;}})()")
        self.in_person_view.page().runJavaScript(
            script, lambda ok: ok or self.in_person_status.setText(
                "The print page changed and couldn't be filled automatically - use its Paste Decklist button."))

    def _generate_decklist_pdf(self, print_after=False):
        """Press pokedata's Generate PDF; the download is caught below."""
        if self.in_person_view is None:
            return
        self._print_after_pdf = bool(print_after)
        self.in_person_status.setText("Making the decklist PDF…")
        self.in_person_view.page().runJavaScript(
            "(function(){ if (typeof toPDF !== 'function') return false; toPDF(); return true; })()",
            lambda ok: ok or self.in_person_status.setText(
                "The print page changed - use its own Generate PDF button."))

    def _on_in_person_download(self, item):
        """pokedata's Generate PDF (and any other download in the In Person
        tab): save to Downloads as "Decklist - <name>.pdf", then offer to print."""
        folder = os.path.join(os.path.expanduser("~"), "Downloads")
        try:
            name = item.downloadFileName() or "download"
            if name.lower().endswith(".pdf") and getattr(self, "_in_person_current", None) == "print":
                entry = self._selected_decklist() or {}
                lid, deck_name = getattr(self, "_print_deck_name", (None, None))
                shown = deck_name if deck_name and lid == entry.get("id") else entry.get("name")
                base = re.sub(r'[\\/:*?"<>|]+', "_", f"Decklist - {shown or 'deck'}")
                name, n = f"{base}.pdf", 2
                while os.path.exists(os.path.join(folder, name)):
                    name, n = f"{base} ({n}).pdf", n + 1
                item.setDownloadFileName(name)
            item.setDownloadDirectory(folder)
            item.accept()
            path = os.path.join(folder, name)

            def finished():
                if not item.isFinished():
                    return
                if item.state() != item.DownloadState.DownloadCompleted:
                    self.in_person_status.setText(f"Couldn't save {name}.")
                    return
                self._last_pdf = path
                self._pdf_label.setText(f"Saved {name} to Downloads")
                self._pdf_bar.setVisible(True)
                if getattr(self, "_print_after_pdf", False):
                    self._print_after_pdf = False
                    QTimer.singleShot(150, lambda: self._print_pdf(path))
            item.isFinishedChanged.connect(finished)
        except Exception as exc:
            self.in_person_status.setText(f"Download failed: {exc}")

    def _print_pdf(self, path):
        """Windows' print dialog for a PDF; the pages are rendered with QtPdf."""
        if not path or not os.path.exists(path):
            return
        try:
            from PySide6.QtPdf import QPdfDocument
            from PySide6.QtPrintSupport import QPrintDialog, QPrinter
        except Exception:
            os.startfile(path, "print")  # type: ignore[attr-defined]
            return
        doc = QPdfDocument(self)
        doc.load(path)
        if doc.pageCount() <= 0:
            os.startfile(path)  # type: ignore[attr-defined]
            return
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setDocName(os.path.basename(path))
        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle("Print decklist")
        self.begin_protected_interaction()
        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        finally:
            self.end_protected_interaction()
        if not accepted:
            return
        painter = QPainter()
        if not painter.begin(printer):
            self.in_person_status.setText("Couldn't start the printer.")
            return
        try:
            first = max(0, printer.fromPage() - 1) if printer.fromPage() else 0
            last = (printer.toPage() - 1) if printer.toPage() else doc.pageCount() - 1
            for index in range(first, min(last, doc.pageCount() - 1) + 1):
                if index > first:
                    printer.newPage()
                target = printer.pageRect(QPrinter.Unit.DevicePixel)
                size = doc.pagePointSize(index)
                scale = min(target.width() / max(1.0, size.width()), target.height() / max(1.0, size.height()))
                image = doc.render(index, QSize(int(size.width() * scale), int(size.height() * scale)))
                x = target.x() + (target.width() - image.width()) / 2
                y = target.y() + (target.height() - image.height()) / 2
                painter.drawImage(int(x), int(y), image)
        finally:
            painter.end()
        self.in_person_status.setText(f"Sent {os.path.basename(path)} to the printer.")

    # ── Meta tab: unified, preference-weighted analysis ───────────────────
    def create_meta_tab(self):
        """All sources combined (online W/L + matchups, in-person placings,
        Japan), weighted per Settings → Data Weights. TrainerHill-style
        result-rate options for ties."""
        from PySide6.QtWidgets import QSpinBox
        outer = QWidget()
        outer.setObjectName("contentWidget")
        vlayout = QVBoxLayout(outer)
        vlayout.setContentsMargins(12, 10, 12, 12)
        vlayout.setSpacing(8)

        controls = QHBoxLayout()
        controls.setSpacing(10)
        title = QLabel("META")
        title.setObjectName("sectionHeader")
        controls.addWidget(title)
        controls.addSpacing(8)

        def label(text, tip=None):
            lbl = QLabel(text)
            lbl.setStyleSheet("color: rgba(255,255,255,0.6); font-size: 11px;")
            if tip:
                lbl.setToolTip(tip)
            return lbl

        controls.addWidget(label("Ties:"))
        self.meta_tie_combo = QComboBox()
        self.meta_tie_combo.setObjectName("metaCombo")
        self.meta_tie_combo.setFixedHeight(28)
        for key, (name, formula) in TIE_MODES.items():
            self.meta_tie_combo.addItem(f"{name}   {formula}", key)
        self.meta_tie_combo.setCurrentIndex(list(TIE_MODES).index(tie_mode()))
        self.meta_tie_combo.setToolTip("How ties count in every win rate (meta, matchups and your own decks).")
        self.meta_tie_combo.currentIndexChanged.connect(self._on_meta_tie_mode_changed)
        controls.addWidget(self.meta_tie_combo)

        controls.addWidget(label("Min games:", "Matchups / archetypes with fewer (weighted) games are greyed or skipped."))
        self.meta_min_games = QSpinBox()
        self.meta_min_games.setRange(0, 2000)
        self.meta_min_games.setSingleStep(10)
        self.meta_min_games.setValue(30)
        self.meta_min_games.setFixedWidth(80)
        self.meta_min_games.setStyleSheet(SPIN_STYLE)
        self.meta_min_games.valueChanged.connect(lambda *_: self._populate_meta_tab())
        controls.addWidget(self.meta_min_games)

        self.meta_matrix_size_label = label("Matrix:", "Number of most-played archetypes in the matchup matrix.")
        controls.addWidget(self.meta_matrix_size_label)
        self.meta_matrix_size = QSpinBox()
        self.meta_matrix_size.setRange(4, 30)
        self.meta_matrix_size.setValue(14)
        self.meta_matrix_size.setFixedWidth(66)
        self.meta_matrix_size.setStyleSheet(SPIN_STYLE)
        self.meta_matrix_size.valueChanged.connect(lambda *_: self._populate_meta_tab())
        controls.addWidget(self.meta_matrix_size)
        self.meta_matrix_pick = QPushButton("Decks…")
        self.meta_matrix_pick.setObjectName("limitlessBtn")
        self.meta_matrix_pick.setFixedHeight(28)
        self.meta_matrix_pick.setToolTip("Choose which archetypes and which of your decks are in the matrix.")
        self.meta_matrix_pick.clicked.connect(self._choose_matrix_decks)
        controls.addWidget(self.meta_matrix_pick)
        # Matchups basis: plain games since the latest expansion (what other
        # sites show), or the whole sheet with its Data / weights choices.
        self.meta_matrix_period_btns = {}
        saved_period = load_app_settings().get("matrix_period", "set")
        for key, text, tip in (("set", "This set", "Games since the latest expansion, each counted once"),
                               ("all", "All data", "The sheet's data: every format in the window, with the "
                                "Data and Custom weights choices below")):
            btn = QPushButton(text)
            btn.setObjectName("eloScaleBtn")
            btn.setCheckable(True)
            btn.setChecked(key == saved_period)
            btn.setFixedHeight(24)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _c=False, k=key: self._set_matrix_period(k))
            controls.addWidget(btn)
            self.meta_matrix_period_btns[key] = btn
        self.meta_matrix_export = QPushButton("Export CSV")
        self.meta_matrix_export.setObjectName("eloScaleBtn")
        self.meta_matrix_export.setFixedHeight(24)
        self.meta_matrix_export.setToolTip("Save the matrix as a spreadsheet (CSV)")
        self.meta_matrix_export.clicked.connect(self._export_meta_matrix)
        controls.addWidget(self.meta_matrix_export)


        controls.addStretch()

        refresh = QPushButton("↻ Refresh")
        refresh.setObjectName("limitlessBtn")
        refresh.setFixedHeight(28)
        refresh.clicked.connect(self._refresh_meta_tab_data)
        controls.addWidget(refresh)
        vlayout.addLayout(controls)

        # Which data feeds the sheet: sources, and Preferences weights on/off.
        # Applied to this tab only (deck pages keep the full weighted sheet).
        view_row = QHBoxLayout()
        view_row.setSpacing(4)
        view_row.addWidget(label("Data:", "Which events feed this sheet (all on by default)"))
        self.meta_source_buttons = {}
        for key, text, tip in (("online", "Online", "play.limitlesstcg.com events: shares, records, matchups"),
                               ("in_person", "In-person", "Regionals / Internationals / Worlds: shares, top cuts, and "
                                "every round's results from Limitless Labs (records, matchups)"),
                               ("japan", "Japan", "City Leagues: shares and top cuts")):
            btn = QPushButton(text)
            btn.setObjectName("eloScaleBtn")
            btn.setCheckable(True)
            btn.setChecked(True)
            btn.setFixedHeight(24)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _c=False, k=key: self._toggle_meta_source(k))
            view_row.addWidget(btn)
            self.meta_source_buttons[key] = btn
        view_row.addSpacing(14)
        self.meta_weights_btn = QPushButton("Custom weights")
        self.meta_weights_btn.setObjectName("eloScaleBtn")
        self.meta_weights_btn.setCheckable(True)
        self.meta_weights_btn.setChecked(True)
        self.meta_weights_btn.setFixedHeight(24)
        self.meta_weights_btn.setToolTip(infotip.tip(
            "On: your custom weights · Off: raw data",
            "<b>On</b>: weighted by your data weights (Settings → Data Weights)<br>" + formulas.event_weights()
            + "<br>" + formulas.game_weights()
            + "<br><b>Off</b>: every event and game counts once (same date window)."))
        self.meta_weights_btn.toggled.connect(lambda on: self._set_meta_view(weights=on))
        view_row.addWidget(self.meta_weights_btn)
        self.meta_include_mine = QPushButton("Show my decks")
        self.meta_include_mine.setObjectName("eloScaleBtn")
        self.meta_include_mine.setCheckable(True)
        self.meta_include_mine.setChecked(True)
        self.meta_include_mine.setFixedHeight(24)
        self.meta_include_mine.setToolTip("Add your ★ decks as rows")
        self.meta_include_mine.toggled.connect(self._on_show_my_decks)
        view_row.addWidget(self.meta_include_mine)
        self.meta_mine_basis = QComboBox()
        self.meta_mine_basis.setObjectName("metaCombo")
        self.meta_mine_basis.setFixedHeight(24)
        self.meta_mine_basis.addItem("scored with archetype", "blended")
        self.meta_mine_basis.addItem("scored on own games only", "own")
        self.meta_mine_basis.setToolTip(infotip.tip(
            "How your ★ decks are scored",
            "<b>With archetype</b>: your games adjust its Limitless archetype's strength.<br>"
            "<b>Own games only</b>: nothing borrowed from Limitless."))
        self.meta_mine_basis.currentIndexChanged.connect(lambda *_: self._populate_meta_tab())
        view_row.addWidget(self.meta_mine_basis)
        view_row.addStretch()
        self.meta_search = QLineEdit()
        self.meta_search.setObjectName("deckSearchInput")
        self.meta_search.setPlaceholderText("Search")
        self.meta_search.setClearButtonEnabled(True)
        self.meta_search.setFixedSize(170, 24)
        self.meta_search.setToolTip("Deck name, or a Pokémon in its icon or its lists")
        self.meta_search.textChanged.connect(lambda *_: self._filter_meta_rows(jump=True))
        self.meta_search.installEventFilter(self)  # Enter / Shift+Enter: next / previous match
        view_row.addWidget(self.meta_search)
        self.meta_filter_btn = QPushButton()
        self.meta_filter_btn.setObjectName("eloScaleBtn")
        self.meta_filter_btn.setCheckable(True)
        self.meta_filter_btn.setFixedHeight(24)
        self.meta_filter_btn.setIcon(self._funnel_icon())
        self.meta_filter_btn.setToolTip("Show only the decks that match the search")
        self.meta_filter_btn.toggled.connect(lambda *_: self._filter_meta_rows(jump=True))
        view_row.addWidget(self.meta_filter_btn)
        self._update_meta_filter_btn(None)
        vlayout.addLayout(view_row)

        self.meta_status = QLabel("Loading meta data…")
        self.meta_status.setStyleSheet("color: rgba(255,255,255,0.45); font-size: 10px;")
        vlayout.addWidget(self.meta_status)


        self.meta_views = QTabWidget()
        self.meta_views.setObjectName("deckTabs")
        self.meta_views.setDocumentMode(True)

        self.meta_arch_table = self._make_meta_table(
            ["#", "Deck", "Score", "Range", "Share", "Top cut", "Record", "Win %", "Converts", "Sources"],
            [40, None, 86, 170, 72, 80, 126, 70, 86, 74], sortable=True, stretch_last=False)
        self.meta_arch_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        # The range bars are cell widgets (no content width): pin the column so
        # the zoomed error bars get room.
        self.meta_arch_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.meta_arch_table.setColumnWidth(3, 150)
        self.meta_arch_table.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # click a deck, then type to jump
        self.meta_arch_table.installEventFilter(self)  # typing on the table jumps to a deck (_meta_type_jump)
        self.meta_arch_table.cellDoubleClicked.connect(lambda row, col: self._open_table_row_link(self.meta_arch_table, row))
        self._meta_row_delegate = MineRowDelegate(self.meta_arch_table)
        self.meta_arch_table.setItemDelegate(self._meta_row_delegate)
        self._meta_header_tips = [
                "Rank by Score. ~ = predicted (not enough games for a firm rank). ★ = your deck.",
                "Double-click a row to open the archetype on Limitless.<br>★ rows are your own decks.",
                infotip.tip(
                    "Expected win rate vs today's meta",
                    formulas.F + "Score = Σ share × matchup estimate" + formulas.END + "<br>"
                    + formulas.F + "matchup estimate = (k·θ + wins) / (k + games)" + formulas.END + "<br>"
                    + formulas.DIM + "θ = deck strength, fitted to all Limitless data with your weights."
                    + formulas.END),
                infotip.tip("90% range · tick = even",
                            "Range of the Score, even (50%) marked by the white tick. "
                            "A chevron means the range runs past the axis."),
                "<b>Share of the field</b> · English-legal unless Japan-only decks are shown<br>"
                + formulas.SHARE + "<br>" + formulas.event_weights(),
                "<b>Share of top finishes</b> (in-person + Japan)<br>" + formulas.TOP_CUT,
                "<b>W-L-T</b> · online events only, weighted (not raw counts)<br>" + formulas.event_weights()
                + "<br><span style='color:#8A97AA'>★ rows: your games, weighted by your Preferences.</span>",
                "Raw result rate under the selected tie rule · from the weighted record.",
                "<b>Top 32 conversion</b> (in-person only)<br>" + formulas.CONVERTS,
                "<span style='color:#6BB6E8'>●</span> Online<br>"
                "<span style='color:#FFD54F'>●</span> In-person<br>"
                "<span style='color:#EF7A9A'>●</span> Japan<br>"
                "<span style='color:#B39DDB'>★</span> Your games"]
        self._apply_meta_header_tips(True)
        self.meta_views.addTab(self.meta_arch_table, "Archetypes")

        self.meta_matrix = QTableWidget()
        self.meta_matrix.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.meta_matrix.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.meta_matrix.setShowGrid(False)
        self.meta_matrix.setIconSize(QSize(26, 26))
        self.meta_matrix.setStyleSheet(
            "QTableWidget { background: rgba(10,14,22,0.92); border: 1px solid rgba(255,255,255,0.08);"
            " border-radius: 8px; color: #EEF4FF; font-size: 11px; }"
            "QHeaderView { background: rgb(12,17,26); border: none; }"
            "QHeaderView::section { background: rgb(12,17,26); color: rgba(220,230,244,0.85);"
            " border: none; padding: 3px 8px; font-size: 11px; }"
            "QTableCornerButton::section { background: rgb(12,17,26); border: none; }")
        self.meta_matrix.setHorizontalHeader(IconHeader(Qt.Orientation.Horizontal, self.meta_matrix))
        self.meta_matrix.setVerticalHeader(IconHeader(Qt.Orientation.Vertical, self.meta_matrix))
        self.meta_matrix.setItemDelegate(MatchupCellDelegate(self.meta_matrix))
        self.meta_matrix.setMouseTracking(True)
        self.meta_matrix.viewport().setMouseTracking(True)
        # A click shows the same card as hovering (handy on a trackpad, or to re-open it).
        self.meta_matrix.cellClicked.connect(self._show_matchup_tip)
        matrix_view = QWidget()
        matrix_layout = QVBoxLayout(matrix_view)
        matrix_layout.setContentsMargins(0, 8, 0, 0)
        matrix_layout.setSpacing(6)
        matrix_layout.addWidget(self.meta_matrix, stretch=1)
        self.meta_matrix_legend = MatchupLegend()
        matrix_layout.addWidget(self.meta_matrix_legend)
        self.meta_views.addTab(matrix_view, "Matchups")
        self.meta_views.addTab(self._create_meta_trend_view(), "Trend")
        self.meta_views.addTab(self._create_meta_cards_view(), "Cards")
        self.meta_views.currentChanged.connect(self._on_meta_view_changed)
        vlayout.addWidget(self.meta_views, stretch=1)
        self._on_meta_view_changed(0)
        return outer

    def _refresh_meta_tab_data(self):
        self.meta_status.setText("Refreshing… (new events only; cached events are instant)")
        fetcher = MetaFetcher("limitless_standard", force=True)
        fetcher.data_ready.connect(self._on_decks_meta_data)
        fetcher.error.connect(lambda _s, msg: self.meta_status.setText(f"Refresh failed: {msg}"))
        self._meta_fetcher = fetcher
        _start_thread(fetcher)

    def _on_meta_tie_mode_changed(self, index):
        mode = self.meta_tie_combo.itemData(index)
        if hasattr(self, "prefs_tie_combo") and self.prefs_tie_combo.currentIndex() != index:
            self.prefs_tie_combo.blockSignals(True)
            self.prefs_tie_combo.setCurrentIndex(index)
            self.prefs_tie_combo.blockSignals(False)
        try:
            from app_settings import load_app_settings, save_app_settings
            settings = load_app_settings()
            settings["tie_mode"] = mode
            save_app_settings(settings)
        except Exception:
            pass
        from deck_analytics import set_tie_mode_cached
        set_tie_mode_cached(mode)
        self._populate_meta_tab()
        QTimer.singleShot(0, self.load_stats)  # your decks use the same tie rule

    def _meta_rate_posterior(self, w, l, t, prior_mean=0.5, strength=4.0):
        return win_rate_posterior(w, l, t, prior_mean=prior_mean, prior_strength=strength)

    @staticmethod
    def _beta_mean_sd(w, l, t, prior_mean=0.5, strength=4.0):
        """Posterior mean/sd only (closed form, no quantiles) - fast path for
        the thousands of matchup cells behind 'Vs field'."""
        from deck_analytics import tie_split
        tw, tl = tie_split(t)
        a = float(w or 0) + tw + prior_mean * strength
        b = float(l or 0) + tl + (1.0 - prior_mean) * strength
        n = a + b
        return a / n, math.sqrt(a * b / (n * n * (n + 1.0)))

    def _split_by_archetype(self, battles, meta_rows, key_of):
        """{archetype key: [battle copies with "frac"]}: each game split
        between its label and the card read (label_dist), so a doubtful label
        can't make a matchup look certain. key_of(deck name) -> key or None."""
        import label_dist
        sheet = self.limitless_standard_meta or {}
        label_dist.fill_card_ranked(battles, meta_rows, stamp=str(sheet.get("fetched_at") or ""))
        groups = {}
        for b in battles:
            if b.get("imported"):
                continue  # imported results have no opponent deck: overall record only
            for deck, share in label_dist.distribution(b.get("opponent"), b.get("source"), b.get("card_ranked")):
                key = key_of(deck)
                if key is not None and share > 0:
                    groups.setdefault(key, []).append(dict(b, frac=share))
        return groups

    @staticmethod
    def _scaled_group_records(detailed, groups, expansions):
        """{key: (wins, losses, ties)} for the split groups, all cells on the
        deck's one Kish scale (label_dist.kish_scale), so they sum to its
        effective sample instead of each claiming its own."""
        import label_dist
        cells = {k: [(battle_weight(b, expansions), b.get("frac", 1.0), b.get("result")) for b in g]
                 for k, g in groups.items()}
        return label_dist.scaled_cells(cells, [battle_weight(b, expansions) for b in detailed])

    def _my_deck_meta_rows(self, meta_rows, starred_only=True, use_weights=True):
        """Your decks as meta rows: weighted record + matchups vs meta archetypes
        (opponents mapped to Limitless archetypes; unmatched -> 'Other').
        mirror_id = the archetype the deck itself matches (its mirror)."""
        expansions = cached_expansions("en")
        other_key = next((r["id"] for r in meta_rows if str(r.get("deck", "")).lower() == "other"), None)

        def record(battles):
            if use_weights:
                return weighted_record(battles, expansions)
            out = {"win": 0.0, "tie": 0.0, "loss": 0.0}
            for b in battles:
                kind = str(b.get("result", "")).strip().lower()
                kind = "tie" if kind in ("tie", "draw") else ("win" if kind == "win" else "loss")
                out[kind] += float(b.get("frac", 1.0))
            return out["win"], out["loss"], out["tie"]
        match_cache = {}
        icons_by_deck = {a.get("deck_name"): a.get("deck_icons") or [] for a in (self.deck_analyses or [])}
        mine = []
        for deck_name, games, *_rest in self.db.get_deck_usage_stats(limit=None):
            if deck_name in self.ignored_decks or (starred_only and deck_name not in self.starred_decks):
                continue
            detailed = self.db.get_deck_battles_detailed(deck_name)
            ww, wl, wt = record(detailed)
            if ww + wl + wt <= 0:
                continue

            def ladder_frac(battles):
                """Share of the (weighted) games that were ladder, not Limitless tournament.
                Arceus League games at a high Elo count as tournament-like
                (leagues.elo_tournament_share: 0 at 1400, 1 from 1800)."""
                from leagues import elo_tournament_share
                ws = [(battle_weight(b, expansions) if use_weights else 1.0,
                       1.0 if b.get("is_tournament") else elo_tournament_share(game_rank(b)))
                      for b in battles]
                total = sum(w for w, _t in ws)
                return sum(w * (1.0 - tour) for w, tour in ws) / total if total > 0 else 1.0
            def key_of(opp):
                opp = opp or ""
                if opp not in match_cache:
                    hit = match_meta_row(opp, meta_rows)
                    match_cache[opp] = hit["row"]["id"] if hit else other_key
                return match_cache[opp]
            groups = self._split_by_archetype(detailed, meta_rows, key_of)
            mine.append({
                "id": f"you:{deck_name}", "deck": deck_name, "icons": icons_by_deck.get(deck_name, []),
                "is_mine": True, "wins": ww, "losses": wl, "ties": wt, "raw_games": games,
                "matchups": ({k: list(v) for k, v in self._scaled_group_records(detailed, groups, expansions).items()}
                             if use_weights else {k: list(record(v)) for k, v in groups.items()}),
                "ladder_frac": ladder_frac(detailed),
                "matchup_ladder_frac": {k: ladder_frac(v) for k, v in groups.items()},
                "sources": {"you": games}, "deck_url": None,
                "mirror_id": (match_meta_row(deck_name, meta_rows) or {}).get("row", {}).get("id"),
            })
        return mine

    def _on_show_my_decks(self, on):
        if hasattr(self, "meta_mine_basis"):
            self.meta_mine_basis.setVisible(on)
        self._populate_meta_tab()

    def _meta_sources(self):
        """The Data toggles that are on, in a fixed order (all three by default)."""
        return tuple(k for k in ALL_META_SOURCES if k in getattr(self, "_meta_source_set", set(ALL_META_SOURCES)))

    def _set_meta_sources(self, sources):
        self._meta_source_set = set(sources)
        for key, btn in getattr(self, "meta_source_buttons", {}).items():
            btn.setChecked(key in self._meta_source_set)

    def _toggle_meta_source(self, key):
        """A Data toggle: each source on or off; the last one can't be turned off."""
        sources = set(self._meta_sources()) ^ {key}
        if not sources:
            self.meta_source_buttons[key].setChecked(True)
            return
        self._set_meta_sources(sources)
        self._populate_meta_tab()

    def _set_meta_view(self, weights=None):
        if weights is not None:
            self._meta_use_weights = bool(weights)
        self._populate_meta_tab()

    def _meta_view_sheet(self):
        """The sheet for the Meta tab's Data / Custom weights choice. The
        default view is the regular sheet; others are re-assembled from the
        cached events (no downloads, a second or two with ~900 events) on a
        background thread and kept in memory. Returns "pending" while one is
        being built, None if it can't be built."""
        base = self.limitless_standard_meta or {}
        sources = self._meta_sources()
        use_weights = getattr(self, "_meta_use_weights", True)
        if sources == ALL_META_SOURCES and use_weights:
            return base
        key = (base.get("fetched_at"), sources, use_weights)
        cache = getattr(self, "_meta_view_cache", {})
        if key in cache:
            return cache[key]
        if getattr(self, "_meta_view_building", None) != key:
            from meta_sources import rebuild_meta_sheet
            self._meta_view_building = key
            self._meta_view_token = getattr(self, "_meta_view_token", 0) + 1
            fetcher = CallFetcher(self._meta_view_token, lambda: rebuild_meta_sheet(use_weights, sources))
            fetcher.done.connect(lambda token, result, k=key: self._meta_view_built(token, k, result))
            self._meta_view_fetcher = fetcher
            _start_thread(fetcher)
        return "pending"

    def _meta_view_built(self, token, key, result):
        if token != getattr(self, "_meta_view_token", 0):
            return  # another view was asked for meanwhile
        self._meta_view_building = None
        if isinstance(result, Exception) or result is None:
            if isinstance(result, Exception):
                print(f"Meta view rebuild failed: {result}")
            self._meta_view_cache = {key: None}
        else:
            result["fetched_at"] = key[0]
            self._meta_view_cache = {key: result}  # keep only the latest alternative view
        self._populate_meta_tab()

    def _deck_scores(self, data=None, use_weights=True):
        """Deck Scores (deck_score.py) for every archetype and all your
        non-ignored decks. Cached until the meta sheet, your games, the tie
        rule, your preferences or the deck flags change."""
        data = data if data is not None else (self.limitless_standard_meta or {})
        rows = list(data.get("rows") or [])
        if not rows:
            return {}, {}
        try:
            signature = self.db.data_signature()
        except Exception:
            signature = None
        try:
            prefs = os.path.getmtime(os.path.join(BASE_DIR, ".app_settings.json"))
        except OSError:
            prefs = None
        key = (id(data), data.get("fetched_at"), len(rows), signature, tie_mode(), prefs, tuple(self.ignored_decks),
               deck_archetypes_signature(), use_weights, self.meta_min_games.value() if hasattr(self, "meta_min_games") else 0)
        caches = getattr(self, "_score_caches", {})
        if key in caches:
            return caches[key]
        mine = self._my_deck_meta_rows(rows, starred_only=False, use_weights=use_weights)
        try:
            results, info = compute_scores(rows, mine, pilot_sd=data.get("pilot_sd"), min_meta_games=key[-1],
                                           strength=load_weights()["strength"] if use_weights else None)
        except Exception as e:
            print(f"Deck score error: {e}")
            results, info = {}, {}
        info["mine"] = {m["id"]: m for m in mine}
        # Two entries: the regular sheet (deck pages) and the Meta tab's view.
        caches = {k: v for k, v in caches.items() if k[0] == id(self.limitless_standard_meta or {})}
        caches[key] = (results, info)
        self._score_caches = caches
        return results, info

    SCORE_FLAG_PTS = 6.5  # Meta tab: * when the 90% range is wider than +/- this (near the prior-only width ~7)

    @classmethod
    def _score_is_uncertain(cls, res):
        return "low" in res and (res["high"] - res["low"]) * 50.0 > cls.SCORE_FLAG_PTS

    META_WEIGHTED_COLS = (4, 5, 7, 8)  # Share, Top cut, Win %, Converts

    def _apply_meta_header_tips(self, use_weights):
        table = getattr(self, "meta_arch_table", None)
        # Say what the numbers are: weighted while Custom weights is on.
        for col, plain in ((6, "Record"), (7, "Win %")):
            item = table.horizontalHeaderItem(col) if table is not None else None
            if item is not None:
                item.setText(f"Weighted {plain[0].lower()}{plain[1:]}" if use_weights else plain)
        for col, tip in enumerate(getattr(self, "_meta_header_tips", [])):
            item = table.horizontalHeaderItem(col) if table is not None else None
            if item is None or not tip:
                continue
            if use_weights and col in self.META_WEIGHTED_COLS:
                tip += "<br><span style='color:#FFD54F'>Weighted by your custom weights (Preferences).</span>"
            item.setToolTip(tip)

    @staticmethod
    def _rank_text(res, with_range=True):
        """'#28' when firmly ranked, '~#28' when predicted; '(#12–#40)' range."""
        if not res.get("rank"):
            return ""
        text = f"{'' if res.get('ranked') else '~'}#{res['rank']}"
        if with_range and res.get("rank_low") is not None:
            text += f" (#{res['rank_low']}–#{res['rank_high']})"
        return text

    def _score_brief(self, name, res, info, is_mine):
        """Short hover for a Score cell: the number, its range, rank and the
        odds it beats the field. Formulas live on the Score heading."""
        res = res.get("own_of", res)
        p = res["p_above_even"]
        summary = (f"<b>{name}</b> · {res['score'] * 100:.1f}"
                   + (f" · {self._rank_text(res, with_range=False)}" if res.get("rank") else "")
                   + "<br>" + (">99%" if p > 0.99 else "<1%" if p < 0.01 else f"{p * 100:.0f}%")
                   + " chance it beats the field")
        details = [f"Range {res['low'] * 100:.1f}–{res['high'] * 100:.1f}"
                   + (f" · likely #{res.get('rank_low')}–#{res.get('rank_high')}" if res.get("rank") else "")]
        if self._score_is_uncertain(res):
            details.append("Few games, so the range is wide")
        own = res.get("own") if is_mine else None
        if own:
            details.append(f"Your games only: {own['score'] * 100:.1f}")
        return infotip.tip(summary, "<br>".join(details))

    def _score_tooltip(self, name, res, info, is_mine):
        """Summary: score, rank, odds it beats the field. Details (on a
        longer hover): rank odds, how it's built, your games only."""
        p = res["p_above_even"]
        chance = ">99%" if p > 0.99 else "<1%" if p < 0.01 else f"{p * 100:.0f}%"
        summary = (f"<b>{name}</b> · Score <b>{res['score'] * 100:.1f}</b>"
                   + (f" · {self._rank_text(res, with_range=False)} of {info.get('ranked', 0)}" if res.get("rank") else "")
                   + f"<br>{chance} chance it beats the field")
        details = [formulas.head("Rank")]
        if res.get("rank"):
            details.append(f"{res.get('p_top5', 0) * 100:.0f}% chance it's top 5"
                           + (f" · {res['p_first'] * 100:.0f}% #1" if res.get("p_first", 0) >= 0.01 else ""))
        if not res.get("ranked") and info.get("n_needed"):
            details.append(f"Predicted until {info['n_needed']:.0f} weighted games ({res['eff_games']:.1f} so far)")
        details.append(f"{formulas.DIM}Likely #{res.get('rank_low')}–#{res.get('rank_high')} · score "
                       f"{_pct_range(res['low'], res['high'])} (90%){formulas.END}" if res.get("rank") else
                       f"{formulas.DIM}Score {_pct_range(res['low'], res['high'])} (90%){formulas.END}")
        details.append(formulas.head("How it's built"))
        details.append(f"Expected win rate vs today's meta · matchups seen for {res['coverage'] * 100:.0f}% of it")
        rows = (self.limitless_standard_meta or {}).get("rows") or []
        names = {r["id"]: r.get("deck", r["id"]) for r in rows}
        archetype = names.get(res.get("mirror_id")) if is_mine else None
        details.append(formulas.score(res, info, is_mine, names, archetype))
        own = res.get("own") if is_mine else None
        if own:
            details.append(formulas.head("Your games only"))
            details.append(f"{own['score'] * 100:.1f} · range {_pct_range(own['low'], own['high'])}"
                           + (f" · {self._rank_text(own)}" if own.get("rank") else ""))
            details.append(formulas.own_score(own, info))
        if is_mine:
            details.append(f"{formulas.DIM}Your games include your piloting and ladder opponents.{formulas.END}")
        return infotip.tip(summary, "<br>".join(details))

    def _populate_meta_tab(self):
        self._populate_meta_rows()
        self._filter_meta_rows()

    @staticmethod
    def _meta_search_text(row):
        """(name, icon Pokemon, Pokemon in the lists, other cards) for the search, casefolded."""
        icons = " ".join(str(i).replace("-", " ") for i in row.get("icons") or [])
        cards = row.get("cards") or []
        pokemon = " | ".join(c.get("name", "") for c in cards if c.get("cat") == "P")
        others = " | ".join(c.get("name", "") for c in cards if c.get("cat") != "P")
        return (row.get("deck", "").casefold(), icons.casefold(), pokemon.casefold(), others.casefold())

    @staticmethod
    def _meta_search_rank(fields, query):
        """How well a row matches (lower is better), None for no match.
        Deck name first (starts with it, then a word starts with it, then
        anywhere: "ninja" is Mega Greninja), then its icon Pokemon, then the
        Pokemon in its lists, then its other cards. Matching inside a word
        and the lists need 3+ letters, so one key doesn't match everything."""
        if not fields:
            return None
        name, icons, pokemon, others = (tuple(fields) + ("", "", ""))[:4]
        inside = len(query) >= 3

        def found(text):
            words = [w for w in re.split(r"[\s'|-]+", text) if w]
            return any(w.startswith(query) for w in words) or (inside and query in text)

        if name.startswith(query):
            return 0
        if any(w.startswith(query) for w in re.split(r"[\s'-]+", name) if w):
            return 1
        if inside and query in name:
            return 2
        if found(icons):
            return 3
        if inside and found(pokemon):
            return 4
        if inside and found(others):
            return 5
        return None

    def _funnel_icon(self):
        dpr = max(1.0, self.devicePixelRatioF())
        pix = QPixmap(round(14 * dpr), round(14 * dpr))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(226, 235, 246, 210))
        painter.drawPolygon([QPointF(1.5, 2.5), QPointF(12.5, 2.5), QPointF(8.2, 7.6), QPointF(8.2, 12),
                             QPointF(5.8, 10.8), QPointF(5.8, 7.6)])
        painter.end()
        return QIcon(pix)

    def _update_meta_filter_btn(self, matches):
        """The filter button shows how many decks match (and is off without a search)."""
        btn = self.meta_filter_btn
        btn.setEnabled(matches is not None)
        btn.setText(f" {matches}" if matches is not None else "")
        if matches is None and btn.isChecked():
            btn.blockSignals(True)
            btn.setChecked(False)
            btn.blockSignals(False)

    def _filter_meta_rows(self, jump=False):
        """Meta → Archetypes search. While there's a search the matches move to
        the top in order (deck name > Pokemon > cards, then by Score) and the
        best one is highlighted; Enter steps to the next (_meta_search_next).
        The filter button hides the rest. Clearing restores the column sort."""
        table, search = getattr(self, "meta_arch_table", None), getattr(self, "meta_search", None)
        if table is None or search is None:
            return
        query = search.text().strip().casefold()
        header = table.horizontalHeader()
        if query and getattr(self, "_meta_sort_before_search", None) is None:
            self._meta_sort_before_search = (header.sortIndicatorSection(), header.sortIndicatorOrder())
        sorting = table.isSortingEnabled()
        table.setSortingEnabled(False)  # or every setData below re-sorts the rows mid-loop
        hits = 0
        for row in range(table.rowCount()):
            item, rank_item = table.item(row, 1), table.item(row, 0)
            if item is None:
                continue
            fields = item.data(META_SEARCH_ROLE)
            rank = self._meta_search_rank(fields, query) if query else None
            hits += rank is not None
            item.setData(META_MATCH_ROLE, rank)
            if query:  # sort key while searching: match tier, then Score rank
                score_rank = rank_item.data(Qt.ItemDataRole.UserRole) if rank_item else 9999
                item.setData(Qt.ItemDataRole.UserRole, (99 if rank is None else rank, score_rank or 9999))
            elif fields:
                item.setData(Qt.ItemDataRole.UserRole, fields[0])  # the deck-name sort again
        if query:
            header.setSortIndicatorShown(False)
            table.sortItems(1, Qt.SortOrder.AscendingOrder)
        elif getattr(self, "_meta_sort_before_search", None) is not None:
            section, order = self._meta_sort_before_search
            self._meta_sort_before_search = None
            header.setSortIndicatorShown(True)
            if not 0 <= section < table.columnCount():  # never header-sorted: back to the Score order (#)
                section, order = 0, Qt.SortOrder.AscendingOrder
            table.sortItems(section, order)
        table.setSortingEnabled(sorting)
        filtering = bool(query) and self.meta_filter_btn.isChecked()
        for row in range(table.rowCount()):
            item = table.item(row, 1)
            table.setRowHidden(row, filtering and (item is None or item.data(META_MATCH_ROLE) is None))
        self._update_meta_filter_btn(hits if query else None)
        if not query:
            return
        if not hits:
            table.clearSelection()
        elif jump:
            self._meta_select_row(0)  # the best match is now the top row

    META_TYPE_PAUSE_S = 1.0  # typing on the table: a longer pause starts a new word

    def _meta_type_jump(self, text):
        """Typing on the table (not in the search box): jump to the best-matching
        deck where it is - nothing moves or hides. Letters typed together build
        one word ("dr" -> Dragapult); after a pause it starts over."""
        now = time.monotonic()
        if now - getattr(self, "_meta_typed_at", 0.0) > self.META_TYPE_PAUSE_S:
            self._meta_typed = ""
        self._meta_typed = getattr(self, "_meta_typed", "") + text.casefold()
        self._meta_typed_at = now
        query = self._meta_typed.strip()
        table = self.meta_arch_table
        best = None
        for row in range(table.rowCount()):
            item = table.item(row, 1)
            if item is None or table.isRowHidden(row):
                continue
            rank = self._meta_search_rank(item.data(META_SEARCH_ROLE), query) if query else None
            if rank is not None and (best is None or rank < best[0]):
                best = (rank, row)
        if best is not None:
            table.selectRow(best[1])
            table.scrollToItem(table.item(best[1], 1), QAbstractItemView.ScrollHint.PositionAtCenter)

    def _meta_select_row(self, row):
        table = self.meta_arch_table
        table.selectRow(row)
        table.scrollToItem(table.item(row, 1), QAbstractItemView.ScrollHint.EnsureVisible)

    def _meta_search_next(self, step=1):
        """Enter in the search: highlight the next matching deck (Shift+Enter: back), wrapping round."""
        table = self.meta_arch_table
        rows = [r for r in range(table.rowCount())
                if table.item(r, 1) is not None and table.item(r, 1).data(META_MATCH_ROLE) is not None]
        if not rows:
            return
        current = table.selectionModel().selectedRows()
        at = current[0].row() if current else None
        index = (rows.index(at) + step) % len(rows) if at in rows else 0
        self._meta_select_row(rows[index])

    def _populate_meta_rows(self):
        if not hasattr(self, "meta_arch_table"):
            return
        data = self._meta_view_sheet()
        if data == "pending":
            self.meta_status.setText("Building this view from the event cache…")
            return
        if data is None:
            self.meta_status.setText("This view is built from the event cache - press ↻ Refresh once to create it.")
            data = self.limitless_standard_meta or {}
        rows = list(data.get("rows") or [])
        self._meta_tab_dirty = False
        if not rows:
            self.meta_status.setText("No meta data yet - press ↻ Refresh.")
            return
        use_weights = getattr(self, "_meta_use_weights", True)
        include_jp = self._meta_sources() == ("japan",)
        min_games = self.meta_min_games.value()
        share_key = "share" if include_jp else "share_en"
        rows = [r for r in rows if (r.get(share_key) or 0) > 0]
        rows.sort(key=lambda r: -(r.get(share_key) or 0))
        by_key = {r["id"]: r for r in rows}

        def overall(r):
            return self._meta_rate_posterior(r.get("wins"), r.get("losses"), r.get("ties"))

        scores, score_info = self._deck_scores(data, use_weights)
        focus = getattr(self, "_meta_focus_deck", None)
        mine = ([m for m in score_info.get("mine", {}).values() if m["deck"] in self.starred_decks or m["deck"] == focus]
                if self.meta_include_mine.isChecked() else [])

        mode_name = TIE_MODES[tie_mode()][0]
        events = data.get("events") or {}
        exp = ((data.get("expansions") or {}).get("en") or [{}])[0]
        fetched = data.get("fetched_at")
        total_events = sum(int(events.get(k, 0) or 0) for k in ("online", "in_person", "japan"))
        pending = int((self.limitless_standard_meta or {}).get("pending") or 0)
        self.meta_status.setText(
            f"{len(rows)} archetypes · {total_events:,} events"
            + (f" · {data['decklists']:,} decklists" if data.get("decklists") else "")
            + f" · updated {_ago(fetched)}"
            + (f" · {pending} newer events loading in the background" if pending else "")
            + ("" if score_info.get("ranked") else " · no Score: Japan publishes placings only"))
        self.meta_status.setToolTip(
            f"<b>Events</b>: {events.get('online', 0)} online · {events.get('in_person', 0)} in-person"
            + (f" ({data.get('in_person_records')} with results)" if data.get("in_person_records") else "")
            + f" · {events.get('japan', 0)} Japan<br>"
            f"<b>Format</b>: {exp.get('name', '?')} · <b>ties</b>: {mode_name}<br>"
            + (f"Sorted by Score · {score_info.get('ranked', 0)} decks firmly ranked<br>" if score_info.get("ranked") else "")
            + ("Custom weights on (Preferences)." if use_weights else "Raw data (custom weights off)."))
        self._apply_meta_header_tips(use_weights)

        table = self.meta_arch_table
        sorting = table.isSortingEnabled()
        table.setSortingEnabled(False)
        table.setUpdatesEnabled(False)  # one repaint at the end, not one per cell
        # Ranked decks by Score first (yours included once they have enough
        # games), then the rest by share.
        pool = mine + rows[:80]

        own_basis = (getattr(self, "meta_mine_basis", None) is not None
                     and self.meta_mine_basis.currentData() == "own")

        def score_for(r):
            res = scores.get(r["id"]) or {}
            if r.get("is_mine") and own_basis and res.get("own"):
                return dict(res["own"], eff_games=res.get("eff_games", 0), qualifies=res.get("qualifies"),
                            needs=res.get("needs"), mirror_id=res.get("mirror_id"), is_mine=True, own_of=res)
            return res

        def order(r):
            # Everything with a Score in Score order (ranked or not - an
            # unranked deck just shows no rank number); rows without match
            # records (placings only) last, by share.
            res = score_for(r)
            if res and res.get("eff_games", 0) > 0:
                return (0, -res["score"], 0 if r.get("is_mine") else 1)
            return (1, -(r.get(share_key) or 0), 0)
        shown = sorted(pool, key=order)
        table.setRowCount(0)
        table.setRowCount(len(shown))
        # One zoomed axis for every Range bar: par +/- 8 points (a 16-point window,
        # about 6x the old 0-100 scale), so the error bars are readable and
        # comparable. Wider ranges end in a chevron at the edge.
        par = score_info.get("par", 0.5)
        range_axis = range_domain([par - 0.08, par + 0.08], pad=0.0, min_span=0.16, step=0.01)
        if table.horizontalHeaderItem(3) is not None:
            table.horizontalHeaderItem(3).setToolTip(infotip.tip(
                "90% range · tick = even",
                f"Zoomed axis {range_axis[0] * 100:.0f}–{range_axis[1] * 100:.0f}%, ticks every 5 points; "
                f"white tick = even ({par * 100:.1f}%). A chevron means the range runs past the axis."))
        for i, r in enumerate(shown):
            link = r.get("deck_url")
            is_mine = bool(r.get("is_mine"))
            res = score_for(r)
            table.setRowHeight(i, 40)
            share = r.get(share_key) or 0.0
            rank = res.get("rank")
            rank_label = (("" if res.get("ranked") else "~") + str(rank)) if rank else ""
            self._set_meta_item(table, i, 0, f"★{rank_label}" if is_mine else rank_label,
                                accent="#B39DDB" if is_mine else None, muted=not res.get("ranked") and not is_mine,
                                sort_value=rank or 9999, link=link)
            if rank:
                table.item(i, 0).setToolTip(
                    f"{'Rank' if res.get('ranked') else 'Predicted'} #{rank} (likely #{res.get('rank_low')}–"
                    f"#{res.get('rank_high')})" + ("" if res.get("ranked") else " · needs more games"))
            table.item(i, 0).setData(MINE_ROLE, is_mine)
            basis = "own games" if (is_mine and own_basis) else "with archetype"
            self._set_meta_deck_cell(table, i, 1, r.get("deck", ""), r.get("icons", []),
                                     subtitle=(f"{r.get('raw_games', 0)} games · {basis}" if is_mine else None),
                                     sort_value=r.get("deck", "").lower(), link=link, mine=is_mine)
            table.item(i, 1).setData(META_SEARCH_ROLE, self._meta_search_text(r))
            # Score + its range
            if res and res.get("eff_games", 0) > 0:
                sc = res["score"]
                sacc = self._confidence_accent(res["p_above_even"])
                wide = self._score_is_uncertain(res)
                half = (res["high"] - res["low"]) * 50.0
                self._set_meta_item(table, i, 2, f"{sc * 100:.1f} ±{half:.1f}",
                                    accent=sacc, sort_value=sc, link=link)
                tip = self._score_brief(r.get("deck", ""), res, score_info, is_mine)
                table.item(i, 2).setToolTip(tip)
                bar_wrap = QWidget()
                bar_layout = QHBoxLayout(bar_wrap)
                bar_layout.setContentsMargins(6, 0, 6, 0)
                bar = RangeBar(res["low"], sc, res["high"], sacc, height=16, par=res.get("par", 0.5),
                               domain=range_axis, uncertain=wide)
                bar.setToolTip(tip)
                bar_layout.addWidget(bar)
                table.setCellWidget(i, 3, bar_wrap)
                self._set_meta_item(table, i, 3, "", sort_value=res["low"], link=link)
            else:
                self._set_meta_item(table, i, 2, "", muted=True, sort_value=-1, link=link)
                self._set_meta_item(table, i, 3, "", muted=True, sort_value=-1, link=link)
            if is_mine:
                self._set_meta_item(table, i, 4, "", muted=True, sort_value=-1)
                self._set_meta_item(table, i, 5, "", muted=True, sort_value=-1)
            else:
                self._set_meta_item(table, i, 4, f"{share:.1f}%", sort_value=share, link=link)
                # Same field as Share: English views compare against in-person top cuts only.
                top = r.get("top_share") if share_key == "share" else r.get("top_share_en", r.get("top_share"))
                self._set_meta_item(table, i, 5, f"{top:.1f}%" if top else "", muted=not top, sort_value=top or 0, link=link)
            w, l, t = (float(r.get(k) or 0) for k in ("wins", "losses", "ties"))
            games = w + l + t
            if games < (1 if is_mine else max(1, min_games)):
                for col in (6, 7):
                    self._set_meta_item(table, i, col, "", muted=True, sort_value=-1, link=link)
            else:
                rate = result_rate(w, l, t)
                # Show games actually played; the weighted sums (used for Win %
                # and the Score) are in the hover.
                raw = (r.get("raw_wins"), r.get("raw_losses"), r.get("raw_ties"))
                shown = raw if not is_mine and raw[0] is not None else (w, l, t)
                self._set_meta_item(table, i, 6, "-".join(f"{v:,.0f}" for v in shown),
                                    sort_value=sum(shown), link=link)
                rec_item = table.item(i, 6)
                if rec_item is not None:
                    rec_item.setToolTip(
                        f"{r.get('raw_games', 0)} of your games" + (" (weighted)" if use_weights else "")
                        if is_mine else
                        f"{r.get('raw_games', 0):,} games played"
                        + (f" · weighted {w:,.0f}-{l:,.0f}-{t:,.0f}" if use_weights else ""))
                self._set_meta_item(table, i, 7, f"{rate * 100:.1f}%", sort_value=rate, link=link)
            conv = (scores.get(r["id"]) or {}).get("conversion")
            if conv and not is_mine:
                p1 = conv["p_above_1"]
                cacc = self.WINNING if p1 >= 0.8 else self.LOSING if p1 <= 0.2 else self.UNCLEAR
                self._set_meta_item(table, i, 8, f"{conv['mean']:.2f}×", accent=cacc, sort_value=conv["mean"], link=link)
                table.item(i, 8).setToolTip(
                    f"Makes Top 32 {conv['mean']:.2f}× as often as its share predicts "
                    f"({conv['low']:.2f}–{conv['high']:.2f}×) · {conv['top32']:.0f} of {conv['day2']:.0f} Day 2 finishes")
            else:
                self._set_meta_item(table, i, 8, "", muted=True, sort_value=-1, link=link)
            src = r.get("sources") or {}
            if is_mine:
                dots = "<span style='color:#B39DDB'>★</span>"
            else:
                dots = "".join(f"<span style='color:{c if src.get(k) else 'rgba(255,255,255,0.12)'}'>●</span>"
                               for k, c in (("online", "#6BB6E8"), ("in_person", "#FFD54F"), ("japan", "#EF7A9A")))
            lbl = QLabel(dots)
            lbl.setTextFormat(Qt.TextFormat.RichText)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("background: transparent; font-size: 13px; letter-spacing: 3px;")
            lbl.setToolTip("Your own games" if is_mine else
                           f"Seen in {src.get('online', 0)} online · {src.get('in_person', 0)} in-person · "
                           f"{src.get('japan', 0)} Japan events")
            table.setCellWidget(i, 9, lbl)
            self._set_meta_item(table, i, 9, "", sort_value=sum(1 for k in ("online", "in_person", "japan") if src.get(k)))
        table.setSortingEnabled(sorting)
        table.setSortingEnabled(sorting)
        table.setUpdatesEnabled(True)
        # The matrix is built only when its view is opened (lazy). It gets ALL
        # your decks; which ones show is the matrix's own choice (Decks…).
        all_mine = sorted(score_info.get("mine", {}).values(), key=lambda m: -(m.get("raw_games") or 0))
        self._meta_matrix_args = (rows, by_key, min_games, all_mine)
        self._meta_matrix_dirty = True
        if self.meta_views.currentIndex() == 1:
            self._ensure_meta_matrix()
        self._meta_cards_rows = [r for r in rows if r.get("cards")]
        self._meta_cards_dirty = True
        if self.meta_views.currentIndex() == 3:
            self._ensure_meta_cards()

    def _on_meta_view_changed(self, index):
        """The matchup matrix is opt-in: built and its size control shown only
        when the Matchups view is selected."""
        matrix = index == 1
        self.meta_matrix_size_label.setVisible(matrix)
        self.meta_matrix_size.setVisible(matrix)
        self.meta_matrix_pick.setVisible(matrix)
        for btn in list(self.meta_matrix_period_btns.values()) + [self.meta_matrix_export]:
            btn.setVisible(matrix)
        if matrix:
            self._ensure_meta_matrix()
        if index == 2 and not getattr(self, "_trend_loaded", False):
            self._trend_loaded = True
            self._trend_fetch(breakdown=True)
        if index == 3:
            self._ensure_meta_cards()

    # ── Meta → Cards (card usage from public decklists) ───────────────────
    def _create_meta_cards_view(self):
        view = QWidget()
        outer = QVBoxLayout(view)
        outer.setContentsMargins(0, 8, 0, 0)
        outer.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(8)

        def label(text):
            lbl = QLabel(text)
            lbl.setStyleSheet("color: rgba(255,255,255,0.6); font-size: 11px;")
            return lbl
        row.addWidget(label("Archetype:"))
        self.cards_arch_combo = QComboBox()
        self.cards_arch_combo.setObjectName("metaCombo")
        self.cards_arch_combo.setFixedHeight(28)
        self.cards_arch_combo.setMinimumWidth(260)
        self.cards_arch_combo.setMaxVisibleItems(25)
        self.cards_arch_combo.currentIndexChanged.connect(lambda *_: self._populate_meta_cards())
        row.addWidget(self.cards_arch_combo)
        row.addSpacing(10)
        row.addWidget(label("Compare with:"))
        self.cards_list_combo = QComboBox()
        self.cards_list_combo.setObjectName("metaCombo")
        self.cards_list_combo.setFixedHeight(28)
        self.cards_list_combo.setMinimumWidth(200)
        self.cards_list_combo.setToolTip(infotip.tip(
            "Compare with one of your lists",
            "Add a list in PTCGL: Decks → Export → Copy to clipboard while the monitor runs. "
            "Picking a list also picks the archetype closest to it."))
        self.cards_list_combo.currentIndexChanged.connect(self._on_cards_list_changed)
        row.addWidget(self.cards_list_combo)
        row.addSpacing(10)
        self.cards_hide_rare = QPushButton("Hide under 10%")
        self.cards_hide_rare.setObjectName("eloScaleBtn")
        self.cards_hide_rare.setCheckable(True)
        self.cards_hide_rare.setChecked(True)
        self.cards_hide_rare.setFixedHeight(24)
        self.cards_hide_rare.setToolTip("Hide cards played in fewer than 10% of the lists (your own cards always show).")
        self.cards_hide_rare.toggled.connect(lambda *_: self._populate_meta_cards())
        row.addWidget(self.cards_hide_rare)
        row.addStretch()
        outer.addLayout(row)

        self.cards_summary = QLabel("")
        self.cards_summary.setTextFormat(Qt.TextFormat.RichText)
        self.cards_summary.setWordWrap(True)
        self.cards_summary.setStyleSheet("color: rgba(236,242,252,0.8); font-size: 11px;")
        outer.addWidget(self.cards_summary)

        self.cards_table = self._make_meta_table(
            ["Card", "Type", "Played in", "Copies", "Usual", "Yours", "±"],
            [None, 76, 86, 70, 64, 64, 56], sortable=True, stretch_last=False)
        self.cards_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, tip in enumerate([
                "Double-click a card to open it on Limitless.",
                "Pokémon · Trainer · Energy",
                infotip.tip("Share of lists that play it",
                            "Weighted by format age (the current set counts most).<br>"
                            "<b>core</b> ≥ 90% · <b>common</b> ≥ 50% · <b>tech</b> below"),
                "Average copies in the lists that play it",
                "The usual count: average copies rounded, for cards in at least half the lists",
                "Copies in your selected list",
                "Your copies minus the usual count"]):
            self.cards_table.horizontalHeaderItem(col).setToolTip(tip)
        self.cards_table.cellDoubleClicked.connect(lambda r, c: self._open_table_row_link(self.cards_table, r))
        outer.addWidget(self.cards_table, stretch=1)
        return view

    def _ensure_meta_cards(self):
        if not getattr(self, "_meta_cards_dirty", True) and self.cards_arch_combo.count():
            self._fill_cards_lists()  # new exports show up without a meta refresh
            self._populate_meta_cards()
            return
        self._meta_cards_dirty = False
        rows = sorted(getattr(self, "_meta_cards_rows", None) or [],
                      key=lambda r: -(r.get("share_en") or r.get("share") or 0))
        self._cards_by_id = {r["id"]: r for r in rows}
        combo = self.cards_arch_combo
        current = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        for r in rows:
            combo.addItem(f"{r['deck']}   ·   {r.get('lists', 0):,} lists", r["id"])
        index = combo.findData(current) if current else -1
        combo.setCurrentIndex(max(0, index))
        combo.blockSignals(False)
        first_time = self._fill_cards_lists()
        if current is None and first_time:
            self._on_cards_list_changed()  # start on the archetype closest to your newest list
        else:
            self._populate_meta_cards()

    def _fill_cards_lists(self):
        """Your decklists in the Compare combo. True when this is the first
        fill and it picked your newest list."""
        try:
            from decklists import all_decklists
            lists = all_decklists()
        except Exception:
            lists = []
        self._cards_lists = {e["id"]: e for e in lists}
        combo = self.cards_list_combo
        first = combo.count() == 0
        current = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("No list", None)
        for e in lists:
            combo.addItem(f"{e['name']}  ({(e.get('captured_at') or '')[:10]})", e["id"])
        index = (1 if lists else 0) if first else max(0, combo.findData(current))
        combo.setCurrentIndex(index)
        combo.blockSignals(False)
        return first and index == 1

    def _on_cards_list_changed(self, *_):
        """Picking a list jumps to the archetype closest to it."""
        entry = (getattr(self, "_cards_lists", {}) or {}).get(self.cards_list_combo.currentData())
        if entry:
            best = card_usage.best_archetype(list(getattr(self, "_cards_by_id", {}).values()),
                                             card_usage.parse_list(entry.get("text")))
            index = self.cards_arch_combo.findData(best["id"]) if best else -1
            if index >= 0 and index != self.cards_arch_combo.currentIndex():
                self.cards_arch_combo.setCurrentIndex(index)  # repopulates
                return
        self._populate_meta_cards()

    def _populate_meta_cards(self):
        import html as _html
        esc = _html.escape
        table = self.cards_table
        row = (getattr(self, "_cards_by_id", {}) or {}).get(self.cards_arch_combo.currentData())
        table.setSortingEnabled(False)
        table.setRowCount(0)
        if not row:
            self.cards_summary.setText("No card data yet - press ↻ Refresh. Card usage comes from the decklists "
                                       "published with online events and in-person Day 2 standings.")
            return
        entry = (getattr(self, "_cards_lists", {}) or {}).get(self.cards_list_combo.currentData())
        mine = card_usage.parse_list(entry.get("text")) if entry else None
        result = card_usage.compare(row.get("cards"), mine)
        hide = self.cards_hide_rare.isChecked()
        shown = [c for c in result if not hide or c["incl"] >= 10.0 or c["mine"]]
        info = card_usage.summary(result)
        text = f"<b>{esc(row['deck'])}</b> · {row.get('lists', 0):,} lists · {info['core']} core cards"
        tip = "Decklists from online events and in-person Day 2, weighted by format age."
        if mine is not None:
            match = card_usage.similarity(row.get("cards"), mine)
            text += f" · yours: <b>{match * 100:.0f}%</b> typical"
            if info["missing_core"]:
                text += f" · <span style='color:#EF5350'>{len(info['missing_core'])} core missing</span>"
                tip += "<br><b>Missing core:</b> " + ", ".join(esc(c["name"]) for c in info["missing_core"])
            if info["unusual"]:
                text += f" · <span style='color:#F9A825'>{len(info['unusual'])} rare picks</span>"
                tip += "<br><b>Rare picks:</b> " + ", ".join(esc(c["name"]) for c in info["unusual"])
        self.cards_summary.setText(text)
        self.cards_summary.setToolTip(tip)
        role_color = {"core": "#EEF4FF", "common": "#6BB6E8", "tech": "#9BA8BC", "only yours": "#B39DDB"}
        table.setUpdatesEnabled(False)
        table.setRowCount(len(shown))
        for i, c in enumerate(shown):
            link = (f"https://limitlesstcg.com/cards/{c['set']}/{c['number']}"
                    if c.get("set") and c.get("number") else None)
            table.setRowHeight(i, 28)
            self._set_meta_item(table, i, 0, c["name"], accent=role_color.get(c["role"]),
                                align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                                sort_value=c["name"].lower(), link=link)
            table.item(i, 0).setToolTip(f"<b>{esc(c['name'])}</b> · {c['role']}"
                                        + (f" · {c['set']} {c['number']}" if c.get("set") else ""))
            self._set_meta_item(table, i, 1, card_usage.CAT_NAMES.get(c["cat"], c["cat"]), muted=True,
                                sort_value="PTE".find(c["cat"]), link=link)
            self._set_meta_item(table, i, 2, f"{c['incl']:.0f}%" if c["incl"] else "–",
                                accent=role_color.get(c["role"]), muted=not c["incl"], sort_value=c["incl"], link=link)
            self._set_meta_item(table, i, 3, f"{c['avg']:.1f}" if c["avg"] else "–", muted=not c["avg"],
                                sort_value=c["avg"], link=link)
            self._set_meta_item(table, i, 4, str(c["typical"]) if c["typical"] else "–", muted=not c["typical"],
                                sort_value=c["typical"], link=link)
            if c["mine"] is None:
                for col in (5, 6):
                    self._set_meta_item(table, i, col, "", muted=True, sort_value=0, link=link)
                continue
            missing_core = c["role"] == "core" and not c["mine"]
            self._set_meta_item(table, i, 5, str(c["mine"]) if c["mine"] else "–",
                                accent="#EF5350" if missing_core else None, muted=not c["mine"],
                                sort_value=c["mine"], link=link)
            diff = c["diff"]
            self._set_meta_item(table, i, 6, f"{diff:+d}" if diff else "", sort_value=diff,
                                accent="#EF5350" if missing_core else "#F9A825" if diff else None, link=link)
        table.setUpdatesEnabled(True)
        table.setSortingEnabled(True)

    def _ensure_meta_matrix(self):
        if not getattr(self, "_meta_matrix_dirty", False) or not getattr(self, "_meta_matrix_args", None):
            return
        self._meta_matrix_dirty = False
        self.meta_matrix.setUpdatesEnabled(False)
        try:
            self._populate_meta_matrix(*self._meta_matrix_args)
        finally:
            self.meta_matrix.setUpdatesEnabled(True)

    # ── Meta → Trend (from our cached Limitless events, meta_trend.py) ────
    TREND_DEFAULTS = {"period": "set", "sources": ["online", "in_person"], "min_players": 32, "mode": "share",
                      "stacked": False, "view": "chart", "smooth": True, "selected": None}

    def _create_meta_trend_view(self):
        saved = load_app_settings().get("meta_trend")
        self._trend = dict(self.TREND_DEFAULTS, **(saved if isinstance(saved, dict) else {}))
        self._trend["sources"] = meta_trend.source_keys(self._trend.get("sources")) or list(meta_trend.SOURCES)
        self._trend_slots = {}
        self._trend_archetypes = []
        self._trend_result = None

        view = QWidget()
        outer = QVBoxLayout(view)
        outer.setContentsMargins(0, 8, 0, 0)
        outer.setSpacing(8)

        def toggle(text, tip, checked, slot):
            btn = QPushButton(text)
            btn.setObjectName("eloScaleBtn")
            btn.setCheckable(True)
            btn.setChecked(checked)
            btn.setFixedHeight(24)
            btn.setToolTip(tip)
            btn.clicked.connect(slot)
            return btn

        def caption(text):
            lbl = QLabel(text)
            lbl.setStyleSheet("color: rgba(255,255,255,0.6); font-size: 11px;")
            return lbl

        bar = QHBoxLayout()
        bar.setSpacing(4)
        bar.addWidget(caption("Period:"))
        self._trend_period_btns = {}
        for key, text, tip in (("2w", "2W", "Last 14 days"), ("1m", "1M", "Last 30 days"), ("3m", "3M", "Last 90 days"),
                               ("set", "This set", "Since the current expansion's release")):
            btn = toggle(text, tip, self._trend["period"] == key, lambda _c=False, k=key: self._trend_set(period=k))
            self._trend_period_btns[key] = btn
            bar.addWidget(btn)
        bar.addSpacing(12)
        self._trend_source_btns = {}
        for key, text in meta_trend.SOURCES.items():
            btn = toggle(text, "play.limitlesstcg.com online events" if key == "online"
                         else "Regionals and other in-person events (whole field)", key in self._trend["sources"],
                         lambda _c=False: self._trend_set(sources=[k for k, b in self._trend_source_btns.items()
                                                                   if b.isChecked()]))
            self._trend_source_btns[key] = btn
            bar.addWidget(btn)
        bar.addSpacing(8)
        bar.addWidget(caption("Min players:"))
        self._trend_min = QSpinBox()
        self._trend_min.setRange(0, 4000)
        self._trend_min.setSingleStep(16)
        self._trend_min.setValue(int(self._trend["min_players"]))
        self._trend_min.setFixedWidth(76)
        self._trend_min.setStyleSheet(SPIN_STYLE)
        self._trend_min.setToolTip("Leave out events smaller than this.")
        self._trend_min.editingFinished.connect(lambda: self._trend_set(min_players=self._trend_min.value()))
        bar.addWidget(self._trend_min)
        bar.addStretch()
        self._trend_mode_btns = {}
        for key, text, tip in (("share", "% Share", "Share among the chosen decks each day (like TrainerHill)"),
                               ("count", "Count", "Players per day")):
            btn = toggle(text, tip, self._trend["mode"] == key, lambda _c=False, k=key: self._trend_set(mode=k))
            self._trend_mode_btns[key] = btn
            bar.addWidget(btn)
        bar.addSpacing(6)
        self._trend_stack_btns = {}
        for key, text in ((False, "Lines"), (True, "Stacked")):
            btn = toggle(text, "Overlaid lines" if not key else "Stacked areas", self._trend["stacked"] == key,
                         lambda _c=False, k=key: self._trend_set(stacked=k))
            self._trend_stack_btns[key] = btn
            bar.addWidget(btn)
        bar.addSpacing(6)
        self._trend_smooth_btn = toggle("7-day", "Smooth: each day shows the 7 days up to it", self._trend["smooth"],
                                        lambda on: self._trend_set(smooth=bool(on)))
        bar.addWidget(self._trend_smooth_btn)
        bar.addSpacing(6)
        self._trend_view_btns = {}
        for key, text in (("chart", "Chart"), ("table", "Table")):
            btn = toggle(text, "Trend chart" if key == "chart" else "Summary table", self._trend["view"] == key,
                         lambda _c=False, k=key: self._trend_set(view=k))
            self._trend_view_btns[key] = btn
            bar.addWidget(btn)
        bar.addSpacing(6)
        site = QPushButton("TrainerHill ↗")
        site.setObjectName("eloScaleBtn")
        site.setFixedHeight(24)
        site.setToolTip("Compare with TrainerHill's Meta Trend (opens the TrainerHill tab)")
        site.clicked.connect(lambda: self.open_trainerhill_tool("dashboards/meta-trend/"))
        bar.addWidget(site)
        outer.addLayout(bar)

        body = QHBoxLayout()
        body.setSpacing(10)
        left = QVBoxLayout()
        left.setSpacing(6)
        self._trend_search = QLineEdit()
        self._trend_search.setObjectName("metaSearch")
        self._trend_search.setPlaceholderText("Search")
        self._trend_search.setClearButtonEnabled(True)
        self._trend_search.textChanged.connect(self._trend_filter_list)
        left.addWidget(self._trend_search)
        quick = QHBoxLayout()
        quick.setSpacing(4)
        for n in (5, 10, MAX_SERIES):
            btn = QPushButton(f"Top {n}")
            btn.setObjectName("eloScaleBtn")
            btn.setFixedHeight(22)
            btn.clicked.connect(lambda _c=False, k=n: self._trend_pick_top(k))
            quick.addWidget(btn)
        clear = QPushButton("Clear")
        clear.setObjectName("eloScaleBtn")
        clear.setFixedHeight(22)
        clear.clicked.connect(lambda: self._trend_pick([]))
        quick.addWidget(clear)
        left.addLayout(quick)
        self._trend_list = QListWidget()
        self._trend_list.setObjectName("matrixPickList")
        self._trend_list.setStyleSheet(MATRIX_PICKER_STYLE)
        self._trend_list.setIconSize(QSize(30, 20))
        self._trend_list.setMouseTracking(True)
        self._trend_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._trend_list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self._trend_list.itemChanged.connect(self._trend_item_changed)
        self._trend_list.itemEntered.connect(
            lambda item: self._trend_chart.set_focus(item.data(Qt.ItemDataRole.UserRole)
                                                     if item.checkState() == Qt.CheckState.Checked else None))
        self._trend_list.viewport().installEventFilter(self)
        left.addWidget(self._trend_list, stretch=1)
        left_wrap = QWidget()
        left_wrap.setLayout(left)
        left_wrap.setFixedWidth(250)
        body.addWidget(left_wrap)

        right = QVBoxLayout()
        right.setSpacing(6)
        self._trend_status = QLabel("Meta data is still loading…")
        self._trend_status.setStyleSheet("color: rgba(255,255,255,0.45); font-size: 10px;")
        right.addWidget(self._trend_status)
        # Headline: who moved most over the last week (the chart shows the detail).
        self._trend_movers = QLabel("")
        self._trend_movers.setTextFormat(Qt.TextFormat.RichText)
        self._trend_movers.setStyleSheet("color: rgba(226,235,246,0.75); font-size: 11px;")
        self._trend_movers.setToolTip("Share among the chosen decks: last 7 days of data vs the 7 days before")
        right.addWidget(self._trend_movers)
        from PySide6.QtWidgets import QStackedWidget
        self._trend_stack = QStackedWidget()
        self._trend_chart = TrendChart()
        self._trend_stack.addWidget(self._trend_chart)
        cols = ["", "Deck", "Players", "Share", "Last 7 days", "Change"]
        self._trend_table = self._make_meta_table(cols, [30, None, 80, 70, 86, 86], sortable=True, stretch_last=False)
        self._trend_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col, tip in ((3, "Share among the chosen decks over the whole period"),
                         (4, "Share among the chosen decks over the last 7 days of data"),
                         (5, "Last 7 days minus the 7 days before (percentage points)")):
            self._trend_table.horizontalHeaderItem(col).setToolTip(tip)
        self._trend_stack.addWidget(self._trend_table)
        self._trend_stack.setCurrentIndex(0 if self._trend["view"] == "chart" else 1)
        right.addWidget(self._trend_stack, stretch=1)
        body.addLayout(right, stretch=1)
        outer.addLayout(body, stretch=1)

        self._trend_debounce = QTimer(self)
        self._trend_debounce.setSingleShot(True)
        self._trend_debounce.setInterval(350)
        self._trend_debounce.timeout.connect(lambda: self._trend_fetch(breakdown=False))
        return view

    def eventFilter(self, obj, event):
        list_widget = getattr(self, "_trend_list", None)
        if list_widget is not None and obj is list_widget.viewport() and event.type() == QEvent.Type.Leave:
            self._trend_chart.set_focus(None)
        if obj is getattr(self, "meta_search", None) and event.type() == QEvent.Type.KeyPress                 and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            back = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self._meta_search_next(-1 if back else 1)
            return True
        if obj is getattr(self, "meta_arch_table", None) and event.type() == QEvent.Type.KeyPress:
            text = event.text()
            if text and text.isprintable() and not (event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)):
                self._meta_type_jump(text)
                return True
        return super().eventFilter(obj, event)

    def _trend_save(self):
        settings = load_app_settings()
        settings["meta_trend"] = dict(self._trend)
        save_app_settings(settings)

    def _trend_set(self, **changes):
        self._trend.update(changes)
        for key, btn in self._trend_period_btns.items():
            btn.setChecked(key == self._trend["period"])
        for key, btn in self._trend_mode_btns.items():
            btn.setChecked(key == self._trend["mode"])
        for key, btn in self._trend_stack_btns.items():
            btn.setChecked(key == self._trend["stacked"])
        for key, btn in self._trend_view_btns.items():
            btn.setChecked(key == self._trend["view"])
        self._trend_stack.setCurrentIndex(0 if self._trend["view"] == "chart" else 1)
        self._trend_save()
        if {"period", "sources", "min_players"} & set(changes):
            if not self._trend["sources"]:
                self._trend_status.setText("Pick at least one source (Online / In-person).")
                return
            self._trend_fetch(breakdown=True)
        else:
            self._trend_render()

    def _trend_params(self):
        period = self._trend["period"]
        if period == "set":
            exp = ((self.limitless_standard_meta or {}).get("expansions") or {}).get("en") or []
            start = exp[0]["date"] if exp and exp[0].get("date") else None
        else:
            start = None
        if not start:
            days = {"2w": 14, "1m": 30, "3m": 90}.get(period, 30)
            start = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
        return start

    def _trend_fetch(self, breakdown=True):
        """Breakdown and trend from the meta sheet's cached events: a few
        milliseconds, no download (the background refresh keeps them current)."""
        sheet = self.limitless_standard_meta or {}
        if not sheet.get("trend_events"):
            self._trend_status.setText("Waiting for the meta data (Refresh on the Meta tab loads it)…")
            return
        start = self._trend_params()
        sources, min_players = self._trend["sources"], self._trend["min_players"]
        arch = meta_trend.breakdown(sheet, start, sources, min_players)
        ids = {a.get("id") for a in arch.get("archetypes") or []}
        chosen = [d for d in (self._trend.get("selected") or []) if d in ids]
        if not chosen and self._trend.get("selected") is None:  # first run: the top 10
            chosen = self._trend_top_ids(arch.get("archetypes") or [], 10)
        self._trend_loaded_result(arch, chosen, meta_trend.trend(sheet, start, sources, chosen, min_players))

    def _trend_loaded_result(self, arch, chosen, trend):
        self._trend_archetypes = arch.get("archetypes") or []
        self._trend_result = trend
        self._trend["selected"] = chosen
        self._trend_assign_slots(chosen)
        self._trend_save()
        self._trend_fill_list()
        self._trend_render()

    def _trend_assign_slots(self, chosen):
        """Colour follows the deck: survivors keep their slot, new decks take
        the first free one."""
        self._trend_slots = {k: v for k, v in self._trend_slots.items() if k in chosen}
        for deck in chosen:
            if deck not in self._trend_slots:
                free = next(i for i in range(MAX_SERIES) if i not in self._trend_slots.values())
                self._trend_slots[deck] = free

    def _trend_swatch_icon(self, archetype, slot):
        dpr = max(1.0, self.devicePixelRatioF())
        pix = QPixmap(round(30 * dpr), round(20 * dpr))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if slot is not None:
            color, dashed = series_style(slot)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            if dashed:
                painter.drawRoundedRect(QRectF(0, 2, 4, 6), 1.5, 1.5)
                painter.drawRoundedRect(QRectF(0, 11, 4, 6), 1.5, 1.5)
            else:
                painter.drawRoundedRect(QRectF(0, 2, 4, 16), 2, 2)
        painter.drawPixmap(9, 0, self._deck_sprite(archetype.get("name", ""), archetype.get("icons") or [], size=20))
        painter.end()
        return QIcon(pix)

    def _trend_fill_list(self):
        chosen = set(self._trend.get("selected") or [])
        self._trend_list.blockSignals(True)
        self._trend_list.clear()
        for a in self._trend_archetypes:
            item = QListWidgetItem(self._trend_swatch_icon(a, self._trend_slots.get(a.get("id"))),
                                   f"{a.get('name', '')}  ·  {100.0 * float(a.get('percentage') or 0):.1f}%")
            item.setData(Qt.ItemDataRole.UserRole, a.get("id"))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if a.get("id") in chosen else Qt.CheckState.Unchecked)
            item.setToolTip(f"{a.get('name', '')} · {int(a.get('count') or 0):,} players · "
                            f"{100.0 * float(a.get('percentage') or 0):.2f}% of the period")
            self._trend_list.addItem(item)
        self._trend_list.blockSignals(False)
        self._trend_filter_list(self._trend_search.text())

    def _trend_filter_list(self, text):
        needle = (text or "").strip().casefold()
        for i in range(self._trend_list.count()):
            item = self._trend_list.item(i)
            item.setHidden(bool(needle) and needle not in item.text().casefold())

    def _trend_item_changed(self, item):
        deck = item.data(Qt.ItemDataRole.UserRole)
        chosen = list(self._trend.get("selected") or [])
        if item.checkState() == Qt.CheckState.Checked and deck not in chosen:
            if len(chosen) >= MAX_SERIES:
                self._trend_list.blockSignals(True)
                item.setCheckState(Qt.CheckState.Unchecked)
                self._trend_list.blockSignals(False)
                self._trend_status.setText(f"Up to {MAX_SERIES} decks at once - untick one first.")
                return
            chosen.append(deck)
        elif item.checkState() != Qt.CheckState.Checked and deck in chosen:
            chosen.remove(deck)
        self._trend_pick(chosen, refill=False)
        a = next((x for x in self._trend_archetypes if x.get("id") == deck), {})
        self._trend_list.blockSignals(True)
        item.setIcon(self._trend_swatch_icon(a, self._trend_slots.get(deck)))
        self._trend_list.blockSignals(False)

    @staticmethod
    def _trend_top_ids(archetypes, n):
        """The n most-played decks; "Other" (unnamed lists) isn't a deck."""
        return [a["id"] for a in archetypes if a.get("id") and a["id"] != "other"][:n]

    def _trend_pick_top(self, n):
        self._trend_pick(self._trend_top_ids(self._trend_archetypes, n))

    def _trend_pick(self, chosen, refill=True):
        self._trend["selected"] = list(chosen)
        self._trend_assign_slots(chosen)
        self._trend_save()
        if refill:
            self._trend_fill_list()
        self._trend_debounce.start()

    def _trend_render(self):
        result = self._trend_result or {}
        chosen = [d for d in (self._trend.get("selected") or []) if d in self._trend_slots]
        names = {a.get("id"): a for a in self._trend_archetypes}
        dates, data = trainerhill_trend.series(result, chosen, smooth_days=7 if self._trend["smooth"] else 1)
        # Biggest decks first (bottom of a stack); colour comes from the slot.
        order = sorted((d for d in chosen if d in data), key=lambda d: -sum(data[d][0]))
        series = [{"id": d, "name": (names.get(d) or {}).get("name", d), "slot": self._trend_slots[d],
                   "values": data[d][1] if self._trend["mode"] == "share" else data[d][0]} for d in order]
        self._trend_chart.empty_text = ("Pick decks on the left to compare" if not chosen else
                                        "No games for these decks in this period")
        self._trend_chart.set_data(dates, series, self._trend["mode"], self._trend["stacked"])

        summary = trainerhill_trend.summary(result, order)
        table = self._trend_table
        table.setSortingEnabled(False)
        table.setRowCount(len(order))
        for i, d in enumerate(order):
            a = names.get(d) or {}
            sm = summary[d]
            color, dashed = series_style(self._trend_slots[d])
            swatch = QTableWidgetItem("┆" if dashed else "▌")
            swatch.setForeground(color)
            swatch.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(i, 0, swatch)
            name = QTableWidgetItem(self._icon_for_deck(a.get("name", d), a.get("icons") or [], size=20), a.get("name", d))
            table.setItem(i, 1, name)
            self._set_meta_item(table, i, 2, f"{sm['players']:,}", sort_value=sm["players"])
            self._set_meta_item(table, i, 3, f"{sm['share']:.1f}%", sort_value=sm["share"])
            self._set_meta_item(table, i, 4, f"{sm['latest']:.1f}%", sort_value=sm["latest"])
            change = sm["trend"]
            arrow = "↑" if change > 1 else "↓" if change < -1 else "→"
            self._set_meta_item(table, i, 5, f"{change:+.1f} {arrow}", sort_value=change,
                                accent=self.WINNING if change > 1 else self.LOSING if change < -1 else None)
        table.setSortingEnabled(True)

        rising, falling = meta_trend.movers(summary, {d: (names.get(d) or {}).get("name", d) for d in order})
        parts = []
        if rising:
            parts.append("<span style='color:#6BB6E8'>▲ Rising</span>  " + ", ".join(
                f"{html.escape(n)} <b>+{c:.1f}</b>" for n, c in rising[:3]))
        if falling:
            parts.append("<span style='color:#E88A8A'>▼ Falling</span>  " + ", ".join(
                f"{html.escape(n)} <b>{c:.1f}</b>" for n, c in falling[:3]))
        quiet = "<span style='color:rgba(226,235,246,0.45)'>{}</span>"
        if parts:
            text = "&nbsp;&nbsp;·&nbsp;&nbsp;".join(parts) + " " + quiet.format("points of share, last 7 days")
        else:
            text = quiet.format("No deck moved more than a point in the last 7 days") if order else ""
        self._trend_movers.setText(text)

        sources = " + ".join(meta_trend.SOURCES[k].lower() for k in self._trend["sources"])
        fetched = (self.limitless_standard_meta or {}).get("fetched_at")
        self._trend_status.setText(
            f"{int(result.get('total_events') or 0):,} events · {int(result.get('total_players') or 0):,} players "
            f"of the chosen decks · {len(dates)} days · {sources} · min {self._trend['min_players']} players · "
            f"Limitless data, updated {_ago(fetched)}")

    @staticmethod
    def _matrix_candidates(rows):
        """Archetypes that can be in the matrix (have match records), by share.
        "Other" (unnamed lists) is a bucket, not a deck to play against."""
        return [r for r in rows if (float(r.get("wins") or 0) + float(r.get("losses") or 0)) > 0
                and r.get("id") != "other"]

    def _matrix_selection(self, rows, all_mine):
        """(archetype rows, your deck rows) for the matrix. Saved picks win;
        otherwise the top N archetypes and your starred decks (if ★ is on)."""
        settings = load_app_settings()
        candidates = self._matrix_candidates(rows)
        picked = settings.get("matrix_archetypes")
        if isinstance(picked, list):
            wanted = set(picked)
            top = [r for r in candidates if r["id"] in wanted]
        else:
            top = candidates[:self.meta_matrix_size.value()]
        mine_pick = settings.get("matrix_my_decks")
        if isinstance(mine_pick, list):
            mine = [m for m in all_mine if m["deck"] in mine_pick]
        elif self.meta_include_mine.isChecked():
            mine = [m for m in all_mine if m["deck"] in self.starred_decks]
        else:
            mine = []
        return top, mine

    def _choose_matrix_decks(self):
        args = getattr(self, "_meta_matrix_args", None)
        if not args:
            return
        rows, _by_key, _min_games, all_mine = args
        top, mine = self._matrix_selection(rows, all_mine)
        dialog = MatrixDeckPicker(self, self._matrix_candidates(rows), all_mine,
                                  {r["id"] for r in top}, {m["deck"] for m in mine},
                                  icon_for=self._icon_for_deck, top_n=self.meta_matrix_size.value(),
                                  default_mine={m["deck"] for m in all_mine if m["deck"] in self.starred_decks}
                                  if self.meta_include_mine.isChecked() else set())
        self.begin_protected_interaction()
        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        finally:
            self.end_protected_interaction()
        if not accepted:
            return
        settings = load_app_settings()
        archetypes, decks = dialog.selection()
        settings["matrix_archetypes"] = archetypes  # None = top N by share
        settings["matrix_my_decks"] = decks         # None = follow "Show my decks" (★ starred)
        save_app_settings(settings)
        self.app_settings = settings
        self._update_matrix_pick_label()
        self._meta_matrix_dirty = True
        self._ensure_meta_matrix()

    def _update_matrix_pick_label(self):
        settings = load_app_settings()
        custom = isinstance(settings.get("matrix_archetypes"), list) or isinstance(settings.get("matrix_my_decks"), list)
        self.meta_matrix_pick.setText("Decks: custom" if custom else "Decks…")
        # A custom archetype pick replaces the size control.
        self.meta_matrix_size.setEnabled(not isinstance(settings.get("matrix_archetypes"), list))

    def _set_matrix_period(self, period):
        for key, btn in self.meta_matrix_period_btns.items():
            btn.setChecked(key == period)
        settings = load_app_settings()
        settings["matrix_period"] = period
        save_app_settings(settings)
        self._meta_matrix_dirty = True
        self._ensure_meta_matrix()

    def _matrix_period(self):
        return next((k for k, b in self.meta_matrix_period_btns.items() if b.isChecked()), "set")

    def _matrix_record(self, deck, opp_id):
        """(w, l, t) for a matrix cell under the chosen basis, or None.
        Your decks always use your own games."""
        if self._matrix_period() == "set" and not deck.get("is_mine") and "matchups_cur" in deck:
            rec = (deck.get("matchups_cur") or {}).get(opp_id)
        else:
            rec = (deck.get("matchups") or {}).get(opp_id)
        return tuple(rec) if rec and sum(rec) > 0 else None

    def _populate_meta_matrix(self, rows, by_key, min_games, mine=()):
        """Archetype x archetype result rates, one heatmap cell each (rate and
        W-L-T, MatchupCellDelegate). Your decks (★) are extra rows against
        the same archetype columns."""
        top, mine = self._matrix_selection(rows, list(mine))
        self._update_matrix_pick_label()
        row_decks = list(mine) + top
        plain = self._matrix_period() == "set"
        m = self.meta_matrix
        m.clear()
        m.setRowCount(len(row_decks))
        m.setColumnCount(len(top))
        for j, r in enumerate(top):
            head = QTableWidgetItem("")
            head.setData(HEADER_PIXMAP_ROLE, self._deck_sprite_pair(r.get("deck", ""), r.get("icons", []), 26))
            head.setToolTip(r.get("deck", ""))
            m.setHorizontalHeaderItem(j, head)
        for i, r in enumerate(row_decks):
            label = f"★ {r.get('deck', '')}" if r.get("is_mine") else r.get("deck", "")
            row_head = QTableWidgetItem(label)
            row_head.setData(HEADER_PIXMAP_ROLE, self._deck_sprite_pair(r.get("deck", ""), r.get("icons", []), 24))
            if r.get("is_mine"):
                row_head.setForeground(QColor("#B39DDB"))
                row_head.setToolTip("Your deck · your games vs each archetype")
            m.setVerticalHeaderItem(i, row_head)
        cells = 0
        for i, a in enumerate(row_decks):
            for j, b in enumerate(top):
                item = MatchupItem()
                rec = self._matrix_record(a, b["id"])
                mirror = a.get("id") == b.get("id")
                if not rec:
                    item.setToolTip(f"{a.get('deck')} vs {b.get('deck')}: no games"
                                    + (" since the latest expansion" if plain and not a.get("is_mine") else ""))
                    m.setItem(i, j, item)
                    continue
                cells += 1
                w, l, t = rec
                games = w + l + t
                rate = result_rate(w, l, t)
                record = "-".join(_count_text(x) for x in rec)
                mean, sd = self._beta_mean_sd(w, l, t)
                low, high = max(0.0, mean - 1.645 * sd), min(1.0, mean + 1.645 * sd)
                unsure = high - low > MATCHUP_SURE_WIDTH or games < min_games
                item.setData(Qt.ItemDataRole.UserRole, {
                    "rate": rate, "low": low, "high": high, "unsure": unsure, "record": record, "games": games,
                    "mirror": mirror, "edge": rate - record_par(w, l, t)})
                item.setText(f"{low * 100:.0f}–{high * 100:.0f}% {record}" if unsure
                             else f"{rate * 100:.0f}% {record}")  # copy / accessibility
                # Built on first hover (it renders a picture), not for every cell up front.
                item.tip_maker = (lambda a=a, b=b, rate=rate, low=low, high=high, record=record, unsure=unsure,
                                  mirror=mirror, par=record_par(w, l, t):
                                  self._matchup_tip(a, b, rate, low, high, record, unsure, mirror, par))
                m.setItem(i, j, item)
        m.horizontalHeader().setDefaultSectionSize(64)
        m.horizontalHeader().setMinimumSectionSize(64)
        m.horizontalHeader().setFixedHeight(40)
        m.verticalHeader().setDefaultSectionSize(44)
        m.verticalHeader().setMinimumWidth(240)
        m.setIconSize(QSize(26, 26))
        self.meta_matrix_legend.note = (
            "row deck vs column deck  ·  "
            + ("games since the latest expansion" if plain else "the sheet's data (Data / Custom weights)")
            + ("" if cells else "  ·  no games yet"))
        self.meta_matrix_legend.update()

    def _deck_sprites(self, deck, icons, size):
        """Up to two sharp sprites for a deck (a placeholder when it has none)."""
        if self._deck_initial(deck) == "?":
            icons = []
        sprites = [px for px in (self._load_sprite_pixmap(n, size) for n in (icons or [])[:2]) if px is not None]
        return sprites or [self._build_placeholder_sprite(self._deck_initial(deck), size)]

    def _deck_sprite_pair(self, deck, icons, size):
        """The deck's sprites side by side in one pixmap (one or two), screen resolution."""
        sprites = self._deck_sprites(deck, icons, size)
        dpr = max(1.0, self.devicePixelRatioF())
        width = size * len(sprites) + 2 * (len(sprites) - 1)
        pix = QPixmap(round(width * dpr), round(size * dpr))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        for k, sprite in enumerate(sprites):
            painter.drawPixmap(QPointF(k * (size + 2), 0), sprite)
        painter.end()
        return pix

    def _tip_image(self, pixmap, name):
        """<img> for rich-text tips (they can't take a QPixmap): the pixmap
        saved under .ui_cache at its real resolution, shown at its logical size."""
        from PySide6.QtCore import QUrl
        folder = os.path.join(BASE_DIR, ".ui_cache", "tip_icons")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, re.sub(r"[^a-z0-9_.-]", "_", name.lower())[:80] + ".png")
        if not pixmap.save(path, "PNG"):
            return ""
        dpr = pixmap.devicePixelRatio() or 1.0
        return (f'<img src="{QUrl.fromLocalFile(path).toString()}" width="{round(pixmap.width() / dpr)}" '
                f'height="{round(pixmap.height() / dpr)}">')

    def _matchup_tip(self, a, b, rate, low, high, record, unsure, mirror, par):
        """The hover card: one short line, then both decks at the ends of a bar
        with the 90% range leaning toward the winner, an even tick and W-L-T."""
        dpr = max(1.0, self.devicePixelRatioF())
        name_a, name_b = a.get("deck", ""), b.get("deck", "")
        card = matchup_card((name_a, self._deck_sprites(name_a, a.get("icons"), 22)),
                            (name_b, self._deck_sprites(name_b, b.get("icons"), 22)),
                            record, low, rate, high, par=par, unsure=unsure, dpr=dpr)
        key = f"mu_{name_a}_{name_b}_{record}_{low:.3f}_{high:.3f}_{int(dpr * 100)}"
        if mirror:
            head = f"<b>{html.escape(name_a)}</b> mirror match"
        else:
            head = (f"<b>{low * 100:.0f}–{high * 100:.0f}%</b> chance <b>{html.escape(name_a)}</b> "
                    f"beats <b>{html.escape(name_b)}</b>")
        if unsure and not mirror:
            head += " <span style='color:#E8C26A'>· few games</span>"
        return infotip.whole(f"{head}<br>{self._tip_image(card, key)}")

    def _show_matchup_tip(self, row, col):
        item = self.meta_matrix.item(row, col)
        text = item.toolTip() if item is not None else ""
        if text:
            rect = self.meta_matrix.visualItemRect(item)
            infotip.show_text(self.meta_matrix.viewport().mapToGlobal(rect.bottomLeft()), text,
                              self.meta_matrix.viewport(), rect)

    def _export_meta_matrix(self):
        """The matrix as CSV: one row per deck, "rate% (W-L-T)" per opponent."""
        m = self.meta_matrix
        if not m.rowCount():
            return
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(self, "Export matchups",
                                              os.path.join(os.path.expanduser("~"), "Downloads", "matchups.csv"),
                                              "CSV (*.csv)")
        if not path:
            return
        import csv
        heads = [(m.horizontalHeaderItem(j).toolTip() if m.horizontalHeaderItem(j) else "") for j in range(m.columnCount())]
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            out = csv.writer(handle)
            out.writerow(["Deck"] + heads)
            for i in range(m.rowCount()):
                info = [(m.item(i, j).data(Qt.ItemDataRole.UserRole) if m.item(i, j) else None) for j in range(m.columnCount())]
                out.writerow([m.verticalHeaderItem(i).text() if m.verticalHeaderItem(i) else ""]
                             + [f"{x['rate'] * 100:.1f}% ({x['record']})" if x else "" for x in info])
        self._flash_button(self.meta_matrix_export, "Saved")

    def create_limitless_dashboard_tab(self):
        """Embedded Limitless tournament dashboard with persistent login."""
        outer = QWidget()
        outer.setObjectName("contentWidget")
        vlayout = QVBoxLayout(outer)
        vlayout.setContentsMargins(12, 12, 12, 12)
        vlayout.setSpacing(10)

        action_row = QHBoxLayout()
        action_row.setSpacing(8)
        action_row.setContentsMargins(0, 0, 0, 0)

        self.limitless_dashboard_autocheck_btn = QPushButton()
        self.limitless_dashboard_autocheck_btn.setObjectName("settingsBtn")
        self.limitless_dashboard_autocheck_btn.setFixedHeight(34)
        self.limitless_dashboard_autocheck_btn.setCheckable(True)
        self.limitless_dashboard_autocheck_btn.clicked.connect(self.toggle_limitless_auto_checkin)
        action_row.addWidget(self.limitless_dashboard_autocheck_btn)

        self.limitless_auto_friend_btn = QPushButton()
        self.limitless_auto_friend_btn.setObjectName("settingsBtn")
        self.limitless_auto_friend_btn.setFixedHeight(34)
        self.limitless_auto_friend_btn.setCheckable(True)
        self.limitless_auto_friend_btn.setToolTip(
            "ON: each round's opponent gets a friend request in Pokémon TCG Live as soon as you're on "
            "the main menu, without asking.\nOFF: a popup asks first.")
        self.limitless_auto_friend_btn.clicked.connect(self.toggle_limitless_auto_friend)
        action_row.addWidget(self.limitless_auto_friend_btn)

        self.limitless_auto_report_btn = QPushButton()
        self.limitless_auto_report_btn.setObjectName("settingsBtn")
        self.limitless_auto_report_btn.setFixedHeight(34)
        self.limitless_auto_report_btn.setCheckable(True)
        self.limitless_auto_report_btn.setToolTip(
            "ON: after each tournament game, the result from the battle log is reported on your "
            "Limitless match page by itself.\nOFF: a popup asks first (and lets you pick the other result).")
        self.limitless_auto_report_btn.clicked.connect(self.toggle_limitless_auto_report)
        action_row.addWidget(self.limitless_auto_report_btn)

        self.limitless_auto_shot_btn = QPushButton()
        self.limitless_auto_shot_btn.setObjectName("settingsBtn")
        self.limitless_auto_shot_btn.setFixedHeight(34)
        self.limitless_auto_shot_btn.setCheckable(True)
        self.limitless_auto_shot_btn.setToolTip(
            "ON: when a tournament game ends, a picture of the end screen (the one with the Battle Log "
            "button) is saved before the battle log is exported, as proof of the result.\n"
            "Saved to Pictures \\ TCG Live Monitor \\ End screens (the folder button opens it).")
        self.limitless_auto_shot_btn.clicked.connect(self.toggle_limitless_auto_screenshot)
        action_row.addWidget(self.limitless_auto_shot_btn)

        shots_btn = QPushButton("📁")
        shots_btn.setObjectName("iconBtn")
        shots_btn.setFixedSize(34, 34)
        shots_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        shots_btn.setToolTip("Open the end screen pictures")
        shots_btn.clicked.connect(self._open_tournament_shots_folder)
        action_row.addWidget(shots_btn)

        opp_deck_btn = QPushButton("Opponent Decklist")
        opp_deck_btn.setObjectName("settingsBtn")
        opp_deck_btn.setFixedHeight(34)
        opp_deck_btn.setToolTip("Show this round's opponent decklist again (it opens by itself when Limitless shows it).")
        opp_deck_btn.clicked.connect(self._show_opponent_decklist)
        action_row.addWidget(opp_deck_btn)
        self.limitless_opp_deck_btn = opp_deck_btn  # the tutorial points at it

        action_row.addStretch()

        # Same look as its neighbours (settingsBtn), square and unpadded.
        refresh_btn = QPushButton("⟳")
        refresh_btn.setObjectName("iconBtn")
        refresh_btn.setToolTip("Reload the dashboard")
        refresh_btn.setFixedSize(34, 34)
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(lambda: self.limitless_dashboard_view.load(QUrl(LIMITLESS_DASHBOARD_URL)) if WEBENGINE_AVAILABLE else webbrowser.open(LIMITLESS_DASHBOARD_URL))
        action_row.addWidget(refresh_btn)
        vlayout.addLayout(action_row)

        if WEBENGINE_AVAILABLE:
            self.limitless_dashboard_view = QWebEngineView()
            self.limitless_dashboard_view.setMinimumHeight(360)
            self.limitless_dashboard_view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            if self.limitless_manager:
                self.limitless_manager.register_view(self.limitless_dashboard_view, None)
            # Loaded when the tab is first opened (handle_tab_changed ->
            # ensure_visible_dashboard_loaded), not while the dashboard starts.
            vlayout.addWidget(self.limitless_dashboard_view, stretch=1)
        else:
            self.limitless_dashboard_view = None
            fallback = QLabel(
                "Qt WebEngine is not available. Open Limitless in your browser to manage your dashboard."
            )
            fallback.setStyleSheet("color: rgba(255,255,255,0.5); font-size: 11px; font-style: italic;")
            fallback.setWordWrap(True)
            vlayout.addWidget(fallback)
            vlayout.addStretch()

        self._sync_limitless_autocheck_button()
        return outer

    def _sync_limitless_autocheck_button(self):
        if hasattr(self, "limitless_dashboard_autocheck_btn"):
            enabled = bool(self.limitless_manager and self.limitless_manager.auto_checkin_enabled)
            self.limitless_dashboard_autocheck_btn.setChecked(enabled)
            self.limitless_dashboard_autocheck_btn.setText(
                "Auto Check-In: ON" if enabled else "Auto Check-In: OFF"
            )
        if hasattr(self, "limitless_auto_friend_btn"):
            on = bool(self.limitless_manager and getattr(self.limitless_manager, "auto_friend_request", False))
            self.limitless_auto_friend_btn.setChecked(on)
            self.limitless_auto_friend_btn.setText(
                "Auto Friend Request: ON" if on else "Auto Friend Request: OFF")
        if hasattr(self, "limitless_auto_report_btn"):
            on = bool(self.limitless_manager and getattr(self.limitless_manager, "auto_report", True))
            self.limitless_auto_report_btn.setChecked(on)
            self.limitless_auto_report_btn.setText("Auto Report: ON" if on else "Auto Report: OFF")
        if hasattr(self, "limitless_auto_shot_btn"):
            on = bool(self.limitless_manager and getattr(self.limitless_manager, "auto_end_screenshot", True))
            self.limitless_auto_shot_btn.setChecked(on)
            self.limitless_auto_shot_btn.setText("Auto Screenshot: ON" if on else "Auto Screenshot: OFF")

    def toggle_limitless_auto_checkin(self):
        if not self.limitless_manager:
            return
        self.limitless_manager.auto_checkin_enabled = not self.limitless_manager.auto_checkin_enabled
        self.limitless_manager._save_state()
        self.limitless_manager.ensure_background_loaded()
        self._sync_limitless_autocheck_button()

    def _show_opponent_decklist(self):
        manager = self.limitless_manager
        if not manager or not manager.show_opponent_deck(activate=True):
            QMessageBox.information(self, "Opponent decklist",
                                    "No opponent decklist yet. It opens by itself once Limitless shows it on the match page.")

    def toggle_limitless_auto_friend(self):
        if not self.limitless_manager:
            return
        manager = self.limitless_manager
        manager.auto_friend_request = not getattr(manager, "auto_friend_request", False)
        manager._save_state()
        self._sync_limitless_autocheck_button()

    def toggle_limitless_auto_report(self):
        if not self.limitless_manager:
            return
        manager = self.limitless_manager
        manager.auto_report = not getattr(manager, "auto_report", True)
        manager._save_state()
        self._sync_limitless_autocheck_button()

    def toggle_limitless_auto_screenshot(self):
        if not self.limitless_manager:
            return
        manager = self.limitless_manager
        manager.auto_end_screenshot = not getattr(manager, "auto_end_screenshot", True)
        manager._save_state()
        self._sync_limitless_autocheck_button()

    def _open_tournament_shots_folder(self):
        import end_screens
        try:
            os.makedirs(end_screens.FOLDER, exist_ok=True)
            os.startfile(end_screens.FOLDER)
        except Exception as exc:
            QMessageBox.information(self, "End screens", f"Couldn't open {end_screens.FOLDER}: {exc}")

    def open_limitless_dashboard_tab(self):
        if hasattr(self, "limitless_dashboard_tab_index"):
            self.show()
            self.raise_()
            self.activateWindow()
            self.tab_widget.setCurrentIndex(self.limitless_dashboard_tab_index)
            if self.limitless_manager:
                self.limitless_manager.ensure_visible_dashboard_loaded()

    def _update_limitless_dashboard_status(self, text):
        self._sync_limitless_autocheck_button()

    def _update_limitless_dashboard_auth(self, authenticated):
        if authenticated and self.limitless_manager:
            self.limitless_manager.ensure_background_loaded()

    def _update_limitless_checkin_summary(self, candidate):
        self._sync_limitless_autocheck_button()

    def create_trainerhill_tab(self):
        """TrainerHill's tools (tools.trainerhill.com) inside the app: their
        dashboards in a web view with our toolbar, dark theme by default.
        The page loads the first time the tab is opened."""
        outer = QWidget()
        outer.setObjectName("contentWidget")
        vlayout = QVBoxLayout(outer)
        vlayout.setContentsMargins(12, 10, 12, 12)
        vlayout.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(6)
        title = QLabel("TRAINERHILL")
        title.setObjectName("sectionHeader")
        bar.addWidget(title)
        bar.addSpacing(8)
        self._th_nav = {}
        for key, text, tip in (("back", "◀", "Back"), ("forward", "▶", "Forward"), ("reload", "↻", "Reload")):
            btn = QPushButton(text)
            btn.setObjectName("eloScaleBtn")
            btn.setFixedSize(30, 26)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _c=False, k=key: self._trainerhill_nav(k))
            bar.addWidget(btn)
            self._th_nav[key] = btn
        bar.addSpacing(8)
        tool_label = QLabel("Tool:")
        tool_label.setStyleSheet("color: rgba(255,255,255,0.6); font-size: 11px;")
        bar.addWidget(tool_label)
        self._th_tools = QComboBox()
        self._th_tools.setObjectName("metaCombo")
        self._th_tools.setFixedHeight(28)
        self._th_tools.setMinimumWidth(170)
        for name, path in TRAINERHILL_TOOLS:
            self._th_tools.addItem(name, path)
        self._th_tools.activated.connect(lambda i: self.open_trainerhill_tool(self._th_tools.itemData(i)))
        bar.addWidget(self._th_tools)
        bar.addStretch()
        self._th_status = QLabel("")
        self._th_status.setStyleSheet("color: rgba(255,255,255,0.45); font-size: 10px;")
        bar.addWidget(self._th_status)
        open_ext = QPushButton("Open in browser ↗")
        open_ext.setObjectName("eloScaleBtn")
        open_ext.setFixedHeight(26)
        open_ext.clicked.connect(lambda: webbrowser.open(self._trainerhill_current_url()))
        bar.addWidget(open_ext)
        vlayout.addLayout(bar)

        self._th_host = QVBoxLayout()
        self._th_host.setContentsMargins(0, 0, 0, 0)
        vlayout.addLayout(self._th_host, stretch=1)
        self.trainerhill_view = None
        if not WEBENGINE_AVAILABLE:
            note = QLabel("The built-in web view isn't available on this install - use Open in browser.")
            note.setStyleSheet("color: rgba(255,255,255,0.5); font-size: 11px;")
            self._th_host.addWidget(note)
            self._th_host.addStretch()
        return outer

    def _ensure_trainerhill_view(self):
        """Build the web view (once): own persistent profile, dark theme
        preset, downloads to the Downloads folder."""
        if self.trainerhill_view is not None or not WEBENGINE_AVAILABLE:
            return
        from PySide6.QtWebEngineCore import QWebEngineScript
        folder = os.path.join(BASE_DIR, ".trainerhill_web_profile")
        os.makedirs(folder, exist_ok=True)
        profile = QWebEngineProfile("trainerhill-tools", self)
        adblock.install(profile)
        profile.setPersistentStoragePath(folder)
        profile.setCachePath(os.path.join(folder, "cache"))
        profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies)
        # Their site reads localStorage "theme-preference" (else the OS
        # setting); start dark like the app, but keep the user's own choice.
        script = QWebEngineScript()
        script.setName("trainerhill-dark-default")
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)
        script.setSourceCode("try { if (!localStorage.getItem('theme-preference')) "
                             "localStorage.setItem('theme-preference', 'dark'); } catch (e) {}")
        profile.scripts().insert(script)
        profile.downloadRequested.connect(self._on_trainerhill_download)
        self._th_profile = profile

        page = ToolsPage(profile, self, "trainerhill.com")
        page.setBackgroundColor(theme.qcolor(16, 20, 28))  # no white flash while loading
        view = QWebEngineView()
        view.setPage(page)
        view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        view.urlChanged.connect(self._on_trainerhill_url)
        view.loadProgress.connect(lambda pct: self._th_status.setText(f"Loading… {pct}%" if pct < 100 else ""))
        view.loadFinished.connect(lambda ok: self._th_status.setText(
            "" if ok else "TrainerHill didn't load - check your connection and press ↻."))
        self._th_loading = False
        view.loadStarted.connect(lambda: setattr(self, "_th_loading", True))
        view.loadFinished.connect(lambda _ok: setattr(self, "_th_loading", False))
        view.loadFinished.connect(self._fill_trainerhill_decklist)
        self._th_host.addWidget(view)
        self.trainerhill_view = view
        last = load_app_settings().get("trainerhill_url") or ""
        start = last if last.startswith(TRAINERHILL_TOOLS_URL) else TRAINERHILL_TOOLS_URL
        view.load(QUrl(start))

    def open_trainerhill_tool(self, path="", decklist=None):
        """Show a TrainerHill tool, e.g. "dashboards/meta-trend/" (switches tab).
        `decklist` is (text, label): once Deck Diff has loaded, it goes into
        the first empty deck slot and is loaded there."""
        index = next((i for i in range(self.tab_widget.count()) if self.tab_widget.tabText(i) == "TrainerHill"), None)
        if index is not None and self.tab_widget.currentIndex() != index:
            self.tab_widget.setCurrentIndex(index)
        self._ensure_trainerhill_view()
        url = TRAINERHILL_TOOLS_URL + (path or "")
        self._th_pending_list = decklist if decklist and decklist[0] else None
        if self.trainerhill_view is None:
            webbrowser.open(url)
        elif self.trainerhill_view.url().toString() != url:
            self.trainerhill_view.load(QUrl(url))
        elif not self._th_loading:
            self._fill_trainerhill_decklist(True)  # already there: fill it in now

    def _fill_trainerhill_decklist(self, ok):
        """Put the pending list into Deck Diff's first empty "Paste" box and
        press its Load list. Their page is a React app that renders after the
        load finishes, so the script waits (up to ~15 s) for the box; if it
        never shows up the list is still on the clipboard."""
        pending = getattr(self, "_th_pending_list", None)
        if not ok or not pending or self.trainerhill_view is None:
            return
        if "/dashboards/deck-diff" not in self.trainerhill_view.url().path():
            return
        self._th_pending_list = None
        text, label = pending
        js = """(function (text, label) {
            if (window.__bliDeckFill) clearInterval(window.__bliDeckFill);
            var tries = 0;
            function setValue(el, value) {  // through the native setter, so React sees it
                var proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement : HTMLInputElement;
                Object.getOwnPropertyDescriptor(proto.prototype, 'value').set.call(el, value);
                el.dispatchEvent(new Event('input', {bubbles: true}));
            }
            window.__bliDeckFill = setInterval(function () {
                if (++tries > 60 || location.pathname.indexOf('/dashboards/deck-diff') !== 0) {
                    clearInterval(window.__bliDeckFill);
                    return;
                }
                var box = Array.prototype.find.call(document.querySelectorAll('textarea'),
                                                    function (t) { return !t.value.trim(); });
                if (!box) return;
                var slot = box.parentElement;
                var load = Array.prototype.find.call(slot.querySelectorAll('button'),
                                                     function (b) { return b.innerText.trim() === 'Load list'; });
                if (!load) return;
                clearInterval(window.__bliDeckFill);
                var name = slot.querySelector('input[placeholder^="Label"]');
                if (name && !name.value && label) setValue(name, label);
                setValue(box, text);
                setTimeout(function () { if (!load.disabled) load.click(); }, 150);
            }, 250);
        })(%s, %s);""" % (json.dumps(text), json.dumps(label or ""))
        self.trainerhill_view.page().runJavaScript(js)

    def _trainerhill_current_url(self):
        if self.trainerhill_view is not None and self.trainerhill_view.url().isValid():
            return self.trainerhill_view.url().toString()
        return TRAINERHILL_TOOLS_URL

    def _trainerhill_nav(self, key):
        view = self.trainerhill_view
        if view is None:
            self._ensure_trainerhill_view()
            return
        {"back": view.back, "forward": view.forward, "reload": view.reload}[key]()

    def _on_trainerhill_url(self, url):
        text = url.toString()
        path = text[len(TRAINERHILL_TOOLS_URL):] if text.startswith(TRAINERHILL_TOOLS_URL) else None
        if path is not None:
            base = path.split("?")[0].split("#")[0]
            index = next((i for i, (_n, p) in enumerate(TRAINERHILL_TOOLS) if p and base.startswith(p)), 0)
            self._th_tools.blockSignals(True)
            self._th_tools.setCurrentIndex(index)
            self._th_tools.blockSignals(False)
            settings = load_app_settings()
            if settings.get("trainerhill_url") != text:
                settings["trainerhill_url"] = text
                save_app_settings(settings)
        history = self.trainerhill_view.history() if self.trainerhill_view is not None else None
        if history is not None:
            self._th_nav["back"].setEnabled(history.canGoBack())
            self._th_nav["forward"].setEnabled(history.canGoForward())

    def _on_trainerhill_download(self, item):
        """Their Share / Download buttons: save to the user's Downloads folder."""
        folder = os.path.join(os.path.expanduser("~"), "Downloads")
        try:
            item.setDownloadDirectory(folder)
            item.accept()
            name = item.downloadFileName()
            self._th_status.setText(f"Saving {name} to Downloads…")
            item.isFinishedChanged.connect(lambda: self._th_status.setText(f"Saved {name} to Downloads."))
        except Exception as exc:
            self._th_status.setText(f"Download failed: {exc}")

    JAPAN_PERIODS = (("2w", "Last 2 weeks", 14), ("1m", "Last month", 30), ("3m", "Last 3 months", 91),
                     ("all", "Whole format window", None))

    def create_japan_tab(self):
        """Japan Data: Japanese City Leagues from Limitless (the official
        top-16 results), named like the Meta tab's archetypes. Built from the
        meta sheet's event cache - no separate download."""
        outer = QWidget()
        outer.setObjectName("contentWidget")
        vlayout = QVBoxLayout(outer)
        vlayout.setContentsMargins(12, 10, 12, 12)
        vlayout.setSpacing(8)

        header_row = QHBoxLayout()
        header_row.setSpacing(10)
        title = QLabel("JAPAN · CITY LEAGUES")
        title.setObjectName("sectionHeader")
        header_row.addWidget(title)
        header_row.addStretch()
        tf_label = QLabel("Period:")
        tf_label.setStyleSheet("color: rgba(255,255,255,0.6); font-size: 11px;")
        header_row.addWidget(tf_label)
        self.japan_timeframe_combo = QComboBox()
        for key, text, _days in self.JAPAN_PERIODS:
            self.japan_timeframe_combo.addItem(text, key)
        self.japan_timeframe_combo.setCurrentIndex(1)
        self.japan_timeframe_combo.setObjectName("metaCombo")
        self.japan_timeframe_combo.setFixedHeight(28)
        self.japan_timeframe_combo.currentIndexChanged.connect(lambda *_: self._render_japan_table())
        header_row.addWidget(self.japan_timeframe_combo)
        open_btn = QPushButton("Limitless JP ↗")
        open_btn.setObjectName("limitlessBtn")
        open_btn.setFixedHeight(28)
        open_btn.clicked.connect(lambda: webbrowser.open("https://limitlesstcg.com/tournaments/jp"))
        header_row.addWidget(open_btn)
        vlayout.addLayout(header_row)

        self.japan_status = QLabel("Loads with the meta data (Meta → ↻ Refresh).")
        self.japan_status.setStyleSheet("color: rgba(255,255,255,0.45); font-size: 10px;")
        self.japan_status.setWordWrap(True)
        vlayout.addWidget(self.japan_status)

        metrics_bar, self.japan_metric_labels = self._create_meta_stats_bar((
            ("events", "City Leagues"),
            ("placings", "Top-16 placings"),
            ("decks", "Archetypes"),
        ))
        vlayout.addWidget(metrics_bar)

        cols = ["#", "Deck", "Points", "Top 16", "Share", "Top 4", "Wins", "Avg place", "Trend"]
        widths = [40, None, 70, 64, 64, 58, 54, 76, 70]
        self.japan_table = self._make_meta_table(cols, widths, sortable=True, stretch_last=False)
        self.japan_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col, tip in enumerate([
                "Order by City League points",
                "Archetype (named like the Meta tab: same Pokémon icons = same deck)",
                "City League points: 16 for 1st, 15 for 2nd … 1 for 16th, summed over the period",
                "Top-16 finishes (only the top 16 of a City League are published)",
                "Share of all published top-16 spots",
                "Finishes in the top 4",
                "Events won",
                "Average placing when it made the top 16 (1 = best)",
                "Change in share: the newer half of the period's events vs the older half (points)"]):
            self.japan_table.horizontalHeaderItem(col).setToolTip(tip)
        vlayout.addWidget(self.japan_table, stretch=1)

        sites_label = QLabel("JAPANESE SITES")
        sites_label.setObjectName("sectionHeader")
        sites_label.setStyleSheet("color: rgba(255,255,255,0.6); font-size: 10px; font-weight: 700; "
                                  "letter-spacing: 1px; margin-top: 6px;")
        vlayout.addWidget(sites_label)
        sites = [
            ("Pokeka Meshi (ポケカ飯)", "https://pokekameshi.com/strongestdeck-tire/",
             "Tier list, deck recipes, data lab reports"),
            ("ポケカ情報局", "https://pokecabook.com/", "Deck recipes, tier lists, tournament results"),
            ("Pokémon Card Official (JP)", "https://www.pokemon-card.com/", "Deck-code viewer, card search, rules"),
            ("Official event results", "https://players.pokemon-card.com/", "Players Club: official City League results"),
        ]
        sites_grid = QGridLayout()
        sites_grid.setSpacing(6)
        for i, (name, url, desc) in enumerate(sites):
            btn = QPushButton(name)
            btn.setObjectName("limitlessBtn")
            btn.setFixedHeight(28)
            btn.clicked.connect(lambda checked=False, u=url: webbrowser.open(u))
            sites_grid.addWidget(btn, i // 2, (i % 2) * 2)
            desc_lbl = QLabel(desc)
            desc_lbl.setStyleSheet("color: rgba(255,255,255,0.4); font-size: 9px;")
            desc_lbl.setWordWrap(True)
            sites_grid.addWidget(desc_lbl, i // 2, (i % 2) * 2 + 1)
        vlayout.addLayout(sites_grid)
        return outer

    def _render_japan_table(self):
        """City League placings for the chosen period (from the event cache)."""
        if not hasattr(self, "japan_table"):
            return
        from meta_sources import japan_view
        key = self.japan_timeframe_combo.currentData()
        days = next((d for k, _t, d in self.JAPAN_PERIODS if k == key), None)
        since = (datetime.now() - timedelta(days=days)).date().isoformat() if days else None
        sheet_rows = (self.limitless_standard_meta or {}).get("rows") or []
        try:
            view = japan_view(since, sheet_rows)
        except Exception as e:
            view = None
            print(f"Japan view failed: {e}")
        table = self.japan_table
        table.setSortingEnabled(False)
        table.setRowCount(0)
        if not view or not view["rows"]:
            self.japan_status.setText("No City League data in this period yet - press ↻ Refresh in the Meta tab once.")
            for label in self.japan_metric_labels.values():
                label.setText("–")
            return
        jp_set = view.get("jp_set") or {}
        self.japan_status.setText(
            f"{view['events']} City Leagues · {view['first']} → {view['last']} · Japanese format, newest set "
            f"{jp_set.get('name', '?')} ({jp_set.get('code', '')}) · best-of-one, top 16 published, so these are "
            f"placings, not win rates · source: Limitless (official results)")
        self.japan_metric_labels["events"].setText(f"{view['events']:,}")
        self.japan_metric_labels["placings"].setText(f"{view['placings']:,}")
        self.japan_metric_labels["decks"].setText(str(len(view["rows"])))
        rows = view["rows"][:80]
        table.setUpdatesEnabled(False)
        table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            table.setRowHeight(i, 40)
            self._set_meta_item(table, i, 0, str(i + 1), sort_value=i + 1)
            self._set_meta_deck_cell(table, i, 1, r["deck"], r["icons"],
                                     subtitle=f"{r['events']} events · {r['win_rate_events']:.1f}% of events won",
                                     sort_value=r["deck"].lower())
            self._set_meta_item(table, i, 2, f"{r['points']:,}", sort_value=r["points"])
            self._set_meta_item(table, i, 3, str(r["top16"]), sort_value=r["top16"])
            self._set_meta_item(table, i, 4, f"{r['share']:.1f}%", sort_value=r["share"])
            self._set_meta_item(table, i, 5, str(r["top4"]), sort_value=r["top4"], muted=not r["top4"])
            self._set_meta_item(table, i, 6, str(r["wins"]), sort_value=r["wins"], muted=not r["wins"],
                                accent="#FFD54F" if r["wins"] else None)
            self._set_meta_item(table, i, 7, f"{r['avg_place']:.1f}", sort_value=-r["avg_place"])
            trend = r.get("trend")
            if trend is None:
                self._set_meta_item(table, i, 8, "", muted=True, sort_value=0)
            else:
                acc = self.WINNING if trend >= 0.5 else self.LOSING if trend <= -0.5 else None
                self._set_meta_item(table, i, 8, f"{trend:+.1f}", accent=acc, muted=acc is None, sort_value=trend)
                table.item(i, 8).setToolTip(f"Share since {view['split']} minus share before it: {trend:+.2f} points")
        table.setUpdatesEnabled(True)
        table.setSortingEnabled(True)

    def create_pokedata_tab(self):
        """PokeData.ovh – embedded interactive tool with nav buttons."""
        POKEDATA_BASE = "https://www.pokedata.ovh"
        POKEDATA_PAGES = [
            ("Events",         POKEDATA_BASE + "/"),
            ("Standings",      POKEDATA_BASE + "/standings"),
            ("Champ Points",   POKEDATA_BASE + "/championship-points"),
            ("Hand Sim",       POKEDATA_BASE + "/hand-simulator"),
            ("Compare Lists",  POKEDATA_BASE + "/compare"),
        ]
        self._pokedata_home_url = POKEDATA_PAGES[0][1]  # loaded on first view of the tab

        outer = QWidget()
        outer.setObjectName("contentWidget")
        vlayout = QVBoxLayout(outer)
        vlayout.setContentsMargins(12, 10, 12, 12)
        vlayout.setSpacing(8)

        # Header
        header_row = QHBoxLayout()
        title = QLabel("POKEDATA.OVH TOOLS")
        title.setObjectName("sectionHeader")
        header_row.addWidget(title)
        header_row.addStretch()
        open_btn = QPushButton("Open in Browser ↗")
        open_btn.setObjectName("limitlessBtn")
        open_btn.setFixedHeight(28)
        open_btn.clicked.connect(lambda: webbrowser.open(POKEDATA_BASE))
        header_row.addWidget(open_btn)
        vlayout.addLayout(header_row)

        note = QLabel("A useful site for events, standings, championship points, hand simulation and decklist comparison.")
        note.setStyleSheet("color: rgba(255,255,255,0.45); font-size: 10px;")
        note.setWordWrap(True)
        vlayout.addWidget(note)

        # Navigation button bar
        nav_bar = QFrame()
        nav_bar.setObjectName("metaHeaderBar")
        nav_layout = QHBoxLayout(nav_bar)
        nav_layout.setSpacing(6)
        nav_layout.setContentsMargins(0, 0, 0, 4)

        self._pokedata_webview = None
        if WEBENGINE_AVAILABLE:
            # View built and loaded on first view of the tab
            # (handle_tab_changed -> _ensure_pokedata_view).
            for label, url in POKEDATA_PAGES:
                btn = QPushButton(label)
                btn.setObjectName("metaNavBtn")
                btn.setFixedHeight(28)
                btn.clicked.connect(lambda checked=False, u=url: self._ensure_pokedata_view().load(QUrl(u)))
                nav_layout.addWidget(btn)
            nav_layout.addStretch()
            vlayout.addWidget(nav_bar)
            self._pokedata_host = vlayout
        else:
            # Fallback: grid of link buttons
            for label, url in POKEDATA_PAGES:
                btn = QPushButton(f"  {label}  ↗")
                btn.setObjectName("limitlessBtn")
                btn.setFixedHeight(38)
                btn.clicked.connect(lambda checked=False, u=url: webbrowser.open(u))
                nav_layout.addWidget(btn)
            nav_layout.addStretch()
            vlayout.addWidget(nav_bar)
            fallback = QLabel("WebEngine not available. Use buttons above to open pages in your browser.")
            fallback.setStyleSheet("color: rgba(255,255,255,0.4); font-size: 10px; font-style: italic;")
            vlayout.addWidget(fallback)
            vlayout.addStretch()

        return outer

    def _ensure_pokedata_view(self):
        if not WEBENGINE_AVAILABLE or self._pokedata_webview is not None:
            return self._pokedata_webview
        adblock.install()  # default profile
        view = QWebEngineView()
        view.setMinimumHeight(450)
        view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        # Zoom out so the tools fit better (was too zoomed in).
        view.setZoomFactor(0.50)
        self._pokedata_webview = view
        self._pokedata_host.addWidget(view, stretch=1)
        return view

    # ─── END META ANALYSIS TABS ─────────────────────────────────────────────

    def create_card(self, title):
        """Create a styled card container"""
        card = QFrame()
        card.setObjectName("settingsCard")
        card_layout = QVBoxLayout(card)
        card_layout.setSpacing(0)
        card_layout.setContentsMargins(0, 0, 0, 0)
        
        # Header
        header = QLabel(title)
        header.setStyleSheet("color: rgba(255, 255, 255, 0.9); font-size: 14px; font-weight: 600; padding: 12px;")
        card_layout.addWidget(header)
        
        return card
    
    def check_console_availability(self):
        """Check if console window is available and set button state"""
        try:
            import win32gui
            import win32process
            import psutil
            
            print("\n[Console Detection] Starting...")
            print(f"[Console Detection] Current process PID: {os.getpid()}")
            
            console_found = False
            monitor_pid = None
            
            # Method 1: Try PID file first
            pid_file = os.path.join(BASE_DIR, ".monitor_pid")
            print(f"[Console Detection] Checking PID file: {pid_file}")
            
            if os.path.exists(pid_file):
                try:
                    with open(pid_file, 'r') as f:
                        file_pid = int(f.read().strip())
                    
                    print(f"[Console Detection] PID from file: {file_pid}")
                    
                    # Verify process is still running
                    try:
                        process = psutil.Process(file_pid)
                        # Check if it's actually TCGLiveMonitor (not Stats UI or other script)
                        if 'python' in process.name().lower():
                            cmdline = ' '.join(process.cmdline())
                            if 'TCGLiveMonitor.py' in cmdline and file_pid != os.getpid():
                                monitor_pid = file_pid
                                print(f"[Console Detection] ✓ Valid monitor PID from file: {monitor_pid}")
                            else:
                                print(f"[Console Detection] PID {file_pid} is not TCGLiveMonitor (cmdline: {cmdline})")
                    except psutil.NoSuchProcess:
                        print(f"[Console Detection] PID {file_pid} from file is stale")
                except Exception as e:
                    print(f"[Console Detection] Error reading PID file: {e}")
            
            # Method 2: Search all Python processes for TCGLiveMonitor
            if monitor_pid is None:
                print("[Console Detection] Searching for TCGLiveMonitor process...")
                # Only python processes need their command line read: list them
                # from one fast Toolhelp snapshot (psutil.process_iter took seconds).
                try:
                    from game_window import process_list
                    candidates = [pid for pid, name in process_list() if 'python' in name.lower()]
                except Exception:
                    candidates = [p.pid for p in psutil.process_iter(['name'])
                                  if 'python' in (p.info.get('name') or '').lower()]
                for pid in candidates:
                    try:
                        # Skip our own process
                        if pid == os.getpid():
                            continue
                        cmdline = ' '.join(psutil.Process(pid).cmdline() or [])
                        if 'TCGLiveMonitor.py' in cmdline:
                            monitor_pid = pid
                            print(f"[Console Detection] ✓ Found TCGLiveMonitor: PID {monitor_pid}")
                            print(f"[Console Detection]   Command: {cmdline}")
                            # Update PID file with correct PID
                            try:
                                with open(pid_file, 'w') as f:
                                    f.write(str(monitor_pid))
                                print("[Console Detection] Updated PID file")
                            except:
                                pass
                            break
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        continue
            
            # Method 3: Find console window for the monitor process (NOT our own)
            if monitor_pid:
                print(f"[Console Detection] Looking for console window (Monitor PID: {monitor_pid}, Our PID: {os.getpid()})...")
                
                def find_console_callback(hwnd, lParam):
                    try:
                        if win32gui.IsWindowVisible(hwnd):
                            _, pid = win32process.GetWindowThreadProcessId(hwnd)
                            # ONLY match the monitor's console, not ours
                            if pid == monitor_pid:
                                class_name = win32gui.GetClassName(hwnd)
                                title = win32gui.GetWindowText(hwnd)
                                if class_name == "ConsoleWindowClass":
                                    self.monitor_console_hwnd = hwnd
                                    print("[Console Detection] ✓ FOUND MONITOR CONSOLE")
                                    print(f"[Console Detection]   PID: {pid}, HWND: {hwnd}, Title: '{title}'")
                                    return False
                    except:
                        pass
                    return True
                
                self.monitor_console_hwnd = None
                win32gui.EnumWindows(find_console_callback, None)
                
                if self.monitor_console_hwnd:
                    console_found = True
                    print("[Console Detection] ✓ Console ready for control")
                else:
                    print(f"[Console Detection] ✗ No console window found for monitor PID {monitor_pid}")
            else:
                print("[Console Detection] ✗ TCGLiveMonitor process not found")
            
            # Do NOT use fallback to own console - we only want the monitor's console
            if not console_found:
                self.console_btn.setText("No Console Available")
                self.console_btn.setEnabled(False)
                self.console_hidden = False
                self.monitor_console_hwnd = None
                if hasattr(self, "debug_status_label"):
                    self.debug_status_label.setText("Monitor console was not found. Run the monitor in console mode to enable live toggling.")
                print("[Console Detection] ✗ Monitor console not found")
            else:
                # Check saved preference and apply it
                self.load_console_preference()
                if hasattr(self, "debug_status_label"):
                    self.debug_status_label.setText("Monitor console detected and ready for visibility control.")
                
        except Exception as e:
            print(f"[Console Detection] Error: {e}")
            import traceback
            traceback.print_exc()
            if hasattr(self, "debug_status_label"):
                self.debug_status_label.setText(f"Console detection hit an error: {e}")
    
    def load_console_preference(self):
        """Load and apply saved console visibility preference"""
        try:
            pref_file = os.path.join(BASE_DIR, ".console_pref")
            if os.path.exists(pref_file):
                with open(pref_file, 'r') as f:
                    pref = f.read().strip()
                
                if pref == "hidden":
                    print("[Console Pref] Applying saved preference: hidden")
                    # Hide console immediately
                    import ctypes
                    if self.monitor_console_hwnd:
                        ctypes.windll.user32.ShowWindow(self.monitor_console_hwnd, 0)
                        self.console_hidden = True
                        self.console_btn.setText("Show Console Window")
                        print("✓ Console auto-hidden on startup")
                else:
                    print("[Console Pref] Applying saved preference: visible")
                    self.console_hidden = False
                    self.console_btn.setText("Hide Console Window")
            else:
                print("[Console Pref] No saved preference, defaulting to visible")
                self.console_btn.setText("Hide Console Window")
        except Exception as e:
            print(f"[Console Pref] Error loading preference: {e}")
    
    def save_console_preference(self):
        """Save console visibility preference"""
        try:
            pref_file = os.path.join(BASE_DIR, ".console_pref")
            with open(pref_file, 'w') as f:
                f.write("hidden" if self.console_hidden else "visible")
            print(f"[Console Pref] Saved: {'hidden' if self.console_hidden else 'visible'}")
        except Exception as e:
            print(f"[Console Pref] Error saving preference: {e}")
    
    def toggle_console(self):
        """Toggle console window visibility"""
        try:
            import ctypes
            
            # Check if we have a console window handle
            if not hasattr(self, 'monitor_console_hwnd') or self.monitor_console_hwnd is None:
                print("No console window available to toggle")
                return
            
            hwnd = self.monitor_console_hwnd
            
            # Toggle based on current state
            if self.console_hidden:
                # Show console
                ctypes.windll.user32.ShowWindow(hwnd, 1)  # SW_SHOWNORMAL
                self.console_hidden = False
                self.console_btn.setText("Hide Console Window")
                print("✓ Monitor console window shown")
            else:
                # Hide console
                ctypes.windll.user32.ShowWindow(hwnd, 0)  # SW_HIDE
                self.console_hidden = True
                self.console_btn.setText("Show Console Window")
                print("✓ Monitor console window hidden (running headless)")
            
            # Save preference
            self.save_console_preference()
                
        except Exception as e:
            print(f"Error toggling console: {e}")
            import traceback
            traceback.print_exc()
    
    def launch_ocr_test(self):
        """Launch OCR test window"""
        import subprocess
        try:
            # Run the main script which will show the OCR test window
            kwargs = {}
            if sys.platform == "win32":
                kwargs["creationflags"] = subprocess.CREATE_NEW_CONSOLE
            subprocess.Popen([_console_python(), os.path.join(BASE_DIR, "TCGLiveMonitor.py"), "--ocr-test"], cwd=BASE_DIR, **kwargs)
        except Exception as e:
            print(f"Error launching OCR test: {e}")
    
    def launch_ai_parser(self):
        """Launch AI battle log parser"""
        import subprocess
        try:
            kwargs = {}
            if sys.platform == "win32":
                kwargs["creationflags"] = subprocess.CREATE_NEW_CONSOLE
            subprocess.Popen([_console_python(), os.path.join(BASE_DIR, "AIParseBattleLog.py")], cwd=BASE_DIR, **kwargs)
        except Exception as e:
            print(f"Error launching AI parser: {e}")

    def open_logs_folder(self):
        log_dir = os.path.join(BASE_DIR, "Logs")
        os.makedirs(log_dir, exist_ok=True)
        try:
            if sys.platform == "win32":
                os.startfile(log_dir)
            elif sys.platform == "darwin":
                subprocess.run(["open", log_dir], check=False)
            else:
                subprocess.run(["xdg-open", log_dir], check=False)
        except Exception as e:
            print(f"Error opening logs folder: {e}")

    AI_PRESETS = (
        ("Ollama (local)", "http://localhost:11434/v1"),
        ("LM Studio (local)", "http://localhost:1234/v1"),
        ("OpenRouter", "https://openrouter.ai/api/v1"),
        ("Groq", "https://api.groq.com/openai/v1"),
    )

    def _apply_ai_preset(self, index):
        url = self.ai_preset_combo.itemData(index)
        if url:
            self.ai_base_url_input.setText(url)
            self.ai_base_url_input.setFocus()
        self.ai_preset_combo.setCurrentIndex(0)

    def _on_ai_provider_changed(self, _index=0):
        # Off == local-only mode: keep the checkbox in step without re-entering.
        want = self.ai_provider_combo.currentData() == "none"
        if self.local_only_checkbox.isChecked() != want:
            self.local_only_checkbox.blockSignals(True)
            self.local_only_checkbox.setChecked(want)
            self.local_only_checkbox.blockSignals(False)
        # Saved right away like every other preference (it used to wait for
        # the Save button, so "Off" on screen could still use the AI).
        provider = self.ai_provider_combo.currentData() or "auto"
        self._save_app_setting("ai_provider", provider)
        self._save_app_setting("local_only_mode", provider == "none")
        self._update_ai_provider_fields()
        self.refresh_parser_mode_status()

    def _on_local_only_toggled(self, checked):
        combo = self.ai_provider_combo
        if checked:
            combo.setCurrentIndex(max(0, combo.findData("none")))
        elif combo.currentData() == "none":
            combo.setCurrentIndex(max(0, combo.findData("auto")))
        else:
            self._on_ai_provider_changed()

    def _update_ai_provider_fields(self):
        provider = self.ai_provider_combo.currentData()
        self.ai_openai_box.setVisible(provider in ("auto", "openai"))
        self.ai_compat_box.setVisible(provider == "compatible")
        if hasattr(self, "clear_key_btn"):
            self.clear_key_btn.setVisible(provider in ("auto", "openai"))

    def refresh_parser_mode_status(self):
        combo = getattr(self, "ai_provider_combo", None)
        choice = combo.currentData() if combo is not None else (
            "none" if self.app_settings.get("local_only_mode", False) else (self.app_settings.get("ai_provider") or "auto"))
        if choice == "auto":
            if combo is not None and hasattr(self, "api_key_input"):
                has_key = bool(self.api_key_input.text().strip())
            else:
                has_key = bool(load_api_key())
            choice = "openai" if has_key else ("hosted" if ai_provider.hosted_available() else "none")
            auto = True
        else:
            auto = False
        if choice == "hosted":
            text = ("Built-in AI is active. Your battle logs go through the app's secure server to OpenAI with "
                    "player names removed; no key needed.")
        elif choice == "openai":
            if auto or (hasattr(self, "api_key_input") and self.api_key_input.text().strip()) or load_api_key():
                text = "Your OpenAI key is used for deck detection. If a call fails, the overlay asks for the deck."
            else:
                text = "No OpenAI key is saved, so deck detection falls back to the local predictor."
        elif choice == "compatible":
            if combo is not None:
                ready = bool(self.ai_base_url_input.text().strip() and self.ai_model_input.text().strip())
            else:
                ready = bool(self.app_settings.get("ai_base_url") and self.app_settings.get("ai_model"))
            if ready:
                text = ("Deck detection uses the model you set up. Local servers keep logs on this PC; "
                        "other providers receive them. If a call fails, the overlay asks for the deck.")
            else:
                text = "Enter a base URL and a model name, or deck detection falls back to the local predictor."
        else:
            text = ("Deck detection is off. The parser will not call an AI; the overlay asks for the "
                    "opponent's deck after each battle.")
            if auto:
                text = "No API key is saved. " + text
        if hasattr(self, "parser_mode_status_label"):
            self.parser_mode_status_label.setText(text)

    def _create_appearance_prefs_card(self):
        """Settings -> Appearance: the UI theme (theme.py).
        Saved immediately; applies when the dashboard and overlay next start."""
        card = self.create_card("Appearance")
        body = QVBoxLayout()
        body.setContentsMargins(12, 0, 12, 12)
        body.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel("Theme")
        label.setObjectName("settingsDesc")
        row.addWidget(label)
        combo = QComboBox()
        combo.setObjectName("metaCombo")
        for key, (title, _type, _palette, _shape) in theme.THEMES.items():
            combo.addItem(title, key)
        saved = theme.theme_key(load_app_settings())
        combo.setCurrentIndex(max(0, combo.findData(saved)))
        row.addWidget(combo)
        row.addStretch()
        body.addLayout(row)
        restart = QPushButton("Restart app")
        restart.setObjectName("eloScaleBtn")
        restart.setFixedHeight(26)
        restart.setToolTip("Restarts the overlay and this dashboard (battle tracking keeps running).")
        restart.clicked.connect(lambda: self.restart_ui())
        row.addWidget(restart)

        def changed(_index):
            if combo.currentData() == saved:
                return
            self._save_app_setting("ui_theme", combo.currentData())
            # A theme is applied when the UI starts: restart it now.
            QTimer.singleShot(150, lambda: self.restart_ui())
        combo.currentIndexChanged.connect(changed)
        # Size for high-resolution screens (4K): applied when the UI starts.
        for title, key, tip in (("HUD size", "hud_scale", "Size of the mini GUI overlay"),
                                ("Text size", "text_scale", "Size of the text in every window")):
            body.addLayout(self._scale_slider_row(title, key, tip))
        card.layout().addLayout(body)
        return card

    def _scale_slider_row(self, title, key, tip):
        """A size slider (80-200% in steps of 5). The app restarts to apply it,
        once you let go of the slider (or a moment after the last arrow key)."""
        from app_settings import SCALE_MAX, SCALE_MIN, SCALE_STEP
        from PySide6.QtWidgets import QSlider
        row = QHBoxLayout()
        row.setSpacing(10)
        label = QLabel(title)
        label.setObjectName("settingsDesc")
        label.setMinimumWidth(70)
        row.addWidget(label)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(SCALE_MIN // SCALE_STEP, SCALE_MAX // SCALE_STEP)  # one notch = 5%
        slider.setPageStep(25 // SCALE_STEP)
        slider.setTickPosition(QSlider.TickPosition.TicksBelow)
        slider.setTickInterval(25 // SCALE_STEP)
        slider.setMinimumWidth(220)
        slider.setToolTip(f"{tip}. The app restarts to apply it.")
        saved = int(self.app_settings.get(key, 100) or 100)
        slider.setValue(max(SCALE_MIN, min(SCALE_MAX, saved)) // SCALE_STEP)
        value = QLabel(f"{slider.value() * SCALE_STEP}%")
        value.setMinimumWidth(44)
        value.setStyleSheet("color: rgba(236,242,252,0.92); font-size: 12px; font-weight: 600;")
        row.addWidget(slider)
        row.addWidget(value)
        note = QLabel("")
        note.setObjectName("settingsDesc")
        row.addWidget(note)
        row.addStretch()
        apply_timer = QTimer(slider)
        apply_timer.setSingleShot(True)
        apply_timer.setInterval(1200)

        def apply():
            pct = slider.value() * SCALE_STEP
            if pct == saved:
                note.setText("")
                return
            self._save_app_setting(key, pct)
            note.setText("Restarting…")
            QTimer.singleShot(150, lambda: self.restart_ui())

        def moved(notch):
            value.setText(f"{notch * SCALE_STEP}%")
            note.setText("" if notch * SCALE_STEP == saved else "Applies when you let go")
            if not slider.isSliderDown():
                apply_timer.start()  # arrow keys / wheel: wait for a pause

        slider.valueChanged.connect(moved)
        slider.sliderReleased.connect(apply)
        apply_timer.timeout.connect(apply)
        return row

    def restart_ui(self, tab=None):
        """Restart the UI and come back to `tab`: inside the overlay the
        monitor relaunches it; a standalone dashboard relaunches itself."""
        tab = tab or SETTINGS_TAB
        overlay = getattr(self, "parent_overlay", None)
        if overlay is not None and hasattr(overlay, "restart_ui"):
            overlay.restart_ui(tab)
            return
        import ui_restart
        try:
            ui_restart.relaunch_dashboard(tab)
        except Exception as exc:
            print(f"Restart failed: {exc}")
            return
        os._exit(0)  # background threads would keep this copy alive next to the new one

    def _create_updates_card(self):
        """Settings -> Startup & updates: the version, checking GitHub."""
        card = self.create_card("Updates")
        body = QVBoxLayout()
        body.setContentsMargins(12, 0, 12, 12)
        body.setSpacing(6)
        box = QCheckBox("Check for updates when the app starts")
        box.setObjectName("settingsCheck")
        box.setToolTip(infotip.tip("Check GitHub on launch",
                                   "If there is a newer release, a card offers to install it in one click. "
                                   "Your battles and settings stay."))
        box.setChecked(bool(load_app_settings().get("check_updates", True)))
        box.toggled.connect(lambda checked: self._save_app_setting("check_updates", bool(checked)))
        body.addWidget(box)
        update_row = QHBoxLayout()
        update_row.setSpacing(8)
        from version import APP_VERSION as _app_version
        update_label = QLabel(f"Version {_app_version}")
        update_label.setStyleSheet("color: rgba(235,242,250,0.65); font-size: 11px;")
        update_row.addWidget(update_label)
        update_btn = QPushButton("Check for updates now")
        update_btn.setObjectName("eloScaleBtn")
        update_btn.setFixedHeight(26)
        update_btn.setToolTip("Ask GitHub for the latest release now (a skipped version is offered again).")
        update_btn.clicked.connect(self._check_updates_now)
        update_row.addWidget(update_btn)
        update_row.addStretch()
        body.addLayout(update_row)
        card.layout().addLayout(body)
        return card

    def _create_advanced_updates_card(self):
        """Settings -> Advanced: install updates with no installer window."""
        card = self.create_card("Background updates")
        body = QVBoxLayout()
        body.setContentsMargins(12, 0, 12, 12)
        body.setSpacing(6)
        box = QCheckBox("Install updates in the background (no installer window)")
        box.setObjectName("settingsCheck")
        box.setToolTip(infotip.tip(
            "Headless update",
            "Off (default): the installer shows its progress window while it updates. "
            "On: it runs with no window at all. Some antivirus programs are stricter about "
            "invisible installers, so leave this off if yours complains about updates."))
        box.setChecked(bool(load_app_settings().get("update_headless", False)))
        box.toggled.connect(lambda checked: self._save_app_setting("update_headless", bool(checked)))
        body.addWidget(box)
        card.layout().addLayout(body)
        return card

    def _create_overlay_prefs_card(self):
        """Settings → Overlay: what the in-game mini GUI shows.
        Saved immediately; the overlay re-reads them every few seconds."""
        card = self.create_card("Overlay")
        body = QVBoxLayout()
        body.setContentsMargins(12, 0, 12, 12)
        body.setSpacing(6)
        settings = load_app_settings()
        for key, text, tip in (
                ("overlay_show_max_elo", "Show max Elo on the overlay",
                 infotip.tip("Show your peak next to your Elo", "Elo:1487 | Max:1513 | 3-2  vs  Elo:1487 | 3-2")),
                ("overlay_session_reset_prompt", "Offer to reset today's W-L when the game starts",
                 infotip.tip("Reset? prompt when the game starts",
                             "A small popup above the overlay when Pokemon TCG Live starts, only if today's "
                             "W-L isn't 0-0. It fades after about 10 seconds.")),
                ("manual_mode_notice", "Remind me when AI deck detection is off",
                 infotip.tip("Card when AI detection is off",
                             "Without a working AI (no key, or detection Off) a small card says so when the "
                             "overlay starts, with a shortcut to the setting."))):
            box = QCheckBox(text)
            box.setObjectName("settingsCheck")
            box.setToolTip(tip)
            box.setChecked(bool(settings.get(key, True)))
            box.toggled.connect(lambda checked, k=key: self._save_app_setting(k, bool(checked)))
            body.addWidget(box)

        # HUD buddy (pet.py): off by default.
        pet_row = QHBoxLayout()
        pet_row.setSpacing(8)
        pet_box = QLabel("HUD buddy")
        pet_box.setStyleSheet("color: rgba(235,242,250,0.85); font-size: 11px;")
        pet_box.setToolTip(infotip.tip(
            "Double-click the Pokéball to call it",
            "Double-click again to recall it. It roams the bottom of the game, hops onto the overlay, naps "
            "(hover to wake it), cheers wins and mopes after losses.<br>"
            "Click: pet it · Right-click: feed it a berry · 1 in 50 is shiny."))
        pet_row.addWidget(pet_box)
        pet_combo = QComboBox()
        pet_combo.setObjectName("metaCombo")
        for key, label in (("pikachu", "Pikachu"), ("gengar", "Gengar"), ("eevee", "Eevee"), ("random", "Random")):
            pet_combo.addItem(label, key)
        pet_combo.setCurrentIndex(max(0, pet_combo.findData(settings.get("overlay_pet_species", "pikachu"))))
        pet_row.addWidget(pet_combo)
        pet_row.addStretch()
        body.addLayout(pet_row)
        pet_combo.currentIndexChanged.connect(lambda _i: self._save_app_setting("overlay_pet_species", pet_combo.currentData()))
        ad_box = QCheckBox("Block ads and trackers in the built-in browser tabs")
        ad_box.setObjectName("settingsCheck")
        ad_box.setToolTip(f"Lightweight host blocking (adblock_hosts.txt, {len(adblock.load_hosts())} domains, editable). "
                          f"Blocked this session: {adblock.blocked_count()}.")
        ad_box.setChecked(bool(settings.get("browser_adblock", True)))
        ad_box.toggled.connect(lambda c: (self._save_app_setting("browser_adblock", bool(c)), adblock.set_enabled(c)))
        body.addWidget(ad_box)
        credit = QLabel("Sprites: PMD Sprite Repository (sprites.pmdcollab.org), CC BY-NC 4.0.")
        credit.setObjectName("settingsDesc")
        body.addWidget(credit)
        card.layout().addLayout(body)
        return card

    def _create_ptcgl_import_prefs_card(self):
        """Settings → General: which Import settings option the app picks when
        it imports a deck into Pokémon TCG Live for you."""
        import ptcgl_import
        card = self.create_card("Importing decks into Pokémon TCG Live")
        body = QVBoxLayout()
        body.setContentsMargins(12, 0, 12, 12)
        body.setSpacing(6)
        row = QHBoxLayout()
        label = QLabel("Import settings")
        label.setStyleSheet("color: rgba(235,242,250,0.85); font-size: 11px;")
        row.addWidget(label)
        combo = QComboBox()
        combo.setObjectName("metaCombo")
        for key, (_ingame, name, _what) in ptcgl_import.IMPORT_MODES.items():
            combo.addItem(name, key)
        combo.setCurrentIndex(max(0, combo.findData(ptcgl_import.import_mode())))
        row.addWidget(combo)
        row.addStretch()
        body.addLayout(row)
        desc = QLabel()
        desc.setObjectName("settingsDesc")
        desc.setWordWrap(True)
        body.addWidget(desc)

        def describe():
            desc.setText(ptcgl_import.IMPORT_MODES[combo.currentData()][2]
                         + ". The same choice as the game's own Import settings box.")

        def changed(*_):
            describe()
            self._save_app_setting("ptcgl_import_mode", combo.currentData())
        combo.currentIndexChanged.connect(changed)
        describe()
        card.layout().addLayout(body)
        return card

    def _create_sound_prefs_card(self):
        """Settings → Sound: what plays when a battle is imported."""
        import sounds
        card = self.create_card("Sound")
        body = QVBoxLayout()
        body.setContentsMargins(12, 0, 12, 12)
        body.setSpacing(8)
        settings = load_app_settings()

        enabled = QCheckBox("Play a sound when a battle is imported")
        enabled.setObjectName("settingsCheck")
        enabled.setChecked(bool(settings.get("import_sound_enabled", True)))
        body.addWidget(enabled)

        row = QHBoxLayout()
        row.setSpacing(8)
        combo = QComboBox()
        combo.setObjectName("metaCombo")
        for key, label in sounds.SOUNDS.items():
            combo.addItem(label, key)
        current = settings.get("import_sound", sounds.DEFAULT_SOUND)
        combo.setCurrentIndex(max(0, combo.findData(current)))
        row.addWidget(combo)

        volume_label = QLabel("Volume")
        volume_label.setStyleSheet("color: rgba(235,242,250,0.85); font-size: 11px;")
        row.addWidget(volume_label)
        volume = QSlider(Qt.Orientation.Horizontal)
        volume.setRange(0, 100)
        volume.setFixedWidth(140)
        volume.setValue(int(settings.get("import_sound_volume", sounds.DEFAULT_VOLUME)))
        row.addWidget(volume)

        preview = QPushButton("▶ Preview")
        preview.setObjectName("settingsBtn")
        preview.setFixedHeight(30)
        row.addWidget(preview)
        row.addStretch()
        body.addLayout(row)

        def sync_enabled(checked):
            for widget in (combo, volume, volume_label, preview):
                widget.setEnabled(checked)
        sync_enabled(enabled.isChecked())
        enabled.toggled.connect(lambda c: (self._save_app_setting("import_sound_enabled", bool(c)),
                                           sync_enabled(c)))
        combo.currentIndexChanged.connect(lambda _i: (
            self._save_app_setting("import_sound", combo.currentData()),
            sounds.play(combo.currentData(), volume.value())))
        volume.sliderReleased.connect(lambda: self._save_app_setting("import_sound_volume", volume.value()))
        preview.clicked.connect(lambda: sounds.play(combo.currentData(), volume.value()))
        card.layout().addLayout(body)
        return card

    def _create_import_card(self):
        """Settings → Import your results: games played before using the app
        or at an in-person event, entered as a record with a weight."""
        from PySide6.QtWidgets import QDateEdit, QDoubleSpinBox
        from PySide6.QtCore import QDate
        card = self.create_card("Import your results")
        body = QVBoxLayout()
        body.setContentsMargins(12, 0, 12, 12)
        body.setSpacing(8)
        intro = QLabel("Add games played outside the app.")
        intro.setToolTip("Games from before you used the app, or from an in-person tournament. They count in "
                         "your deck pages, Deck Performance and the Meta Score; not in today's W-L, the charts, "
                         "Recent Battles or matchups (there are no opponent decks).")
        intro.setObjectName("settingsDesc")
        intro.setWordWrap(True)
        body.addWidget(intro)

        def caption(text):
            lbl = QLabel(text)
            lbl.setStyleSheet("color: rgba(235,242,250,0.85); font-size: 11px;")
            return lbl

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self._imp_deck = QComboBox()
        self._imp_deck.setEditable(True)
        self._imp_deck.setObjectName("metaCombo")
        self._imp_deck.setMinimumWidth(220)
        try:
            names = self.db.get_known_deck_names()
        except Exception:
            names = []
        self._imp_deck.addItems(names)
        self._imp_deck.setCurrentText(names[0] if names else "")
        self._imp_deck.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        self._imp_deck.setToolTip("One of your decks, or type a new name.")
        grid.addWidget(caption("Deck"), 0, 0)
        grid.addWidget(self._imp_deck, 0, 1, 1, 3)
        self._imp_date = QDateEdit(QDate.currentDate())
        self._imp_date.setCalendarPopup(True)
        self._imp_date.setDisplayFormat("yyyy-MM-dd")
        self._imp_date.setToolTip("When the games were played (older expansions count less, like your other games).")
        self._imp_date.setFixedWidth(130)
        self._imp_date.setStyleSheet(
            "QDateEdit { background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.12); "
            "border-radius: 6px; color: rgba(245,249,255,0.92); font-size: 11px; padding: 4px 8px; }"
            "QDateEdit::drop-down { border: none; width: 18px; }"
            f"QDateEdit::down-arrow {{ image: url({ARROW_DOWN}); width: 10px; height: 9px; }}")
        grid.addWidget(caption("Date"), 0, 4)
        grid.addWidget(self._imp_date, 0, 5)
        self._imp_type = QComboBox()
        self._imp_type.setObjectName("metaCombo")
        self._imp_type.addItem("Ladder (ranked)", False)
        self._imp_type.addItem("Tournament (in person / Limitless)", True)
        self._imp_type.setToolTip("Counts as tournament evidence in the Score")
        grid.addWidget(caption("Type"), 1, 0)
        grid.addWidget(self._imp_type, 1, 1, 1, 3)
        self._imp_counts = {}
        for col, key in enumerate(("Wins", "Losses", "Ties")):
            spin = QSpinBox()
            spin.setRange(0, 9999)
            spin.setFixedWidth(80)
            spin.setStyleSheet(SPIN_STYLE)
            spin.valueChanged.connect(lambda *_: self._update_import_preview())
            grid.addWidget(caption(key), 2, col * 2)
            grid.addWidget(spin, 2, col * 2 + 1)
            self._imp_counts[key] = spin
        # Only have a win rate? Fill the counts from it.
        self._imp_rate = QDoubleSpinBox()
        self._imp_rate.setRange(0.0, 100.0)
        self._imp_rate.setDecimals(1)
        self._imp_rate.setSuffix(" %")
        self._imp_rate.setFixedWidth(90)
        self._imp_rate.setStyleSheet(SPIN_STYLE)
        self._imp_games = QSpinBox()
        self._imp_games.setRange(0, 9999)
        self._imp_games.setFixedWidth(80)
        self._imp_games.setStyleSheet(SPIN_STYLE)
        fill = QPushButton("Fill W / L")
        fill.setObjectName("eloScaleBtn")
        fill.setFixedHeight(26)
        fill.setToolTip("Wins = win rate × games (rounded), losses = the rest, no ties.")
        fill.clicked.connect(self._fill_import_from_rate)
        grid.addWidget(caption("or win rate"), 3, 0)
        grid.addWidget(self._imp_rate, 3, 1)
        grid.addWidget(caption("of games"), 3, 2)
        grid.addWidget(self._imp_games, 3, 3)
        grid.addWidget(fill, 3, 4)
        self._imp_weight = QDoubleSpinBox()
        self._imp_weight.setRange(0.0, 5.0)
        self._imp_weight.setSingleStep(0.05)
        self._imp_weight.setDecimals(2)
        self._imp_weight.setSuffix(" ×")
        self._imp_weight.setFixedWidth(90)
        self._imp_weight.setStyleSheet(SPIN_STYLE)
        self._imp_weight.setToolTip("How much each game counts (scale below)")
        grid.addWidget(caption("Weight per game"), 4, 0)
        grid.addWidget(self._imp_weight, 4, 1)
        self._imp_note = QLineEdit()
        self._imp_note.setObjectName("metaSearch")
        self._imp_note.setPlaceholderText("Note (optional), e.g. Regional Louisville")
        grid.addWidget(self._imp_note, 4, 2, 1, 4)
        grid.setColumnStretch(6, 1)  # keep the fields together on the left
        self._imp_deck.setMaximumWidth(320)
        self._imp_type.setMaximumWidth(320)
        body.addLayout(grid)

        ladder = load_weights()["ladder"]
        marks = [(WEIGHT_LABELS["ladder"][k][0].replace(" Ball", "").replace("Limitless tournament", "Tournament")
                  .replace("No rank recorded", "Unranked"), float(v)) for k, v in ladder.items()]
        self._imp_scale = WeightScale(marks, ladder["master"])
        self._imp_scale.setToolTip(infotip.tip(
            "Blue dot = the weight you're adding",
            "Ticks are the leagues and tournament games, as weighted in Settings → Data Weights."))
        body.addWidget(self._imp_scale)
        self._imp_type.currentIndexChanged.connect(
            lambda *_: self._imp_weight.setValue(ladder["tournament"] if self._imp_type.currentData() else ladder["master"]))
        self._imp_weight.valueChanged.connect(lambda v: (self._imp_scale.set_value(v), self._update_import_preview()))
        self._imp_weight.setValue(ladder["master"])

        action = QHBoxLayout()
        self._imp_preview = QLabel("")
        self._imp_preview.setObjectName("settingsDesc")
        action.addWidget(self._imp_preview, stretch=1)
        add = QPushButton("Add to my stats")
        add.setObjectName("settingsBtn")
        add.setFixedHeight(34)
        add.clicked.connect(self._add_import)
        action.addWidget(add)
        body.addLayout(action)

        self._imp_table = self._make_meta_table(["Date", "Deck", "Record", "Weight", "Type", "Note", ""],
                                                [90, None, 100, 70, 90, 160, 96], stretch_last=False)
        self._imp_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._imp_table.setMinimumHeight(140)
        body.addWidget(self._imp_table)
        card.layout().addLayout(body)
        self._update_import_preview()
        self._refresh_import_table()
        return card

    def _fill_import_from_rate(self):
        games = self._imp_games.value()
        wins = int(round(self._imp_rate.value() / 100.0 * games))
        self._imp_counts["Wins"].setValue(wins)
        self._imp_counts["Losses"].setValue(games - wins)
        self._imp_counts["Ties"].setValue(0)

    def _update_import_preview(self):
        if not hasattr(self, "_imp_preview"):
            return
        w, l, t = (self._imp_counts[k].value() for k in ("Wins", "Losses", "Ties"))
        games = w + l + t
        if not games:
            self._imp_preview.setText("Enter a record (or a win rate and games, then Fill W / L).")
            return
        rate = result_rate(w, l, t)
        weight = self._imp_weight.value()
        self._imp_preview.setText(
            f"{w}-{l}-{t} · {rate * 100:.1f}% ({TIE_MODES[tie_mode()][0].lower()}) · {games} games, "
            f"each counting {weight:.2f}× (a Master Ball ladder game = 1×)" if rate is not None else
            f"{w}-{l}-{t}")

    def _add_import(self):
        deck = " ".join(self._imp_deck.currentText().split())
        w, l, t = (self._imp_counts[k].value() for k in ("Wins", "Losses", "Ties"))
        if not deck or not (w + l + t):
            self._imp_preview.setText("Pick a deck and enter at least one game.")
            return
        self.db.add_imported_record(deck, w, l, t, self._imp_weight.value(),
                                    self._imp_date.date().toString("yyyy-MM-dd"),
                                    tournament=bool(self._imp_type.currentData()), note=self._imp_note.text().strip())
        for spin in self._imp_counts.values():
            spin.setValue(0)
        self._imp_note.clear()
        self._imp_preview.setText(f"Added {w}-{l}-{t} to {deck}.")
        self._refresh_import_table()
        QTimer.singleShot(0, self.load_stats)

    def _refresh_import_table(self):
        try:
            imports = self.db.list_imports()
        except Exception:
            imports = []
        table = self._imp_table
        table.setRowCount(len(imports))
        for i, (iid, day, deck, w, l, t, weight, tour, note) in enumerate(imports):
            table.setRowHeight(i, 30)
            for col, text in enumerate((day, deck, f"{w}-{l}-{t}", f"{(weight or 0):.2f}×",
                                        "Tournament" if tour else "Ladder", note or "")):
                self._set_meta_item(table, i, col, str(text),
                                    align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter if col in (1, 5)
                                    else Qt.AlignmentFlag.AlignCenter)
            remove = QPushButton("Remove")
            remove.setObjectName("eloScaleBtn")
            remove.setFixedSize(78, 24)
            remove.clicked.connect(lambda _c=False, k=iid, d=deck: self._remove_import(k, d))
            table.setCellWidget(i, 6, remove)
        table.setVisible(bool(imports))

    def _remove_import(self, import_id, deck):
        self.begin_protected_interaction()
        try:
            answer = QMessageBox.question(self, "Remove imported results",
                                          f"Remove this imported record from {deck}?")
        finally:
            self.end_protected_interaction()
        if answer == QMessageBox.StandardButton.Yes:
            self.db.delete_import(import_id)
            self._refresh_import_table()
            QTimer.singleShot(0, self.load_stats)

    def _report_bug(self):
        try:
            import bug_report_ui
            self._bug_panel = bug_report_ui.open_report_panel(self, moment=bug_report_ui.press())
        except Exception as exc:
            QMessageBox.warning(self, "Report a bug", f"Couldn't open the bug report: {exc}")

    def _save_app_setting(self, key, value):
        self.app_settings = load_app_settings()
        self.app_settings[key] = value
        save_app_settings(self.app_settings)

    def _save_auto_export_setting(self, checked):
        self.app_settings = load_app_settings()
        self.app_settings["auto_export_battle_log"] = bool(checked)
        save_app_settings(self.app_settings)

    def _save_limitless_key(self):
        self.app_settings = load_app_settings()
        key = self.limitless_key_input.text().strip()
        if key:
            self.app_settings["limitless_api_key"] = key
        else:
            self.app_settings.pop("limitless_api_key", None)
        save_app_settings(self.app_settings)

    def save_parser_settings(self):
        key_value = (self.api_key_input.text() if hasattr(self, "api_key_input") else "").strip()
        self.app_settings = {**load_app_settings(), **self.app_settings}
        if hasattr(self, "ai_provider_combo"):
            provider = self.ai_provider_combo.currentData() or "auto"
            self.app_settings["ai_provider"] = provider
            self.app_settings["local_only_mode"] = provider == "none"
            base_url = self.ai_base_url_input.text().strip()
            model = self.ai_model_input.text().strip()
            for setting, value in (("ai_base_url", base_url), ("ai_model", model)):
                if value:
                    self.app_settings[setting] = value
                else:
                    self.app_settings.pop(setting, None)
            try:
                ai_provider.save_compat_key(self.ai_compat_key_input.text())
            except Exception as exc:
                print(f"[AI] could not save the provider key: {exc}")
        else:
            self.app_settings["local_only_mode"] = bool(
                self.local_only_checkbox.isChecked() if hasattr(self, "local_only_checkbox") else False
            )
        save_app_settings(self.app_settings)
        if key_value:
            save_api_key(key_value)
        else:
            clear_api_key()
        self.refresh_parser_mode_status()
        QMessageBox.information(self, "Parser Settings Saved", "Parser settings were updated successfully.")

    def clear_parser_api_key(self):
        clear_api_key()
        if hasattr(self, "api_key_input"):
            self.api_key_input.clear()
        self.refresh_parser_mode_status()
    
    def add_autorun(self):
        """Add to Windows startup"""
        print("\n" + "="*50)
        print("Adding TCG Live Monitor to Windows startup (headless mode)...")
        print("="*50)
        report = startup_utils.enable_startup(BASE_DIR)
        methods = []
        if report["registry_ok"]:
            methods.append("Registry Run key")
        if report["task_ok"]:
            methods.append("Scheduled Task (elevated)")

        if methods:
            print("\nSuccessfully added to Windows startup!")
            print("   The monitor will now start automatically when you log in.")
            print("   Startup mode: Headless (no console window)")
            print(f"   Methods: {', '.join(methods)}")
            print("="*50 + "\n")
            QMessageBox.information(
                self,
                "Startup Enabled",
                "Windows startup is enabled.\n\n"
                f"Mode: Headless (no console)\n"
                f"Methods: {', '.join(methods)}"
            )
            return

        errors = [msg for msg in (report["registry_error"], report["task_error"]) if msg]
        error_text = "\n".join(errors) if errors else "Unknown startup registration error."
        print(f"\n❌ Error adding to startup:\n   {error_text}")
        print("="*50 + "\n")
        QMessageBox.warning(self, "Startup Failed", error_text)
    
    def remove_autorun(self):
        """Remove from Windows startup"""
        print("\n" + "="*50)
        print("Removing TCG Live Monitor from Windows Startup...")
        print("="*50)
        report = startup_utils.disable_startup()
        if report["registry_ok"] and report["task_ok"]:
            removed = ", ".join(report["removed_tasks"]) if report["removed_tasks"] else "no scheduled tasks were present"
            print("\nSuccessfully removed Windows startup!")
            print("   The monitor will no longer start automatically.")
            print(f"   Removed tasks: {removed}")
            print("="*50 + "\n")
            QMessageBox.information(
                self,
                "Startup Disabled",
                "Windows startup has been removed.\n\n"
                f"Removed tasks: {removed}"
            )
            return

        errors = []
        if report["registry_error"]:
            errors.append(report["registry_error"])
        errors.extend(report["task_errors"])
        error_text = "\n".join(errors) if errors else "Unknown startup removal error."
        print(f"\n❌ Error removing from startup:\n   {error_text}")
        print("="*50 + "\n")
        QMessageBox.warning(self, "Startup Removal Failed", error_text)
    
    def close_application(self):
        """Close the entire application including overlay and monitor process"""
        try:
            # Confirm closure
            reply = QMessageBox.question(
                self, 
                'Close Application',
                'Are you sure you want to close the entire TCG Live Monitor?\n\nThis will stop all monitoring and close all windows.',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            
            if reply == QMessageBox.StandardButton.Yes:
                print("\n" + "="*50)
                print("Closing TCG Live Monitor...")
                print("="*50 + "\n")
                # Closed on purpose: the watchdog leaves it closed until the next sign-in.
                startup_utils.mark_stopped(BASE_DIR)
                
                # Try to terminate the monitor process
                try:
                    import psutil
                    pid_file = os.path.join(BASE_DIR, ".monitor_pid")
                    if os.path.exists(pid_file):
                        with open(pid_file, 'r') as f:
                            monitor_pid = int(f.read().strip())
                        
                        # Kill the monitor process
                        try:
                            process = psutil.Process(monitor_pid)
                            process.terminate()
                            process.wait(timeout=3)
                            print(f"✓ Terminated monitor process (PID: {monitor_pid})")
                        except psutil.NoSuchProcess:
                            print("Monitor process already terminated")
                        except psutil.TimeoutExpired:
                            process.kill()
                            print(f"✓ Force killed monitor process (PID: {monitor_pid})")
                        
                        # Clean up PID file
                        os.remove(pid_file)
                except Exception as e:
                    print(f"Warning: Could not terminate monitor process: {e}")
                
                # Close overlay if it exists
                if hasattr(self, 'parent_overlay') and self.parent_overlay:
                    self.parent_overlay.close()
                
                # Close this window
                self.close()
                
                # Quit the application
                QApplication.quit()
                
        except Exception as e:
            print(f"Error closing application: {e}")
            import traceback
            traceback.print_exc()
    
    def create_stats_cards(self):
        """Headline cards: the numbers you check first, one row."""
        container = QFrame()
        container.setObjectName("statsGrid")

        layout = QGridLayout(container)
        layout.setSpacing(10)
        layout.setContentsMargins(0, 0, 0, 0)

        self.headline_cards = {}
        cards = [
            ("rank", "CURRENT RANK", "#F9A825"),
            ("winrate", "ACTUAL WIN RATE", "#9CC344"),
            ("session", "TODAY", "#4A9FD8"),
            ("form", "LAST 10", "#B388FF"),
        ]
        for col, (key, title, color) in enumerate(cards):
            card, title_label, value_label, sub_label = self.create_stat_card(title, color)
            self.headline_cards[key] = (title_label, value_label, sub_label)
            layout.addWidget(card, 0, col)
            layout.setColumnStretch(col, 1)

        return container

    def create_stat_card(self, title, accent_color):
        """Card with a title, a big value and one line of context."""
        card = QFrame()
        card.setObjectName("statCard")
        card.setStyleSheet(f"""
            QFrame#statCard {{
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(255, 255, 255, 0.03),
                    stop:1 rgba(255, 255, 255, 0.01));
                border: 1px solid rgba(255, 255, 255, 0.08);
                border-radius: 8px;
                border-left: 3px solid {accent_color};
            }}
        """)
        card.setFixedHeight(88)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(2)

        title_label = QLabel(title)
        title_label.setObjectName("cardTitle")
        title_label.setStyleSheet(f"color: {accent_color}; font-size: 9px; font-weight: 600; letter-spacing: 1px;")
        layout.addWidget(title_label)

        value_label = QLabel("--")
        value_label.setObjectName("cardValue")
        value_label.setTextFormat(Qt.TextFormat.RichText)
        value_label.setStyleSheet("color: rgba(255, 255, 255, 0.95); font-size: 28px; font-weight: 700;")
        layout.addWidget(value_label)

        sub_label = QLabel("")
        sub_label.setObjectName("cardSub")
        sub_label.setTextFormat(Qt.TextFormat.RichText)
        sub_label.setStyleSheet("color: rgba(214, 225, 240, 0.62); font-size: 10px;")
        layout.addWidget(sub_label)

        layout.addStretch()
        return card, title_label, value_label, sub_label

    def create_graphs_section(self):
        """Rank and win-rate charts with one shared range selector."""
        container = QFrame()
        container.setObjectName("graphsContainer")
        outer = QVBoxLayout(container)
        outer.setSpacing(6)
        outer.setContentsMargins(0, 0, 0, 0)

        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 0, 0)
        header.setSpacing(4)
        # Taught, not told: a faint "drag to zoom" only the first few times a
        # chart is hovered; once zoomed, a Reset zoom chip instead of words.
        self.chart_hint_label = infotip.HintLabel("Drag across a chart to zoom", "chart_zoom")
        self.chart_hint_label.setObjectName("chartHint")
        header.addWidget(self.chart_hint_label)
        self.chart_reset_btn = QPushButton("Reset zoom")
        self.chart_reset_btn.setObjectName("eloScaleBtn")
        self.chart_reset_btn.setFixedHeight(22)
        self.chart_reset_btn.setToolTip("Back to the full range (or double-click a chart)")
        self.chart_reset_btn.clicked.connect(self._reset_chart_zoom)
        self.chart_reset_btn.hide()
        header.addWidget(self.chart_reset_btn)
        header.addStretch()
        self.chart_range_buttons = {}
        for key, label, tip in self.CHART_RANGES:
            btn = QPushButton(label)
            btn.setObjectName("eloScaleBtn")
            btn.setCheckable(True)
            btn.setChecked(key == self.chart_range)
            btn.setFixedHeight(22)
            btn.setMinimumWidth(30)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda checked=False, range_key=key: self._set_chart_range(range_key))
            header.addWidget(btn)
            self.chart_range_buttons[key] = btn
        outer.addLayout(header)

        row = QHBoxLayout()
        row.setSpacing(10)
        row.setContentsMargins(0, 0, 0, 0)

        self.elo_chart = SeriesChart("#F9A825")
        self.elo_chart.y_format = lambda v: f"{v:,.0f}"
        self.elo_chart.y_min_pad = 6
        self.elo_chart.y_clamp = (0, float("inf"))
        self.elo_chart.empty_text = "No rank readings in this range"
        self.elo_chart.viewChanged.connect(self._update_elo_summary)
        self.elo_summary_label = QLabel("")
        row.addWidget(self.create_graph_card("RANK", self.elo_chart, summary_label=self.elo_summary_label), 1)

        self.winrate_chart = SeriesChart("#9CC344")
        self.winrate_chart.y_format = lambda v: f"{v:.0f}%"
        self.winrate_chart.y_clamp = (0, 100)
        self.winrate_chart.y_include = (50,)
        self.winrate_chart.y_min_pad = 5
        self.winrate_chart.empty_text = "No games in this range"
        self.winrate_chart.ref_lines = [(50, "50%", QColor(255, 255, 255, 60))]
        self.winrate_chart.viewChanged.connect(self._update_winrate_summary)
        self.winrate_summary_label = QLabel("")
        self.chart_hint_label.attach(self.elo_chart, self.winrate_chart)
        window_box = QComboBox()
        window_box.setObjectName("metaCombo")
        for size in (5, 10, 20, 50):
            window_box.addItem(f"Last {size}", size)
        window_box.setCurrentIndex(max(0, window_box.findData(self.winrate_window)))
        window_box.setToolTip("Rolling average (games)")
        window_box.currentIndexChanged.connect(lambda _i, box=window_box: self._set_winrate_window(box.currentData()))
        # One deck or all of them (ignored decks are never in the charts).
        self.winrate_deck_box = QComboBox()
        self.winrate_deck_box.setObjectName("metaCombo")
        self.winrate_deck_box.addItem("All decks", None)
        self.winrate_deck_box.setToolTip("Show the win rate of one deck only")
        self.winrate_deck_box.setMaxVisibleItems(20)
        self.winrate_deck_box.currentIndexChanged.connect(lambda *_: self.update_winrate_graph())
        boxes = QWidget()
        boxes_row = QHBoxLayout(boxes)
        boxes_row.setContentsMargins(0, 0, 0, 0)
        boxes_row.setSpacing(6)
        boxes_row.addWidget(self.winrate_deck_box)
        boxes_row.addWidget(window_box)
        row.addWidget(self.create_graph_card("ADJUSTED WIN RATE", self.winrate_chart, header_widget=boxes,
                                             summary_label=self.winrate_summary_label), 1)
        outer.addLayout(row)
        return container

    def _set_replay_tab_visible(self, visible):
        self._replay_tab_visible = bool(visible)
        if not hasattr(self, "tab_widget") or not hasattr(self, "replay_tab_index"):
            return
        try:
            self.tab_widget.setTabVisible(self.replay_tab_index, self._replay_tab_visible)
            return
        except Exception:
            pass
        try:
            self.tab_widget.tabBar().setTabVisible(self.replay_tab_index, self._replay_tab_visible)
        except Exception:
            pass

    # (key, button text, tooltip)
    CHART_RANGES = (
        ("auto", "Auto", "Current climb"),
        ("session", "Session", "Your latest day of play"),
        ("1w", "1W", "Last 7 days"),
        ("1m", "1M", "Last 30 days"),
        ("3m", "3M", "Last 90 days"),
        ("all", "All", "Everything"),
    )
    CHART_RANGE_DAYS = {"1w": 7, "1m": 30, "3m": 90}

    def _set_chart_range(self, range_key):
        self.chart_range = range_key
        for key, button in getattr(self, "chart_range_buttons", {}).items():
            button.setChecked(key == range_key)
        try:
            self.app_settings["dashboard_chart_range"] = range_key
            save_app_settings(self.app_settings)
        except Exception:
            pass
        self.update_elo_graph()
        self.update_winrate_graph()

    def _filter_winrate_deck(self, battles):
        """Keep the deck picker in step with the decks played (most games
        first) and return only the chosen deck's games."""
        box = getattr(self, "winrate_deck_box", None)
        if box is None:
            return battles
        counts = {}
        for b in battles:
            if b.get("deck"):
                counts[b["deck"]] = counts.get(b["deck"], 0) + 1
        decks = sorted(counts, key=lambda d: (-counts[d], d.lower()))
        if [box.itemData(i) for i in range(1, box.count())] != decks:
            current = box.currentData()
            box.blockSignals(True)
            box.clear()
            box.addItem("All decks", None)
            for deck in decks:
                box.addItem(f"{deck} ({counts[deck]})", deck)
            box.setCurrentIndex(max(0, box.findData(current)) if current else 0)
            box.blockSignals(False)
        chosen = box.currentData()
        return [b for b in battles if b.get("deck") == chosen] if chosen else battles

    def _set_winrate_window(self, size):
        try:
            self.winrate_window = int(size)
        except (TypeError, ValueError):
            return
        try:
            self.app_settings["dashboard_winrate_window"] = self.winrate_window
            save_app_settings(self.app_settings)
        except Exception:
            pass
        self.update_winrate_graph()

    def _chart_view(self, times, auto_view):
        """(first, last) indices for the selected range, or None if empty."""
        n = len(times)
        if n == 0:
            return None
        key = self.chart_range
        if key == "auto":
            return auto_view
        if key == "all":
            return (0, n - 1)
        if key == "session":
            day = times[-1].date()
            first = next(i for i, t in enumerate(times) if t.date() == day)
            return (first, n - 1)
        cutoff = datetime.now() - timedelta(days=self.CHART_RANGE_DAYS.get(key, 7))
        first = next((i for i, t in enumerate(times) if t >= cutoff), None)
        return None if first is None else (first, n - 1)

    def create_graph_card(self, title, chart, header_widget=None, summary_label=None):
        """Graph card: title row, one-line summary of the visible range, chart."""
        card = QFrame()
        card.setObjectName("graphCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(4)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(8)
        title_label = QLabel(title)
        title_label.setObjectName("graphTitle")
        header_row.addWidget(title_label)
        header_row.addStretch()
        if header_widget is not None:
            header_row.addWidget(header_widget, alignment=Qt.AlignmentFlag.AlignRight)
        layout.addLayout(header_row)

        if summary_label is not None:
            summary_label.setObjectName("chartSummary")
            summary_label.setTextFormat(Qt.TextFormat.RichText)
            layout.addWidget(summary_label)

        chart.setMinimumHeight(220)
        layout.addWidget(chart, 1)
        return card

    def _load_timeline(self):
        """Battles (oldest first) and de-duplicated rank readings."""
        battles = []
        for row in self.db.get_battle_timeline():
            if (row[1] or "") in self.ignored_decks:
                continue
            try:
                stamp = datetime.fromisoformat(str(row[0]))
            except (TypeError, ValueError):
                continue
            battles.append({
                "t": stamp, "deck": row[1] or "", "opp": row[2] or "", "result": str(row[3] or ""),
                # what deck_analytics.battle_weight() reads
                "raw": {"timestamp": str(row[0]), "my_rank": row[4], "is_tournament": bool(row[5])},
            })
        ranks = []
        for stamp, rank in self.db.get_elo_history(limit=None) or []:
            try:
                stamp, rank = datetime.fromisoformat(str(stamp)), int(rank)
            except (TypeError, ValueError):
                continue
            # The OCR re-reads the same value many times; keep each change once.
            if ranks and ranks[-1][1] == rank:
                continue
            ranks.append((stamp, rank))
        return battles, ranks

    @staticmethod
    def _result_kind(result):
        value = (result or "").strip().lower()
        if value == "win":
            return "W"
        if value == "loss":
            return "L"
        return "T"

    def _update_headline_cards(self, battles, ranks):
        cards = getattr(self, "headline_cards", None)
        if not cards:
            return
        win_c, loss_c, tie_c = "#66BB6A", "#EF5350", "#9AA5B1"

        def record(games):
            w = sum(1 for b in games if self._result_kind(b["result"]) == "W")
            l = sum(1 for b in games if self._result_kind(b["result"]) == "L")
            return w, l, len(games) - w - l

        def record_text(w, l, t):
            return f"{w}-{l}-{t}" if t else f"{w}-{l}"

        # Current rank
        _title, value, sub = cards["rank"]
        if ranks:
            current = ranks[-1][1]
            peak = self.db.get_max_rank()  # spike-guarded, not the raw maximum
            if peak is None:
                peak = max(r for _t, r in ranks)
            value.setText(f"{current:,}")
            parts = [league_name(current)]
            parts.append("at peak" if current >= peak else f"peak {peak:,}")
            sub.setText(" · ".join(p for p in parts if p))
        else:
            value.setText("--")
            sub.setText("No rank read yet")

        # Win rate (under the chosen tie rule)
        _title, value, sub = cards["winrate"]
        w, l, t = record(battles)
        rate = result_rate(w, l, t)
        value.setText(f"{rate * 100:.1f}%" if rate is not None else "--")
        estimate = ""
        tip = f"<b>Actual win rate</b>: {record_text(w, l, t)} in {len(battles)} games"
        if t:
            tip += f" ({TIE_MODES[tie_mode()][0].lower()})"
        try:
            expansions = cached_expansions("en")
            post = win_rate_posterior(*weighted_record([b["raw"] | {"result": b["result"]} for b in battles], expansions))
            if post["games"] > 0:
                estimate = f" · adjusted {post['mean'] * 100:.0f}%"
                level = int(round(post["level"] * 100))
                tip = infotip.tip(
                    f"<b>Adjusted {post['mean'] * 100:.0f}%</b> · actual {record_text(w, l, t)}",
                    f"Range {_pct_range(post['low'], post['high'])} · {post['games']:.1f} weighted games<br>"
                    f"{formulas.DIM}{RANGE_EXPLAINED.format(level=level)}{formulas.END}<br>" + formulas.estimate(post))
        except Exception:
            pass
        sub.setText(f"{record_text(w, l, t)}{estimate}")
        sub.parentWidget().setToolTip(tip)

        # Latest session (today, or the last day you played)
        title, value, sub = cards["session"]
        if battles:
            day = battles[-1]["t"].date()
            session = [b for b in battles if b["t"].date() == day]
            title.setText("TODAY" if day == datetime.now().date() else f"LAST SESSION · {_short_day(day)}")
            w, l, t = record(session)
            value.setText(record_text(w, l, t))
            details = []
            day_ranks = [r for stamp, r in ranks if stamp.date() == day]
            before = [r for stamp, r in ranks if stamp.date() < day]
            if day_ranks:
                start = before[-1] if before else day_ranks[0]
                delta = day_ranks[-1] - start
                color = win_c if delta > 0 else loss_c if delta < 0 else tie_c
                details.append(f"<span style='color:{color}'>{delta:+,} pts</span>")
            rate = result_rate(w, l, t)
            if rate is not None:
                details.append(f"{rate * 100:.0f}%")
            sub.setText(" · ".join(details))
        else:
            title.setText("TODAY")
            value.setText("--")
            sub.setText("No games yet")

        # Last 10 games: record, form dots, streak
        _title, value, sub = cards["form"]
        recent = battles[-10:]
        if recent:
            w, l, t = record(recent)
            value.setText(record_text(w, l, t))
            colors = {"W": win_c, "L": loss_c, "T": tie_c}
            dots = "".join(f"<span style='color:{colors[self._result_kind(b['result'])]}'>●</span>" for b in recent)
            last_kind = self._result_kind(battles[-1]["result"])
            streak = 0
            for b in reversed(battles):
                if self._result_kind(b["result"]) != last_kind:
                    break
                streak += 1
            sub.setText(f"<span style='letter-spacing:1px'>{dots}</span> &nbsp;{last_kind}{streak}")
        else:
            value.setText("--")
            sub.setText("")

    def create_deck_section(self):
        """Create modern deck usage section"""
        card = QFrame()
        card.setObjectName("deckCard")
        
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        
        # Header
        header = QLabel("DECK PERFORMANCE")
        header.setObjectName("sectionHeader")
        layout.addWidget(header)
        
        # Deck list
        self.deck_list_layout = QVBoxLayout()
        self.deck_list_layout.setSpacing(6)
        layout.addLayout(self.deck_list_layout)
        
        return card
    
    def create_battles_section(self):
        """Create modern battles section"""
        card = QFrame()
        card.setObjectName("battlesCard")
        
        layout = QVBoxLayout(card)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        
        # Header
        header = QLabel("RECENT BATTLES")
        header.setObjectName("sectionHeader")
        layout.addWidget(header)
        
        # Battles list
        self.battles_list_layout = QVBoxLayout()
        self.battles_list_layout.setSpacing(4)
        layout.addLayout(self.battles_list_layout)
        
        return card
    
    def _refresh_if_changed(self):
        """15 s timer: reload only when the database actually changed.

        A full load_stats rebuilds every deck analysis, both graphs and marks
        all deck pages for rebuilding, which made the UI stutter every 15 s
        and the Decks tab freeze on the next visit even with no new data.
        Skipped while hidden (the Show event catches up) and while the user
        is mid-interaction (next tick).
        """
        if not self.isVisible() or self._refresh_blocked():
            return
        try:
            signature = self.db.data_signature()
        except Exception:
            signature = None
        if signature is not None and signature == getattr(self, "_last_data_signature", None):
            return
        self.load_stats()

    def _refresh_blocked(self):
        """A dialog, popup menu, drag/resize or held mouse button: rebuilding
        the pages now would yank things out from under the user."""
        if self.dragging or self.resizing or self.chrome.busy():
            return True
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return True
        app = QApplication.instance()
        return bool(app is not None and (app.activePopupWidget() is not None
                                         or app.activeModalWidget() is not None))

    def load_stats(self):
        """Load and display all statistics"""
        if self.tab_widget.tabText(self.tab_widget.currentIndex()) == SETTINGS_TAB:
            QTimer.singleShot(0, self._refresh_battle_mgmt_if_stale)
        try:
            try:
                self._last_data_signature = self.db.data_signature()
            except Exception:
                self._last_data_signature = None
            stats_scroll_value = None
            if hasattr(self, "stats_scroll"):
                try:
                    stats_scroll_value = self.stats_scroll.verticalScrollBar().value()
                except Exception:
                    stats_scroll_value = None

            # Headline cards + charts share one read of the timeline
            self._timeline = self._load_timeline()
            self._update_headline_cards(*self._timeline)
            try:
                self.update_elo_graph()
                self.update_winrate_graph()
            except Exception as graph_error:
                print(f"Graph error: {graph_error}")
                import traceback
                traceback.print_exc()
            
            deck_rows = self.db.get_deck_usage_stats(limit=None)
            self.deck_analyses = [
                self._build_deck_analysis(deck_name, games, wins, losses, ties, last_played)
                for deck_name, games, wins, losses, ties, last_played in deck_rows
            ]
            
            # Load deck usage
            self.update_deck_usage(self.deck_analyses)
            self._deck_dashboards_dirty = True
            if hasattr(self, "tab_widget") and self.tab_widget.currentIndex() == getattr(self, "decks_tab_index", -1):
                self._refresh_deck_dashboards(self.deck_analyses)
            elif not getattr(self, "_deck_pages_prebuilt", False):
                # Pre-build the deck tabs shortly after the first load (tab
                # shells now, pages one by one), so the first click into
                # Decks or on a deck is instant instead of freezing. Later
                # refreshes only mark them dirty: the Decks tab rebuilds the
                # visible page when shown, the rest on first view (BUG-028).
                QTimer.singleShot(1500, self._prebuild_deck_dashboards)

            # Load recent battles
            self.update_recent_battles()

            if stats_scroll_value is not None and hasattr(self, "stats_scroll"):
                QTimer.singleShot(0, lambda v=stats_scroll_value: self._restore_scroll_value(self.stats_scroll, v))
            
        except Exception as e:
            print(f"Error loading stats: {e}")
            import traceback
            traceback.print_exc()
    
    def update_elo_graph(self):
        """Rank chart: one point per rank change, coloured up/down."""
        try:
            battles, ranks = getattr(self, "_timeline", None) or self._load_timeline()
            chart = self.elo_chart
            points = []
            b_index = 0
            for i, (stamp, rank) in enumerate(ranks):
                # Most recent battle saved before this reading (rank is read
                # just after the game ends).
                while b_index < len(battles) and battles[b_index]["t"] <= stamp + timedelta(minutes=2):
                    b_index += 1
                battle = battles[b_index - 1] if b_index else None
                delta = rank - ranks[i - 1][1] if i else 0
                if delta > 0:
                    dot, head = "#66BB6A", f"{rank:,}   ▲ {delta:,}"
                elif delta < 0:
                    dot, head = "#EF5350", f"{rank:,}   ▼ {-delta:,}"
                else:
                    dot, head = None, f"{rank:,}"
                tip = [head]
                recent = bool(battle and stamp - battle["t"] < timedelta(hours=3))
                if recent:
                    kind = self._result_kind(battle["result"])
                    tip.append(f"{kind} vs {battle['opp']}" if battle["opp"] else {"W": "Win", "L": "Loss", "T": "Tie"}[kind])
                tip.append(f"{_short_day(stamp)} · {_clock(stamp)} · {league_name(rank)}")
                if recent and battle["deck"]:
                    tip.append(f"with {battle['deck']}")
                points.append({"y": rank, "t": stamp, "dot": dot, "tip": tip})

            # Auto: the current climb - walk back until a league-scale jump
            # (e.g. ladder points → Master points) or a 3-week break.
            n = len(points)
            first = n - 1
            while first > 0 and first > n - 60:
                gap = ranks[first][0] - ranks[first - 1][0]
                if abs(ranks[first][1] - ranks[first - 1][1]) >= 300 or gap > timedelta(days=21):
                    break
                first -= 1
            first = min(first, max(0, n - 3))
            view = self._chart_view([p["t"] for p in points], (max(0, first), n - 1))
            if view and view[0] > 0 and self.chart_range in self.CHART_RANGE_DAYS.keys() | {"session"}:
                # Start from the rank you had going into the window, so the
                # change matches the Today card (+pts since last session).
                view = (view[0] - 1, view[1])

            chart.ref_lines = [(threshold, name, QColor(249, 168, 37, 70)) for threshold, _key, name in LEAGUES if threshold > 0]
            if view is None:
                chart.set_data([])
            else:
                chart.set_data(points, auto_view=view)
        except Exception as e:
            print(f"Error in Elo graph: {e}")
            import traceback
            traceback.print_exc()

    def _update_elo_summary(self, first, last, custom):
        self._update_chart_hint()
        points = self.elo_chart.visible_points()
        if not points:
            self.elo_summary_label.setText("<span style='color:rgba(214,225,240,0.5)'>No rank changes in this range</span>")
            return
        start, end = points[0]["y"], points[-1]["y"]
        peak = max(p["y"] for p in points)
        delta = end - start
        color = "#66BB6A" if delta > 0 else "#EF5350" if delta < 0 else "#9AA5B1"
        arrow = "▲" if delta > 0 else "▼" if delta < 0 else "■"
        self.elo_summary_label.setText(
            f"<span style='color:#F4F9FF;font-size:13px;font-weight:700'>{start:,} → {end:,}</span>"
            f"&nbsp;&nbsp;<span style='color:{color};font-weight:700'>{arrow} {abs(delta):,}</span>"
            f"<span style='color:rgba(214,225,240,0.55)'>&nbsp;&nbsp;·&nbsp; {_range_dates(points)}</span>"
        )
        low = min(p["y"] for p in points)
        self.elo_summary_label.setToolTip(infotip.tip(
            f"<b>{start:,} → {end:,}</b> ({delta:+,}) · peak {peak:,}",
            f"Low {low:,} · {len(points)} rank changes in view."))

    def update_winrate_graph(self):
        """Win-rate chart: weighted Bayesian estimate with its 90% likely range
        (narrows as games accumulate), rolling last-N dashed, result strip.

        Same maths as the deck pages: each game weighted by era x league /
        tournament (Settings → Data Weights), record rescaled to Kish's
        effective sample, Beta(2, 2) posterior under the tie rule.
        """
        try:
            battles, _ranks = getattr(self, "_timeline", None) or self._load_timeline()
            battles = self._filter_winrate_deck(battles)
            chart = self.winrate_chart
            size = self.winrate_window
            expansions = cached_expansions("en")
            level = int(round(CREDIBLE_LEVEL * 100))
            points = []
            win_c, loss_c, tie_c = "#66BB6A", "#EF5350", "#9AA5B1"
            kinds = [self._result_kind(b["result"]) for b in battles]
            total = sq = ws = ls = ts = 0.0
            for i, battle in enumerate(battles):
                kind = kinds[i]
                weight = battle_weight(battle["raw"], expansions)
                if weight > 0:
                    total += weight
                    sq += weight * weight
                    if kind == "W":
                        ws += weight
                    elif kind == "L":
                        ls += weight
                    else:
                        ts += weight
                scale = total / sq if sq else 0.0  # (sum w)^2 / sum w^2 / sum w
                post = win_rate_posterior(ws * scale, ls * scale, ts * scale)
                window = kinds[max(0, i - size + 1):i + 1]
                w, l, t = window.count("W"), window.count("L"), window.count("T")
                rolling = result_rate(w, l, t)
                color = {"W": win_c, "L": loss_c, "T": tie_c}[kind]
                label = {"W": "Win", "L": "Loss", "T": "Tie"}[kind]
                record = f"{w}-{l}-{t}" if t else f"{w}-{l}"
                tip = [
                    f"{post['mean'] * 100:.0f}%   range {_pct_range(post['low'], post['high'])}",
                    f"Game {i + 1} · {kind} vs {battle['opp']}" if battle["opp"] else f"Game {i + 1} · {label}",
                    f"{_short_day(battle['t'])} · {_clock(battle['t'])}",
                ]
                if battle["deck"]:
                    tip.append(f"with {battle['deck']}")
                if rolling is not None:
                    tip.append(f"Last {len(window)}: {rolling * 100:.0f}% ({record})")
                if weight <= 0:
                    tip.append("Older format, not counted")
                elif abs(weight - 1.0) >= 0.005:
                    tip.append(f"Counts ×{weight:.2f} · {post['games']:.1f} weighted games")
                points.append({
                    "y": post["mean"] * 100,
                    "lo": post["low"] * 100,
                    "hi": post["high"] * 100,
                    "alt": rolling * 100 if rolling is not None else None,
                    "t": battle["t"],
                    "dot": color,
                    "strip": color,
                    "tip": tip,
                    "post": post,
                })
            self._winrate_level = level
            n = len(points)
            # Auto: enough games to watch the range narrow, still readable.
            view = self._chart_view([p["t"] for p in points], (max(0, n - 100), n - 1))
            if view is None:
                chart.set_data([])
            else:
                chart.set_data(points, auto_view=view)
        except Exception as e:
            print(f"Error in win rate graph: {e}")
            import traceback
            traceback.print_exc()

    def _update_winrate_summary(self, first, last, custom):
        self._update_chart_hint()
        # The chart's games (one deck's when the deck filter is set).
        battles = self._filter_winrate_deck((getattr(self, "_timeline", None) or ([], []))[0])
        games = battles[first:last + 1] if self.winrate_chart.points else []
        if not games:
            self.winrate_summary_label.setText("<span style='color:rgba(214,225,240,0.5)'>No games in this range</span>")
            return
        post = self.winrate_chart.points[last]["post"]
        kinds = [self._result_kind(b["result"]) for b in games]
        w, l, t = kinds.count("W"), kinds.count("L"), kinds.count("T")
        record = f"{w}-{l}-{t}" if t else f"{w}-{l}"
        color = "#66BB6A" if post["low"] > 0.5 else "#EF5350" if post["high"] < 0.5 else "#F4F9FF"
        level = getattr(self, "_winrate_level", 90)
        self.winrate_summary_label.setText(
            f"<span style='color:{color};font-size:13px;font-weight:700'>{post['mean'] * 100:.0f}%</span>"
            f"<span style='color:rgba(214,225,240,0.75)'>&nbsp; {_pct_range(post['low'], post['high'])}</span>"
            f"<span style='color:rgba(214,225,240,0.55)'>&nbsp;&nbsp;·&nbsp; {record} &nbsp;·&nbsp; "
            f"{_range_dates(games, key='t')}</span>"
        )
        self.winrate_summary_label.setToolTip(infotip.tip(
            f"<b>Estimated {post['mean'] * 100:.0f}%</b> · range {_pct_range(post['low'], post['high'])}",
            f"{post['p_above_even'] * 100:.0f}% chance it's above {_par_text(post.get('par', 0.5))} · "
            f"{post['games']:.1f} weighted games<br>"
            f"{formulas.DIM}{RANGE_EXPLAINED.format(level=level)}{formulas.END}<br>" + formulas.estimate(post)))

    def _update_chart_hint(self):
        label = getattr(self, "chart_hint_label", None)
        if label is None:
            return
        zoomed = any(getattr(c, "custom", False) for c in (getattr(self, "elo_chart", None), getattr(self, "winrate_chart", None)) if c)
        if zoomed:
            label.used()
        self.chart_reset_btn.setVisible(zoomed)

    def _reset_chart_zoom(self):
        for chart in (getattr(self, "elo_chart", None), getattr(self, "winrate_chart", None)):
            if chart is not None and chart.custom:
                chart.reset_view()

    def update_deck_usage(self, deck_analyses=None):
        """Update the dashboard deck summary with richer, clickable deck stats."""
        try:
            # Clear existing
            while self.deck_list_layout.count():
                child = self.deck_list_layout.takeAt(0)
                if child.widget():
                    child.widget().deleteLater()
            
            deck_analyses = deck_analyses if deck_analyses is not None else self.deck_analyses
            hidden = sum(1 for a in deck_analyses if a.get("deck_name") in self.ignored_decks)
            deck_analyses = [a for a in deck_analyses if a.get("deck_name") not in self.ignored_decks]
            if hidden:
                note = QLabel(f"{hidden} hidden")
                note.setToolTip("Ignored decks. Un-ignore on the deck's page.")
                note.setStyleSheet("color: rgba(214,225,240,0.38); font-size: 10px;")
                self.deck_list_layout.addWidget(note)

            if not deck_analyses:
                no_data = QLabel("No deck data yet")
                no_data.setObjectName("noData")
                no_data.setStyleSheet("color: rgba(255, 255, 255, 0.3); font-size: 11px; font-style: italic;")
                self.deck_list_layout.addWidget(no_data)
                return
            
            for analysis in deck_analyses[:8]:
                summary = analysis.get("summary", {})
                bayes_pct = summary.get("mean", 0) * 100.0
                ci_low = summary.get("low", 0) * 100.0
                ci_high = summary.get("high", 0) * 100.0
                matched_meta = analysis.get("matched_meta")
                deck_icons = analysis.get("deck_icons", [])

                row_button = QPushButton()
                row_button.setCursor(Qt.CursorShape.PointingHandCursor)
                row_button.setMinimumHeight(58)
                row_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                row_button.setStyleSheet("""
                    QPushButton {
                        background-color: rgba(255, 255, 255, 0.025);
                        border-radius: 8px;
                        border: 1px solid rgba(255,255,255,0.04);
                        text-align: left;
                        padding: 0px;
                    }
                    QPushButton:hover {
                        background-color: rgba(255, 255, 255, 0.06);
                        border-color: rgba(74,159,216,0.25);
                    }
                """)
                row_button.clicked.connect(lambda checked=False, deck_name=analysis.get("deck_name", ""): self.open_deck_dashboard(deck_name))

                row_layout = QVBoxLayout(row_button)
                row_layout.setContentsMargins(10, 8, 10, 8)
                row_layout.setSpacing(6)

                top_row = QHBoxLayout()
                top_row.setContentsMargins(0, 0, 0, 0)
                top_row.setSpacing(8)
                deck_cell = self._create_deck_cell_widget(
                    analysis.get("deck_name", ""),
                    deck_icons,
                    subtitle=f"{analysis.get('record')}",
                )
                self._set_mouse_passthrough(deck_cell)
                top_row.addWidget(deck_cell)
                top_row.addStretch()

                right_col = QVBoxLayout()
                right_col.setContentsMargins(0, 0, 0, 0)
                right_col.setSpacing(1)

                # Same estimate and range as the deck's own page.
                post = analysis.get("posterior") or {}
                if post:
                    bayes_pct = post["mean"] * 100.0
                    ci_low, ci_high = post["low"] * 100.0, post["high"] * 100.0
                raw_games = analysis.get("games") or 0
                actual = (analysis.get("wins", 0) / raw_games * 100.0) if raw_games else 0.0
                stale = bool(post) and post.get("games", 0) <= 0  # every game is from an older format
                row_details = [f"Range {ci_low:.0f}–{ci_high:.0f}% · {raw_games} game{'s' if raw_games != 1 else ''} "
                               f"({actual:.0f}% actual)"]
                if post:
                    row_details.append(f"{post['p_above_even'] * 100:.0f}% chance it's above {_par_text(post.get('par', 0.5))}")
                    if post.get("alpha"):
                        row_details.append(formulas.estimate(post))
                if matched_meta:
                    row_details.append(f"Limitless archetype: {matched_meta['row'].get('deck')} (#{matched_meta.get('rank')})")
                if stale:
                    row_details.append("All games are from an older format, so they don't count toward the estimate.")
                row_tip = infotip.tip(f"<b>{bayes_pct:.0f}% est</b> · {analysis.get('record')}", "<br>".join(row_details))
                row_button.setToolTip(row_tip)
                wr_label = QLabel("--" if stale else f"{bayes_pct:.0f}%")
                wr_label.setStyleSheet(f"color: {'#8A97AA' if stale else self._percent_accent(bayes_pct)}; font-size: 13px; font-weight: 700;")
                wr_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                wr_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                right_col.addWidget(wr_label)

                meta_label = QLabel("Older format" if stale else f"{ci_low:.0f}–{ci_high:.0f}%")
                meta_label.setStyleSheet("color: rgba(255,255,255,0.55); font-size: 9px;")
                meta_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                meta_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                right_col.addWidget(meta_label)
                top_row.addLayout(right_col)
                row_layout.addLayout(top_row)

                bar_container = QFrame()
                bar_container.setFixedHeight(6)
                bar_container.setStyleSheet("""
                    QFrame {
                        background-color: rgba(255, 255, 255, 0.05);
                        border-radius: 3px;
                    }
                """)

                bar_layout = QHBoxLayout(bar_container)
                bar_layout.setContentsMargins(0, 0, 0, 0)
                bar_layout.setSpacing(0)
                fill_bar = QFrame()
                fill_bar.setFixedHeight(6)
                gradient_color = (
                    "stop:0 #5C6675, stop:1 #6B7585" if stale else
                    "stop:0 #66BB6A, stop:1 #81C784" if bayes_pct >= 55 else
                    "stop:0 #4A9FD8, stop:1 #6BB6E8" if bayes_pct >= 50 else
                    "stop:0 #EF5350, stop:1 #E57373"
                )
                fill_bar.setStyleSheet(f"""
                    QFrame {{
                        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, {gradient_color});
                        border-radius: 3px;
                    }}
                """)
                bar_container.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                fill_bar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                fill = 0 if stale else max(0, min(100, int(round(bayes_pct))))
                bar_layout.addWidget(fill_bar, fill)
                bar_layout.addStretch(max(0, 100 - fill))
                row_layout.addWidget(bar_container)

                self.deck_list_layout.addWidget(row_button)
        
        except Exception as e:
            print(f"Error updating deck usage: {e}")
    
    def update_recent_battles(self):
        """Update recent battles with modern styling"""
        try:
            # Clear existing
            while self.battles_list_layout.count():
                child = self.battles_list_layout.takeAt(0)
                if child.widget():
                    child.widget().deleteLater()
            
            battles = [b for b in self.db.get_recent_battles(limit=200)
                       if (b[1] or "") not in self.ignored_decks][:10]
            
            if not battles:
                no_data = QLabel("No battles yet")
                no_data.setStyleSheet("color: rgba(255, 255, 255, 0.3); font-size: 11px; font-style: italic;")
                self.battles_list_layout.addWidget(no_data)
                return
            
            for battle in battles:
                timestamp, my_deck, opp_deck, result, my_rank, log_file, is_tournament = battle
                
                battle_row = QPushButton()  # Changed to QPushButton for clickability
                battle_row.setFixedHeight(32)
                battle_row.setCursor(Qt.CursorShape.PointingHandCursor)
                battle_row.setStyleSheet("""
                    QPushButton {
                        background-color: rgba(255, 255, 255, 0.02);
                        border-radius: 4px;
                        border: none;
                        text-align: left;
                        padding: 0px;
                    }
                    QPushButton:hover {
                        background-color: rgba(255, 255, 255, 0.06);
                    }
                    QPushButton:pressed {
                        background-color: rgba(255, 255, 255, 0.08);
                    }
                """)
                
                # Connect click event
                if log_file:
                    battle_row.clicked.connect(lambda checked=False, lf=log_file: self.open_battle_replay(lf))
                    battle_row.setToolTip("Open replay")
                
                layout = QHBoxLayout(battle_row)
                layout.setContentsMargins(10, 4, 10, 4)
                layout.setSpacing(10)
                
                # Result indicator
                result_indicator = QFrame()
                result_indicator.setFixedSize(4, 20)
                color = "#66BB6A" if result == "Win" else "#EF5350"
                result_indicator.setStyleSheet(f"""
                    QFrame {{
                        background-color: {color};
                        border-radius: 2px;
                    }}
                """)
                layout.addWidget(result_indicator)
                
                # Decks
                decks_text = f"{my_deck[:18]} vs {opp_deck[:18]}"
                decks_label = QLabel(decks_text)
                decks_label.setStyleSheet("color: rgba(255, 255, 255, 0.8); font-size: 10px;")
                layout.addWidget(decks_label)

                # Yellow "Limitless Tournament" tag for tournament games
                if is_tournament:
                    tourney_tag = QLabel("Limitless Tournament")
                    tourney_tag.setStyleSheet("""
                        QLabel {
                            color: #FFD54F;
                            background-color: rgba(255, 213, 79, 0.12);
                            border: 1px solid rgba(255, 213, 79, 0.45);
                            border-radius: 3px;
                            font-size: 8px;
                            font-weight: 600;
                            padding: 1px 5px;
                        }
                    """)
                    layout.addWidget(tourney_tag)
                
                layout.addStretch()
                
                # Time
                try:
                    time_obj = datetime.fromisoformat(timestamp)
                    time_str = time_obj.strftime("%m/%d %H:%M")
                except:
                    time_str = "Unknown"
                
                time_label = QLabel(time_str)
                time_label.setStyleSheet("color: rgba(255, 255, 255, 0.4); font-size: 9px;")
                time_label.setFixedWidth(65)
                layout.addWidget(time_label)
                
                self.battles_list_layout.addWidget(battle_row)
        
        except Exception as e:
            print(f"Error updating recent battles: {e}")
    
    def _resolve_log_file_path(self, log_file_path):
        if not log_file_path:
            return None
        resolved_path = log_file_path
        if not os.path.isabs(resolved_path):
            resolved_path = os.path.join(BASE_DIR, "Logs", resolved_path)
        return os.path.abspath(resolved_path)

    def _launch_ptcgl_replay_browser(self, log_file_path, *, headless=False, action_index=0):
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:
            raise RuntimeError(f"Playwright is not available: {e}") from e

        with sync_playwright() as playwright:
            browser = None
            context = None
            launch_kwargs = {
                "headless": headless,
                "args": ["--new-window", "--start-maximized"],
            }
            launch_attempts = [
                ("msedge", lambda: playwright.chromium.launch(channel="msedge", **launch_kwargs)),
                ("chrome", lambda: playwright.chromium.launch(channel="chrome", **launch_kwargs)),
                ("chromium", lambda: playwright.chromium.launch(**launch_kwargs)),
            ]

            last_error = None
            for browser_name, launcher in launch_attempts:
                try:
                    browser = launcher()
                    context_kwargs = {}
                    if not headless:
                        context_kwargs["no_viewport"] = True
                    context = browser.new_context(**context_kwargs)
                    print(f"Opened PTCGL Replay using {browser_name}")
                    break
                except Exception as e:
                    last_error = e
                    browser = None
                    context = None

            if context is None:
                raise RuntimeError(f"Unable to launch a supported browser for PTCGL Replay: {last_error}")

            try:
                page = context.new_page()
                page.goto(PTCGL_REPLAY_URL, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_selector('input[type="file"][accept=".txt"]', state="attached", timeout=60000)
                page.locator('input[type="file"][accept=".txt"]').set_input_files(log_file_path)
                page.wait_for_timeout(1500)
                page.wait_for_load_state("networkidle", timeout=60000)
                page.wait_for_selector("text=ACTION LOG", timeout=15000)
                try:
                    action_index = max(0, int(action_index or 0))
                except Exception:
                    action_index = 0
                if action_index > 0:
                    next_action = page.locator('button[title="Next action"]')
                    for _ in range(action_index):
                        next_action.click(timeout=5000)
                        page.wait_for_timeout(35)
                page.bring_to_front()
                if headless:
                    return
                while any(not open_page.is_closed() for open_page in context.pages):
                    time.sleep(1.0)
            finally:
                try:
                    context.close()
                except Exception:
                    pass
                try:
                    browser.close()
                except Exception:
                    pass

    def _open_replay_manually(self, log_file_path):
        """Last resort: open PTCGL Replay in the default browser and show the log in Explorer to drag in."""
        print(f"Opening PTCGL Replay in your browser; drag {os.path.basename(log_file_path)} onto the page.")
        try:
            webbrowser.open(PTCGL_REPLAY_URL)
        except Exception as e:
            print(f"Could not open the browser: {e}")
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", f"/select,{os.path.normpath(log_file_path)}"])
        except Exception as e:
            print(f"Could not show the log file: {e}")

    def open_battle_replay(self, log_file_path):
        """Open a battle log in PTCGL Replay and auto-load the .txt file."""
        try:
            resolved_path = self._resolve_log_file_path(log_file_path)
            if not resolved_path:
                print("No log file associated with this battle")
                return
            if not os.path.exists(resolved_path):
                print(f"Log file not found: {resolved_path}")
                return

            self._ensure_replay_view()
            if WEBENGINE_AVAILABLE and getattr(self, "replay_view", None) is not None and getattr(self, "replay_page", None) is not None:
                self._replay_request_token += 1
                self.replay_pending_log_path = resolved_path
                self.replay_status_label.setText(f"Closing previous replay and loading {os.path.basename(resolved_path)}…")
                self._rebuild_replay_page()
                self.replay_page.queue_upload(resolved_path)
                self._set_replay_tab_visible(True)
                self.tab_widget.setCurrentIndex(self.replay_tab_index)
                self.replay_view.load(QUrl(PTCGL_REPLAY_URL))
                print(f"Opening battle replay in embedded tab for: {resolved_path}")
                return

            def worker():
                try:
                    self._launch_ptcgl_replay_browser(resolved_path, headless=False)
                except Exception as e:
                    print(f"Error opening PTCGL Replay: {e}")
                    self._open_replay_manually(resolved_path)

            threading.Thread(target=worker, daemon=True).start()
            print(f"Opening battle replay for: {resolved_path}")
        except Exception as e:
            print(f"Error starting PTCGL Replay launch: {e}")

    def _set_battle_mgmt_status(self, message, *, error=False):
        if not hasattr(self, "battle_mgmt_status_label"):
            return
        color = "rgba(255, 170, 170, 0.9)" if error else "rgba(255, 255, 255, 0.62)"
        self.battle_mgmt_status_label.setStyleSheet(f"color: {color}; font-size: 10px;")
        self.battle_mgmt_status_label.setText(message)

    def _handle_battle_mgmt_cell_clicked(self, row, column):
        table = getattr(self, "battle_mgmt_table", None)
        if table is None:
            return
        if column not in (1, 2, 3, 4, 5, 6):
            return
        item = table.item(row, column)
        if item and (item.flags() & Qt.ItemFlag.ItemIsEditable):
            table.editItem(item)

    def open_log_file_on_pc(self, log_file_path):
        """Open a battle log .txt file with the default text editor."""
        try:
            resolved_path = self._resolve_log_file_path(log_file_path)
            if not resolved_path or not os.path.exists(resolved_path):
                self._set_battle_mgmt_status(f"Log file not found: {log_file_path}", error=True)
                return
            if os.name == "nt":
                os.startfile(resolved_path)  # type: ignore[attr-defined]
            else:
                import subprocess
                subprocess.Popen(["xdg-open", resolved_path])
            self._set_battle_mgmt_status(f"Opened log: {os.path.basename(resolved_path)}")
        except Exception as exc:
            self._set_battle_mgmt_status(f"Could not open log: {exc}", error=True)

    def _normalize_battle_mgmt_field(self, column, raw_value):
        text = (raw_value or "").strip()
        if column in (1, 2):
            return text or "Unknown"
        if column == 3:
            normalized = text.casefold()
            result_map = {
                "win": "Win",
                "w": "Win",
                "loss": "Loss",
                "lose": "Loss",
                "l": "Loss",
                "tie": "Tie",
                "draw": "Tie",
                "t": "Tie",
            }
            if normalized not in result_map:
                raise ValueError("Result must be Win, Loss, or Tie.")
            return result_map[normalized]
        if column == 4:
            if not text:
                return None
            rank = int(text)
            if rank < 0:
                raise ValueError("Rank must be 0 or higher.")
            return rank
        if column == 5:
            if not text:
                return None
            confidence = int(text)
            if confidence < 0 or confidence > 100:
                raise ValueError("Confidence must be between 0 and 100.")
            return confidence
        if column == 6:
            return text or "Manual"
        raise ValueError("That field is not editable.")

    def _make_battle_mgmt_item(self, battle_id, value, *, editable=False):
        item = QTableWidgetItem("" if value is None else str(value))
        item.setData(Qt.ItemDataRole.UserRole, battle_id)
        item.setData(Qt.ItemDataRole.UserRole + 1, value)
        flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
        if editable:
            flags |= Qt.ItemFlag.ItemIsEditable
        item.setFlags(flags)
        return item

    def _populate_battle_mgmt_actions(self, row, buttons):
        """One cell of compact buttons: [(label, tooltip, callback or None, object_name)]."""
        wrapper = QWidget()
        wrapper.setStyleSheet("background: transparent;")
        wrap_layout = QHBoxLayout(wrapper)
        wrap_layout.setContentsMargins(4, 0, 4, 0)
        wrap_layout.setSpacing(4)
        wrap_layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        for label, tip, callback, object_name in buttons:
            button = QPushButton(label)
            button.setObjectName(object_name)
            button.setToolTip(tip)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(26)
            button.setStyleSheet("padding: 0px 8px;")
            button.setEnabled(callback is not None)
            if callback is not None:
                button.clicked.connect(callback)
            wrap_layout.addWidget(button)
        self.battle_mgmt_table.setCellWidget(row, 7, wrapper)

    def _refresh_battle_mgmt_if_stale(self):
        """Keeps the editor current without a Refresh button: rebuilt when the
        data changed since it was filled (never while a field is being edited)."""
        table = getattr(self, "battle_mgmt_table", None)
        if table is None or table.state() == QAbstractItemView.State.EditingState:
            return
        try:
            signature = self.db.data_signature()
        except Exception:
            signature = None
        if signature is None or signature != getattr(self, "_battle_mgmt_signature", None):
            self.refresh_battle_management()

    def _handle_battle_mgmt_item_changed(self, item):
        if not item or getattr(self, "_battle_mgmt_populating", False):
            return

        column = item.column()
        if column not in (1, 2, 3, 4, 5, 6):
            return

        battle_id = item.data(Qt.ItemDataRole.UserRole)
        original_value = item.data(Qt.ItemDataRole.UserRole + 1)
        if not battle_id:
            return

        try:
            normalized_value = self._normalize_battle_mgmt_field(column, item.text())
        except Exception as exc:
            self._battle_mgmt_populating = True
            try:
                item.setText("" if original_value is None else str(original_value))
            finally:
                self._battle_mgmt_populating = False
            self._set_battle_mgmt_status(f"Battle #{battle_id} not saved: {exc}", error=True)
            return

        if normalized_value == original_value:
            return

        field_map = {
            1: "my_deck",
            2: "opponent_deck",
            3: "result",
            4: "my_rank",
            5: "confidence",
            6: "deck_source",
        }
        updates = {field_map[column]: normalized_value}
        if column == 2 and normalized_value:
            # You set the opponent's deck: it's yours now (the detectors learn from it).
            updates.update(deck_source="Manual", confidence=100)

        try:
            changed = self.db.update_battle_record(battle_id, updates=updates)
        except Exception as exc:
            self._battle_mgmt_populating = True
            try:
                item.setText("" if original_value is None else str(original_value))
            finally:
                self._battle_mgmt_populating = False
            self._set_battle_mgmt_status(f"Battle #{battle_id} failed to save: {exc}", error=True)
            return

        if not changed:
            self._set_battle_mgmt_status(f"Battle #{battle_id} could not be updated.", error=True)
            return

        self._battle_mgmt_populating = True
        try:
            item.setText("" if normalized_value is None else str(normalized_value))
        finally:
            self._battle_mgmt_populating = False
        item.setData(Qt.ItemDataRole.UserRole + 1, normalized_value)
        self._set_battle_mgmt_status(f"Saved battle #{battle_id}.")
        self._deck_dashboards_dirty = True
        QTimer.singleShot(0, self.load_stats)
    
    def refresh_battle_management(self):
        """Refresh the battle management editor."""
        table = getattr(self, "battle_mgmt_table", None)
        if table is None:
            return

        try:
            self._battle_mgmt_populating = True
            table.clearContents()
            table.setRowCount(0)

            try:
                self._battle_mgmt_signature = self.db.data_signature()
            except Exception:
                self._battle_mgmt_signature = None
            battles = self.db.get_recent_battles_with_ids(limit=BATTLE_MGMT_LIMIT)
            if not battles:
                self._set_battle_mgmt_status("No battles found.")
                return

            for row, battle in enumerate(battles):
                table.insertRow(row)
                battle_id, timestamp, my_deck, opp_deck, result, my_rank, confidence, deck_source, log_file, is_tournament = battle

                try:
                    time_obj = datetime.fromisoformat(timestamp)
                    time_str = time_obj.strftime("%b %d · %H:%M")
                except Exception:
                    time_str = timestamp

                items = [
                    self._make_battle_mgmt_item(battle_id, time_str, editable=False),
                    self._make_battle_mgmt_item(battle_id, my_deck, editable=True),
                    self._make_battle_mgmt_item(battle_id, opp_deck, editable=True),
                    self._make_battle_mgmt_item(battle_id, result, editable=True),
                    self._make_battle_mgmt_item(battle_id, my_rank, editable=True),
                    self._make_battle_mgmt_item(battle_id, confidence, editable=True),
                    self._make_battle_mgmt_item(battle_id, deck_source, editable=True),
                    self._make_battle_mgmt_item(battle_id, "", editable=False),
                ]
                log_name = os.path.basename(log_file) if log_file else ""
                items[0].setToolTip(f"Battle #{battle_id} · {timestamp}" + (" · tournament" if is_tournament else "")
                                    + (f"\n{log_name}" if log_name else ""))
                if is_tournament:
                    items[0].setForeground(QColor("#FFD54F"))  # tournament game (was a trophy emoji)
                for column, item in enumerate(items):
                    table.setItem(row, column, item)

                self._populate_battle_mgmt_actions(row, [
                    ("Replay", "Open this battle in the Replay tab",
                     (lambda checked=False, lf=log_file: self.open_battle_replay(lf)) if log_file else None,
                     "battleMgmtReplayBtn"),
                    ("Log", f"Open {log_name}" if log_name else "No log file",
                     (lambda checked=False, lf=log_file: self.open_log_file_on_pc(lf)) if log_file else None,
                     "battleMgmtReplayBtn"),
                    ("Delete", f"Delete battle #{battle_id}",
                     lambda checked=False, bid=battle_id: self.delete_battle(bid),
                     "battleMgmtDeleteBtn"),
                ])

            self._set_battle_mgmt_status("")
            print(f"Loaded {len(battles)} battles for management")

        except Exception as e:
            print(f"Error refreshing battle management: {e}")
            import traceback
            traceback.print_exc()
            self._set_battle_mgmt_status(f"Could not load battle management: {e}", error=True)
        finally:
            self._battle_mgmt_populating = False
    
    def delete_battle(self, battle_id):
        """Delete a battle from the database"""
        try:
            # Confirm deletion
            reply = QMessageBox.question(
                self, 
                'Confirm Delete',
                f'Are you sure you want to delete battle #{battle_id}?\n\nThis will also update your session stats.',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            
            if reply == QMessageBox.StandardButton.No:
                return

            if not self.db.delete_battle(battle_id):
                self._set_battle_mgmt_status(f"Battle #{battle_id} was not found.", error=True)
                return
            
            print(f"✓ Deleted battle #{battle_id}")
            
            # Refresh the list and main stats
            self.refresh_battle_management()
            self._set_battle_mgmt_status(f"Deleted battle #{battle_id}.")
            self._deck_dashboards_dirty = True
            self.load_stats()
            
        except Exception as e:
            print(f"Error deleting battle: {e}")
            import traceback
            traceback.print_exc()
            self._set_battle_mgmt_status(f"Could not delete battle #{battle_id}: {e}", error=True)
    
    def apply_modern_style(self):
        """Apply modern glass-morphism styling"""
        scale = getattr(self, "surface_opacity_scale", 1.0)

        def alpha(value):
            return max(0.0, min(1.0, value * scale))

        style = """
            /* Main glass container */
            QFrame#glassContainer {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(15, 15, 15, __GLASS_TOP__),
                    stop:1 rgba(10, 10, 10, __GLASS_BOTTOM__));
                border: 1px solid rgba(255, 255, 255, __GLASS_BORDER__);
                border-radius: 12px;
            }
            
            /* Title bar */
            QFrame#titleBar {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(25, 25, 25, __TITLE_TOP__),
                    stop:1 rgba(15, 15, 15, __TITLE_BOTTOM__));
                border-bottom: 1px solid rgba(255, 255, 255, __TITLE_BORDER__);
                border-top-left-radius: 12px;
                border-top-right-radius: 12px;
            }

            QFrame#footerBar {
                background: rgba(12, 17, 26, __FOOTER_BG__);
                border-top: 1px solid rgba(255, 255, 255, __FOOTER_BORDER__);
                border-bottom-left-radius: 12px;
                border-bottom-right-radius: 12px;
            }

            QSlider#opacitySlider {
                background: transparent;
            }
            QSlider#opacitySlider::groove:horizontal {
                height: 4px;
                background: rgba(255,255,255,__SLIDER_GROOVE__);
                border-radius: 2px;
            }
            QSlider#opacitySlider::sub-page:horizontal {
                background: rgba(74,159,216,__SLIDER_FILL__);
                border-radius: 2px;
            }
            QSlider#opacitySlider::handle:horizontal {
                width: 9px;
                margin: -4px 0;
                border-radius: 4px;
                background: rgba(235,243,252,__SLIDER_HANDLE__);
                border: 1px solid rgba(255,255,255,__SLIDER_HANDLE_BORDER__);
            }
            QSlider#opacitySlider::handle:horizontal:hover {
                background: rgba(255,255,255,__SLIDER_HANDLE_HOVER__);
                border-color: rgba(74,159,216,__SLIDER_HANDLE_HOVER_BORDER__);
            }

            QLabel#titleText {
                color: rgba(255, 255, 255, 0.95);
                font-family: 'Segoe UI', 'San Francisco', Arial;
                font-size: 12px;
                font-weight: 700;
                letter-spacing: 2px;
            }
            
            /* Buttons */
            QPushButton#minBtn, QPushButton#closeBtn {
                background-color: rgba(255, 255, 255, 0.05);
                border: 1px solid rgba(255, 255, 255, 0.1);
                border-radius: 6px;
                color: rgba(255, 255, 255, 0.7);
                font-size: 18px;
                font-weight: 300;
            }
            
            QPushButton#minBtn:hover {
                background-color: rgba(255, 255, 255, 0.1);
                color: rgba(255, 255, 255, 0.9);
            }
            
            QPushButton#closeBtn:hover {
                background-color: rgba(239, 83, 80, 0.3);
                border-color: rgba(239, 83, 80, 0.5);
                color: #EF5350;
            }
            
            /* Scroll area */
            QScrollArea#scrollArea {
                background-color: transparent;
                border: none;
            }
            
            QWidget#contentWidget {
                background-color: transparent;
            }
            
            /* Scrollbar */
            QScrollBar:vertical {
                background-color: transparent;
                width: 8px;
                margin: 0px;
            }
            
            QScrollBar::handle:vertical {
                background-color: rgba(255, 255, 255, 0.1);
                border-radius: 4px;
                min-height: 20px;
            }
            
            QScrollBar::handle:vertical:hover {
                background-color: rgba(255, 255, 255, 0.15);
            }
            
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
            
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
                background: none;
            }
            
            /* Section cards */
            QFrame#graphCard, QFrame#deckCard, QFrame#battlesCard, QFrame#limitlessCard, QFrame#deckDashboardCard {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(255, 255, 255, 0.03),
                    stop:1 rgba(255, 255, 255, 0.01));
                border: 1px solid rgba(255, 255, 255, 0.06);
                border-radius: 10px;
            }

            QFrame#deckRecentBattleRow {
                background-color: rgba(255,255,255,0.025);
                border: 1px solid rgba(255,255,255,0.04);
                border-radius: 8px;
            }
            
            QLabel#graphTitle, QLabel#sectionHeader {
                color: rgba(255, 255, 255, 0.7);
                font-family: 'Segoe UI', 'San Francisco', Arial;
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 1.5px;
            }

            QLabel#deckInsightText {
                color: rgba(212,224,241,0.78);
                font-size: 10px;
                line-height: 1.35;
            }

            QLabel#deckPageTitle {
                color: rgba(246,250,255,0.98);
                font-size: 24px;
                font-weight: 700;
            }

            QLabel#baseArchetypeCaption {
                color: rgba(200,212,228,0.55);
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 0.5px;
            }
            QLineEdit#baseArchetypeInput {
                background: rgba(255,255,255,0.05);
                border: 1px solid rgba(255,255,255,0.10);
                border-radius: 6px;
                color: rgba(245,249,255,0.92);
                font-size: 11px;
                padding: 3px 8px;
            }
            QLineEdit#baseArchetypeInput:focus {
                border-color: rgba(74,159,216,0.55);
                background: rgba(255,255,255,0.08);
            }
            QLineEdit#baseArchetypeInput[invalid="true"] {
                border-color: rgba(239,83,80,0.65);
            }
            QListView#baseArchetypePopup {
                background: #1b2230;
                border: 1px solid rgba(74,159,216,0.35);
                color: rgba(235,242,250,0.92);
                font-size: 11px;
                selection-background-color: rgba(74,159,216,0.35);
            }
            QLabel#deckPageSubtitle {
                color: rgba(168,182,204,0.82);
                font-size: 11px;
                font-weight: 500;
            }

            QFrame#deckMetricCard {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(255,255,255,0.045),
                    stop:1 rgba(255,255,255,0.018));
                border: 1px solid rgba(255,255,255,0.06);
                border-radius: 9px;
            }

            QLabel#deckScaleValue {
                color: rgba(245,249,255,0.96);
                font-size: 20px;
                font-weight: 700;
            }

            QLabel#deckMetricNote {
                color: rgba(164,181,203,0.72);
                font-size: 9px;
            }

            QFrame#deckScaleTrack {
                min-height: 8px;
                background-color: rgba(255,255,255,0.06);
                border-radius: 4px;
            }

            QFrame#metaStatsBar {
                background: transparent;
                border: none;
            }

            QFrame#metaStatCard {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(255,255,255,0.05),
                    stop:1 rgba(255,255,255,0.02));
                border: 1px solid rgba(255,255,255,0.06);
                border-radius: 8px;
            }

            QLabel#metaStatValue {
                color: rgba(245,249,255,0.96);
                font-size: 16px;
                font-weight: 700;
            }

            QLabel#metaStatTitle {
                color: rgba(164,181,203,0.72);
                font-size: 9px;
                font-weight: 700;
                letter-spacing: 1px;
            }
            
            /* Limitless button */
            QPushButton#limitlessBtn {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 rgba(74, 159, 216, 0.3),
                    stop:1 rgba(107, 182, 232, 0.3));
                border: 1px solid rgba(74, 159, 216, 0.4);
                border-radius: 6px;
                color: rgba(255, 255, 255, 0.95);
                font-family: 'Segoe UI', Arial;
                font-size: 11px;
                font-weight: 600;
                padding: 8px 16px;
            }
            
            QPushButton#limitlessBtn:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 rgba(74, 159, 216, 0.5),
                    stop:1 rgba(107, 182, 232, 0.5));
                border-color: rgba(74, 159, 216, 0.6);
            }
            
            QLabel#placeholder {
                color: rgba(255, 255, 255, 0.3);
                font-size: 10px;
                font-style: italic;
            }
            
            /* Tab Widget */
            QTabWidget#mainTabs {
                background-color: transparent;
                border: none;
            }
            
            QTabWidget::pane {
                background: transparent;
                border: none;
                border-top: 1px solid rgba(255, 255, 255, 0.05);
            }
            
            QTabBar::tab {
                background: rgba(255, 255, 255, 0.02);
                border: 1px solid rgba(255, 255, 255, 0.05);
                border-bottom: none;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                color: rgba(255, 255, 255, 0.5);
                font-family: 'Segoe UI', Arial;
                font-size: 11px;
                font-weight: 600;
                padding: 8px 20px;
                margin-right: 4px;
            }
            
            QTabBar::tab:selected {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(74, 159, 216, 0.15),
                    stop:1 rgba(74, 159, 216, 0.05));
                border-color: rgba(74, 159, 216, 0.3);
                color: rgba(255, 255, 255, 0.95);
            }
            
            QTabBar::tab:hover:!selected {
                background: rgba(255, 255, 255, 0.05);
                color: rgba(255, 255, 255, 0.7);
            }

            QTabWidget#mainTabs > QTabBar QToolButton {
                background: rgba(20,24,30,0.92);
                border: 1px solid rgba(255,255,255,0.14);
                border-radius: 6px;
                color: rgba(255,255,255,0.85);
                width: 22px;
                margin: 2px 1px;
            }
            QTabWidget#mainTabs > QTabBar QToolButton:hover {
                background: rgba(74,159,216,0.35);
                border-color: rgba(74,159,216,0.6);
                color: white;
            }
            QTabWidget#mainTabs > QTabBar QToolButton:disabled {
                color: rgba(255,255,255,0.2);
            }

            QTabWidget#deckTabs::pane {
                border: none;
                background: transparent;
                margin-top: 6px;
            }
            QTabWidget#deckTabs QTabBar::tab {
                padding: 6px 14px;
                margin-right: 3px;
                font-size: 10px;
            }
            /* Tab scroll buttons: bigger, clearly visible when many decks
               overflow the tab bar. */
            QTabWidget#deckTabs QTabBar::scroller {
                background: transparent;
            }
            QTabWidget#deckTabs QToolButton::menu-indicator {
                image: none;
            }
            QTabWidget#deckTabs QTabBar QToolButton {
                background: rgba(255,255,255,0.06);
                border: 1px solid rgba(255,255,255,0.14);
                border-radius: 6px;
                color: rgba(255,255,255,0.85);
                width: 22px;
                margin: 2px 1px;
            }
            QTabWidget#deckTabs QTabBar QToolButton:hover {
                background: rgba(74,159,216,0.35);
                border-color: rgba(74,159,216,0.6);
                color: white;
            }
            QTabWidget#deckTabs QTabBar QToolButton:disabled {
                background: rgba(255,255,255,0.02);
                border-color: rgba(255,255,255,0.05);
                color: rgba(255,255,255,0.2);
            }

            QToolButton#deckPinBtn {
                background: rgba(255,255,255,0.04);
                border: 1px solid rgba(255,255,255,0.12);
                border-radius: 6px;
                color: rgba(255,255,255,0.6);
                font-size: 15px;
            }
            QToolButton#deckPinBtn:hover {
                background: rgba(249,168,37,0.18);
                border-color: rgba(249,168,37,0.45);
                color: rgba(249,168,37,0.9);
            }
            QToolButton#deckPinBtn:checked {
                background: rgba(249,168,37,0.22);
                border-color: rgba(249,168,37,0.55);
                color: #F9A825;
            }

            QLineEdit#deckSearchInput {
                background: rgba(255,255,255,0.05);
                border: 1px solid rgba(255,255,255,0.10);
                border-radius: 6px;
                color: rgba(245,249,255,0.92);
                font-size: 10px;
                padding: 5px 8px;
            }

            QToolButton#deckSearchBtn {
                background: rgba(255,255,255,0.04);
                border: 1px solid rgba(255,255,255,0.10);
                border-radius: 6px;
                color: rgba(255,255,255,0.82);
                font-size: 13px;
                font-weight: 700;
                padding: 3px 8px;
            }
            QToolButton#deckSearchBtn:hover {
                background: rgba(74,159,216,0.22);
                border-color: rgba(74,159,216,0.45);
            }

            QToolButton#deckIconArrowBtn {
                background: rgba(255,255,255,0.04);
                border: 1px solid rgba(255,255,255,0.10);
                border-radius: 6px;
                color: rgba(255,255,255,0.76);
                font-size: 12px;
                font-weight: 700;
                min-width: 22px;
                min-height: 18px;
                padding: 0px 4px 1px 4px;
            }
            QToolButton#deckIconArrowBtn:hover {
                background: rgba(74,159,216,0.22);
                border-color: rgba(74,159,216,0.45);
                color: rgba(255,255,255,0.95);
            }
            
            /* Settings cards and buttons */
            QFrame#settingsCard {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(255, 255, 255, 0.03),
                    stop:1 rgba(255, 255, 255, 0.01));
                border: 1px solid rgba(255, 255, 255, 0.06);
                border-radius: 10px;
            }
            
            QPushButton#settingsBtn {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(255, 255, 255, 0.06),
                    stop:1 rgba(255, 255, 255, 0.02));
                border: 1px solid rgba(255, 255, 255, 0.1);
                border-radius: 6px;
                color: rgba(255, 255, 255, 0.9);
                font-family: 'Segoe UI', Arial;
                font-size: 12px;
                font-weight: 500;
                padding: 8px 16px;
            }
            
            QPushButton#settingsBtn:hover {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(74, 159, 216, 0.3),
                    stop:1 rgba(74, 159, 216, 0.1));
                border-color: rgba(74, 159, 216, 0.4);
            }
            QPushButton#settingsBtn:checked {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(74, 159, 216, 0.34),
                    stop:1 rgba(74, 159, 216, 0.14));
                border-color: rgba(74, 159, 216, 0.55);
            }
            QPushButton#iconBtn {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(255, 255, 255, 0.06),
                    stop:1 rgba(255, 255, 255, 0.02));
                border: 1px solid rgba(255, 255, 255, 0.1);
                border-radius: 6px;
                color: rgba(255, 255, 255, 0.9);
                font-family: 'Segoe UI Symbol', 'Segoe UI', Arial;
                font-size: 21px;
                padding: 0 0 2px 0;
            }
            QPushButton#iconBtn:hover {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(74, 159, 216, 0.3),
                    stop:1 rgba(74, 159, 216, 0.1));
                border-color: rgba(74, 159, 216, 0.4);
            }
            
            QLabel#settingsDesc {
                color: rgba(255, 255, 255, 0.5);
                font-size: 11px;
                font-style: italic;
            }

            QPushButton#battleMgmtReplayBtn {
                background: rgba(74,159,216,0.22);
                border: 1px solid rgba(74,159,216,0.40);
                border-radius: 6px;
                color: rgba(238,246,255,0.96);
                font-size: 11px;
                font-weight: 700;
                padding: 4px 10px;
            }
            QPushButton#battleMgmtReplayBtn:hover {
                background: rgba(74,159,216,0.34);
                border-color: rgba(74,159,216,0.55);
            }
            QPushButton#battleMgmtReplayBtn:disabled {
                background: rgba(255,255,255,0.04);
                border-color: rgba(255,255,255,0.08);
                color: rgba(238,246,255,0.30);
            }

            QPushButton#battleMgmtDeleteBtn {
                background: rgba(239, 83, 80, 0.20);
                border: 1px solid rgba(239, 83, 80, 0.36);
                border-radius: 6px;
                color: rgba(255, 204, 204, 0.96);
                font-size: 11px;
                font-weight: 700;
                padding: 4px 10px;
            }
            QPushButton#battleMgmtDeleteBtn:hover {
                background: rgba(239, 83, 80, 0.32);
                border-color: rgba(239, 83, 80, 0.52);
            }

            QLineEdit#metaSearch {
                background: rgba(255,255,255,0.05);
                border: 1px solid rgba(255,255,255,0.10);
                border-radius: 6px;
                color: rgba(245,249,255,0.92);
                font-size: 11px;
                padding: 8px 10px;
            }

            QLineEdit#metaSearch:focus {
                border-color: rgba(74,159,216,0.45);
                background: rgba(255,255,255,0.07);
            }

            QCheckBox#settingsCheck {
                color: rgba(235,242,250,0.88);
                font-size: 11px;
                spacing: 8px;
            }

            QCheckBox#settingsCheck::indicator {
                width: 14px;
                height: 14px;
                border-radius: 4px;
                border: 1px solid rgba(255,255,255,0.18);
                background: rgba(255,255,255,0.05);
            }

            QCheckBox#settingsCheck::indicator:checked {
                background: rgba(74,159,216,0.75);
                border-color: rgba(74,159,216,0.85);
            }
            
            /* Buy Me a Coffee button */
            QPushButton#coffeeBtn {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 rgba(255, 221, 87, 0.4),
                    stop:1 rgba(255, 193, 7, 0.4));
                border: 2px solid rgba(255, 221, 87, 0.6);
                border-radius: 25px;
                color: rgba(255, 255, 255, 0.95);
                font-family: 'Segoe UI', Arial;
                font-size: 14px;
                font-weight: 700;
                letter-spacing: 0.5px;
            }
            
            QPushButton#coffeeBtn:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 rgba(255, 221, 87, 0.6),
                    stop:1 rgba(255, 193, 7, 0.6));
                border-color: rgba(255, 221, 87, 0.8);
            }
            
            /* Meta tab buttons */
            QPushButton#metaRefreshBtn {
                background: rgba(255,255,255,0.06);
                border: 1px solid rgba(255,255,255,0.12);
                border-radius: 5px;
                color: rgba(255,255,255,0.8);
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton#metaRefreshBtn:hover {
                background: rgba(74,159,216,0.25);
                border-color: rgba(74,159,216,0.5);
            }
            QPushButton#metaRefreshBtn:disabled {
                color: rgba(255,255,255,0.25);
            }
            
            QPushButton#settingsNavBtn {
                background: transparent;
                border: none;
                border-left: 2px solid transparent;
                border-radius: 0;
                color: rgba(255,255,255,0.6);
                font-size: 12px;
                font-weight: 600;
                padding: 7px 10px;
                text-align: left;
            }
            QPushButton#settingsNavBtn:hover {
                background: rgba(255,255,255,0.04);
                color: rgba(255,255,255,0.9);
            }
            QPushButton#settingsNavBtn:checked {
                background: rgba(74,159,216,0.12);
                border-left: 2px solid rgba(74,159,216,0.9);
                color: rgba(255,255,255,0.95);
            }

            QLabel#settingsSection {
                color: rgba(255, 255, 255, 0.55);
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 1.5px;
                padding: 10px 2px 0 2px;
            }

            QPushButton#metaNavBtn {
                background: rgba(255,255,255,0.04);
                border: 1px solid rgba(255,255,255,0.08);
                border-radius: 5px;
                color: rgba(255,255,255,0.7);
                font-size: 10px;
                font-weight: 600;
                padding: 4px 8px;
            }
            QPushButton#metaNavBtn:hover {
                background: rgba(74,159,216,0.2);
                border-color: rgba(74,159,216,0.4);
                color: rgba(255,255,255,0.95);
            }

            QPushButton#sizePresetBtn {
                background: rgba(255,255,255,0.05);
                border: 1px solid rgba(255,255,255,0.10);
                border-radius: 4px;
                color: rgba(236,242,252,0.88);
                font-size: 10px;
                font-weight: 700;
            }
            QPushButton#sizePresetBtn:hover {
                background: rgba(74,159,216,0.26);
                border-color: rgba(74,159,216,0.40);
            }

            QLabel#chartHint {
                color: rgba(214,225,240,0.42);
                font-size: 10px;
            }
            QLabel#chartSummary {
                color: rgba(214,225,240,0.75);
                font-size: 11px;
            }

            QPushButton#eloScaleBtn {
                background: rgba(255,255,255,0.035);
                border: 1px solid rgba(255,255,255,0.09);
                border-radius: 5px;
                color: rgba(226,235,246,0.72);
                font-size: 10px;
                font-weight: 600;
                padding: 0px 8px;
            }
            QPushButton#eloScaleBtn:hover {
                background: rgba(255,255,255,0.06);
                border-color: rgba(255,255,255,0.16);
                color: rgba(240,246,255,0.90);
            }
            QPushButton#eloScaleBtn:checked {
                background: rgba(74,159,216,0.18);
                border-color: rgba(74,159,216,0.34);
                color: rgba(244,249,255,0.95);
            }
            
            QComboBox#metaCombo {
                background: rgba(255,255,255,0.06);
                border: 1px solid rgba(255,255,255,0.12);
                border-radius: 5px;
                color: rgba(255,255,255,0.85);
                font-size: 11px;
                padding: 2px 8px;
            }
            QComboBox#metaCombo::drop-down {
                border: none;
                width: 18px;
            }
            QComboBox#metaCombo::down-arrow {
                image: url(__ARROW_DOWN__);
                width: 10px;
                height: 9px;
            }
            QComboBox#metaCombo QAbstractItemView {
                background: rgb(20,20,20);
                color: rgba(255,255,255,0.85);
                selection-background-color: rgba(74,159,216,0.3);
                border: 1px solid rgba(255,255,255,0.1);
            }

            QFrame#windowSizeHandle {
                background: transparent;
                border: none;
                border-radius: 4px;
            }
            QFrame#windowSizeHandle:hover {
                background: rgba(74,159,216,0.12);
            }
        """
        style = (
            style
            .replace("__GLASS_TOP__", f"{alpha(0.85):.3f}")
            .replace("__ARROW_DOWN__", ARROW_DOWN)
            .replace("__GLASS_BOTTOM__", f"{alpha(0.88):.3f}")
            .replace("__GLASS_BORDER__", f"{alpha(0.10):.3f}")
            .replace("__TITLE_TOP__", f"{alpha(0.50):.3f}")
            .replace("__TITLE_BOTTOM__", f"{alpha(0.30):.3f}")
            .replace("__TITLE_BORDER__", f"{alpha(0.05):.3f}")
            .replace("__FOOTER_BG__", f"{alpha(0.88):.3f}")
            .replace("__FOOTER_BORDER__", f"{alpha(0.05):.3f}")
            .replace("__SLIDER_GROOVE__", f"{alpha(0.10):.3f}")
            .replace("__SLIDER_FILL__", f"{alpha(0.34):.3f}")
            .replace("__SLIDER_HANDLE__", f"{alpha(0.68):.3f}")
            .replace("__SLIDER_HANDLE_BORDER__", f"{alpha(0.16):.3f}")
            .replace("__SLIDER_HANDLE_HOVER__", f"{alpha(0.86):.3f}")
            .replace("__SLIDER_HANDLE_HOVER_BORDER__", f"{alpha(0.38):.3f}")
        )
        # Only the glass/title/footer/slider rules depend on the opacity. The
        # other ~80 rules are applied once: re-applying the whole sheet to
        # the window re-polished every widget on every slider tick (lag).
        start = style.index("/* Main glass container */")
        end = style.index("QLabel#titleText {")
        dynamic, static = style[start:end], style[:start] + style[end:]
        if getattr(self, "_static_style", None) != static:
            self._static_style = static
            self.setStyleSheet(static)
        if hasattr(self, "container") and isinstance(self.container, GlassFrame):
            self.container.set_scale(scale)
        # Title bar and footer (with the slider) are small subtrees.
        for name in ("titleBar", "footerBar"):
            bar = self.findChild(QFrame, name)
            if bar is not None:
                bar.setStyleSheet(dynamic)


def main():
    """Run the stats window standalone"""
    app = QApplication(sys.argv)
    theme.install(app)  # before any widget: legacy does nothing
    import app_icon
    app_icon.install(app)  # our icon on the taskbar, not Python's
    
    window = StatsWindow()
    window.show()
    # The background monitor only auto-starts at Windows sign-in; if it was
    # closed or killed since, opening the dashboard brings it back. A second
    # copy exits at once (single-instance lock), so this is safe to repeat.
    try:
        startup_utils.launch_monitor(BASE_DIR, headless=True)
    except Exception as exc:
        print(f"Could not start the background monitor: {exc}")
    import ui_restart
    note = ui_restart.take()  # relaunched by Restart app: back on the same tab
    if note and note.get("tab") and window._main_tab_index(note["tab"]) >= 0:
        window.tab_widget.setCurrentIndex(window._main_tab_index(note["tab"]))
    try:
        import tutorial
        tutorial.cleanup_stale()
        if not note and tutorial.should_offer(window.db):
            QTimer.singleShot(1200, window.start_tutorial)  # first run, opened from the Start menu
    except Exception as exc:
        print(f"Tutorial: {exc}")

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
