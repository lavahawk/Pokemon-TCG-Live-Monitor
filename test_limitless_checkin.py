"""Auto Check-In clicks only a real check-in button on the Limitless
dashboard (run: python test_limitless_checkin.py). The page scripts run in
Node with fake elements; no browser, no Limitless."""
import json
import os
import shutil
import subprocess
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import StatsUI as S  # noqa: E402

NODE = shutil.which("node")
S._limitless_log = lambda message: None   # no writes to the real Logs/

BUTTONS = ["Check in", "Check-in", "CHECK IN", "Checkin", "Late check-in", "Confirm check-in", "Match check-in"]
NOT_BUTTONS = [
    "Check-in opens at 10:00 AM",                      # #11: a card's note, not the action
    "Check-in closes in 5 minutes",
    "Check-in required",
    "Pokémon TCG Live Weekly #12 Check-in opens 9:30 AM Swiss 5 rounds Registered",
    "Checked in",
    "Standings",
    "",
]


def _run(script):
    run = subprocess.run([NODE, "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert run.returncode == 0, run.stdout + run.stderr
    return run.stdout


def test_only_the_check_in_action_counts():
    if not NODE:
        print("SKIP node not installed")
        return
    cases = [[t, ""] for t in BUTTONS + NOT_BUTTONS] + [["", "https://play.limitlesstcg.com/tournament/x/checkin"]]
    out = _run(S.CHECKIN_ACTION_JS + f"console.log(JSON.stringify({json.dumps(cases)}.map(c => isCheckinAction(c[0], c[1]))));")
    got = dict(zip([c[0] or c[1] for c in cases], json.loads(out)))
    for text in BUTTONS:
        assert got[text], text
    for text in NOT_BUTTONS:
        if text:
            assert not got[text], text
    assert got["https://play.limitlesstcg.com/tournament/x/checkin"]


def test_page_scripts_still_parse():
    if not NODE:
        print("SKIP node not installed")
        return
    scan = S.LimitlessDashboardManager._checkin_scan_js(None)
    click = S.LimitlessDashboardManager._build_checkin_click_js(None, {"id": "3"})
    assert "/*CHECKIN_ACTION*/" not in scan and "isCheckinAction(text, href)" in scan
    assert "isCheckinAction(" in click
    for js in (scan, click):
        _run(f"new Function({json.dumps(js)}); console.log('ok')")


class _FakeManager:
    """Just what the check-in result and its confirmation touch."""
    CHECKIN_CONFIRM_S = S.LimitlessDashboardManager.CHECKIN_CONFIRM_S
    _handle_auto_checkin_result = S.LimitlessDashboardManager._handle_auto_checkin_result
    _confirm_auto_checkin = S.LimitlessDashboardManager._confirm_auto_checkin

    class _Signal:
        def emit(self, *a):
            pass

    class _Timer:
        def start(self, *a):
            pass

    class _Alert:
        def __init__(self):
            self.shown = []

        def position_near_overlay(self, overlay):
            pass

        def show_message(self, text):
            self.shown.append(text)

    def __init__(self):
        self.status_changed = self._Signal()
        self.delayed_poll_timer = self._Timer()
        self.alert = self._Alert()
        self.notices = []
        self._background_loaded_at = 0.0
        self.last_status = ""

    def _set_enrolled(self, enrolled):
        pass

    def _reload_after_checkin(self):
        pass

    def get_overlay(self):
        return None

    def _notify_match(self, url, title, sub, checked_in=False):
        self.notices.append(title)


CARD = "Weekly #12 Check in"
BUTTON = {"id": "3", "text": "Check in", "href": "", "context": CARD}


def _clicked(monkey_time):
    m = _FakeManager()
    S.QTimer.singleShot = lambda *a, **k: None   # no reload in the test
    S.time.time = lambda: monkey_time[0]
    m._handle_auto_checkin_result(True, CARD, BUTTON)
    return m


def test_click_then_login_page_is_not_announced():
    # #11: clicked right after start-up, the next load was the login page.
    real_time, real_shot = S.time.time, S.QTimer.singleShot
    try:
        now = [1000.0]
        m = _clicked(now)
        assert m.notices == []                       # nothing said at the click
        m._confirm_auto_checkin({"loggedIn": True, "candidates": []})   # mid-reload scan
        assert m.notices == []
        now[0] += 5
        m._background_loaded_at = now[0]
        m._confirm_auto_checkin({"loggedIn": False, "url": "https://play.limitlesstcg.com/login", "candidates": []})
        assert m.notices == [] and m._checkin_unconfirmed is None
    finally:
        S.time.time, S.QTimer.singleShot = real_time, real_shot


def test_click_confirmed_after_reload():
    real_time, real_shot = S.time.time, S.QTimer.singleShot
    try:
        now = [1000.0]
        m = _clicked(now)
        now[0] += 5
        m._background_loaded_at = now[0]
        m._confirm_auto_checkin({"loggedIn": True, "candidates": [dict(BUTTON)]})   # still there: wait
        assert m.notices == []
        m._confirm_auto_checkin({"loggedIn": True, "candidates": []})
        assert m.notices == ["Checked in to the tournament"]
        m._confirm_auto_checkin({"loggedIn": True, "candidates": []})
        assert len(m.notices) == 1                   # once
    finally:
        S.time.time, S.QTimer.singleShot = real_time, real_shot


def test_button_still_there_asks_to_check_in_by_hand():
    real_time, real_shot = S.time.time, S.QTimer.singleShot
    try:
        now = [1000.0]
        m = _clicked(now)
        now[0] += m.CHECKIN_CONFIRM_S + 1
        m._background_loaded_at = now[0]
        m._confirm_auto_checkin({"loggedIn": True, "candidates": [dict(BUTTON)]})
        assert m.notices == [] and m.alert.shown == [CARD]
    finally:
        S.time.time, S.QTimer.singleShot = real_time, real_shot


if __name__ == "__main__":
    failures = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except Exception as exc:
                failures += 1
                print(f"FAIL {name}: {type(exc).__name__}: {exc}")
    sys.exit(1 if failures else 0)
