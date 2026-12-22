"""Exercise alarms, backups, recording and failed-save diagnostics on private Wayland."""
import json
import os
from pathlib import Path
import sys
import time
import traceback
from unittest.mock import patch

root = Path(os.environ["WARAQ_TEST_PROFILE"])
assert root == Path.home() and root in Path(os.environ["XDG_DATA_HOME"]).parents
os.environ.setdefault("GSK_RENDERER", "cairo")

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk
from waraqpad.app import WaraqPad
from waraqpad.paths import Paths
from waraqpad.store import Store
from waraqpad import diagnostics, dialogs

assert "wayland" in type(Gdk.Display.get_default()).__name__.lower()
paths = Paths()
paths.save({"language": "en", "theme": "light"})
db = Store(paths.db)
secret = "SYNTHETIC-NEVER-EXPORT"
now = int(time.time())
a = db.create(state="hidden", title=secret, reminder=now-100)
b = db.create(state="hidden", body=secret, reminder=now-60, repeat="daily")
c = db.create(state="hidden", reminder=now+600)
db.close()
app = WaraqPad(paths)
requested = []
failed = []
original = app.notify_alarm


def notify(key):
    requested.append(key)
    original(key)


app.notify_alarm = notify


def descendants(widget):
    child = widget.get_first_child()
    while child:
        yield child
        yield from descendants(child)
        child = child.get_next_sibling()


def click(parent, label):
    button = next(w for w in descendants(parent)
                  if isinstance(w, Gtk.Button) and w.get_label() == label)
    assert button.get_sensitive()
    button.emit("clicked")


class SaveTarget:
    """File selection is the only UI boundary replaced during the failure test."""
    def __init__(self, title, modal):
        pass

    def set_initial_name(self, name):
        self.path = root / name

    def save(self, parent, cancellable, callback):
        callback(self, None)

    def save_finish(self, result):
        return Gio.File.new_for_path(str(self.path))


def checks():
    yield 310
    assert app.alarm_hold and app.due == [a.id, b.id] and not app.get_windows()
    assert requested == [a.id]
    assert not app.session.recording and not app.backup_source
    app.schedule()
    app.snooze(a.id)
    assert requested == [a.id, b.id] and app.due == [b.id]
    app.acknowledge(b.id)
    assert not app.due and app.store.get(b.id).reminder > now
    diag = diagnostics.report(app)
    assert diag["renderer_actual"] is None and diag["background"]
    assert diag["counters"]["notification_requested"] == 2
    assert diag["counters"]["reminder_missed"] == 2
    # Only the app's wall clock is simulated. No system time or power changes.
    app.set_metadata(a.id, reminder=0, anchor=0)
    with patch("waraqpad.app.time.time", return_value=now+3700):
        app.schedule()
        app.schedule()
        assert requested == [a.id, b.id, c.id] and app.due == [c.id]
    with patch("waraqpad.app.time.time", return_value=now-240):
        app.schedule()
        assert not app.due
    with patch("waraqpad.app.time.time", return_value=now+3800):
        app.schedule()
        assert app.due == [c.id] and requested == [a.id, b.id, c.id]
        app.acknowledge(c.id)
    assert app.store.get(c.id).reminder == 0
    print("PASS no-window reminders, queue, snooze, simulated clock and resume", flush=True)
    m = app.show_manager()
    yield 490
    m.activate_action("win.session", None)
    yield 280
    recorder = m.get_visible_dialog()
    click(recorder, "Start recording")
    assert app.session.recording and m.title_label.get_subtitle()
    recorder.force_close()
    yield 310
    app.preferences()
    yield 330
    dialog = m.get_visible_dialog()
    options = [w for w in descendants(dialog) if isinstance(w, Adw.ComboRow)]
    frequency = next(w for w in options if w.get_title() == "Automatic backup")
    retention = next(w for w in descendants(dialog) if isinstance(w, Adw.SpinRow))
    frequency.set_selected(1)
    retention.set_value(4)
    yield 450
    assert paths.read()["backup"] == "daily" and paths.read()["retention"] == 4
    assert len(list(paths.backups.glob("waraqpad-auto-*.sqlite3"))) == 1
    frequency.set_selected(0)
    assert not app.backup_source
    dialog.force_close()
    yield 310
    app.present_note(a.id)
    w = app.editors[a.id]
    w.set_layout("tasks")
    w.add_task()
    yield 280
    assert w.get_focus() and app.session.recording
    w.buffer.set_text(secret)
    with patch.object(app.store, "update", side_effect=OSError(secret)):
        assert not w.flush()
        with patch.object(Gtk, "FileDialog", SaveTarget):
            dialogs.choose(m, "diagnostics")
            dialogs.choose(m, "session")
    for kind in ("diagnostics", "session"):
        saved = next(root.glob(f"waraqpad-{kind}-*.json"))
        payload = saved.read_text()
        assert secret not in payload and str(root) not in payload
        report = json.loads(payload)
        if kind == "diagnostics":
            assert report["counters"]["save_failed"] and "OSError" in report["errors"]
            assert report["renderer_actual"] == "cairo"
        else:
            events = [event["event"] for event in report["events"]]
            assert {"save_failed", "error", "layout_changed", "backup_completed", "task_created"} <= set(events)
    if app.error_dialog:
        app.error_dialog.force_close()
    assert w.flush() and app.store.get(a.id).body == secret
    w.close()
    yield 380
    m.activate_action("win.session", None)
    yield 260
    recorder = m.get_visible_dialog()
    click(recorder, "Stop recording")
    assert not app.session.recording and not m.title_label.get_subtitle()
    click(recorder, "Clear session")
    assert not app.session.export()["events"]
    recorder.force_close()
    print("PASS preferences, automatic backup, recorder controls, diagnostic exports on write failure", flush=True)


def fail(*exc):
    traceback.print_exception(*exc)
    failed.append(True)
    app.quit()


def tick():
    try:
        GLib.timeout_add(next(steps), tick)
    except StopIteration:
        app.quit_safely()
    except Exception:
        fail(*sys.exc_info())
    return False


steps = checks()
sys.excepthook = fail
GLib.timeout_add(100, tick)
status = app.run(["waraqpad", "--background"])
sys.exit(1 if failed else status)
