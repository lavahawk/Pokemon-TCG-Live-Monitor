"""Starts the Bug reports workflow (bug-reports.yml) now, so a Report a bug
message in Discord becomes an issue (and a fix run) within minutes.

GitHub runs that workflow's "every 5 minutes" schedule only every 6-8 hours
(Dec 2026), so the developer's PC starts it instead: a scheduled task runs
this with pythonw every 5 minutes while they're logged in. The schedule in
the workflow stays as the fallback for when the PC is off.

Needs the GitHub CLI (gh), signed in. Standard library only, no window.

  pythonw kick_bug_reports.pyw            start a run unless one is queued or running
  Installed on the dev PC as the task "PTCGL Monitor bug reports" (every 5 min),
  running a copy in %USERPROFILE%\.ptcgl_monitor_dev (the task couldn't read it
  from a folder made under AppData\Local). Re-copy it there after changing it:
  schtasks /create /tn "PTCGL Monitor bug reports" /sc minute /mo 5 /f
           /tr "\"<pythonw.exe>\" \"<this file>\""
"""
import os
import shutil
import subprocess
import time

REPO = "lavahawk/Pokemon-TCG-Live-Monitor"
WORKFLOW = "bug-reports.yml"
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "kick_bug_reports.log")


def gh(*args):
    exe = shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"
    return subprocess.run([exe, *args], capture_output=True, text=True, timeout=60,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def log(text):
    try:
        if os.path.exists(LOG) and os.path.getsize(LOG) > 200_000:
            os.replace(LOG, LOG + ".old")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {text}\n")
    except OSError:
        pass


def main():
    # Only a run from the last 15 minutes counts as busy: on 7 Dec 2026 a run
    # sat "queued" for good (GitHub never started it, and it can't be
    # cancelled), and counting it kept this from starting any run for a day.
    busy = gh("run", "list", "-R", REPO, "-w", WORKFLOW, "-L", "5", "--json", "status,createdAt", "--jq",
              '[.[] | select(.status != "completed" and '
              '(.createdAt | fromdateiso8601) > (now - 900))] | length')
    if busy.returncode:
        log(f"gh run list failed: {busy.stderr.strip()[:200]}")
        return
    if busy.stdout.strip() not in ("", "0"):
        return   # one is queued or running: it'll pick the new reports up
    run = gh("workflow", "run", WORKFLOW, "-R", REPO)
    if run.returncode:
        log(f"gh workflow run failed: {run.stderr.strip()[:200]}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        log(f"error: {exc}")
