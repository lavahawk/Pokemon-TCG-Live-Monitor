"""
Pokemon TCG Live Monitor - main process.

Runs at Windows login (pythonw, --headless) or in a console (debug mode).

Lifecycle
---------
1. Single-instance lock, PID file, output redirected to Logs/monitor.log when
   there is no console (pythonw has sys.stdin/stdout = None - that crashed the
   old version at import time; BUG-009).
2. IDLE: check every few seconds whether the game process is running. Nothing
   else runs, so the idle cost is one process scan per poll.
3. GAME RUNNING: start the overlay (once), the battle-end auto-export thread
   and the post-battle worker; watch the clipboard via the cheap Windows
   clipboard sequence number and only read text when it changes.
4. Battle log on the clipboard -> dedupe by content hash (DB-backed, BUG-002)
   -> save as UTF-8 (BUG-011) -> notify auto-export -> ding -> queue the
   parse + post-battle OCR on a worker thread so capture never blocks (BUG-018).

Debug: run in a console (Run_TCGLiveMonitor_Command_Prompt.bat) to see live
output; everything is also written to Logs/monitor.log.
"""

import argparse
import atexit
import os
import queue
import re
import subprocess
import sys
import threading
import time
from datetime import datetime

###Version=2.4
from version import VERSION

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(BASE_DIR, "Logs")
PARSER_SCRIPT = os.path.join(BASE_DIR, "AIParseBattleLog.py")
OVERLAY_SCRIPT = os.path.join(BASE_DIR, "OverlayUI.py")
BLOCKER_SCRIPT = os.path.join(BASE_DIR, "ContinueBlocker.py")
DEBUG_OVERLAY_SCRIPT = os.path.join(BASE_DIR, "debug_overlay.py")
PID_FILE = os.path.join(BASE_DIR, ".monitor_pid")
LOCK_FILE = os.path.join(BASE_DIR, ".monitor_lock")
LAST_DECK_FILE = os.path.join(BASE_DIR, ".last_deck")
LAST_RANK_FILE = os.path.join(BASE_DIR, ".last_rank")
BLOCKER_DISMISS_FILE = os.path.join(LOG_DIR, ".blocker_dismiss")
BLOCKER_READY_FILE = os.path.join(LOG_DIR, ".blocker_ready")
BLOCKER_SHOW_FILE = os.path.join(LOG_DIR, ".blocker_show")
MONITOR_LOG = os.path.join(LOG_DIR, "monitor.log")
CLICKER_LOG = os.path.join(LOG_DIR, "autoclicker.log")

OVERLAY_CRASH_WINDOW_S = 120  # an overlay that exits sooner than this counts as a crash
IDLE_POLL_S = 5            # game-process check while the game is closed
RUNNING_PROC_CHECK_S = 10  # game-process check while it is running
CLIPBOARD_POLL_S = 0.5
PARSER_TIMEOUT_S = 180
MENU_OCR_TIMEOUT_S = 120
SUSPECT_RANK_JUMP = 300    # one game never moves the rank this far
SUSPECT_RECHECK_S = 8      # re-read a suspect rank after the menu settles

os.makedirs(LOG_DIR, exist_ok=True)


# ───────────────────────────── output / logging ─────────────────────────────
def _rotate(path, max_bytes=2_000_000):
    try:
        if os.path.exists(path) and os.path.getsize(path) > max_bytes:
            backup = path + ".1"
            if os.path.exists(backup):
                os.remove(backup)
            os.replace(path, backup)
    except Exception:
        pass


class _Tee:
    """Write to the console (if any) and to Logs/monitor.log."""

    def __init__(self, console, logfile):
        self.console = console
        self.logfile = logfile

    def write(self, text):
        for stream in (self.console, self.logfile):
            if stream is not None:
                try:
                    stream.write(text)
                except Exception:
                    pass
        return len(text)

    def flush(self):
        for stream in (self.console, self.logfile):
            if stream is not None:
                try:
                    stream.flush()
                except Exception:
                    pass

    def isatty(self):
        return bool(self.console and getattr(self.console, "isatty", lambda: False)())


def setup_output():
    """Make print() safe under pythonw and mirror it to Logs/monitor.log."""
    _rotate(MONITOR_LOG)
    try:
        logfile = open(MONITOR_LOG, "a", encoding="utf-8", buffering=1)
    except Exception:
        logfile = None
    console_out, console_err = sys.stdout, sys.stderr
    for stream in (console_out, console_err):
        try:
            if stream is not None:
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    sys.stdout = _Tee(console_out, logfile)
    sys.stderr = _Tee(console_err, logfile)


def has_console():
    try:
        return bool(sys.stdin is not None and sys.stdin.isatty())
    except Exception:
        return False


def log(msg):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)


def alog(msg):
    """Auto-export events: Logs/autoclicker.log + main log."""
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    log(f"[AutoExport] {msg}")
    try:
        _rotate(CLICKER_LOG, 1_000_000)
        with open(CLICKER_LOG, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except Exception:
        pass


# ───────────────────────────── how the last run ended ─────────────────────────────
ALIVE_FILE = os.path.join(LOG_DIR, ".monitor_alive")
CRASH_LOG = os.path.join(LOG_DIR, "monitor_crash.log")
HEARTBEAT_S = 30
_crash_handle = None


# Task Manager, Process Explorer: open when the app dies = the user ended it.
_TASK_MANAGER_CLASSES = ("TaskManagerWindow", "PROCEXPL")


def task_manager_open():
    """A process manager window exists (cheap: one FindWindow per class)."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        find = ctypes.windll.user32.FindWindowW
        return any(find(cls, None) for cls in _TASK_MANAGER_CLASSES)
    except Exception:
        return False


def parse_alive(text):
    """(state, pid, time, task_manager_open) from the heartbeat file."""
    parts = (text or "").split()
    if len(parts) < 3:
        return None
    try:
        return parts[0], int(parts[1]), float(parts[2]), len(parts) > 3 and parts[3] == "1"
    except ValueError:
        return None


def closed_from_task_manager(alive_text):
    """The last run was ended while Task Manager was open: the user did it."""
    info = parse_alive(alive_text)
    return bool(info and info[0] == "alive" and info[3] and not _pid_is_monitor(info[1]))


def last_run_report(alive_text, crash_grew, now, closed_by_user=False, booted_at=None):
    """One log line on how the previous run ended, or None if it exited
    normally (or there was none). alive_text: the old heartbeat file."""
    info = parse_alive(alive_text)
    if not info or info[0] != "alive":
        return None
    _, pid, seen, task_manager = info
    when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(seen))
    gap = max(0, int(now - seen))
    if crash_grew:
        return (f"The last run (pid {pid}) crashed around {when}; "
                f"details in Logs/monitor_crash.log.")
    if closed_by_user:
        return f"The last run (pid {pid}) was closed from the dashboard around {when}."
    if booted_at and seen < booted_at:
        return f"The last run (pid {pid}) ended when Windows restarted (last seen {when})."
    if task_manager:
        return f"The last run (pid {pid}) was ended from Task Manager around {when}."
    return (f"The last run (pid {pid}) was ended from outside the app around {when} "
            f"(no crash, no normal exit: another program or Windows closed it)."
            + (f" Down for about {gap // 60} min." if gap >= 120 else ""))


def start_death_watch():
    """Record enough to tell later how this run ended: a heartbeat (time of
    the last sign of life), a crash dump for native crashes and fatal Python
    errors, uncaught thread errors, and a clean-exit mark. A kill from
    outside (taskkill, an installer's Restart Manager) leaves only the
    heartbeat - which is exactly what tells it apart."""
    global _crash_handle
    try:
        with open(ALIVE_FILE, encoding="utf-8") as fh:
            previous = fh.read()
    except OSError:
        previous = ""
    try:
        crash_size_at_start = os.path.getsize(CRASH_LOG)
    except OSError:
        crash_size_at_start = 0
    marker_file = ALIVE_FILE + ".crashsize"
    try:
        with open(marker_file, encoding="utf-8") as fh:
            crash_size_before = int(fh.read().strip() or 0)
    except (OSError, ValueError):
        crash_size_before = crash_size_at_start
    try:
        import startup_utils
        closed_by_user = startup_utils.stopped_on_purpose(BASE_DIR)
    except Exception:
        closed_by_user = False
    try:
        import psutil
        booted_at = psutil.boot_time()
    except Exception:
        booted_at = None
    report = last_run_report(previous, crash_size_at_start > crash_size_before, time.time(),
                             closed_by_user=closed_by_user, booted_at=booted_at)
    if report:
        log(report)
    write_text(marker_file, crash_size_at_start)

    try:
        import faulthandler
        _crash_handle = open(CRASH_LOG, "a", encoding="utf-8")
        _crash_handle.write("")
        faulthandler.enable(file=_crash_handle, all_threads=True)
    except Exception as exc:
        log(f"Crash recorder unavailable: {exc}")

    def thread_error(args):
        import traceback
        log(f"Error in thread {getattr(args.thread, 'name', '?')}: "
            + "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)).rstrip())
    threading.excepthook = thread_error

    pid = os.getpid()

    def beat():
        # Written every HEARTBEAT_S, and at once when Task Manager opens or
        # closes, so a kill from it is always recorded as one.
        written, shown = 0.0, None
        while True:
            now, open_now = time.time(), task_manager_open()
            if open_now != shown or now - written >= HEARTBEAT_S:
                write_text(ALIVE_FILE, f"alive {pid} {now:.0f} {1 if open_now else 0}")
                written, shown = now, open_now
            time.sleep(2)
    threading.Thread(target=beat, daemon=True, name="heartbeat").start()

    def clean_exit():
        write_text(ALIVE_FILE, f"exited {pid} {time.time():.0f}")
        log("Monitor stopped.")
    atexit.register(clean_exit)


# ───────────────────────────── single instance ─────────────────────────────
_lock_handle = None


def _pid_is_monitor(pid):
    try:
        import psutil
        proc = psutil.Process(pid)
        return proc.is_running() and "TCGLiveMonitor" in " ".join(proc.cmdline() or [])
    except Exception:
        return False


def acquire_single_instance():
    """Race-free on Windows (byte lock); PID-file check elsewhere."""
    global _lock_handle
    if os.name == "nt":
        try:
            import msvcrt
            handle = open(LOCK_FILE, "a+")
            # Always byte 0: "a+" starts at the end of the file, whose length is the
            # last pid's - two copies would lock different bytes and both run.
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                handle.close()
                return False
            handle.seek(0)
            handle.truncate()
            handle.write(str(os.getpid()))
            handle.flush()
            _lock_handle = handle
            return True
        except Exception:
            pass
    try:
        with open(PID_FILE, "r") as fh:
            existing = int(fh.read().strip() or 0)
        if existing and existing != os.getpid() and _pid_is_monitor(existing):
            return False
    except Exception:
        pass
    return True


def release_single_instance():
    global _lock_handle
    if _lock_handle is not None:
        try:
            import msvcrt
            _lock_handle.seek(0)
            msvcrt.locking(_lock_handle.fileno(), msvcrt.LK_UNLCK, 1)
        except Exception:
            pass
        try:
            _lock_handle.close()
        except Exception:
            pass
        _lock_handle = None
    for path in (LOCK_FILE, PID_FILE):
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass


# ───────────────────────────── battle log detection ─────────────────────────
RESULT_RE = re.compile(r"(?im)^.*\bwins\.\s*$")
OLD_TURN_RE = re.compile(r"Turn #\s*\d+\s*-\s*.+?'s Turn", re.IGNORECASE)
NEW_TURN_RE = re.compile(r"(?m)^[^\n]{1,40}'s Turn\s*$")
ACTION_RE = re.compile(r"\b(played|drew|attached|used|retreated|evolved|was Knocked Out|took a Prize card)\b")


def is_battle_log(text):
    if not text:
        return False
    normalized = text.replace("\r\n", "\n").strip()
    if len(normalized) < 120:
        return False
    has_result = bool(RESULT_RE.search(normalized))
    if OLD_TURN_RE.search(normalized) and has_result:
        return True
    has_setup = normalized.startswith("Setup") or "\nSetup\n" in f"\n{normalized}\n"
    return bool(has_setup and NEW_TURN_RE.search(normalized) and has_result
                and len(ACTION_RE.findall(normalized)) >= 3)


def looks_like_partial_log(text):
    """Only near-misses are kept for debugging (never arbitrary clipboard text)."""
    markers = sum(bool(x) for x in (
        "'s Turn" in text, text.lstrip().startswith("Setup"), "Prize card" in text,
        RESULT_RE.search(text), len(ACTION_RE.findall(text)) >= 3,
    ))
    return markers >= 3


def normalized_hash(text):
    from BattleDatabase import log_hash
    return log_hash(text)


# ───────────────────────────── clipboard ─────────────────────────────
def clipboard_sequence():
    """Windows clipboard change counter (cheap). None when unavailable."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        return int(ctypes.windll.user32.GetClipboardSequenceNumber())
    except Exception:
        return None


def read_clipboard():
    """The clipboard's text; "" when it holds no text, None when it couldn't
    be read (another program had it open for more than pyperclip's 0.5 s)."""
    try:
        import pyperclip
        return pyperclip.paste() or ""
    except Exception:
        return None


def clipboard_holder():
    """Name of the program that has the clipboard open, if any (for the log)."""
    if os.name != "nt":
        return ""
    try:
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        user32.GetOpenClipboardWindow.restype = wintypes.HWND
        hwnd = user32.GetOpenClipboardWindow()
        if not hwnd:
            return ""
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        handle = kernel32.OpenProcess(0x1000, False, pid.value)   # QUERY_LIMITED_INFORMATION
        if not handle:
            return f"pid {pid.value}"
        try:
            buf = ctypes.create_unicode_buffer(260)
            size = wintypes.DWORD(260)
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return os.path.basename(buf.value)
        finally:
            kernel32.CloseHandle(handle)
        return f"pid {pid.value}"
    except Exception:
        return ""


CLIPBOARD_READ_TRIES = 20   # x CLIPBOARD_POLL_S: keep trying a change we couldn't read


# ───────────────────────────── helpers ─────────────────────────────
def set_low_priority(low):
    """Below-normal CPU priority while idling for the game; normal while it
    runs (so battle-end clicks are not delayed when the game is busy)."""
    if os.name != "nt":
        return
    try:
        import psutil
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if low else psutil.NORMAL_PRIORITY_CLASS)
    except Exception:
        pass


def play_sound_async():
    """The import sound chosen in Settings → Sound (sounds.py)."""
    try:
        import sounds
        sounds.play_import_sound()
    except Exception:
        pass


def _no_window_flags():
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def gui_python():
    """pythonw.exe next to the current interpreter (no console window)."""
    exe = sys.executable or "python"
    if os.name == "nt" and exe.lower().endswith("python.exe"):
        candidate = exe[:-len("python.exe")] + "pythonw.exe"
        if os.path.exists(candidate):
            return candidate
    return exe


def write_text(path, value):
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(str(value))
    except Exception:
        pass


def read_int(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return int(handle.read().strip())
    except Exception:
        return None


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read().strip()
    except Exception:
        return ""


_settings_cache = {"t": 0.0, "data": {}}


def app_setting(key, default):
    """Read a setting from .app_settings.json (cached for 3 s)."""
    now = time.time()
    if now - _settings_cache["t"] > 3:
        try:
            from app_settings import load_app_settings
            _settings_cache["data"] = load_app_settings()
        except Exception:
            _settings_cache["data"] = {}
        _settings_cache["t"] = now
    return _settings_cache["data"].get(key, default)


# ───────────────────────────── Continue blocker ─────────────────────────────
_standby_blocker = {"proc": None}


def _remove_files(*paths):
    for path in paths:
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass


def prewarm_blocker():
    """Start a hidden standby blocker during a battle (Qt fully loaded), so
    the end screen only needs a signal file to cover Continue (~30 ms)."""
    proc = _standby_blocker["proc"]
    if proc is not None and proc.poll() is None:
        return
    if not os.path.exists(BLOCKER_SCRIPT):
        return
    _remove_files(BLOCKER_SHOW_FILE)
    try:
        _standby_blocker["proc"] = subprocess.Popen(
            [gui_python(), BLOCKER_SCRIPT, "--standby", "--parent", str(os.getpid())],
            cwd=BASE_DIR, creationflags=_no_window_flags())
    except Exception as exc:
        alog(f"Standby blocker launch failed: {exc}")


def stop_standby_blocker():
    proc = _standby_blocker["proc"]
    _standby_blocker["proc"] = None
    if proc is not None and proc.poll() is None:
        try:
            proc.kill()
        except Exception:
            pass


def launch_blocker(wait_s=4.0):
    """Cover the Continue button and wait until the blocker is in place.

    Uses the pre-warmed standby blocker when there is one (appears in one
    10 ms poll); otherwise starts a new one (Qt needs 1-2 s). The click
    sequence only starts once the blocker reports it is positioned
    (wait_blocker). wait_s=0 only signals it and returns at once.
    """
    _remove_files(BLOCKER_DISMISS_FILE, BLOCKER_READY_FILE)
    standby = _standby_blocker["proc"]
    _standby_blocker["proc"] = None
    if standby is not None and standby.poll() is None:
        proc, how = standby, "standby"
        write_text(BLOCKER_SHOW_FILE, time.time())
    else:
        if not os.path.exists(BLOCKER_SCRIPT):
            return None
        try:
            proc, how = subprocess.Popen([gui_python(), BLOCKER_SCRIPT], cwd=BASE_DIR,
                                         creationflags=_no_window_flags()), "cold start"
        except Exception as exc:
            alog(f"Continue blocker launch failed: {exc}")
            return None
    proc.how, proc.signalled = how, time.time()
    if wait_s > 0:
        wait_blocker(proc, wait_s)
    return proc


def wait_blocker(proc, wait_s=4.0):
    """Wait until the blocker reports it covers Continue."""
    if proc is None:
        return
    signalled = getattr(proc, "signalled", time.time())
    started = time.time()
    while time.time() - started < wait_s:
        if os.path.exists(BLOCKER_READY_FILE):
            # The blocker writes when it was placed: with the early cover that
            # is during the text check, long before this loop looks.
            try:
                up_at = float(read_text(BLOCKER_READY_FILE))
            except ValueError:
                up_at = time.time()
            alog(f"Continue blocker up after {max(0.0, up_at - signalled):.2f}s ({getattr(proc, 'how', '?')}).")
            return
        if proc.poll() is not None:
            break
        time.sleep(0.02)
    alog(f"Continue blocker not confirmed after {time.time() - signalled:.1f}s - continuing anyway.")


def signal_blocker_dismiss():
    write_text(BLOCKER_DISMISS_FILE, time.time())


def close_blocker(proc):
    signal_blocker_dismiss()
    if proc is None:
        return
    def _reap():
        try:
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    threading.Thread(target=_reap, daemon=True).start()


# ───────────────────────────── OCR (rank / deck) ─────────────────────────────
def detect_menu_stats(timeout_s, reason, update_battle_id=None):
    """Wait for the main menu, read deck + rank, store them.

    update_battle_id: if given, that exact battle row gets the post-battle
    rank and the OCR deck name (never "the newest row" - BUG-006).
    """
    try:
        from RankDetector import RankDetector, read_rank_confirmed, snap_deck_name
        from BattleDatabase import BattleDatabase
    except Exception as exc:
        log(f"OCR unavailable: {exc}")
        return
    detector = RankDetector()
    deadline = time.time() + timeout_s
    deck = None
    suspect = None
    misses = {}  # check name -> how many polls it failed
    while time.time() < deadline:
        try:
            on_menu = detector.is_on_main_menu(validation_method="auto")
            checks = getattr(detector, "last_menu_checks", None)
            if checks and not on_menu:
                _count_menu_misses(checks, misses)
            if on_menu:
                try:
                    from deck_confirm import mark_menu_seen
                    mark_menu_seen()  # lets the overlay's deck card fade
                except Exception:
                    pass
                db = BattleDatabase()
                if not deck:
                    # The menu check just read the deck name; don't OCR it twice
                    raw_deck = (checks or {}).get("deck_name") or detector.read_deck_name()
                    deck = snap_deck_name(raw_deck, db.get_known_deck_names()) if raw_deck else None
                rank = read_rank_confirmed(detector, last_accepted=read_int(LAST_RANK_FILE))
                if rank is None and time.time() + 4 < deadline:
                    # After a battle the points counter animates for a few
                    # seconds, so consecutive reads disagree. Keep reading
                    # until it settles instead of giving up (BUG-040).
                    time.sleep(1)
                    continue
                last = read_int(LAST_RANK_FILE)
                if rank and last and abs(rank - last) > SUSPECT_RANK_JUMP and rank != suspect:
                    # A stable but implausible reading (1513 -> 402 while the
                    # menu was still loading). Read again once the screen has
                    # settled and keep it only if it repeats, e.g. a season reset.
                    _save_rank_snapshot(detector, rank)
                    log(f"Menu OCR ({reason}): rank {rank} is {abs(rank - last)} from the last "
                        f"rank {last}; re-checking in {SUSPECT_RECHECK_S}s.")
                    suspect = rank
                    time.sleep(SUSPECT_RECHECK_S)
                    continue
                if (rank and last and abs(rank - last) > SUSPECT_RANK_JUMP
                        and deck not in db.get_known_deck_names()):
                    # The suspect reading repeated, but the deck name isn't one
                    # of yours: this wasn't the main menu (24 Nov 2026: a card
                    # in the deck editor read as rank 1, deck "aay"). A real
                    # jump (a season reset) comes with your deck's name.
                    _save_rank_snapshot(detector, rank)
                    log(f"Menu OCR ({reason}): rank {rank} (last {last}) with unknown deck {deck!r} - "
                        f"not the main menu, nothing stored.")
                    return
                if deck:
                    write_text(LAST_DECK_FILE, deck)
                if rank:
                    write_text(LAST_RANK_FILE, rank)
                    db.add_rank_update(rank, deck)
                if update_battle_id:
                    updates = {}
                    if rank:
                        updates["my_rank"] = rank
                    if deck:
                        updates["my_deck"] = deck
                    if updates:
                        db.update_battle_record(update_battle_id, updates=updates)
                log(f"Menu OCR ({reason}): deck={deck!r} rank={rank}" +
                    (f" -> battle #{update_battle_id}" if update_battle_id else ""))
                return
        except Exception as exc:
            log(f"Menu OCR error: {exc}")
        time.sleep(2)
    if suspect is not None:
        log(f"Menu OCR ({reason}): rank {suspect} not confirmed within {timeout_s}s - not stored.")
    else:
        log(f"Menu OCR ({reason}): main menu not seen within {timeout_s}s.")
        checks = getattr(detector, "last_menu_checks", None)
        if checks:
            failed = ", ".join(f"{name} {n}x" for name, n in misses.items()) or "none"
            last = " ".join(f"{name}={value!r}" for name, value in checks.items())
            log(f"Menu OCR ({reason}): first failed check over the wait: {failed}. "
                f"Last read: {last or 'nothing'}")
            _save_menu_snapshot(detector, reason)


def _count_menu_misses(checks, misses):
    """Tally which of is_on_main_menu's checks failed on one poll (it stops
    at the first failure, so later checks are absent from `checks`)."""
    failed = []
    if "menu_text" in checks and not checks["menu_text"]:
        failed.append("menu_text")
    elif checks.get("home_tab") is False:
        failed.append("home_tab (another menu screen)")
    if "rank" in checks and not (checks["rank"] is not None and 0 < checks["rank"] < 99999):
        failed.append("rank")
    if "deck_name" in checks and (checks["deck_name"] is None or len(checks["deck_name"].strip()) < 3):
        failed.append("deck_name")
    for name in failed:
        misses[name] = misses.get(name, 0) + 1


def _save_menu_snapshot(detector, reason):
    """Keep the three menu crops from a timed-out wait so the failing region can be seen."""
    stamp = time.strftime('%Y%m%d_%H%M%S')
    tag = reason.replace(" ", "_")
    for region in ("menu_text", "rank", "my_deck_name"):
        try:
            img = detector.capture_region(region)
            if img is not None:
                img.save(os.path.join(LOG_DIR, f"menu_miss_{tag}_{stamp}_{region}.png"))
        except Exception as exc:
            log(f"Menu snapshot ({region}) failed: {exc}")


def ask_if_conceded(battle_started):
    """The battle went straight to the main menu (no end screen, so no log):
    read the rank, then let the overlay ask whether it was a concede."""
    def run():
        try:
            from end_screens import tournament_opponent
            if tournament_opponent():
                # Limitless games are reported on the match page, and a
                # tournament game that skips the end screen isn't a concede
                # to add here.
                log("Battle with no end screen during a tournament match - no concede question.")
                return
        except Exception:
            pass
        asked_at = time.time()
        rank_before = read_int(LAST_RANK_FILE)
        detect_menu_stats(20, "after a battle with no end screen")
        rank_after = read_int(LAST_RANK_FILE)
        try:
            from deck_confirm import battle_started_at
            if (battle_started_at() or 0) > asked_at:
                log("A new battle started while the rank was read - no concede question.")
                return
        except Exception:
            pass
        if rank_before and rank_after and rank_after > rank_before:
            log(f"Battle with no end screen, rank {rank_before} -> {rank_after}: a win, no concede question.")
            return
        try:
            from deck_confirm import ask_concede
            ask_concede(battle_started, read_text(LAST_DECK_FILE) or None, rank_before, rank_after)
            log(f"Asked whether the last battle was conceded (rank {rank_before} -> {rank_after}).")
        except Exception as exc:
            log(f"Concede question failed: {exc}")
    threading.Thread(target=run, daemon=True, name="ConcedeAsk").start()


def _save_rank_snapshot(detector, rank):
    """Keep the rank crop behind a suspect reading so misreads can be diagnosed."""
    try:
        from RankDetector import RANK_PAD_Y
        img = detector.capture_region("rank", pad_y=RANK_PAD_Y)
        if img is not None:
            img.save(os.path.join(LOG_DIR, f"rank_suspect_{rank}_{time.strftime('%Y%m%d_%H%M%S')}.png"))
    except Exception as exc:
        log(f"Rank snapshot failed: {exc}")


# ───────────────────────────── the monitor ─────────────────────────────
class Monitor:
    def __init__(self, args):
        self.args = args
        self.jobs = queue.Queue()
        self.overlay_proc = None
        self.overlay_starts = 0
        self.overlay_started_at = 0.0
        self._overlay_gave_up = False
        self.automation = None
        self.debug_overlay_proc = None
        self.recent_hashes = {}  # hash -> time (fast path; DB is the source of truth)
        self.worker = threading.Thread(target=self._worker, daemon=True, name="BattleWorker")
        self.worker.start()

    # ── overlay ──
    def ensure_overlay(self):
        if self.args.no_overlay or not os.path.exists(OVERLAY_SCRIPT):
            return
        if self.overlay_proc is not None and self.overlay_proc.poll() is None:
            return
        if getattr(self, "_overlay_closed_by_user", False):
            return
        import ui_restart
        if self.overlay_proc is not None and not ui_restart.pending() and task_manager_open():
            self._overlay_closed_by_user = True
            log("The overlay was ended from Task Manager - not starting it again until the game is reopened.")
            return
        if self.overlay_proc is not None and time.time() - self.overlay_started_at > OVERLAY_CRASH_WINDOW_S:
            self.overlay_starts = 0  # it ran a while: closed or killed, not a crash loop
        if ui_restart.pending():
            pass  # Settings -> Restart app / a theme change: not a crash
        elif self.overlay_starts >= 5:
            if not self._overlay_gave_up:
                self._overlay_gave_up = True
                log("Overlay keeps exiting right after it starts; not starting it again "
                    "until the game is reopened. See Logs/overlay_error.log.")
            return
        else:
            self.overlay_starts += 1
        try:
            err = open(os.path.join(LOG_DIR, "overlay_error.log"), "a", encoding="utf-8")
            self.overlay_proc = subprocess.Popen([gui_python(), OVERLAY_SCRIPT], cwd=BASE_DIR,
                                                 stderr=err, creationflags=_no_window_flags())
            self.overlay_started_at = time.time()
            log("Overlay started.")
        except Exception as exc:
            log(f"Could not start overlay: {exc}")

    # ── OCR Bounding Box Debug (Settings) ──
    def ensure_debug_overlay(self):
        """Boxes over the game showing what the checks read, while debug
        mode is on (the overlay exits by itself when it is turned off)."""
        import ocr_debug
        if not ocr_debug.enabled() or not os.path.exists(DEBUG_OVERLAY_SCRIPT):
            return
        if self.debug_overlay_proc is not None and self.debug_overlay_proc.poll() is None:
            return
        try:
            self.debug_overlay_proc = subprocess.Popen(
                [gui_python(), DEBUG_OVERLAY_SCRIPT, "--parent", str(os.getpid())],
                cwd=BASE_DIR, creationflags=_no_window_flags())
            log("OCR Bounding Box Debug overlay started.")
        except Exception as exc:
            log(f"Could not start the debug overlay: {exc}")

    # ── auto export ──
    def ensure_automation(self):
        if self.automation is not None and self.automation.is_alive():
            return
        if not app_setting("auto_export_battle_log", True):
            return
        try:
            from BattleEndAutomation import BattleEndAutomation
            self.automation = BattleEndAutomation(
                alog, launch_blocker, close_blocker, wait_blocker=wait_blocker,
                enabled_fn=lambda: bool(app_setting("auto_export_battle_log", True)),
                prewarm_blocker=prewarm_blocker,
                on_menu_without_end=ask_if_conceded,
            )
            atexit.register(stop_standby_blocker)
            self.automation.start()
        except Exception as exc:
            alog(f"Auto-export unavailable: {exc}")
            self.automation = None

    # ── clipboard ──
    def handle_link(self, text):
        """A shared deck link copied while the game is open (the backup to
        clicking it): offer the import box. The deck is decoded from the link
        itself, so this works even when the web page is down. Asked once per
        link; links you made yourself, and decks you already have (same cards,
        same name), are skipped. True when `text` was a link."""
        try:
            import deck_share
            if not deck_share.looks_like_link(text):
                return False
            if not deck_share.is_own_link(text) and not deck_share.was_offered(text):
                cards, name = deck_share.parse(text)  # a damaged link opens nothing
                from decklists import already_have, stored_copy
                if stored_copy(cards, name) or already_have(cards):
                    log("Shared deck link on the clipboard: already in your decklists, not offered.")
                    return True
                deck_share.remember_seen(text)
                import ui_restart
                flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                subprocess.Popen([ui_restart.gui_python(), os.path.join(BASE_DIR, "deck_link.py"), text.strip()],
                                 cwd=BASE_DIR, creationflags=flags, close_fds=True)
                log("Shared deck link on the clipboard: opened the import box.")
            return True
        except Exception as exc:
            log(f"Deck link handling failed: {exc}")
            return True

    def handle_clipboard(self, text):
        if self.handle_link(text):
            return
        # Your own deck exported from PTCGL (Export → Copy to clipboard):
        # remembered for the In Person tab's "Print your decklist".
        try:
            from decklists import is_ptcgl_decklist, save_decklist
            if is_ptcgl_decklist(text):
                if self.overlay_proc is not None and self.overlay_proc.poll() is None:
                    return  # the HUD asks whether to import it
                deck = read_text(LAST_DECK_FILE) or None
                entry = save_decklist(text, deck)
                log(f"Decklist {'saved' if entry.get('new') else 'updated'}: {entry['deck']} ({entry['cards']} cards).")
                return
        except Exception as exc:
            log(f"Decklist capture failed: {exc}")
        if not is_battle_log(text):
            if len(text) >= 120 and looks_like_partial_log(text):
                stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                write_text(os.path.join(LOG_DIR, f"unmatched_{stamp}.txt"), text[:200_000])
                log("Clipboard looked like a partial battle log; saved for debugging.")
            return

        # Any battle log on the clipboard means the export happened.
        signal_blocker_dismiss()
        if self.automation is not None:
            self.automation.notify_log_captured()

        digest = normalized_hash(text)
        now = time.time()
        if digest in self.recent_hashes:
            log("Same battle log copied again - ignored.")
            return
        self.recent_hashes = {h: t for h, t in self.recent_hashes.items() if now - t < 6 * 3600}
        self.recent_hashes[digest] = now
        try:
            from BattleDatabase import BattleDatabase
            if BattleDatabase().has_log_hash(digest):
                log("Battle log already stored in the database - ignored.")
                return
        except Exception as exc:
            log(f"DB dedupe check failed: {exc}")

        path = self.save_log(text)
        log(f"Battle log saved: {os.path.basename(path)}")
        play_sound_async()
        self.jobs.put(path)

    @staticmethod
    def save_log(text):
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        path = os.path.join(LOG_DIR, f"battle_log_{stamp}.txt")
        n = 1
        while os.path.exists(path):
            n += 1
            path = os.path.join(LOG_DIR, f"battle_log_{stamp}_{n}.txt")
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text.replace("\r\n", "\n").strip() + "\n")
        return path

    # ── worker: parse + post-battle OCR ──
    def _worker(self):
        while True:
            path = self.jobs.get()
            try:
                battle_id = self.run_parser(path)
                detect_menu_stats(MENU_OCR_TIMEOUT_S, "after battle", update_battle_id=battle_id)
            except Exception as exc:
                log(f"Worker error: {exc}")

    @staticmethod
    def run_parser(path):
        cmd = [sys.executable, PARSER_SCRIPT, os.path.abspath(path)]
        try:
            # Output is captured, so the parser must not prompt in the console:
            # the overlay's deck card asks for the opponent's deck instead.
            env = dict(os.environ, PTCGL_NO_PROMPT="1")
            result = subprocess.run(cmd, cwd=BASE_DIR, capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=PARSER_TIMEOUT_S, creationflags=_no_window_flags(),
                                    env=env)
        except subprocess.TimeoutExpired:
            log(f"Parser timed out after {PARSER_TIMEOUT_S}s.")
            return None
        except Exception as exc:
            log(f"Parser failed to start: {exc}")
            return None
        output = (result.stdout or "") + (result.stderr or "")
        for line in output.splitlines():
            if line.strip():
                log(f"[Parser] {line.rstrip()}")
        match = re.search(r"BATTLE_ID=(\d+)", output)
        return int(match.group(1)) if match else None

    # ── main loop ──
    def run(self):
        from game_window import is_game_process_running
        game_running = False
        last_proc_check = 0.0
        last_seq = None
        log("Waiting for Pokemon TCG Live...")
        set_low_priority(True)
        while True:
            now = time.time()
            interval = RUNNING_PROC_CHECK_S if game_running else IDLE_POLL_S
            if now - last_proc_check >= interval:
                last_proc_check = now
                running = is_game_process_running()
                if running and not game_running:
                    log("Pokemon TCG Live detected.")
                    # New game session: the overlay offers today's W-L reset.
                    write_text(os.path.join(LOG_DIR, ".game_session"), f"{time.time():.3f}")
                    ensure_username()  # no-op once saved; first run asks now, not at sign-in
                    set_low_priority(False)
                    self.overlay_starts = 0  # a new game session gets a fresh try
                    self._overlay_gave_up = False
                    self._overlay_closed_by_user = False
                    self.ensure_overlay()
                    self.ensure_automation()
                    last_seq = clipboard_sequence()
                    threading.Thread(target=detect_menu_stats, args=(60, "startup"), daemon=True).start()
                elif not running and game_running:
                    log("Pokemon TCG Live closed. Idling.")
                    set_low_priority(True)
                game_running = running
                if game_running:
                    self.ensure_overlay()
                    self.ensure_automation()
            if game_running and now - getattr(self, "_debug_checked", 0) >= 2:
                self._debug_checked = now  # turning debug mode on shows the boxes within ~3 s
                self.ensure_debug_overlay()

            if not game_running:
                time.sleep(IDLE_POLL_S)
                continue
            if self.overlay_proc is not None and self.overlay_proc.poll() is not None:
                import ui_restart
                if ui_restart.pending():
                    self.ensure_overlay()  # restart asked for: don't wait for the next process check

            seq = clipboard_sequence()
            if seq is None or seq != last_seq:
                text = read_clipboard()
                if text is None and seq is not None:
                    # Another program has the clipboard open (a clipboard
                    # manager, a browser...): read this change again next
                    # time, or a battle log copied right now is lost.
                    tries = getattr(self, "_clip_tries", 0) + 1
                    self._clip_tries = tries
                    if tries == 2:
                        holder = clipboard_holder()
                        log("Couldn't read the clipboard" + (f" ({holder} has it open)" if holder else "")
                            + " - trying again.")
                    if tries < CLIPBOARD_READ_TRIES:
                        time.sleep(CLIPBOARD_POLL_S)
                        continue
                    log("Gave up reading a clipboard change.")
                self._clip_tries = 0
                last_seq = seq
                text = text or ""
                if seq is None:
                    # Non-Windows fallback: only act on content changes.
                    if text == getattr(self, "_last_text", None):
                        time.sleep(CLIPBOARD_POLL_S)
                        continue
                    self._last_text = text
                if text:
                    try:
                        self.handle_clipboard(text)
                    except Exception as exc:
                        log(f"Clipboard handling error: {exc}")
            time.sleep(CLIPBOARD_POLL_S)


# ───────────────────────────── entry point ─────────────────────────────
def ensure_username():
    from app_settings import load_username, save_username
    username = load_username()
    if username:
        return username
    if has_console():
        while not username:
            username = input("First time setup\nEnter your TCG Live username: ").strip()
    else:
        from qt_dialogs import ask_string
        username = ask_string("TCG Live Monitor", "Enter your TCG Live username:") or ""
    if username:
        save_username(username)
    return username


def ocr_test():
    """--ocr-test: one-shot OCR diagnostic (used by the dashboard's button)."""
    from RankDetector import RankDetector
    detector = RankDetector()
    print("Game window:", detector.find_game_window())
    print("On main menu:", detector.is_on_main_menu(validation_method="auto", debug=True))
    print("Deck:", detector.read_deck_name(debug=True))
    print("Rank:", detector.extract_rank(debug=True))
    print("Debug images saved next to the app (debug_*.png).")
    if has_console():
        input("Press Enter to close...")


def main():
    parser = argparse.ArgumentParser(description="Pokemon TCG Live Monitor")
    parser.add_argument("--headless", action="store_true", help="No console UI (used by auto-start)")
    parser.add_argument("--no-overlay", action="store_true", help="Do not start the overlay")
    parser.add_argument("--ocr-test", action="store_true", help="Run a one-shot OCR diagnostic and exit")
    parser.add_argument("--watchdog", action="store_true",
                        help="Started by the watchdog task: exit quietly if already running or closed on purpose")
    args = parser.parse_args()

    if args.watchdog:
        import startup_utils
        if startup_utils.stopped_on_purpose(BASE_DIR):
            return 0
        if not startup_utils.auto_start_on():
            startup_utils.remove_watchdog()   # auto-start was turned off (in the app or Task Manager)
            return 0

    setup_output()
    if args.watchdog:
        try:
            with open(ALIVE_FILE, encoding="utf-8") as fh:
                alive = fh.read()
        except OSError:
            alive = ""
        if closed_from_task_manager(alive):
            import startup_utils
            startup_utils.mark_stopped(BASE_DIR)
            info = parse_alive(alive)
            write_text(ALIVE_FILE, f"closed {info[1]} {info[2]:.0f}")
            log(f"Ended from Task Manager around "
                f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(info[2]))} - left closed "
                f"until you open it or sign in again.")
            return 0
    if args.ocr_test:
        ocr_test()
        return 0

    if not acquire_single_instance():
        if not args.watchdog:   # the watchdog checks every few minutes: no log line each time
            log("Another monitor instance is already running - exiting.")
        return 0
    write_text(PID_FILE, os.getpid())
    start_death_watch()
    if args.watchdog:
        log("Watchdog: the monitor wasn't running - started it again.")

    def keep_watchdog():
        try:
            import startup_utils
            startup_utils.clear_stopped(BASE_DIR)
            result = startup_utils.ensure_watchdog(BASE_DIR)
            if result in ("added", "removed"):
                log(f"Watchdog task {result}.")
        except Exception as exc:
            log(f"Watchdog setup failed: {exc}")
    threading.Thread(target=keep_watchdog, daemon=True, name="watchdog-setup").start()
    try:
        import deck_link
        if deck_link.register():
            log("Registered ptcglmonitor:// deck links.")
    except Exception as exc:
        log(f"Deck link registration failed: {exc}")

    try:
        from game_window import ensure_dpi_aware
        ensure_dpi_aware()
    except Exception:
        pass

    if has_console() and not args.headless:
        try:
            print("\033]0;PTCGL Monitor Console\007", end="")
            import pyfiglet
            print(pyfiglet.figlet_format("TCG Live Monitor"))
        except Exception:
            pass
    log(f"Monitor v{VERSION} starting (pid {os.getpid()}, {'console' if has_console() else 'headless'}).")
    if has_console() and not args.headless:
        ensure_username()
    # Headless (auto-start at sign-in): never block on a dialog before the game
    # is even open - the username is asked when Pokemon TCG Live is detected.

    try:
        Monitor(args).run()
    except KeyboardInterrupt:
        log("Stopped by user.")
    except Exception as exc:
        import traceback
        log(f"FATAL: {exc}\n{traceback.format_exc()}")
        raise
    finally:
        release_single_instance()
    return 0


if __name__ == "__main__":
    sys.exit(main())
