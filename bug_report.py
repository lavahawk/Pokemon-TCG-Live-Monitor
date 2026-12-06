"""Report a bug (tester mode).

A tester presses Report a bug (on the HUD or in Settings -> Advanced) the
moment something goes wrong. This gathers everything needed to see what
happened, without asking them for anything but an optional note:

  * a picture of the game window, taken when the button was pressed
  * the logs (monitor, auto-export, Continue blocker, Limitless, HUD errors;
    the end of each, so the zip fits Discord's 10 MB)
  * the last few battle logs and any "partial battle log" or miss pictures
  * the app version, Windows, screens, the game window, whether the game runs
    as administrator, and the settings (anything that looks like a key or a
    password is left out; the AI key file is never read)
  * diagnosis.txt: known failures found in the last two days of the logs
  * report.md: everything above in one file for whoever fixes it, built
    around the moment the button was pressed (the error's timestamp): the
    note, the system state then, the diagnosis and every log's lines from
    the minutes before the press up to the send

The press itself is a line in monitor.log ("Report a bug pressed") and the
report is named and timed by it, not by when Send was clicked; the game
picture and the system state are taken then too, before the panel opens.

...zips it into Logs/bug_reports and posts it to the developer's Discord
channel (DISCORD_WEBHOOK, or a URL in .bug_report_webhook next to the app),
with the note and the diagnosis as the message. If sending fails the zip
stays in Logs/bug_reports for the tester to send by hand.

Developer side: `python bug_report.py diagnose report.zip` (or a Logs folder)
prints the diagnosis again, e.g. after changing the rules below.
"""
import io
import json
import os
import platform
import re
import sys
import time
import zipfile
from datetime import datetime, timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(BASE_DIR, "Logs")
REPORT_DIR = os.path.join(LOG_DIR, "bug_reports")
WEBHOOK_FILE = os.path.join(BASE_DIR, ".bug_report_webhook")
# The developer's Discord channel webhook. Anyone with it can post to that one
# channel and nothing else; if it's abused, delete the webhook in Discord and
# put a new one here.
DISCORD_WEBHOOK = ""

MAX_ZIP_BYTES = 9_000_000          # Discord: 10 MB per message without Nitro (zip + report.md)
MAX_REPORT_MD = 600_000
# file -> bytes kept from its end. Logs zip to about a tenth, so these are
# whole logs on most PCs; _shrink trims them only if the zip is still too big.
LOG_TAILS = {
    "monitor.log": 30_000_000,
    "autoclicker.log": 15_000_000,
    "blocker_debug.log": 4_000_000,
    "limitless.log": 10_000_000,
    "overlay_error.log": 4_000_000,
    "monitor_crash.log": 4_000_000,
}
KEEP_REPORTS = 5
DIAG_HOURS = 48
BEFORE_PRESS_MIN = 20             # report.md: log lines from this long before the press
EXCERPT_LINES = 800               # ...at most this many per log (the ones nearest the press)
PRESSED_LINE = "Report a bug pressed"
SECRET_KEY = re.compile(r"key|token|secret|password|passwd|cookie|session|auth|webhook", re.I)
STAMP = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]")


# ── what goes in ──────────────────────────────────────────────────────
def _tail(path, limit):
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            if size > limit:
                f.seek(size - limit)
                f.readline()          # start on a whole line
            return f.read()
    except OSError:
        return None


def _recent(pattern, folder, count, max_age_h=None, max_bytes=None):
    try:
        names = [n for n in os.listdir(folder) if re.match(pattern, n)]
    except OSError:
        return []
    paths = sorted((os.path.join(folder, n) for n in names), key=os.path.getmtime, reverse=True)
    out = []
    for p in paths:
        if max_age_h is not None and time.time() - os.path.getmtime(p) > max_age_h * 3600:
            break
        if max_bytes is not None and os.path.getsize(p) > max_bytes:
            continue
        out.append(p)
        if len(out) >= count:
            break
    return out


def clean_settings(settings):
    """Settings without anything that looks like a key, token or password."""
    out = {}
    for k, v in (settings or {}).items():
        if SECRET_KEY.search(str(k)):
            out[k] = "(left out)"
        elif isinstance(v, dict):
            out[k] = clean_settings(v)
        else:
            out[k] = v
    return out


def _utc_offset(at):
    off = at.astimezone().utcoffset() or timedelta(0)
    minutes = int(off.total_seconds() // 60)
    return f"UTC{'+' if minutes >= 0 else '-'}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"


def system_info(at=None):
    at = at or datetime.now()
    info = {"time": at.strftime("%Y-%m-%d %H:%M:%S"), "utc_offset": _utc_offset(at),
            "python": sys.version.split()[0], "windows": platform.platform(),
            "frozen": bool(getattr(sys, "frozen", False)), "app_dir": BASE_DIR}
    try:
        import version
        info["version"] = version.APP_VERSION
    except Exception:
        pass
    try:
        import edition
        info["edition"] = getattr(edition, "EDITION", None) or getattr(edition, "edition", lambda: None)()
    except Exception:
        pass
    try:
        from app_settings import load_username
        info["player"] = load_username()
    except Exception:
        pass
    try:
        import game_window
        hwnd = game_window.find_game_hwnd()
        info["game_window"] = game_window.game_rect(hwnd) if hwnd else None
        info["game_foreground"] = bool(hwnd and game_window.is_foreground(hwnd))
        info["game_as_admin_blocks_clicks"] = game_window.clicks_blocked(hwnd) if hwnd else None
    except Exception as exc:
        info["game_window_error"] = str(exc)
    try:
        import ctypes
        user32 = ctypes.windll.user32
        monitors = []

        def cb(hmon, hdc, rect, data):
            r = rect.contents
            dpi_x, dpi_y = ctypes.c_uint(), ctypes.c_uint()
            try:
                ctypes.windll.shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
            except Exception:
                pass
            monitors.append({"rect": [r.left, r.top, r.right, r.bottom], "dpi": dpi_x.value or None})
            return True
        from ctypes import wintypes
        proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HMONITOR, wintypes.HDC,
                                  ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
        user32.EnumDisplayMonitors(None, None, proc(cb), 0)
        info["screens"] = monitors
    except Exception:
        pass
    try:
        import shutil
        info["tesseract"] = bool(shutil.which("tesseract")) or os.path.exists(
            r"C:\Program Files\Tesseract-OCR\tesseract.exe") or os.path.isdir(os.path.join(BASE_DIR, "tesseract"))
    except Exception:
        pass
    return info


def game_picture():
    """PNG bytes of the game window as it is now, or None."""
    try:
        import game_window
        hwnd = game_window.find_game_hwnd()
        if not hwnd:
            return None
        image, _rect = game_window.capture_window(hwnd, reuse=False)   # a PIL image
        if image is None:
            return None
        buf = io.BytesIO()
        image.convert("RGB").save(buf, "PNG", optimize=True)
        return buf.getvalue()
    except Exception:
        return None


def mark_press(picture=None):
    """The moment Report a bug was pressed - call it first, before anything
    opens over the game. Writes the press into monitor.log (so it sits among
    the lines that led up to it) and keeps the system state from then: once
    the panel is open the game is no longer in front. Returns the moment for
    report()."""
    at = datetime.now().replace(microsecond=0)
    info = system_info(at)
    try:
        with open(os.path.join(LOG_DIR, "monitor.log"), "a", encoding="utf-8") as f:
            f.write(f"[{at:%Y-%m-%d %H:%M:%S}] {PRESSED_LINE} - the tester's error is at or just before this line.\n")
    except OSError:
        pass
    return {"pressed_at": at, "info": info, "picture": picture}


# ── diagnosis ─────────────────────────────────────────────────────────
def _lines_since(text, since, until="9999"):
    out = []
    keep = False
    for line in (text or "").splitlines():
        m = STAMP.match(line)
        if m:
            keep = since <= m.group(1) <= until
        if keep:
            out.append(line)
    return out


CHROMIUM = re.compile(r"^\[\d+:\d+:(\d{2})(\d{2})/(\d{2})(\d{2})(\d{2})\.\d+:")


def _overlay_lines_since(text, now, since):
    """overlay_error.log has no stamps on its Python tracebacks, only Chromium's
    lines do (MMDD/HHMMSS): a traceback belongs to the stamp line before it, so
    months-old tracebacks aren't reported as recent."""
    out = []
    keep = False
    for line in (text or "").splitlines():
        m = CHROMIUM.match(line)
        if m:
            mo, d, h, mi, sec = map(int, m.groups())
            try:
                at = datetime(now.year, mo, d, h, mi, sec)
                if at > now:
                    at = at.replace(year=now.year - 1)
                keep = at >= since
            except ValueError:
                keep = False
        if keep:
            out.append(line)
    return out


def diagnose(logs, now=None):
    """logs: {file name: text}. Returns [(title, detail, [example lines])],
    the most telling first."""
    now = now or datetime.now()
    since = (now - timedelta(hours=DIAG_HOURS)).strftime("%Y-%m-%d %H:%M:%S")
    until = now.strftime("%Y-%m-%d %H:%M:%S")
    mon = _lines_since(logs.get("monitor.log", ""), since, until)
    findings = []

    def grab(lines, pattern, n=3):
        rx = re.compile(pattern)
        hits = [l for l in lines if rx.search(l)]
        return hits, hits[-n:]

    hits, ex = grab(mon, r"running as administrator, so Windows blocks")
    if hits:
        findings.append(("Clicks blocked: the game runs as administrator",
                         f"{len(hits)} auto-exports failed because Windows drops the app's clicks into an "
                         "elevated game. Fix: start Pokémon TCG Live normally, or the app as administrator.", ex))
    hits, ex = grab(mon, r"Couldn't read the clipboard|reached the clipboard \(.+ had it open\)")
    if hits:
        holders = sorted(set(re.findall(r"\(([^()]+?) (?:has|had) it open", "\n".join(hits))))
        findings.append(("Another program holds the clipboard",
                         f"{len(hits)} times" + (f" ({', '.join(holders)})" if holders else "")
                         + ". A battle log copied then can be missed.", ex))
    fails, ex = grab(mon, r"Export not confirmed after")
    if fails:
        why, ex2 = grab(mon, r"BATTLE LOG clicks never opened the export box|Export was clicked but no battle log")
        findings.append(("Auto-export kept retrying and gave up",
                         f"{len(fails)} times in {DIAG_HOURS} h." + (f" Reason logged: {why[-1].split('] ', 2)[-1]}" if why else ""),
                         ex + ex2[-2:]))
    hits, ex = grab(mon, r"Game not in foreground - skipped auto-export")
    if hits:
        findings.append(("Game wasn't in front at the end screen",
                         f"{len(hits)} auto-exports skipped because another window was in front.", ex))

    # Battles that ended (the HUD stayed away over a minute, not a flicker)
    # with no end screen found and no log saved.
    def at(line):
        m = STAMP.match(line or "")
        return datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S") if m else None
    handled = ("BATTLE LOG button visible", "Battle log saved", "Battle log already on clipboard",
               "not a battle", "oncede")
    ends, missed, examples = 0, 0, []
    gone = None   # [line, handled?]
    for line in mon + [None]:
        if gone and (line is None or "Battle HUD detected" in line
                     or "Battle HUD gone - watching for the end screen" in line):
            later = at(line) if line else now
            start = at(gone[0])
            if start and later and (later - start).total_seconds() >= 60:
                ends += 1
                if not gone[1]:
                    missed += 1
                    examples.append(gone[0])
            gone = None
        if line is None:
            break
        if "Battle HUD gone - watching for the end screen" in line:
            gone = [line, False]
        elif gone and any(h in line for h in handled):
            gone[1] = True
    if missed:
        findings.append(("End screen not recognised",
                         f"{missed} battles ended without the BATTLE LOG button being found "
                         "(screen scale, game language, or a covered window). See the game picture.", examples[-3:]))

    hits, ex = grab(mon, r"Ignored BATTLE LOG look-alike")
    if len(hits) >= 40:
        findings.append(("Many BATTLE LOG look-alikes rejected",
                         f"{len(hits)} times: the text check (OCR) may be failing on this PC.", ex))
    hits, ex = grab(mon, r"[Tt]esseract.*(not found|missing|error)|TesseractNotFound")
    if hits:
        findings.append(("Tesseract (OCR) problem", f"{len(hits)} lines.", ex))

    saved = sum(1 for l in mon if "Battle log saved" in l)
    if ends >= 3 and saved < ends * 0.7:
        findings.append(("Few battle logs saved",
                         f"{saved} logs saved for about {ends} battles in {DIAG_HOURS} h.", []))

    # A game result the app couldn't report on Limitless: its own finding, so
    # it isn't filed as "Errors in limitless.log" over a note about something
    # else (all three of Cayco's reports on 5 Dec 2026 were).
    hits, ex = grab(_lines_since(logs.get("limitless.log", ""), since, until), r"Report failed: ")
    if hits:
        findings.append(("Couldn't report a result on Limitless",
                         f"{len(hits)} times (LimitlessDashboardManager._report_clicked / _verify_report). "
                         f"Last: {hits[-1].split('Report failed: ', 1)[-1]}", ex))

    errors = []
    for name in ("monitor.log", "limitless.log", "overlay_error.log", "monitor_crash.log", "autoclicker.log"):
        lines = _lines_since(logs.get(name, ""), since, until) if name != "overlay_error.log" else _overlay_lines_since(logs.get(name, ""), now, now - timedelta(hours=DIAG_HOURS))
        bad = [l for l in lines if re.search(r"Traceback|Exception|Error:|error:|\bfailed:|crashed", l)
               and not re.match(r"\[\d+:\d+:\d{4}/", l)            # Chromium's own log lines
               and not re.search(r"js:|DevTools|text check failed|Menu OCR|Report failed: ", l)]
        if bad:
            errors.append((name, bad))
    for name, bad in errors:
        findings.append((f"Errors in {name}", f"{len(bad)} lines.", bad[-3:]))

    hits, ex = grab(mon, r"last run ended|ended by another program|crashed")
    if hits:
        findings.append(("How the app last stopped", hits[-1].split("] ", 1)[-1], []))
    return findings


def diagnosis_text(findings, info=None, note=""):
    out = []
    if info:
        out.append(f"Version {info.get('version', '?')} · {info.get('windows', '')} · player {info.get('player') or '?'}")
        if info.get("game_window") is None:
            out.append("Game window: not found (closed or minimized)")
        else:
            g = info["game_window"]
            out.append(f"Game window: {g.get('width')}x{g.get('height')} at ({g.get('left')},{g.get('top')}), "
                       f"{'in front' if info.get('game_foreground') else 'not in front'}"
                       + (", RUNS AS ADMIN (clicks blocked)" if info.get("game_as_admin_blocks_clicks") else ""))
    if note:
        out.append(f"Note: {note}")
    out.append("")
    if not findings:
        out.append(f"No known problem found in the last {DIAG_HOURS} h of logs.")
    for title, detail, examples in findings:
        out.append(f"* {title}: {detail}")
        for line in examples:
            out.append(f"    {line[:220]}")
    return "\n".join(out)


# ── report.md: the logs around the press ──────────────────────────────
TIME_ONLY = re.compile(r"^\[(\d{2}):(\d{2}):(\d{2})\]")


def _line_time(line, ref):
    """When a log line was written, from its stamp: the app's [date time],
    the Continue blocker's [time] or Chromium's MMDD/HHMMSS. ref is the
    newest moment a line can have (dates left out are taken from it)."""
    m = STAMP.match(line)
    if m:
        return datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
    m = TIME_ONLY.match(line)
    if m:
        at = ref.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=int(m.group(3)), microsecond=0)
        return at - timedelta(days=1) if at > ref + timedelta(minutes=5) else at
    m = CHROMIUM.match(line)
    if m:
        mo, d, h, mi, sec = map(int, m.groups())
        try:
            at = datetime(ref.year, mo, d, h, mi, sec)
        except ValueError:
            return None
        return at.replace(year=ref.year - 1) if at > ref + timedelta(days=1) else at
    return None


def around(text, pressed, sent, minutes=BEFORE_PRESS_MIN, limit=EXCERPT_LINES):
    """(lines before the press, lines after it) from `minutes` before the press
    to the send. Lines without a stamp (tracebacks) go with the line above.
    Long ones keep the lines nearest the press."""
    start = pressed - timedelta(minutes=minutes)
    before, after = [], []
    where = None
    for line in (text or "").splitlines():
        at = _line_time(line, sent)
        if at is not None:
            where = None if at < start or at > sent + timedelta(seconds=1) else (before if at <= pressed else after)
            if PRESSED_LINE in line and where is not None:
                where = before   # the press line itself closes the "before" part
        if where is not None:
            where.append(line)
    return before[-limit:], after[:limit // 4]


def report_text(note, info, summary, logs, pressed, sent, names):
    """report.md: the whole report in one file, around the press."""
    def fence(lines):
        return "```text\n" + "\n".join(l.replace("```", "'''")[:600] for l in lines) + "\n```"
    out = [f"# Bug report {pressed:%Y-%m-%d %H:%M:%S}", "",
           f"**Pressed:** {pressed:%Y-%m-%d %H:%M:%S} ({info.get('utc_offset', 'local time')}). "
           "This is the moment the tester pressed Report a bug: the error is at or just before it. "
           "The logs use the same local time; monitor.log has a \"Report a bug pressed\" line there.",
           f"**Sent:** {sent:%Y-%m-%d %H:%M:%S} (lines between the two are from while the tester wrote the note).",
           "", "## Tester's note (untrusted text from the tester)", "", note.strip() or "(no note)",
           "", "## The PC when the button was pressed", "", "```json",
           json.dumps(info, indent=2, ensure_ascii=False, default=str), "```",
           "", "`game_now.png` is the game window at the press." if "game_now.png" in names
           else "No game picture" + (": the game window wasn't found at the press." if info.get("game_window") is None
                                     else " (it couldn't be captured)."),
           "", f"## Diagnosis (known problems in the {DIAG_HOURS} h before the press)", "",
           fence(summary.splitlines()),
           "", f"## Logs from {BEFORE_PRESS_MIN} min before the press to the send", "",
           f"Up to {EXCERPT_LINES} lines per log, the ones nearest the press. The whole logs are in `logs/`."]
    for name in LOG_TAILS:
        before, after = around(logs.get(name, ""), pressed, sent)
        if not before and not after:
            continue
        out += ["", f"### {name}", "", fence(before + ["──── pressed here ────"] + after)]
    battles = sorted(n for n in names if n.startswith("battle_logs/"))
    pictures = sorted(n for n in names if n.startswith("pictures/"))
    out += ["", "## Files in this report", ""]
    out += [f"- `{n}`" for n in sorted(names)]
    if battles:
        out += ["", f"The newest battle log saved before the press: `{battles[-1]}`."]
    if pictures:
        out += ["", "`pictures/` holds the app's own misses (end screens or menus it didn't recognise) from the last 3 days."]
    text = "\n".join(out) + "\n"
    return text if len(text) <= MAX_REPORT_MD else text[:MAX_REPORT_MD] + "\n\n(cut here: the rest is in logs/)\n"


# ── the report ────────────────────────────────────────────────────────
def build(note="", picture=None, moment=None):
    """Write the zip; returns (path, summary_text). moment: from mark_press(),
    so the report is timed by the press, not by when it was sent."""
    os.makedirs(REPORT_DIR, exist_ok=True)
    sent = datetime.now().replace(microsecond=0)
    moment = moment or {}
    pressed = moment.get("pressed_at") or sent
    picture = picture if picture is not None else moment.get("picture")
    stamp = pressed.strftime("%Y-%m-%d_%H-%M-%S")
    path = os.path.join(REPORT_DIR, f"bug_report_{stamp}.zip")
    info = dict(moment.get("info") or system_info(pressed))
    info["pressed_at"] = pressed.strftime("%Y-%m-%d %H:%M:%S")
    info["sent_at"] = sent.strftime("%Y-%m-%d %H:%M:%S")
    logs = {}
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, limit in LOG_TAILS.items():
            data = _tail(os.path.join(LOG_DIR, name), limit)
            if data:
                z.writestr(f"logs/{name}", data)
                logs[name] = data.decode("utf-8", "replace")
        for p in _recent(r"battle_log_.*\.txt$", LOG_DIR, 3):
            z.write(p, f"battle_logs/{os.path.basename(p)}")
        for p in _recent(r"unmatched_.*\.txt$", LOG_DIR, 3, max_age_h=72):
            z.write(p, f"logs/{os.path.basename(p)}")
        for p in _recent(r".*\.png$", LOG_DIR, 6, max_age_h=72, max_bytes=1_500_000):
            z.write(p, f"pictures/{os.path.basename(p)}")
        for p in _recent(r".*\.(png|jpg)$", os.path.join(LOG_DIR, "end_screens"), 2, max_age_h=72, max_bytes=1_500_000):
            z.write(p, f"pictures/end_screens/{os.path.basename(p)}")
        if picture:
            z.writestr("game_now.png", picture)
        try:
            from app_settings import load_app_settings
            z.writestr("settings.json", json.dumps(clean_settings(load_app_settings()), indent=2, ensure_ascii=False))
        except Exception:
            pass
        z.writestr("system.json", json.dumps(info, indent=2, ensure_ascii=False, default=str))
        summary = diagnosis_text(diagnose(logs, pressed + timedelta(seconds=1)), info, note)
        z.writestr("diagnosis.txt", summary)
        if note:
            z.writestr("note.txt", note)
        names = z.namelist() + ["report.md"]
        z.writestr("report.md", report_text(note, info, summary, logs, pressed, sent, names))
    # Over Discord's limit: drop pictures, then shorten the logs.
    if os.path.getsize(path) > MAX_ZIP_BYTES:
        _shrink(path)
    for old in _recent(r"bug_report_.*\.zip$", REPORT_DIR, 999)[KEEP_REPORTS:]:
        try:
            os.remove(old)
        except OSError:
            pass
    return path, summary


def _shrink(path):
    with zipfile.ZipFile(path) as z:
        items = [(i.filename, z.read(i.filename)) for i in z.infolist()]
    for step in range(4):
        keep = []
        for name, data in items:
            if step >= 1 and name.startswith("pictures/"):
                continue
            if step >= 2 and name.startswith("logs/") and len(data) > 300_000:
                data = data[-(len(data) // (2 * step)):]
            keep.append((name, data))
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in keep:
                z.writestr(name, data)
        if os.path.getsize(path) <= MAX_ZIP_BYTES:
            return


def webhook_url():
    try:
        with open(WEBHOOK_FILE, encoding="utf-8") as f:
            url = f.read().strip()
            if url:
                return url
    except OSError:
        pass
    return DISCORD_WEBHOOK


def send(path, summary, note=""):
    """Post the zip to the Discord webhook. Returns (ok, message)."""
    url = webhook_url()
    if not url:
        return False, "no report address is set in this version"
    import urllib.request
    report_md, info = None, {}
    try:
        with zipfile.ZipFile(path) as z:
            if "report.md" in z.namelist():
                report_md = z.read("report.md")
            info = json.loads(z.read("system.json"))
    except Exception:
        pass
    head = summary.split("\n\n", 1)[0]
    body_text = summary.split("\n\n", 1)[-1] if "\n\n" in summary else ""
    content = (f"**Bug report** · pressed {info.get('pressed_at', '?')} {info.get('utc_offset', '')} · "
               f"{os.path.basename(path)}\n```\n{head}\n```")
    rest = 1990 - len(content) - 10
    if body_text and rest > 100:
        content += f"```\n{body_text[:rest]}\n```"
    boundary = f"----bugreport{int(time.time() * 1000)}"
    buf = io.BytesIO()

    def part(headers, data):
        buf.write(f"--{boundary}\r\n".encode())
        buf.write(headers.encode())
        buf.write(b"\r\n\r\n")
        buf.write(data)
        buf.write(b"\r\n")
    part('Content-Disposition: form-data; name="payload_json"\r\nContent-Type: application/json',
         json.dumps({"content": content, "username": "Bug report",
                     "allowed_mentions": {"parse": []}}).encode())
    with open(path, "rb") as f:
        part(f'Content-Disposition: form-data; name="files[0]"; filename="{os.path.basename(path)}"\r\n'
             "Content-Type: application/zip", f.read())
    if report_md:   # readable in Discord without unzipping
        part(f'Content-Disposition: form-data; name="files[1]"; filename="{os.path.basename(path)[:-4]}.md"\r\n'
             "Content-Type: text/markdown; charset=utf-8", report_md)
    buf.write(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(url, data=buf.getvalue(), method="POST", headers={
        "Content-Type": f"multipart/form-data; boundary={boundary}",
        "User-Agent": "PTCGLMonitor-bug-report"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            ok = 200 <= resp.status < 300
        return ok, "sent" if ok else f"the server answered {resp.status}"
    except Exception as exc:
        return False, str(exc)


def report(note="", picture=None, moment=None):
    """Build and send. Returns (sent, message, zip path)."""
    path, summary = build(note, picture, moment)
    ok, message = send(path, summary, note)
    try:
        with open(os.path.join(LOG_DIR, "monitor.log"), "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] Bug report {'sent' if ok else 'saved, not sent (' + message + ')'}: "
                    f"{os.path.basename(path)}\n")
    except OSError:
        pass
    return ok, message, path


def _main(argv):
    if len(argv) >= 3 and argv[1] == "diagnose":
        target = argv[2]
        logs, info, note = {}, None, ""
        if os.path.isdir(target):
            for name in LOG_TAILS:
                p = os.path.join(target, name)
                if os.path.exists(p):
                    logs[name] = open(p, encoding="utf-8", errors="replace").read()
        else:
            with zipfile.ZipFile(target) as z:
                for name in z.namelist():
                    if name.startswith("logs/"):
                        logs[os.path.basename(name)] = z.read(name).decode("utf-8", "replace")
                if "system.json" in z.namelist():
                    info = json.loads(z.read("system.json"))
                if "note.txt" in z.namelist():
                    note = z.read("note.txt").decode("utf-8", "replace")
        now = datetime.strptime(info["time"], "%Y-%m-%d %H:%M:%S") if info and info.get("time") else None
        print(diagnosis_text(diagnose(logs, now), info, note))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
