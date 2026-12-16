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
