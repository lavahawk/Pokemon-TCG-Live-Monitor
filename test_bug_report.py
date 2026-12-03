"""Report a bug (bug_report.py, bug_report_ui.py): the diagnosis rules, what
goes in the zip, the Discord post (to a local stand-in), and the panel."""
import http.server
import json
import os
import sys
import tempfile
import threading
import zipfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import bug_report as B  # noqa: E402

NOW = datetime(2026, 12, 2, 21, 0, 0)


def _log(*lines):
    return "\n".join(lines) + "\n"


def _titles(logs):
    return [t for t, _d, _e in B.diagnose(logs, NOW)]


def test_admin_game_is_named():
    logs = {"monitor.log": _log(
        "[2026-12-02 20:00:00] [AutoExport] Export not confirmed after 25s (6 BATTLE LOG and 0 export clicks).",
        "[2026-12-02 20:00:00] [AutoExport] Pokémon TCG Live is running as administrator, so Windows blocks the app's clicks. Start the game normally.")}
    titles = _titles(logs)
    assert titles[0].startswith("Clicks blocked"), titles
    assert any(t.startswith("Auto-export kept retrying") for t in titles)


def test_clipboard_holder_is_named():
    logs = {"monitor.log": _log("[2026-12-02 20:00:00] Couldn't read the clipboard (Ditto.exe has it open) - trying again.")}
    (title, detail, _ex), = B.diagnose(logs, NOW)
    assert "clipboard" in title and "Ditto.exe" in detail


def test_hud_flicker_is_not_a_missed_end_screen():
    logs = {"monitor.log": _log(
        "[2026-12-02 19:00:00] [AutoExport] Battle HUD detected (gear=0.95).",
        "[2026-12-02 19:04:57] [AutoExport] Battle HUD gone - watching for the end screen.",
        "[2026-12-02 19:05:11] [AutoExport] Battle HUD detected (gear=0.95).",
        "[2026-12-02 19:20:00] [AutoExport] Battle HUD gone - watching for the end screen.",
        "[2026-12-02 19:20:05] [AutoExport] BATTLE LOG button visible (score 1.00).",
        "[2026-12-02 19:20:06] Battle log saved: battle_log_x.txt")}
    assert _titles(logs) == []


def test_a_battle_with_no_end_screen_is_counted():
    logs = {"monitor.log": _log(
        "[2026-12-02 19:20:00] [AutoExport] Battle HUD gone - watching for the end screen.",
        "[2026-12-02 19:40:00] [AutoExport] Battle HUD detected (gear=0.95).")}
    assert _titles(logs) == ["End screen not recognised"]


def test_old_lines_and_chromium_noise_are_left_out():
    logs = {"monitor.log": _log("[2026-11-01 10:00:00] [AutoExport] Export not confirmed after 25s (1 BATTLE LOG and 1 export clicks)."),
            "overlay_error.log": _log("[56072:49480:1130/201435.069:ERROR:direct_composition_support.cc(1122)] QueryInterface failed: x")}
    assert _titles(logs) == []


def test_old_overlay_tracebacks_are_left_out_but_recent_ones_count():
    chrom = "[56072:49480:%s/201435.069:ERROR:direct_composition_support.cc(1122)] QueryInterface failed: x"
    tb = "Exception ignored in: <_io.TextIOWrapper name='<stdout>'>\nOSError: [Errno 22] Invalid argument"
    assert _titles({"overlay_error.log": _log(chrom % "1011", tb)}) == []
    assert "Errors in overlay_error.log" in _titles({"overlay_error.log": _log(chrom % "1202", tb)})


def test_settings_lose_their_secrets():
    clean = B.clean_settings({"limitless_api_key": "abc", "ui_theme": "dark",
                              "limitless": {"password": "p", "user": "u"}, "trainerhill_url": "x"})
    assert clean["limitless_api_key"] == "(left out)" and clean["limitless"]["password"] == "(left out)"
    assert clean["ui_theme"] == "dark" and clean["limitless"]["user"] == "u"


def _temp_logs():
    root = tempfile.mkdtemp(prefix="ptcgl_bug_")
    logs = os.path.join(root, "Logs")
    os.makedirs(logs)
    with open(os.path.join(logs, "monitor.log"), "w", encoding="utf-8") as f:
        f.write("[2026-12-02 20:00:00] start\n" + "x" * 5_000_000 + "\n[2026-12-02 20:59:00] Battle log saved: b.txt\n")
    with open(os.path.join(logs, "battle_log_2026-12-02_20-59-00.txt"), "w", encoding="utf-8") as f:
        f.write("Setup\n")
    B.LOG_DIR, B.REPORT_DIR = logs, os.path.join(logs, "bug_reports")
    return logs


def test_zip_has_the_logs_the_picture_and_the_diagnosis():
    _temp_logs()
    path, summary = B.build("it kept clicking", picture=b"\x89PNG fake")
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        mon = z.read("logs/monitor.log")
        info = json.loads(z.read("system.json"))
    assert {"logs/monitor.log", "game_now.png", "diagnosis.txt", "note.txt", "settings.json", "system.json"} <= names
    assert "battle_logs/battle_log_2026-12-02_20-59-00.txt" in names
    assert len(mon) <= B.LOG_TAILS["monitor.log"] and mon.rstrip().endswith(b"Battle log saved: b.txt")   # the end is kept
    assert "version" in info and "Note: it kept clicking" in summary
    assert os.path.getsize(path) <= B.MAX_ZIP_BYTES


class _Hook(http.server.BaseHTTPRequestHandler):
    got = []

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        _Hook.got.append((self.headers["Content-Type"], body))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *a):
        pass


def test_post_to_the_webhook():
    _temp_logs()
    server = http.server.HTTPServer(("127.0.0.1", 0), _Hook)
    threading.Thread(target=server.handle_request, daemon=True).start()
    B.DISCORD_WEBHOOK = f"http://127.0.0.1:{server.server_port}/hook"
    B.WEBHOOK_FILE = os.path.join(B.LOG_DIR, "none")
    try:
        sent, message, path = B.report("note here", None)
    finally:
        B.DISCORD_WEBHOOK = ""
        server.server_close()
    assert sent, message
    ctype, body = _Hook.got[-1]
    assert ctype.startswith("multipart/form-data; boundary=")
    assert b'name="payload_json"' in body and b"**Bug report**" in body and b"note here" in body
    assert b'name="files[0]"; filename="bug_report_' in body and b"PK\x03\x04" in body   # the zip itself


def test_no_address_keeps_the_zip():
    _temp_logs()
    B.WEBHOOK_FILE = os.path.join(B.LOG_DIR, "none")
    sent, message, path = B.report("", None)
    assert not sent and "no report address" in message and os.path.exists(path)


def test_panel_sends_and_says_so():
    from PySide6.QtWidgets import QApplication, QPushButton, QLabel, QWidget
    from PySide6.QtCore import Qt
    app = QApplication.instance() or QApplication([])
    import bug_report_ui

    class Dash(QWidget):
        surface_opacity_scale = 1.0
        _glass_panels = []
        parent_overlay = None
    calls = []
    real = B.report
    B.report = lambda note, picture: (calls.append((note, picture)) or (True, "sent", "C:/x/bug_report_1.zip"))
    try:
        panel = bug_report_ui.open_report_panel(Dash(), picture=b"png")
        from PySide6.QtWidgets import QPlainTextEdit
        panel.findChild(QPlainTextEdit).setPlainText("  the log never saved  ")
        send = [b for b in panel.findChildren(QPushButton) if b.text() == "Send report"][0]
        send.click()
        for _ in range(200):
            app.processEvents()
            if send.text() == "Sent":
                break
            threading.Event().wait(0.01)
        assert calls == [("the log never saved", b"png")]
        assert send.text() == "Sent" and not send.isEnabled()
        assert any("Sent. Thanks" in l.text() for l in panel.findChildren(QLabel))
        panel.close()
    finally:
        B.report = real


if __name__ == "__main__":
    passed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            passed += 1
            print(f"PASS {name}")
    print(f"{passed} passed")
