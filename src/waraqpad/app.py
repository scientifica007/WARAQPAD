"""Application lifetime, window coordination, persistence and local alarms."""
from datetime import datetime
from pathlib import Path
import signal
import sqlite3
import sys
import time

from gi.repository import Adw, Gdk, Gio, GLib, Gtk

from . import APP_ID, diagnostics
from .i18n import _, configure, ROOT
from .store import Store, next_reminder

ERRORS = (OSError, ValueError, KeyError, sqlite3.Error, OverflowError)


class WaraqPad(Adw.Application):
    def __init__(self, paths):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
                         register_session=True)
        self.connect("query-end", lambda *_: self.flush())
        self.paths = paths
        self.session = diagnostics.Session()
        self._announced = set()
        self._counted = set()
        self.settings = paths.read()
        self.language = configure(self.settings.get("language", "system"))
        self.store = None
        self.editors = {}
        self.manager = None
        self.error_types = []
        self.started = False
        self.alarm_source = 0
        self.alarm_hold = False
        self.backup_source = 0
        self.alerted = None
        self.due = []
        self.signals = []
        self.error_dialog = None

    def action(self, name, callback, shortcuts=(), parameter=None):
        kind = GLib.VariantType.new(parameter) if parameter else None
        action = Gio.SimpleAction.new(name, kind)
        if kind:
            action.connect("activate", lambda a, p: callback(p.unpack()))
        else:
            action.connect("activate", lambda *_: callback())
        self.add_action(action)
        if shortcuts:
            self.set_accels_for_action("app." + name, shortcuts)

    def do_startup(self):
        Adw.Application.do_startup(self)
        GLib.set_application_name("WARAQPAD")
        Gtk.Window.set_default_icon_name(APP_ID)
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL if self.language == "ar"
                                         else Gtk.TextDirection.LTR)
        self.apply_theme()
        for filename in ("manager.css", "editor.css"):
            provider = Gtk.CssProvider()
            provider.load_from_path(str(Path(__file__).with_name(filename)))
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                       Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        try:
            self.paths.lock()
            self.store = Store(self.paths.db)
            if self.store.migration_backup:
                self.session.event("backup_completed")
        except ERRORS as error:
            self.error_types.append(type(error).__name__)
            self.session.event("error")
            return
        self.action("new", self.new_note, ["<Control>n"])
        self.action("manager", self.show_manager, ["<Control>m"])
        self.action("quit", self.quit_safely, ["<Control>q"])
        self.action("preferences", self.preferences, ["<Control>comma"])
        self.action("open-alarm", self.open_alarm, parameter="x")
        self.action("snooze", self.snooze, parameter="x")
        for sig in (signal.SIGTERM, signal.SIGINT):
            self.signals.append(GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self._stop))

    def apply_theme(self):
        scheme = {"light": Adw.ColorScheme.FORCE_LIGHT, "dark": Adw.ColorScheme.FORCE_DARK}
        Adw.StyleManager.get_default().set_color_scheme(
            scheme.get(self.settings.get("theme"), Adw.ColorScheme.DEFAULT))

    def do_command_line(self, command):
        if self.store is None:
            message = _("Cannot open your notes. Close other sessions and check the data folder.")
            print(message, file=sys.stderr)
            if not self.get_windows():
                window = Adw.ApplicationWindow(application=self, title="WARAQPAD",
                                               default_width=400, default_height=280)
                layout = Adw.ToolbarView()
                layout.add_top_bar(Adw.HeaderBar())
                layout.set_content(Adw.StatusPage(title=message, icon_name="dialog-error-symbolic"))
                window.set_content(layout)
                window.present()
            return 1
        arguments = command.get_arguments()[1:]
        first = not self.started
        if first:
            self.started = True
            try:
                for key in self.store.visible_ids():
                    self.present_note(key)
            except ERRORS as error:
                self.report(error, _("Unable to read the notes database."))
                return 1
        if "--new" in arguments:
            self.new_note()
        elif "--background" not in arguments and (
                "--manager" in arguments or not first or not self.editors):
            self.show_manager()
        if first:
            try:
                self.schedule(startup=True)
                self.session.ready(self)
                self.configure_backup()
            except ERRORS as error:
                self.report(error, _("Unable to read the notes database."))
                return 1
        return 0

    def do_activate(self):
        if self.store:
            self.show_manager()

    def show_manager(self):
        if self.manager is None:
            from .manager import Manager
            self.manager = Manager(self)
            self.session.event("manager_opened")
            self.manager.connect("close-request", self._close_manager)
        self.manager.present()
        return self.manager

    def _close_manager(self, window):
        self.session.event("manager_closed")
        window.dispose_sources()
        GLib.idle_add(window.detach)
        self.manager = None
        return False

    def preferences(self):
        from .dialogs import preferences
        preferences(self, self.get_active_window() or self.show_manager())

    def changed(self):
        if self.manager:
            self.manager.queue_refresh()

    def report(self, error, message=None, parent=None):
        self.session.event("error")
        self.error_types = (self.error_types + [type(error).__name__])[-12:]
        if self.error_dialog and self.error_dialog.get_root():
            return
        if message is None:
            message = _("Unable to save. Keep this window open and check free space and permissions.")
        parent = parent or self.get_active_window() or self.show_manager()
        dialog = Adw.AlertDialog(heading=_("WARAQPAD needs your attention"), body=message)
        dialog.add_response("ok", _("Close"))
        self.error_dialog = dialog
        dialog.connect("closed", lambda *_: setattr(self, "error_dialog", None))
        dialog.present(parent)

    def save(self, note_id, **fields):
        start = time.monotonic()
        try:
            self.store.update(note_id, **fields)
        except ERRORS as error:
            self.session.event("save_failed", (time.monotonic() - start) * 1000)
            self.report(error)
            return False
        self.session.event("save_succeeded", (time.monotonic() - start) * 1000)
        if fields.get("reminder"):
            self.session.event("reminder_scheduled")
        if fields.keys() - {"layout", "split", "task_sort", "hide_done", "width", "height"}:
            self.changed()
        if {"reminder", "repeat", "state"}.intersection(fields):
            self.schedule()
        return True

    def flush(self, key=None):
        targets = [self.editors[key]] if key in self.editors else (
            list(self.editors.values()) if key is None else [])
        return all([window.flush() for window in targets])

    def set_metadata(self, key, **fields):
        if self.flush(key) and self.save(key, **fields):
            if key in self.editors:
                self.editors[key].sync(self.store.get(key))
            return True
        return False

    def present_note(self, key):
        if key not in self.editors:
            from .editor import NoteWindow
            note = self.store.get(key)
            if not note or note.state in ("archived", "trash"):
                return
            if note.state == "hidden":
                if not self.save(key, state="visible"):
                    return
                note.state = "visible"
            self.editors[key] = NoteWindow(self, note)
            self.session.event("note_opened")
        self.editors[key].present()

    def new_note(self):
        try:
            key = self.store.create().id
        except ERRORS as error:
            self.report(error)
            return
        self.session.event("note_created")
        self.present_note(key)
        self.changed()

    def duplicate(self, key):
        if not self.flush(key):
            return
        try:
            copy = self.store.duplicate(key)
        except ERRORS as error:
            self.report(error)
            return
        self.session.event("note_created")
        self.present_note(copy.id)
        self.changed()

    def transition(self, key, state):
        if not self.flush(key) or not self.save(key, state=state):
            return
        if state == "visible":
            self.present_note(key)
        elif key in self.editors:
            self.editors.pop(key).destroy()
            self.session.event("note_closed")
            if state == "hidden":
                self.session.event("note_hidden")

    def edit_reminder(self, key):
        from .dialogs import reminder_dialog
        parent = self.get_active_window() or self.show_manager()
        reminder_dialog(self, parent, self.store.get(key))

    def schedule(self, startup=False):
        """Keep one source only while reminders exist, including after suspend."""
        if self.alarm_source:
            GLib.source_remove(self.alarm_source)
            self.alarm_source = 0
        alarms = self.store.alarms()
        now = int(time.time())
        previous = self.due
        self.due = [key for key, stamp, repeat in alarms if stamp <= now]
        if bool(alarms) != self.alarm_hold:
            self.alarm_hold = bool(alarms)
            if self.alarm_hold:
                self.hold()
            else:
                self.release()
        # Count every occurrence once, but show one notification at a time.
        # Advancing or snoozing the front item must expose the next hidden one.
        occurrences = {(key, stamp) for key, stamp, _ in alarms}
        self._announced.intersection_update(occurrences)
        self._counted.intersection_update(occurrences)
        due = [(key, stamp) for key, stamp, _ in alarms if stamp <= now]
        new = [pair for pair in due if pair not in self._counted]
        if new:
            self.session.event("reminder_triggered", count=len(new))
            missed = sum(stamp < now and (startup or now - stamp > 30) for key, stamp in new)
            if missed:
                self.session.event("reminder_missed", count=missed)
            self._counted.update(new)
        if self.alerted is not None and self.alerted not in due:
            self.withdraw_notification("alarm")
            self.alerted = None
        if self.alerted is None:
            # Retain occurrence identity through a backward wall-clock jump.
            pending = next((pair for pair in due if pair not in self._announced), None)
            if pending:
                self.alerted = pending
                self.notify_alarm(pending[0])
                self._announced.add(pending)
        future = [stamp for _, stamp, _ in alarms if stamp > now]
        if future:
            delay = min(30, min(future) - now)
            self.alarm_source = GLib.timeout_add_seconds(delay, self._tick)
        if self.due != previous:
            self.changed()

    def _tick(self):
        self.alarm_source = 0
        self.schedule()
        return GLib.SOURCE_REMOVE

    def notify_alarm(self, key):
        notification = Gio.Notification.new(_("WARAQPAD reminder"))
        notification.set_body(_("A note is due. Open WARAQPAD to review it."))
        notification.set_default_action_and_target("app.open-alarm", GLib.Variant("x", key))
        notification.add_button_with_target(_("Snooze 10 min"), "app.snooze", GLib.Variant("x", key))
        self.send_notification("alarm", notification)
        self.session.event("notification_requested")

    def open_alarm(self, key):
        if key in self.due:
            self.present_note(key)
            self.acknowledge(key)

    def acknowledge(self, key):
        if key in self.due:
            note = self.store.get(key)
            anchor = note.anchor or note.reminder
            upcoming = next_reminder(anchor, note.repeat, int(time.time()))
            self.set_metadata(key, reminder=upcoming, anchor=anchor if upcoming else 0)

    def snooze(self, key):
        if key in self.due:
            note = self.store.get(key)
            self.set_metadata(key, reminder=int(time.time()) + 600, anchor=note.anchor or note.reminder)

    def configure_backup(self):
        if self.backup_source:
            GLib.source_remove(self.backup_source)
            self.backup_source = 0
        if self.settings.get("backup", "off") != "off":
            self.backup_source = GLib.idle_add(self._backup_tick)

    def _backup_tick(self):
        from .backups import automatic
        self.backup_source = 0
        try:
            if self.flush() and automatic(self.store, self.paths.backups, self.settings):
                self.session.event("backup_completed")
        except ERRORS as error:
            self.session.event("backup_failed")
            self.report(error, _("Automatic backup failed. Check free space and permissions."))
        # This timer never holds the app open. A missed period is caught at startup.
        self.backup_source = GLib.timeout_add_seconds(3600, self._backup_tick)
        return GLib.SOURCE_REMOVE

    def backup(self):
        name = datetime.now().strftime("waraqpad-%Y%m%d-%H%M%S-%f.sqlite3")
        try:
            if self.paths.backups.is_symlink():
                raise ValueError("Invalid backup directory")
            self.paths.backups.mkdir(mode=0o700, exist_ok=True, parents=True)
            self.store.backup(self.paths.backups / name)
        except ERRORS:
            self.session.event("backup_failed")
            raise
        self.session.event("backup_completed")
        return name

    def _stop(self):
        self.quit_safely()
        return GLib.SOURCE_CONTINUE

    def quit_safely(self):
        if self.flush():
            self.quit()

    def do_shutdown(self):
        self.session.stop()
        if self.backup_source:
            GLib.source_remove(self.backup_source)
        if self.manager:
            self.manager.dispose_sources()
        if self.alarm_source:
            GLib.source_remove(self.alarm_source)
        for source in self.signals:
            GLib.source_remove(source)
        if self.store:
            for window in list(self.editors.values()):
                window.flush()
                window.destroy()
            self.editors.clear()
            self.store.close()
        self.paths.unlock()
        Adw.Application.do_shutdown(self)
