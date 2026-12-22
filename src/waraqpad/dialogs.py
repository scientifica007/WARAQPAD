"""Native preferences, calendar, reminder review and local file dialogs."""
from datetime import datetime
import json
from pathlib import Path
import time

from gi.repository import Adw, Gio, GLib, Gtk

from . import APP_ID, VERSION
from .app import ERRORS
from .backups import INTERVALS
from .i18n import _
from .paths import LANGUAGES, THEMES, write_private


def confirm(parent, heading, body, accept, callback, destructive=False):
    dialog = Adw.AlertDialog(heading=heading, body=body)
    dialog.add_response("cancel", _("Cancel"))
    dialog.add_response("ok", accept)
    dialog.set_close_response("cancel")
    dialog.set_default_response("cancel")
    dialog.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE if destructive
                                   else Adw.ResponseAppearance.SUGGESTED)
    dialog.connect("response", lambda d, response: callback() if response == "ok" else None)
    dialog.present(parent)


def preferences(app, parent):
    dialog = Adw.PreferencesDialog(title=_("Preferences"), search_enabled=False)
    page = Adw.PreferencesPage()
    dialog.add(page)
    display = Adw.PreferencesGroup(title=_("Appearance"))
    page.add(display)
    language = Adw.ComboRow(title=_("Language"), subtitle=_("Applies after quitting and reopening."),
                            model=Gtk.StringList.new([_("System"), "العربية", "English", "Français"]),
                            selected=LANGUAGES.index(app.settings.get("language", "system")))
    theme = Adw.ComboRow(title=_("Theme"), model=Gtk.StringList.new([_("System"), _("Light"), _("Dark")]),
                         selected=THEMES.index(app.settings.get("theme", "system")))
    display.add(language)
    display.add(theme)

    backups = Adw.PreferencesGroup(title=_("Local backups"), description=_(
        "While running, save a verified copy when due. Only older automatic copies are rotated."))
    frequency = Adw.ComboRow(title=_("Automatic backup"),
        model=Gtk.StringList.new([_("Off"), _("Daily"), _("Weekly")]),
        selected=INTERVALS.index(app.settings.get("backup", "off")))
    retention = Adw.SpinRow.new_with_range(1, 30, 1)
    retention.set_title(_("Automatic copies to keep"))
    retention.set_value(app.settings.get("retention", 7))
    retention.set_sensitive(frequency.get_selected() != 0)
    backups.add(frequency)
    backups.add(retention)
    page.add(backups)

    def change(*args):
        values = {"language": LANGUAGES[language.get_selected()], "theme": THEMES[theme.get_selected()],
                  "backup": INTERVALS[frequency.get_selected()], "retention": int(retention.get_value())}
        try:
            app.paths.save(values)
        except OSError as error:
            app.report(error)
            return
        reschedule = app.settings.get("backup", "off") != values["backup"]
        app.settings = values
        retention.set_sensitive(values["backup"] != "off")
        app.apply_theme()
        if reschedule:
            app.configure_backup()

    lang_handler = language.connect("notify::selected", change)
    theme_handler = theme.connect("notify::selected", change)
    backup_handler = frequency.connect("notify::selected", change)
    retention_handler = retention.connect("notify::value", change)
    alarms = Adw.PreferencesGroup(title=_("Reminders"),
        description=_("Closing all windows keeps scheduled reminders active. Quit stops reminders. "
                      "Missed reminders appear next time you open WARAQPAD."))
    page.add(alarms)
    startup = Adw.SwitchRow(title=_("Start at login"), subtitle=_("Requires the installed application."),
                            active=app.paths.startup.is_file())
    alarms.add(startup)

    def start(row, *args):
        try:
            app.paths.autostart(row.get_active())
        except OSError as error:
            with row.handler_block(handler):
                row.set_active(not row.get_active())
            app.report(error, _("Could not update the startup entry. Check for a custom entry."))

    handler = startup.connect("notify::active", start)

    def cleanup(*args):
        frequency.disconnect(backup_handler)
        retention.disconnect(retention_handler)
        language.disconnect(lang_handler)
        theme.disconnect(theme_handler)
        startup.disconnect(handler)

    dialog.connect("closed", cleanup)
    dialog.present(parent)


def reminder_dialog(app, parent, note):
    dialog = Adw.Dialog(title=_("Reminder"), content_width=350, content_height=312)
    layout = Adw.ToolbarView()
    layout.add_top_bar(Adw.HeaderBar())
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_start=16, margin_end=16,
                  margin_bottom=12, margin_top=8)
    calendar = Gtk.Calendar()
    initial = note.reminder or (int(time.time()) + 600)
    date = datetime.fromtimestamp(initial)
    calendar.select_day(GLib.DateTime.new_from_unix_local(initial))
    date_button = Gtk.MenuButton(child=Adw.ButtonContent(icon_name="x-office-calendar-symbolic",
                                                         label=date.strftime("%Y-%m-%d")))
    date_button.set_popover(Gtk.Popover(child=calendar))
    date_button.set_tooltip_text(_("Choose date"))

    def change_date(widget):
        date_button.get_child().set_label(widget.get_date().format("%Y-%m-%d"))
        date_button.popdown()

    change_handler = calendar.connect("day-selected", change_date)
    box.append(date_button)
    clock = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
    clock.set_direction(Gtk.TextDirection.LTR)
    hour = Gtk.SpinButton.new_with_range(0, 23, 1)
    minute = Gtk.SpinButton.new_with_range(0, 59, 1)
    for widget, value, title in ((hour, date.hour, _("Hour")), (minute, date.minute, _("Minute"))):
        widget.set_direction(Gtk.TextDirection.LTR)
        widget.set_wrap(True)
        widget.connect("output", lambda spin: (spin.set_text(f"{spin.get_value_as_int():02d}"), True)[1])
        widget.set_numeric(True)
        widget.set_value(value)
        widget.set_tooltip_text(title)
        widget.update_property([Gtk.AccessibleProperty.LABEL], [title])
    clock.append(hour)
    clock.append(Gtk.Label(label="∶"))
    clock.append(minute)
    box.append(clock)
    options = ("none", "daily", "weekly", "monthly")
    repeat = Gtk.DropDown.new_from_strings([_("Once"), _("Daily"), _("Weekly"), _("Monthly")])
    repeat.set_selected(options.index(note.repeat))
    repeat.set_tooltip_text(_("Repeat"))
    box.append(repeat)
    message = Gtk.Label(label=_("Local time, 24-hour clock. Keep WARAQPAD running for alerts."),
                        css_classes=["caption", "dim-label"], wrap=True)
    box.append(message)
    controls = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER, margin_top=8, margin_bottom=12)
    if note.reminder:
        remove = Gtk.Button(label=_("Remove"), css_classes=["destructive-action"])
        remove.connect("clicked", lambda *_: commit(0, "none"))
        controls.append(remove)
    save = Gtk.Button(label=_("Set reminder"), css_classes=["suggested-action"])
    controls.append(save)

    def commit(stamp, pattern):
        if app.set_metadata(note.id, reminder=stamp, repeat=pattern, anchor=0):
            dialog.close()

    def apply(*args):
        day = calendar.get_date()
        try:
            selected = datetime(day.get_year(), day.get_month(), day.get_day_of_month(),
                                hour.get_value_as_int(), minute.get_value_as_int())
            stamp = int(selected.timestamp())
            if stamp <= int(time.time()) or datetime.fromtimestamp(stamp) != selected:
                raise ValueError
        except (ValueError, OverflowError, OSError):
            message.set_text(_("Choose a valid future date and time."))
            message.add_css_class("error")
            return
        commit(stamp, options[repeat.get_selected()])

    save.connect("clicked", apply)
    dialog.connect("closed", lambda d: (calendar.disconnect(change_handler), d.set_child(None)))
    layout.set_content(Gtk.ScrolledWindow(child=box, hscrollbar_policy=Gtk.PolicyType.NEVER))
    layout.add_bottom_bar(controls)
    dialog.set_child(layout)
    dialog.present(parent)


def review(manager, key):
    app = manager.app
    note = app.store.get(key)
    dialog = Adw.AlertDialog(heading=_("Reminder"), body=note.heading or _("Untitled"))
    dialog.add_response("snooze", _("Snooze 10 min"))
    dialog.add_response("dismiss", _("Dismiss"))
    dialog.add_response("open", _("Open"))
    dialog.set_response_appearance("open", Adw.ResponseAppearance.SUGGESTED)

    def respond(d, response):
        actions = {"open": app.open_alarm, "snooze": app.snooze, "dismiss": app.acknowledge}
        if response in actions:
            actions[response](key)

    dialog.connect("response", respond)
    dialog.present(manager)


def choose(manager, mode):
    from .diagnostics import report
    app = manager.app
    saving = mode in ("export", "diagnostics", "session")
    names = {"session": _("Export session report"), "export": _("Export all notes"), "diagnostics": _("Save diagnostics"),
             "restore": _("Restore backup"), "import": _("Import notes")}
    chooser = Gtk.FileDialog(title=names[mode], modal=True)
    if saving:
        chooser.set_initial_name(datetime.now().strftime(f"waraqpad-{mode}-%Y%m%d-%H%M%S.json"))
    if mode == "restore" and app.paths.backups.is_dir():
        chooser.set_initial_folder(Gio.File.new_for_path(str(app.paths.backups)))

    def execute(path):
        if mode not in ("diagnostics", "session") and not app.flush():
            return
        try:
            if mode == "export":
                app.store.export_json(path)
            elif mode == "session":
                write_private(path, json.dumps(app.session.export(), indent=2))
            elif mode == "diagnostics":
                write_private(path, json.dumps(report(app), indent=2))
            else:
                merge = app.store.restore if mode == "restore" else app.store.import_json
                added = merge(path, quiet=True)
                app.schedule()
                app.changed()
                manager.toast(_("Notes added · {count}").format(count=added))
                return
            manager.toast(_("File saved"))
        except FileExistsError as error:
            app.report(error, _("File already exists. Choose a new name."))
        except ERRORS as error:
            app.report(error, _("Check the file format, size, permissions and free space."))

    def selected(dialog, result):
        try:
            file = (dialog.save_finish if saving else dialog.open_finish)(result)
        except GLib.Error as error:
            if not error.matches(Gtk.dialog_error_quark(), Gtk.DialogError.DISMISSED):
                app.report(error, _("Could not access the selected file."))
            return
        if not file.get_path():
            app.report(ValueError(), _("Choose a local file."))
            return
        path = Path(file.get_path())
        if saving:
            execute(path)
        else:
            confirm(manager, _("Add notes to this library?"),
                    _("Existing notes stay intact. Copies are added with new IDs. "
                      "Visible notes become hidden. Imported reminders will be active."),
                    _("Add notes"), lambda: execute(path))

    (chooser.save if saving else chooser.open)(manager, None, selected)


def recorder(manager):
    session = manager.app.session
    dialog = Adw.Dialog(title=_("Test session"), content_width=390, content_height=365)
    layout = Adw.ToolbarView()
    layout.add_top_bar(Adw.HeaderBar())
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, margin_start=20,
                      margin_end=20, margin_top=8, margin_bottom=16)
    explanation = Gtk.Label(wrap=True, xalign=0, label=_(
        "Record technical events and memory samples only. No text or keystrokes. "
        "Starting again replaces the previous recording. Quitting clears it."))
    content.append(explanation)
    status = Gtk.Label(css_classes=["caption", "dim-label"])
    content.append(status)
    toggle = Gtk.Button(css_classes=["suggested-action"])
    export = Gtk.Button(label=_("Export session report"))
    clear = Gtk.Button(label=_("Clear session"), css_classes=["flat"])
    for control in (toggle, export, clear):
        content.append(control)

    def update():
        active = session.recording
        toggle.set_label(_("Stop recording") if active else _("Start recording"))
        status.set_text(_("Recording locally") if active else _("Recording off"))
        has_data = bool(session.export()["samples_kib"])
        export.set_sensitive(has_data)
        clear.set_sensitive(has_data)

    def change(button):
        (session.stop if session.recording else session.start)()
        update()
        manager.recording_status()

    def reset(button):
        session.clear()
        update()
        manager.recording_status()

    def save(button):
        button.get_ancestor(Adw.Dialog).close()
        choose(manager, "session")

    handlers = [(toggle, toggle.connect("clicked", change)), (clear, clear.connect("clicked", reset)),
                (export, export.connect("clicked", save))]
    dialog.connect("closed", lambda d: [button.disconnect(h) for button, h in handlers])
    update()
    layout.set_content(Gtk.ScrolledWindow(child=content, hscrollbar_policy=Gtk.PolicyType.NEVER))
    dialog.set_child(layout)
    dialog.present(manager)


def shortcuts(manager):
    dialog = Adw.AlertDialog(heading=_("Shortcuts and windows"),
        body=_("Ctrl+N  New note\nCtrl+M  Notes Manager\nCtrl+F  Search in manager\n"
               "Ctrl+T  Add task\nCtrl+L  Bullets\nCtrl+R  Reminder\nCtrl+D  Duplicate\n"
               "Ctrl+I  Details\nCtrl+H  Toggle toolbar\nCtrl+W  Close window\nCtrl+Q  Quit\n\n"
               "On GNOME try Alt+Space for window options and Super+Shift+Page Up or Page Down "
               "to move a window between workspaces."))
    dialog.add_response("ok", _("Close"))
    dialog.present(manager)


def about(manager):
    dialog = Adw.AboutDialog(application_name="WARAQPAD", application_icon=APP_ID, version=VERSION,
                             developer_name="scientifica007", license_type=Gtk.License.MIT_X11,
                             comments="Small footprint. Clear mind.")
    dialog.present(manager)
