"""A single independently sized sheet of paper and its inline task list."""
from datetime import date, datetime
import weakref

from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from .i18n import _
from .store import Note
from .layout import layouts, task_orders, ordered, plan
from .taskrow import Task, TaskRow

_BODY_LIMIT = 8 << 20


def palette():
    return (
        ("#fff2b3", _("Yellow")), ("#cbe6ff", _("Blue")),
        ("#cbeed6", _("Green")), ("#ffd5df", _("Pink")),
        ("#ffdab5", _("Orange")), ("#e2d6ff", _("Purple")),
        ("#ffffff", _("White")), ("#34363c", _("Dark gray")),
    )


def _light(hex_color):
    def linear(value):
        return value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4
    return sum(w * linear(c / 255) for w, c in zip(
        (.2126, .7152, .0722), bytes.fromhex(hex_color[1:])))


def text_color(background, ink=""):
    """Keep readable custom ink. Even midtones have a 4.5:1 black or white option."""
    light = _light(background)
    for candidate in (ink, "#302e2a", "#faf9f6", "#000000", "#ffffff"):
        if candidate:
            dark, bright = sorted((light, _light(candidate)))
            if (bright + .05) / (dark + .05) >= 4.5:
                return candidate


def _rgba(color):
    rgba = Gdk.RGBA()
    rgba.parse(color)
    return rgba


def _label(widget, name):
    widget.update_property([Gtk.AccessibleProperty.LABEL], [name])
    return widget


def _button(icon, hint, callback=None):
    widget = Gtk.Button(icon_name=icon, tooltip_text=hint, css_classes=["flat", "wp-icon"])
    if callback:
        widget.connect("clicked", lambda b: callback())
    return _label(widget, hint)


def _field(box, title, widget):
    box.append(Gtk.Label(label=title, xalign=0, css_classes=["caption-heading"]))
    box.append(_label(widget, title))


def _entry(**properties):
    """Prevent GTK's bounded fields silently truncating a pasted replacement."""
    def paste(field):
        field.stop_emission_by_name("paste-clipboard")
        original = field.get_text()
        selection = field.get_selection_bounds() or (field.get_position(),) * 2

        def ready(clipboard, result):
            try:
                text = clipboard.read_text_finish(result)
            except GLib.Error:
                return
            current = field.get_selection_bounds() or (field.get_position(),) * 2
            if not text or not field.get_root() or original != field.get_text() or current != selection:
                return
            start, end = selection
            if len(original) - (end - start) + len(text) > field.get_max_length():
                field.error_bell()
                return
            if start != end:
                field.delete_text(start, end)
            field.set_position(field.insert_text(text, start))

        field.get_clipboard().read_text_async(None, ready)

    entry = Gtk.Entry(**properties)
    entry.get_delegate().connect("paste-clipboard", paste)
    return entry


class NoteWindow(Adw.ApplicationWindow):
    def __init__(self, app, note: Note):
        super().__init__(application=app, default_width=note.width, default_height=note.height)
        self.app = app
        self.note_id = note.id
        self._pending = {}
        self._timeout = 0
        self._body_dirty = False
        self.tasks = [dict(task) for task in note.tasks]
        self.focus_task = None
        self.task_model = None
        self.layout, self.split = note.layout, note.split
        self.task_sort, self.hide_done = note.task_sort, note.hide_done
        self.effective = None
        self._position_source = 0
        self._span = None
        self._refresh_source = 0
        self._changing = False
        self.color, self.ink, self.size = note.color, note.ink, note.size
        self.priority, self.tags, self.group = note.priority, note.tags, note.group
        self.add_css_class("wp-note")
        self._style_name = f"wp-sheet-{note.id}"
        self.add_css_class(self._style_name)
        self._style = Gtk.CssProvider()
        self._paint()
        self._window_handlers = [
            self.connect("realize", lambda w: Gtk.StyleContext.add_provider_for_display(
                self.get_display(), self._style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)),
            self.connect("unrealize", self._release),
        ]

        sheet = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, css_classes=["wp-sheet"])
        self.overlay = Adw.ToastOverlay(child=sheet)
        self.set_content(self.overlay)
        self._actions()
        sheet.append(self._header())
        self.title_entry = _label(_entry(
            has_frame=False, placeholder_text=_("Title"), text=note.title,
            max_length=256, width_chars=4, css_classes=["wp-title", "wp-entry"]), _("Title"))
        self.set_title(note.title or "WARAQPAD")
        self.title_entry.set_tooltip_text(note.title or None)
        self.title_entry.set_position(0)
        self.title_entry.connect("changed", self._title_changed)
        self.title_entry.connect("activate", lambda entry: self._focus_content())
        sheet.append(self.title_entry)
        self.view = _label(Gtk.TextView(
            wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, left_margin=17, right_margin=17,
            top_margin=5, bottom_margin=10, pixels_below_lines=3, pixels_inside_wrap=2,
            css_classes=["wp-body"]), _("Note text"))
        self.buffer = self.view.get_buffer()
        self.buffer.set_text(note.body)
        self.buffer.set_max_undo_levels(100)
        self._rejected = False
        self._selection = None
        # Apply the plain-text rule to keyboard, context-menu, primary selection
        # and drop operations alike. Never display content that cannot round-trip.
        self._buffer_handlers = [
            self.buffer.connect("begin-user-action", self._remember_selection),
            self.buffer.connect("end-user-action", self._finish_edit),
            self.buffer.connect("insert-text", self._limit_body),
            self.buffer.connect("insert-paintable", self._reject_object, "insert-paintable"),
            self.buffer.connect("insert-child-anchor", self._reject_object, "insert-child-anchor"),
            self.buffer.connect("apply-tag", lambda buf, *_: buf.stop_emission_by_name("apply-tag")),
            self.buffer.connect("changed", self._body_changed),
        ]
        self.text_area = Gtk.ScrolledWindow(child=self.view, hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.task_area = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                            vexpand=True, css_classes=["wp-tasks"])
        self.task_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.task_box.append(self.task_area)
        self.pane = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL, vexpand=True,
                              start_child=self.text_area, end_child=self.task_box,
                              resize_start_child=True, resize_end_child=True,
                              shrink_start_child=True, shrink_end_child=True,
                              wide_handle=True, css_classes=["wp-split"])
        self.pane.update_property([Gtk.AccessibleProperty.LABEL], [_("Text and tasks")])
        sheet.append(self.pane)
        self.toolbar = self._footer()
        sheet.append(self.toolbar)
        self.sync(note)
        self._refresh_tasks()
        self.pane.connect("notify::max-position", self._position_later)
        self.pane.connect("notify::position", self._position_changed)
        self._window_handlers.extend([
            self.connect("notify::default-width", self._resized),
            self.connect("notify::default-height", self._resized),
            self.connect("map", self._position_later),
            self.connect("close-request", self._close),
        ])
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", self._finished_typing)
        self.view.add_controller(focus)
        if self.text_area.get_visible():
            self.set_focus(self.view)
        else:
            self.set_focus(self.layout_button)

    def _focus_content(self):
        if self.text_area.get_visible():
            self.view.grab_focus()
        elif self.task_model and self.task_model.get_n_items():
            self._focus_task_at(0)
        else:
            self.add_task()

    def _header(self):
        bar = Gtk.Box(css_classes=["wp-bar"])
        bar.append(_button("list-add-symbolic", _("New note") + "  Ctrl+N", self.app.new_note))
        self.star_button = _button("non-starred-symbolic", _("Star"), self._star)
        bar.append(self.star_button)
        grip = Gtk.Box(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                       hexpand=True, css_classes=["wp-grip"])
        bar.append(grip)
        self.layout_button = _label(Gtk.MenuButton(
            icon_name="view-dual-symbolic", has_frame=False, css_classes=["wp-more"],
            tooltip_text=_("Layout and tasks") + "  Ctrl+Shift+L"), _("Layout and tasks"))
        self.layout_button.set_create_popup_func(self._layout_menu)
        bar.append(self.layout_button)
        self.menu = _label(Gtk.MenuButton(
            icon_name="view-more-horizontal-symbolic", has_frame=False,
            tooltip_text=_("Note menu"), css_classes=["wp-more"]), _("Note menu"))
        self._update_menu()
        bar.append(self.menu)
        bar.append(_button("window-close-symbolic", _("Hide note") + "  Ctrl+W", self.close))
        return Gtk.WindowHandle(child=bar)

    def _footer(self):
        bar = Gtk.Box(css_classes=["wp-bar", "wp-footer"])
        self.appearance = _label(Gtk.MenuButton(
            icon_name="color-select-symbolic", has_frame=False,
            tooltip_text=_("Appearance"), css_classes=["wp-more"]), _("Appearance"))
        self.appearance.set_create_popup_func(self._create_palette)
        bar.append(self.appearance)
        self.bullets = _button("view-list-bullet-symbolic", _("Bullets") + "  Ctrl+L",
                               self.toggle_bullets)
        bar.append(self.bullets)
        bar.append(_button("checkbox-symbolic", _("Add task") + "  Ctrl+T", self.add_task))
        self.progress = Gtk.Label(hexpand=True, css_classes=["numeric", "caption"],
                                  ellipsize=Pango.EllipsizeMode.END, width_chars=1)
        self.progress.set_direction(Gtk.TextDirection.LTR)
        gauge = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3,
                        halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, hexpand=True)
        self.meter = Gtk.ProgressBar(css_classes=["wp-meter"], width_request=54)
        gauge.append(self.progress)
        gauge.append(self.meter)
        bar.append(gauge)
        self.bell = _button("alarm-symbolic", _("Reminder") + "  Ctrl+R", self._reminder)
        bar.append(self.bell)
        bar.append(_button("view-grid-symbolic", _("Notes manager") + "  Ctrl+M",
                           self.app.show_manager))
        return bar

    def _actions(self):
        shortcuts = Gtk.ShortcutController()
        self.add_controller(shortcuts)
        actions = {
            "menu": (self._menu_popup, "F10"),
            "layouts": (lambda: self.layout_button.popup(), "<Control><Shift>l"),
            "reset-split": (self.reset_split, None),
            "hide-done": (lambda: self.set_hide_done(not self.hide_done), None),
            "hide": (self.close, "<Control>w"),
            "duplicate": (lambda: self.app.duplicate(self.note_id), "<Control>d"),
            "task": (self.add_task, "<Control>t"),
            "bullets": (self.toggle_bullets, "<Control>l"),
            "details": (self.details, "<Control>i"),
            "reminder": (self._reminder, "<Control>r"),
            "toggle-toolbar": (self._toggle_toolbar, "<Control>h"),
            "larger": (lambda: self._font(self.size + 1), "<Control>plus|<Control>equal"),
            "smaller": (lambda: self._font(self.size - 1), "<Control>minus"),
            "reset": (lambda: self._font(15), "<Control>0"),
            "archive": (lambda: self.app.transition(self.note_id, "archived"), None),
            "trash": (lambda: self.app.transition(self.note_id, "trash"), None),
        }
        for name, (callback, key) in actions.items():
            if name == "hide-done":
                action = Gio.SimpleAction.new_stateful(name, None, GLib.Variant("b", self.hide_done))
            else:
                action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda a, p, fn=callback: fn())
            self.add_action(action)
            if key:
                shortcuts.add_shortcut(Gtk.Shortcut.new(
                    Gtk.ShortcutTrigger.parse_string(key), Gtk.NamedAction.new("win." + name)))

        for name, current, update in (("layout", self.layout, self.set_layout),
                                      ("order", self.task_sort, self.set_task_sort)):
            action = Gio.SimpleAction.new_stateful(name, GLib.VariantType.new("s"),
                                                   GLib.Variant("s", current))
            action.connect("activate", lambda a, value, fn=update: fn(value.unpack()))
            self.add_action(action)

    def _layout_menu(self, button, *args):
        menu = Gio.Menu()
        modes = Gio.Menu()
        for code, title in layouts().items():
            modes.append(title, "win.layout::" + code)
        menu.append_section(None, modes)
        options = Gio.Menu()
        options.append(_("Reset divider"), "win.reset-split")
        sort = Gio.Menu()
        for code, title in task_orders().items():
            sort.append(title, "win.order::" + code)
        options.append_submenu(_("Sort tasks"), sort)
        options.append(_("Hide completed"), "win.hide-done")
        menu.append_section(None, options)
        button.set_menu_model(menu)

    def set_layout(self, mode):
        if mode not in layouts():
            return
        if mode != self.layout:
            self.layout = mode
            self.lookup_action("layout").set_state(GLib.Variant("s", mode))
            self._save(layout=mode)
            self.app.session.event("layout_changed")
        self._arrange()

    def reset_split(self):
        self.split = 50
        self._save(split=self.split)
        self._arrange()

    def _finished_typing(self, *_):
        if self.layout == "smart" and self.get_mapped():
            self._arrange()

    def _arrange(self):
        """Recompute at structural changes and focus boundaries, never per key."""
        width, height = self.get_default_size()
        visible = self.task_model.get_n_items() if self.task_model is not None else 0
        chars = self.buffer.get_char_count()
        if chars and chars < 160 and not self.buffer.get_text(*self.buffer.get_bounds(), True).strip():
            chars = 0
        rtl = self.get_direction() == Gtk.TextDirection.RTL
        mode, share = plan(self.layout, self.split, width, chars, self.buffer.get_line_count(),
                           visible, rtl)
        self._changing = True
        self.effective, self.share = mode, share
        self._span = None
        side = mode in ("left", "right")
        self.pane.set_orientation(Gtk.Orientation.HORIZONTAL if side else Gtk.Orientation.VERTICAL)
        # GtkPaned's position is the size of the start child in both directions.
        self.pane.set_direction(Gtk.TextDirection.RTL if mode == "left" else Gtk.TextDirection.LTR)
        self.text_area.set_visible(mode != "tasks")
        self.task_box.set_visible(mode != "text")
        self.bullets.set_sensitive(mode != "tasks")
        self.lookup_action("bullets").set_enabled(mode != "tasks")
        self.lookup_action("reset-split").set_enabled(self.layout in ("split", "left", "right"))
        self.task_area.set_visible(bool(visible))
        if mode == "tasks" and not visible:
            if not hasattr(self, "empty_tasks"):
                self.empty_tasks = Gtk.Button(halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                                              vexpand=True, css_classes=["flat"])
                self.empty_tasks.connect("clicked", lambda b: self.set_hide_done(False)
                                         if self.tasks else self.add_task())
                self.task_box.append(self.empty_tasks)
            self.empty_tasks.set_label(_("Show completed") if self.tasks else _("Add task"))
        if hasattr(self, "empty_tasks"):
            self.empty_tasks.set_visible(mode == "tasks" and not visible)
        classic = mode == "classic"
        self.pane.set_wide_handle(not classic)
        self._changing = False
        self._position_later()

    def _position_later(self, *_):
        if not self._position_source and self.effective not in ("tasks", "text"):
            self._position_source = GLib.idle_add(self._place_divider)

    def _bounds(self, span):
        side = self.pane.get_orientation() == Gtk.Orientation.HORIZONTAL
        return min(112 if side else 35, span // 3), min(200 if side else 44, span // 3)

    def _place_divider(self):
        self._position_source = 0
        if not self.get_mapped() or self.effective in ("text", "tasks"):
            return False
        span = self.pane.get_property("max-position")
        if span > 0:
            self._span = span
            minimum, last = self._bounds(span)
            self._changing = True
            if self.effective == "classic":
                # RC1 reserved up to half of the *window* for the checklist.
                # Do not let a virtual list's first row dictate its natural size.
                count = self.task_model.get_n_items()
                budget = min(self.get_default_size()[1] // 2, count * max(45, 3 * self.size))
                position = max(48, span - budget)
            else:
                position = round(span * self.share / 100)
            self.pane.set_position(max(minimum, min(position, span - last)))
            self._changing = False
        return False

    def _position_changed(self, pane, *_):
        # GTK emits position changes during allocation too. Only an independent
        # position change at an unchanged extent represents a manual adjustment.
        span = pane.get_property("max-position")
        if (self._changing or self._position_source or not span or span != self._span
                or not self.get_mapped() or self.effective in ("text", "tasks", "classic")):
            return
        minimum, last = self._bounds(span)
        position = min(span - last, max(minimum, pane.get_position()))
        share = max(10, min(90, round(position * 100 / span)))
        if self.layout == "smart":
            self.layout = self.effective
            self.lookup_action("layout").set_state(GLib.Variant("s", self.layout))
            self.lookup_action("reset-split").set_enabled(True)
            self.app.session.event("layout_changed")
        self.split = self.share = share
        self.queue_save(layout=self.layout, split=share)
        if pane.get_position() != position:
            self._position_later()

    def _menu_popup(self):
        self.menu.popup()

    def _update_menu(self):
        menu = Gio.Menu()
        menu.append(_("Note details"), "win.details")
        menu.append(_("Layout and tasks"), "win.layouts")
        menu.append(_("Duplicate"), "win.duplicate")
        menu.append(_("Hide toolbar") if not hasattr(self, "toolbar") or self.toolbar.get_visible()
                    else _("Show toolbar"), "win.toggle-toolbar")
        section = Gio.Menu()
        section.append(_("Archive"), "win.archive")
        section.append(_("Move to trash"), "win.trash")
        menu.append_section(None, section)
        self.menu.set_menu_model(menu)

    def _toggle_toolbar(self):
        self.toolbar.set_visible(not self.toolbar.get_visible())
        self._update_menu()

    def _star(self):
        self._set_star(not self.starred)
        self._save(starred=self.starred)

    def _set_star(self, starred):
        self.starred = starred
        self.star_button.set_icon_name("starred-symbolic" if starred else "non-starred-symbolic")
        hint = _("Unstar") if starred else _("Star")
        self.star_button.set_tooltip_text(hint)
        _label(self.star_button, hint)

    def _reminder(self):
        if self.flush():
            self.app.edit_reminder(self.note_id)

    def sync(self, note: Note):
        """Reflect changes from the manager without replacing live editing buffers."""
        self._set_star(note.starred)
        self.bell.set_icon_name("appointment-soon-symbolic" if note.reminder else "alarm-symbolic")
        hint = _("Reminder") + "  Ctrl+R"
        if note.reminder:
            hint += datetime.fromtimestamp(note.reminder).strftime(" · %Y-%m-%d %H:%M")
        self.bell.set_tooltip_text(hint)
        _label(self.bell, hint)

    def _close(self, window):
        if self.flush():
            self.app.transition(self.note_id, "hidden")
        return True

    def _release(self, window):
        Gtk.StyleContext.remove_provider_for_display(self.get_display(), self._style)
        if self._timeout:
            GLib.source_remove(self._timeout)
            self._timeout = 0

    def destroy(self):
        if self._position_source:
            GLib.source_remove(self._position_source)
            self._position_source = 0
        if self._refresh_source:
            GLib.source_remove(self._refresh_source)
            self._refresh_source = 0
        # The clipboard can outlive its owner, including during an async paste.
        for handler in self._buffer_handlers:
            self.buffer.disconnect(handler)
        self._buffer_handlers.clear()
        super().destroy()
        # Unroot the editor and release Python references to its native children.
        # GTK signal closures otherwise retain the entire sheet and undo buffer.
        self.set_focus(None)
        self.set_content(None)
        for name in self.list_actions():
            self.remove_action(name)
        for handler in self._window_handlers:
            if self.handler_is_connected(handler):
                self.disconnect(handler)
        self._window_handlers.clear()
        self.swatches = {}
        for name, child in list(vars(self).items()):
            if isinstance(child, (Gtk.Widget, Gtk.TextBuffer)):
                delattr(self, name)

    def _title_changed(self, entry):
        self.set_title(entry.get_text() or "WARAQPAD")
        entry.set_tooltip_text(entry.get_text() or None)
        self.queue_save(title=entry.get_text())

    def _limit_body(self, buffer, position, text, length):
        if buffer.get_char_count() + len(text) > _BODY_LIMIT:
            buffer.stop_emission_by_name("insert-text")
            self._rejected = True
            self.overlay.add_toast(Adw.Toast(title=_("Text is too long for one note.")))

    def _reject_object(self, buffer, position, item, signal):
        buffer.stop_emission_by_name(signal)
        self._rejected = True

    def _remember_selection(self, buffer):
        # GTK may delete the selection before emitting the insertion signal.
        self._rejected = False
        self._selection = None
        bounds = buffer.get_selection_bounds()
        if bounds:
            self._selection = (bounds[0].get_offset(), buffer.get_char_count(),
                               buffer.get_text(*bounds, True))

    def _finish_edit(self, buffer):
        saved, self._selection = self._selection, None
        if self._rejected and saved:
            start, count, original = saved
            if buffer.get_char_count() == count - len(original):
                end = buffer.get_iter_at_offset(start)
                buffer.insert(end, original)
                buffer.select_range(buffer.get_iter_at_offset(start), end)

    def _body_changed(self, buffer):
        self._body_dirty = True
        self.queue_save()

    def _resized(self, window, prop):
        width, height = self.get_default_size()
        if min(width, height) >= 100 and not (self.is_maximized() or self.is_fullscreen()):
            self._arrange()
            self.queue_save(width=width, height=height)

    def queue_save(self, **fields):
        self._pending.update(fields)
        # Bound even continuous typing to one pending interval.
        if not self._timeout:
            self._timeout = GLib.timeout_add(300, self._autosave)

    def _autosave(self):
        self._timeout = 0
        self.flush()
        return GLib.SOURCE_REMOVE

    def _save(self, **fields):
        self._pending.update(fields)
        return self.flush()

    def flush(self):
        if self._timeout:
            GLib.source_remove(self._timeout)
            self._timeout = 0
        if self._body_dirty:
            self._pending["body"] = self.buffer.get_text(*self.buffer.get_bounds(), True)
            self._body_dirty = False
        if self._pending:
            if not self.app.save(self.note_id, **self._pending):
                return False
            self._pending.clear()
        return True

    def toggle_bullets(self):
        """Toggle the current paragraph or a selection in a single undo step."""
        buf = self.buffer
        bounds = buf.get_selection_bounds()
        start = bounds[0] if bounds else buf.get_iter_at_mark(buf.get_insert())
        end = bounds[1] if bounds else start
        first = start.get_line()
        last = end.get_line() - int(end.starts_line() and end.get_line() > first)
        if last - first > 10000:
            self.overlay.add_toast(Adw.Toast(title=_("Select fewer lines.")))
            return
        lines = list(range(first, last + 1))

        def marked(line):
            it = buf.get_iter_at_line(line)[1]
            return it.get_char() == "•" and it.forward_char() and it.get_char() == " "

        remove = all(marked(line) for line in lines)
        buf.begin_user_action()
        try:
            for line in reversed(lines):
                it = buf.get_iter_at_line(line)[1]
                if remove:
                    after = it.copy()
                    after.forward_chars(2)
                    buf.delete(it, after)
                elif not marked(line):
                    buf.insert(it, "• ")
        finally:
            buf.end_user_action()
        self.view.grab_focus()
        self.view.scroll_mark_onscreen(buf.get_insert())

    # Tasks share the note's transaction and autosave path.
    def _refresh_idle(self):
        self._refresh_source = 0
        self._refresh_tasks()
        return GLib.SOURCE_REMOVE

    def _refresh_tasks(self):
        if self._refresh_source:
            GLib.source_remove(self._refresh_source)
            self._refresh_source = 0
        rows = ordered(self.tasks, self.task_sort, self.hide_done)
        if rows and self.task_model is None:
            self.task_model = Gio.ListStore.new(Task)
            factory = Gtk.SignalListItemFactory()
            ref = weakref.ref(self)
            factory.connect("setup", lambda f, item: item.set_child(TaskRow(ref())))
            factory.connect("bind", lambda f, item: item.get_child().bind(item.get_item().data))
            self.task_view = Gtk.ListView(
                model=Gtk.NoSelection(model=self.task_model), factory=factory,
                css_classes=["wp-checklist"], tab_behavior=Gtk.ListTabBehavior.ALL)
            self.task_area.set_child(self.task_view)
        if self.task_model is not None:
            self.task_model.splice(0, self.task_model.get_n_items(), [Task(task) for task in rows])
        self._progress()
        self._arrange()
        if self.focus_task is not None:
            for i, task in enumerate(rows):
                if task is self.focus_task:
                    self._focus_task_at(i)
                    break
        return False

    def _progress(self):
        done = sum(task["done"] for task in self.tasks)
        self.progress.set_label(f"\u2066{done} / {len(self.tasks)}\u2069" if self.tasks else "")
        self.meter.set_visible(bool(self.tasks))
        self.meter.set_fraction(done / len(self.tasks) if self.tasks else 0)
        self.progress.set_tooltip_text(_("Hide completed") if self.hide_done else _("Completed"))

    def set_task_sort(self, order):
        if order in task_orders() and order != self.task_sort:
            self.task_sort = order
            self.lookup_action("order").set_state(GLib.Variant("s", order))
            self._save(task_sort=order)
            self._refresh_tasks()

    def set_hide_done(self, hide):
        self.hide_done = hide
        self.lookup_action("hide-done").set_state(GLib.Variant("b", hide))
        self._save(hide_done=hide)
        self._refresh_tasks()

    def _focus_task_at(self, index):
        if self.task_model is None or not 0 <= index < self.task_model.get_n_items():
            return
        task = self.task_model.get_item(index).data
        self.focus_task = task
        self.task_view.scroll_to(index, Gtk.ListScrollFlags.FOCUS, None)
        child = self.task_view.get_first_child()
        while child:
            row = child.get_first_child()
            if isinstance(row, TaskRow) and row.task is task:
                row.focus_new(task)
                break
            child = child.get_next_sibling()

    def navigate_task(self, task, delta):
        for i, item in enumerate(self.task_model):
            if item.data is task:
                self._focus_task_at(i + delta)
                break

    def move_task(self, task, delta):
        if self.task_sort != "manual":
            self.overlay.add_toast(Adw.Toast(title=_("Choose manual order to move tasks.")))
            return
        rows = ordered(self.tasks, "manual", self.hide_done)
        index = next(i for i, item in enumerate(rows) if item is task)
        if not 0 <= index + delta < len(rows):
            return
        other = rows[index + delta]
        start = next(i for i, item in enumerate(self.tasks) if item is task)
        end = next(i for i, item in enumerate(self.tasks) if item is other)
        self.tasks[start], self.tasks[end] = self.tasks[end], self.tasks[start]
        self.focus_task = task
        self.app.session.event("task_reordered")
        self.save_tasks(refresh=True)

    def save_tasks(self, refresh=False):
        self._progress()
        self._save(tasks=self.tasks)
        if refresh and not self._refresh_source:
            # Do not replace a row from within its own toggle or key handler.
            self._refresh_source = GLib.idle_add(self._refresh_idle)

    def add_task(self):
        if len(self.tasks) >= 4096:
            self.overlay.add_toast(Adw.Toast(title=_("This checklist is full.")))
            return
        if self.layout == "text":
            self.set_layout("smart")
        self.focus_task = dict(text="", done=False, due="", completed=0, priority=0)
        self.tasks.append(self.focus_task)
        self.app.session.event("task_created")
        self.save_tasks(refresh=True)

    def _remove_task(self, index):
        dialog = Adw.AlertDialog(heading=_("Delete this task?"))
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("remove", _("Delete"))
        dialog.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)

        def remove(dialog, response):
            if response == "remove":
                self.tasks.pop(index)
                self.app.session.event("task_deleted")
                self.save_tasks(refresh=True)

        dialog.connect("response", remove)
        dialog.present(self)

    def details(self, task=None):
        form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        dialog = Adw.AlertDialog(heading=_("Task details") if task else _("Note details"),
                                 extra_child=form)
        priorities = Gtk.DropDown.new_from_strings([_("Normal"), _("Medium"), _("High")])
        priorities.set_selected(task["priority"] if task else self.priority)
        _field(form, _("Priority"), priorities)
        if task:
            due_box = Gtk.Box(spacing=4)
            due = _entry(placeholder_text="YYYY-MM-DD", text=task["due"], hexpand=True,
                         max_length=10, width_chars=10)
            due_box.append(_label(due, _("Due date")))
            calendar = Gtk.Calendar()
            if task["due"]:
                day = date.fromisoformat(task["due"])
                calendar.select_day(GLib.DateTime.new_local(day.year, day.month, day.day, 12, 0, 0))
            popover = Gtk.Popover(child=calendar)
            due_box.append(_label(Gtk.MenuButton(icon_name="x-office-calendar-symbolic",
                                                 popover=popover), _("Choose date")))
            _field(form, _("Due date"), due_box)
            moves = Gtk.Box(spacing=6, homogeneous=True)
            for delta, caption in ((-1, _("Move up")), (1, _("Move down"))):
                button = Gtk.Button(label=caption, sensitive=self.task_sort == "manual")
                button.set_tooltip_text(_("Manual order") + " · Alt+↑ / Alt+↓")
                button.connect("clicked", lambda b, step=delta: self.move_task(task, step))
                moves.append(button)
            form.append(moves)
            if task["completed"]:
                stamp = datetime.fromtimestamp(task["completed"]).strftime("%Y-%m-%d %H:%M")
                form.append(Gtk.Label(label=_("Completed") + " · " + stamp,
                                      css_classes=["caption"]))
            dialog.add_response("remove", _("Delete"))
            dialog.set_response_appearance("remove", Adw.ResponseAppearance.DESTRUCTIVE)

            def pick(calendar):
                due.set_text(calendar.get_date().format("%Y-%m-%d"))
                calendar.get_ancestor(Gtk.Popover).popdown()

            def validate(entry):
                value = entry.get_text()
                try:
                    valid = not value or date.fromisoformat(value).isoformat() == value
                except ValueError:
                    valid = False
                (entry.remove_css_class if valid else entry.add_css_class)("error")
                entry.get_ancestor(Adw.AlertDialog).set_response_enabled("apply", valid)

            calendar.connect("day-selected", pick)
            due.connect("changed", validate)
        else:
            group = _entry(text=self.group, max_length=256)
            tags = _entry(text=self.tags, max_length=4096)
            _field(form, _("Group"), group)
            _field(form, _("Tags, separated by commas"), tags)
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("apply", _("Apply"))
        dialog.set_default_response("apply")
        dialog.set_response_appearance("apply", Adw.ResponseAppearance.SUGGESTED)

        def respond(dialog, response):
            if response == "remove":
                self._remove_task(next(i for i, value in enumerate(self.tasks) if task is value))
            elif response == "apply":
                priority = priorities.get_selected()
                if task:
                    task.update(priority=priority, due=due.get_text())
                    self.save_tasks(refresh=True)
                else:
                    self.priority = priority
                    self.tags = tags.get_text().replace("،", ",").strip()
                    self.group = group.get_text().strip()
                    self._save(priority=priority, tags=self.tags, group=self.group)

        dialog.connect("response", respond)
        dialog.present(self)

    # The per-sheet provider is registered only while its window is realized.
    def _paint(self):
        selector = "window." + self._style_name
        ink = text_color(self.color, self.ink)
        self._style.load_from_string(f"""
            {selector}, {selector} .wp-sheet {{ background-color: {self.color}; }}
            {selector} .wp-sheet, {selector} .wp-body, {selector} .wp-body text,
            {selector} .wp-entry, {selector} .wp-entry text, {selector} .wp-icon,
            {selector} .wp-more > button, {selector} .wp-task, {selector} .wp-task-text,
            {selector} .wp-task-text text, {selector} .wp-meter, {selector} .wp-split > separator {{
                color: {ink}; caret-color: {ink};
            }}
            {selector} .wp-entry placeholder {{ color: alpha({ink}, .62); }}
            {selector} .wp-body {{ font-size: {self.size}pt; }}
            {selector} .wp-title {{ font-size: {max(15, self.size + 2)}pt; }}
            {selector} .wp-task-text {{ font-size: {max(10, self.size - 2)}pt; }}
            {selector} .wp-task check:not(:checked) {{
                background-color: transparent;
                box-shadow: inset 0 0 0 1.5px alpha({ink}, .6);
            }}
        """)

    def _font(self, size):
        size = max(10, min(size, 32))
        if size != self.size:
            self.size = size
            if hasattr(self, "spin"):
                self.spin.set_value(size)
            self._paint()
            self._save(size=size)

    def _choose(self, color, ink):
        actual = text_color(color, ink)
        adjusted = bool(ink and ink != actual)
        self.color, self.ink = color, "" if adjusted else ink
        self._updating = True
        self.paper_picker.set_rgba(_rgba(color))
        self.text_picker.set_rgba(_rgba(actual))
        self.contrast.set_visible(adjusted)
        for value, swatch in self.swatches.items():
            swatch.get_child().set_opacity(float(value == color.lower()))
        self._updating = False
        self._paint()
        self._save(color=self.color, ink=self.ink)

    def _picked(self, picker, prop):
        if not self._updating:
            rgba = picker.get_rgba()
            hex_color = "#" + "".join(f"{round(ch * 255):02x}"
                                       for ch in (rgba.red, rgba.green, rgba.blue))
            if picker is self.paper_picker:
                self._choose(hex_color, self.ink)
            else:
                self._choose(self.color, hex_color)

    def _create_palette(self, button, *args):
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10,
                        css_classes=["wp-palette"])
        grid = Gtk.Grid(column_spacing=14, row_spacing=9, halign=Gtk.Align.CENTER)
        self.swatches = {}
        for i, (color, name) in enumerate(palette()):
            swatch = _label(Gtk.Button(
                tooltip_text=name, css_classes=["wp-swatch", "wp-c" + str(i)]), name)
            tick = Gtk.Image(icon_name="object-select-symbolic")
            tick.set_opacity(float(color == self.color.lower()))
            swatch.set_child(tick)
            swatch.connect("clicked", lambda b, c=color: self._choose(c, self.ink))
            self.swatches[color] = swatch
            grid.attach(swatch, i % 4, i // 4, 1, 1)
        panel.append(grid)
        panel.append(Gtk.Separator())

        def line(label, widget):
            row = Gtk.Box(spacing=8)
            row.append(Gtk.Label(label=label, xalign=0, hexpand=True))
            row.append(_label(widget, label))
            panel.append(row)
            return row

        self._updating = False
        self.paper_picker = Gtk.ColorDialogButton(
            dialog=Gtk.ColorDialog(title=_("Paper color"), with_alpha=False),
            rgba=_rgba(self.color))
        self.text_picker = Gtk.ColorDialogButton(
            dialog=Gtk.ColorDialog(title=_("Text color"), with_alpha=False),
            rgba=_rgba(text_color(self.color, self.ink)))
        self.paper_picker.connect("notify::rgba", self._picked)
        self.text_picker.connect("notify::rgba", self._picked)
        line(_("Paper color"), self.paper_picker)
        row = line(_("Text color"), self.text_picker)
        reset = _button("edit-undo-symbolic", _("Automatic text color"),
                        lambda: self._choose(self.color, ""))
        reset.remove_css_class("wp-icon")
        row.append(reset)
        self.contrast = Gtk.Label(label=_("Text color adjusted for contrast."), wrap=True,
                                  max_width_chars=26, visible=False, css_classes=["caption"])
        panel.append(self.contrast)
        self.spin = Gtk.SpinButton.new_with_range(10, 32, 1)
        self.spin.set_value(self.size)
        self.spin.connect("value-changed", lambda spin: self._font(spin.get_value_as_int()))
        line(_("Font size"), self.spin)
        button.set_popover(Gtk.Popover(child=panel))
