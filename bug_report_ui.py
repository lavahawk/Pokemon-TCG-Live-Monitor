"""The Report a bug panel (tester mode): an optional note, then bug_report
builds the zip and posts it to the developer while the panel says how it went.
Opened from the HUD's flag (tester mode) or Settings -> Advanced -> Tools."""
import os
import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

STYLE = (
    "QLabel { color: rgba(236,242,252,0.90); background: transparent; }"
    "QLabel#hint { color: #8A97AA; font-size: 11px; }"
    "QPlainTextEdit { background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.14);"
    " border-radius: 6px; color: white; padding: 6px 8px; font-size: 13px; }"
    "QPlainTextEdit:focus { border-color: rgba(74,159,216,0.75); }"
    "QPushButton#primary { background: rgba(74,159,216,0.85); border: none; border-radius: 6px;"
    " color: white; font-weight: 700; padding: 7px 18px; }"
    "QPushButton#primary:disabled { background: rgba(255,255,255,0.08); color: rgba(255,255,255,0.35); }"
    "QPushButton#secondary { background: transparent; border: 1px solid rgba(255,255,255,0.16);"
    " border-radius: 6px; color: #D6DAE0; padding: 7px 16px; }"
    "QPushButton#secondary:hover { border-color: rgba(255,255,255,0.32); color: #FFFFFF; }")


class _Done(QObject):
    finished = Signal(bool, str, str)   # sent, message, zip path


def take_picture():
    """The game as it is right now - call before anything opens over it."""
    try:
        import bug_report
        return bug_report.game_picture()
    except Exception:
        return None


def press():
    """The button was just pressed: the game picture, the time and the PC's
    state from this moment (bug_report.mark_press). Call before the panel opens."""
    picture = take_picture()
    try:
        import bug_report
        return bug_report.mark_press(picture)
    except Exception:
        return {"picture": picture}


def open_report_panel(owner, picture=None, moment=None):
    """owner: the dashboard (StatsWindow), for the panel's look. moment: from
    press(), so the report is timed by the press, not by Send."""
    moment = moment or {}
    if picture is None:
        picture = moment.get("picture")
    from StatsUI import GlassPanel
    panel = GlassPanel(owner, "Report a bug", size=(460, 360), pill_text="Bug report")
    panel.add_style(STYLE)
    col = QVBoxLayout(panel.content)
    col.setContentsMargins(18, 12, 18, 14)
    col.setSpacing(8)
    pressed = moment.get("pressed_at")
    intro = QLabel("What happened, and what did you expect? A few words is plenty."
                   + (f" The report is stamped {pressed:%H:%M:%S}, when you pressed the button." if pressed else ""))
    intro.setWordWrap(True)
    col.addWidget(intro)
    note = QPlainTextEdit()
    note.setPlaceholderText("e.g. the battle ended and it kept clicking but never saved the log")
    col.addWidget(note, 1)
    what = QLabel("Sends the app's logs, your last battle logs, the settings (no keys or passwords) and "
                  + ("a picture of the game from when you pressed the button" if picture else "no game picture (the game wasn't open)")
                  + " to the developer. The logs include your and your opponents' in-game names.")
    what.setObjectName("hint")
    what.setWordWrap(True)
    col.addWidget(what)
    status = QLabel("")
    status.setWordWrap(True)
    status.setTextFormat(Qt.TextFormat.RichText)
    col.addWidget(status)
    row = QHBoxLayout()
    row.addStretch()
    folder = QPushButton("Open folder")
    folder.setObjectName("secondary")
    folder.hide()
    cancel = QPushButton("Cancel")
    cancel.setObjectName("secondary")
    send = QPushButton("Send report")
    send.setObjectName("primary")
    for b in (folder, cancel, send):
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        row.addWidget(b)
    col.addLayout(row)

    done = _Done(panel)
    state = {"path": None}

    def finished(sent, message, path):
        state["path"] = path
        send.setEnabled(not sent)
        send.setText("Send again" if not sent else "Sent")
        cancel.setText("Close")
        if sent:
            status.setText("<span style='color:#7FD49A;font-weight:700'>Sent. Thanks!</span> "
                           "<span style='color:#8A97AA'>The developer has it with your note.</span>")
        else:
            status.setText("<span style='color:#EF9A9A;font-weight:700'>Couldn't send it</span> "
                           f"<span style='color:#8A97AA'>({message}). It's saved as {os.path.basename(path)}: "
                           "send that file to the developer.</span>")
            folder.show()
    done.finished.connect(finished)

    def go():
        send.setEnabled(False)
        send.setText("Sending…")
        status.setText("<span style='color:#8A97AA'>Collecting the logs…</span>")
        text = note.toPlainText().strip()[:1500]

        def work():
            try:
                import bug_report
                sent, message, path = bug_report.report(text, picture, moment)
            except Exception as exc:
                sent, message, path = False, str(exc), ""
            done.finished.emit(bool(sent), str(message), str(path or ""))
        threading.Thread(target=work, daemon=True, name="bug-report").start()

    send.clicked.connect(go)
    cancel.clicked.connect(panel.close)
    folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(
        os.path.dirname(state["path"]) if state["path"] else "")))
    panel.open_panel()
    note.setFocus()
    return panel
