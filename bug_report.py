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

MAX_ZIP_BYTES = 9_500_000          # Discord: 10 MB per message without Nitro
LOG_TAILS = {                      # file -> bytes kept from its end
    "monitor.log": 3_000_000,
    "autoclicker.log": 1_500_000,
    "blocker_debug.log": 400_000,
    "limitless.log": 1_000_000,
    "overlay_error.log": 400_000,
    "monitor_crash.log": 400_000,
}
KEEP_REPORTS = 5
DIAG_HOURS = 48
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


def system_info():
    info = {"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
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

    errors = []
    for name in ("monitor.log", "limitless.log", "overlay_error.log", "monitor_crash.log", "autoclicker.log"):
        lines = _lines_since(logs.get(name, ""), since, until) if name != "overlay_error.log" else _overlay_lines_since(logs.get(name, ""), now, now - timedelta(hours=DIAG_HOURS))
        bad = [l for l in lines if re.search(r"Traceback|Exception|Error:|error:|\bfailed:|crashed", l)
               and not re.match(r"\[\d+:\d+:\d{4}/", l)            # Chromium's own log lines
               and not re.search(r"js:|DevTools|text check failed|Menu OCR", l)]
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


# ── the report ────────────────────────────────────────────────────────
def build(note="", picture=None):
    """Write the zip; returns (path, summary_text)."""
    os.makedirs(REPORT_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    path = os.path.join(REPORT_DIR, f"bug_report_{stamp}.zip")
    info = system_info()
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
        summary = diagnosis_text(diagnose(logs), info, note)
        z.writestr("diagnosis.txt", summary)
        if note:
            z.writestr("note.txt", note)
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
    head = summary.split("\n\n", 1)[0]
    body_text = summary.split("\n\n", 1)[-1] if "\n\n" in summary else ""
    content = f"**Bug report** · {os.path.basename(path)}\n```\n{head}\n```"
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


def report(note="", picture=None):
    """Build and send. Returns (sent, message, zip path)."""
    path, summary = build(note, picture)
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
