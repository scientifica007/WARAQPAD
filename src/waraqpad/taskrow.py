"""A reusable, wrapping task editor for a virtualized GTK checklist."""
import time

from gi.repository import Gdk, GLib, GObject, Gtk, Pango

from .i18n import _


class Task(GObject.Object):
    def __init__(self, data):
        super().__init__()
        self.data = data


class TaskText(Gtk.TextView):
    """Plain text. Enter adds a row and Shift+Enter inserts a line break."""
    def __init__(self):
        super().__init__(wrap_mode=Gtk.WrapMode.WORD_CHAR, accepts_tab=False, hexpand=True,
                         css_classes=["wp-task-text"], top_margin=5, bottom_margin=5,
                         left_margin=3, right_margin=3)
        self.update_property([Gtk.AccessibleProperty.LABEL], [_("Task")])
        ref = self.weak_ref()
        self.rejected = False
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", lambda *args: ref() and ref()._key(*args))
        self.add_controller(keys)

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, orientation, for_size):
        # GtkTextView normally scrolls internally. A virtualized checklist must
        # instead know the full wrapped row height before placing the next row.
        if orientation == Gtk.Orientation.HORIZONTAL:
            return 28, 116, -1, -1
        layout = self.create_pango_layout(self.get_text() or " ")
        if for_size > 0:
            layout.set_width(max(1, for_size - 6) * Pango.SCALE)
            layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        height = layout.get_pixel_size()[1] + 11
        return height, height, -1, -1

    def bind_buffer(self, row, text):
        # Paste requests can complete after ListView has recycled this widget.
        # Give each binding a distinct buffer so delayed input stays detached.
        buf = Gtk.TextBuffer()
        buf.set_text(text)
        buf.set_max_undo_levels(40)
        self.set_buffer(buf)
        parent = row.weak_ref()

        def current(callback):
            def dispatch(buffer, *args):
                owner = parent()
                if owner and owner.entry.get_buffer() is buffer:
                    getattr(owner, callback)(buffer, *args)
            return dispatch

        buf.connect("begin-user-action", current("_begin"))
        buf.connect("end-user-action", current("_end"))
        buf.connect("changed", current("_edit"))
        buf.connect("insert-text", current("_limit"))
        for name in ("insert-paintable", "insert-child-anchor"):
            buf.connect(name, current("_reject"), name)
        self._strike = buf.create_tag(None, strikethrough=True)
        self._plain_text = buf.connect("apply-tag", lambda b, *_: b.stop_emission_by_name("apply-tag"))

    def sync_completion(self, done):
        # CSS opacity follows the widget, but GtkTextView can retain the
        # old CSS line-through in its paragraph layout after a toggle.
        buf = self.get_buffer()
        if done:
            self.add_css_class("completed")
            # Only the binding's private decoration may bypass plain paste.
            with buf.handler_block(self._plain_text):
                buf.apply_tag(self._strike, *buf.get_bounds())
        else:
            self.remove_css_class("completed")
            buf.remove_tag(self._strike, *buf.get_bounds())

    def _limit(self, buf, it, text, size):
        if buf.get_char_count() + len(text) > 4096:
            buf.stop_emission_by_name("insert-text")
            self.rejected = True
            self.error_bell()

    def set_text(self, text):
        self.get_buffer().set_text(text)

    def get_text(self):
        buf = self.get_buffer()
        return buf.get_text(*buf.get_bounds(), True)

    def _key(self, controller, key, code, state):
        row = self.get_ancestor(TaskRow)
        if not row or not row.task:
            return False
        if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and not state & Gdk.ModifierType.SHIFT_MASK:
            if self.get_buffer().get_char_count():
                row.window.add_task()
            return True
        if key in (Gdk.KEY_Up, Gdk.KEY_Down):
            delta = 1 if key == Gdk.KEY_Down else -1
            if state & Gdk.ModifierType.ALT_MASK:
                row.window.move_task(row.task, delta)
                return True
            if state & Gdk.ModifierType.CONTROL_MASK:
                row.window.navigate_task(row.task, delta)
                return True
        if key == Gdk.KEY_space and state & Gdk.ModifierType.CONTROL_MASK:
            row.check.set_active(not row.check.get_active())
            return True
        return False


class TaskRow(Gtk.Box):
    def __init__(self, window):
        super().__init__(spacing=5, css_classes=["wp-task"])
        self._window = window.weak_ref()
        self.task = None
        self.check = Gtk.CheckButton(tooltip_text=_("Completed"), valign=Gtk.Align.START)
        self.check.update_property([Gtk.AccessibleProperty.LABEL], [_("Completed")])
        self.entry = TaskText()
        self.details = Gtk.Button(icon_name="view-more-horizontal-symbolic",
                                  tooltip_text=_("Task details"), css_classes=["flat", "wp-icon"],
                                  valign=Gtk.Align.START)
        self.details.update_property([Gtk.AccessibleProperty.LABEL], [_("Task details")])
        self.badge = Gtk.Label(css_classes=["caption", "numeric", "wp-badge"], xalign=0)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        column.append(self.entry)
        column.append(self.badge)
        for widget in (self.check, column, self.details):
            self.append(widget)
        self.check.connect("toggled", lambda c: c.get_parent()._toggle(c))
        self.details.connect("clicked", lambda b: b.get_parent().window.details(b.get_parent().task))

    @property
    def window(self):
        return self._window()

    def bind(self, task):
        self.task = None
        self.before = None
        self.check.set_active(task["done"])
        self.entry.bind_buffer(self, task["text"])
        self.task = task
        self._decorate()
        if self.window.focus_task is task:
            GLib.idle_add(self.focus_new, task)

    def focus_new(self, task):
        if self.get_root() and self.task is task and self.window.focus_task is task:
            self.window.focus_task = None
            self.entry.grab_focus()
        return GLib.SOURCE_REMOVE

    def _decorate(self):
        task = self.task
        self.entry.sync_completion(task["done"])
        priority = ("", _("Medium"), _("High"))[task["priority"]]
        due = task["due"]
        self.badge.set_label("  ·  ".join(filter(None, (priority, f"\u2066{due}\u2069" if due else ""))))
        self.badge.set_visible(bool(priority or due))

    def _begin(self, buf):
        self.before = None
        bounds = buf.get_selection_bounds()
        if bounds:
            self.before = (bounds[0].get_offset(), buf.get_char_count(),
                           buf.get_text(*bounds, True))
        self.entry.rejected = False

    def _end(self, buf):
        saved, self.before = self.before, None
        if saved and self.entry.rejected:
            # A paste may have deleted the selection before insert-text was
            # rejected. Restore it inside this undo group, without set_text.
            start, count, original = saved
            if buf.get_char_count() == count - len(original):
                end = buf.get_iter_at_offset(start)
                buf.insert(end, original)
                buf.select_range(buf.get_iter_at_offset(start), end)

    def _limit(self, *args):
        self.entry._limit(*args)

    def _reject(self, buf, position, item, signal):
        buf.stop_emission_by_name(signal)
        self.entry.rejected = True

    def _edit(self, buf):
        if self.task is not None:
            self.task["text"] = self.entry.get_text()
            # Text inserted at either edge need not inherit an existing tag.
            if self.task["done"]:
                self.entry.sync_completion(True)
            self.entry.queue_resize()
            self.window.queue_save(tasks=self.window.tasks)

    def _toggle(self, check):
        if self.task is not None:
            done = check.get_active()
            self.task.update(done=done, completed=int(time.time()) if done else 0)
            self._decorate()
            self.window.app.session.event("task_completed" if done else "task_reopened")
            self.window.save_tasks(refresh=self.window.hide_done or self.window.task_sort == "status")
