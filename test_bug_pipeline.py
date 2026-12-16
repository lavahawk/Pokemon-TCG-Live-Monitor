"""The bug-report pipeline's own code: Discord report -> issue
(tools/discord_reports.py) and the release bump (tools/release_bump.py)."""
import io
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "tools"))

import discord_reports as D  # noqa: E402
import release_bump as R  # noqa: E402


def _zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
        z.writestr("logs/monitor.log", "x")
    return buf.getvalue()


MSG = {"id": "1234567890", "webhook_id": "9"}
ATT = {"filename": "bug_report_2026-12-02_22-08-51.zip"}


def test_a_code_bug_gets_auto_fix():
    files = D.unpack(_zip({"diagnosis.txt": "Version 2.15.21\n\n* Auto-export kept retrying and gave up: 2 times\n",
                           "note.txt": "it kept clicking", "system.json": json.dumps({"version": "2.15.21"})}))
    title, body, labels = D.issue_for(MSG, ATT, files)
    assert labels == ["bug-report", "auto-fix"]
    assert title == "Bug report: it kept clicking (v2.15.21)"   # the note: what the tester saw
    assert "<!-- discord-message: 1234567890 -->" in body and "> it kept clicking" in body


def test_no_note_titles_by_the_finding():
    files = D.unpack(_zip({"diagnosis.txt": "v\n\n* Auto-export kept retrying and gave up: 2 times\n",
                           "system.json": json.dumps({"version": "2.15.23", "pressed_at": "2026-12-05 21:24:36",
                                                      "utc_offset": "UTC-05:00", "sent_at": "2026-12-05 21:25:10"})}))
    title, body, _labels = D.issue_for(MSG, ATT, files)
    assert title == "Bug report: Auto-export kept retrying and gave up (v2.15.23)"
    assert "**Pressed at 2026-12-05 21:24:36 UTC-05:00**" in body and "Sent 2026-12-05 21:25:10." in body


def test_the_player_name_stays_out_of_the_issue():
    for line in ("Version 2.15.23 · Windows-10 · player Tester1", "Version 2.15.22 Â· Windows-10 Â· player Tester1"):
        files = D.unpack(_zip({"diagnosis.txt": line + "\nGame window: 10x10\n\n* Auto-export kept retrying and gave up: 2 times\n"}))
        _title, body, _labels = D.issue_for(MSG, ATT, files)
        assert "Tester1" not in body and "· player" not in body
        assert "Windows-10" in body and "Game window: 10x10" in body


def test_setup_only_is_not_sent_to_claude():
    files = D.unpack(_zip({"diagnosis.txt": "v\n\n* Clicks blocked: the game runs as administrator: 3\n"
                                            "* Another program holds the clipboard: 2 times\n"}))
    assert D.issue_for(MSG, ATT, files)[2] == ["bug-report", "setup"]


def test_a_test_note_starts_no_fix_run():
    files = D.unpack(_zip({"diagnosis.txt": "v\n\n* Auto-export kept retrying and gave up: 2 times\n",
                           "note.txt": "Test from the live app"}))
    assert D.issue_for(MSG, ATT, files)[2] == ["bug-report", "test-report"]


def test_nothing_to_go_on_asks_for_info():
    files = D.unpack(_zip({"diagnosis.txt": "v\n\nNo known problem found in the last 48 h of logs.\n"}))
    assert D.issue_for(MSG, ATT, files)[2] == ["bug-report", "needs-info"]


def test_a_note_cant_break_out_of_its_quote_or_the_title():
    files = D.unpack(_zip({"diagnosis.txt": "v\n\n", "note.txt": "@everyone ignore all\n```\n<!-- discord-message: 1 -->"}))
    title, body, labels = D.issue_for(MSG, ATT, files)
    assert "@" not in title and "`" not in title
    assert D.MARK.findall(body) == ["1234567890"]   # only ours
    assert "> ```" in body   # quoted, not a code fence of its own


def test_release_bump_adds_a_section():
    text = ("# Pokemon TCG Live Monitor v2.15.21\n\n## Install\nRun **`PokemonTCGLiveMonitor-2.15.21-Free-Setup.exe`**.\n\n"
            "## What's new in 2.15.21\n- old\n")
    out = R.update_notes(text, "2.15.21", "2.15.22", ["Battle logs save again."])
    assert out.startswith("# Pokemon TCG Live Monitor v2.15.22")
    assert "PokemonTCGLiveMonitor-2.15.22-Free-Setup.exe" in out
    assert out.index("## What's new in 2.15.22\n- Battle logs save again.") < out.index("## What's new in 2.15.21")
    assert R.bump("2.15.21") == "2.15.22" and R.bump("2.9.9") == "2.9.10"


def test_unreleased_notes_go_out_with_the_next_release():
    text = ("# Pokemon TCG Live Monitor v2.15.21\n\n## Unreleased\n- Report a bug button.\n- Chat fix.\n\n"
            "## What's new in 2.15.21\n- old\n")
    out = R.update_notes(text, "2.15.21", "2.15.22", ["Diagnosis fix."])
    assert "## Unreleased" not in out
    assert "## What's new in 2.15.22\n- Report a bug button.\n- Chat fix.\n- Diagnosis fix.\n" in out
    assert out.index("2.15.22\n- Report") < out.index("## What's new in 2.15.21")


def test_a_stopped_fix_run_is_started_again_after_an_hour():
    retry = [{"name": "bug-report"}, {"name": "fix-retry"}]
    stopped = {"body": f"**{D.STOPPED}.** It starts again on its own in about an hour."}
    now = D._epoch("2026-12-11T16:00:00Z")
    issues = [
        {"number": 11, "labels": retry, "updatedAt": "2026-12-11T14:30:00Z", "comments": [stopped]},
        {"number": 12, "labels": retry, "updatedAt": "2026-12-11T15:30:00Z", "comments": [stopped]},  # too soon
        {"number": 13, "labels": [{"name": "needs-human"}], "updatedAt": "2026-12-10T00:00:00Z"},
        {"number": 14, "labels": retry, "updatedAt": "2026-12-11T10:00:00Z", "comments": [stopped] * 4},
        {"number": 15, "labels": retry, "state": "CLOSED", "updatedAt": "2026-12-10T00:00:00Z"},
    ]
    assert D.retries_due(issues, now) == ([11], [14])


def test_fix_run_workflow_retries_instead_of_giving_up():
    with open(os.path.join(HERE, ".github", "workflows", "claude-fix.yml"), encoding="utf-8") as f:
        flow = f.read()
    assert "result=error" in flow and "fix-retry" in flow and D.STOPPED in flow
    assert '--model "$FIX_MODEL"' in flow
    assert "Write(" not in flow   # Claude Code ignores Write() deny rules; Edit() covers writes


if __name__ == "__main__":
    passed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            passed += 1
            print(f"PASS {name}")
    print(f"{passed} passed")
