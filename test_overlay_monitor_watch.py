"""The HUD closes when the monitor it started under is gone, even after a new
monitor has written its own pid to .monitor_pid (run: python test_overlay_monitor_watch.py)."""
import os
import sys
import tempfile
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import OverlayUI as O


def test_old_hud_closes_when_a_new_monitor_takes_over():
    tmp = tempfile.mkdtemp()
    pid_file = os.path.join(tmp, ".monitor_pid")
    real_base, real_quit = O.BASE_DIR, O.QApplication.quit
    alive = {100}
    quits = []
    hud = types.SimpleNamespace()
    hud.check_monitor_running = lambda: O.MinimalOverlay.check_monitor_running(hud)
    hud.parent_monitor_running = True
    hud._is_monitor_pid = lambda pid: pid in alive
    O.BASE_DIR = tmp
    O.QApplication.quit = staticmethod(lambda: quits.append(1))
    try:
        open(pid_file, "w").write("100")
        hud.check_monitor_running()
        assert not quits                     # our monitor is running
        alive.discard(100)
        alive.add(200)                       # restarted: new monitor, new pid
        open(pid_file, "w").write("200")
        hud.check_monitor_running()
        assert quits, "the old HUD stayed open beside the new one"
    finally:
        O.BASE_DIR, O.QApplication.quit = real_base, real_quit


if __name__ == "__main__":
    try:
        test_old_hud_closes_when_a_new_monitor_takes_over()
        print("PASS test_old_hud_closes_when_a_new_monitor_takes_over")
    except AssertionError as exc:
        print(f"FAIL test_old_hud_closes_when_a_new_monitor_takes_over: {exc}")
        sys.exit(1)
