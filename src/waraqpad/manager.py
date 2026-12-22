"""A searchable, keyboard-accessible overview independent of the note windows."""
from datetime import datetime

from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from . import APP_ID
from .app import ERRORS
from .i18n import _, ROOT
from .store import select

VERTICAL = Gtk.Orientation.VERTICAL
SORT = ("updated", "created", "title", "priority")


def icon_button(icon, title, callback):
    button = Gtk.Button(icon_name=icon, tooltip_text=title, css_classes=["flat"],
                        valign=Gtk.Align.CENTER)
    button.update_property([Gtk.AccessibleProperty.LABEL], [title])
    button.connect("clicked", lambda *_: callback())
    return button


def inset(widget, horizontal=18, vertical=12):
    widget.set_margin_start(horizontal)
    widget.set_margin_end(horizontal)
    widget.set_margin_top(vertical)
    widget.set_margin_bottom(vertical)
    return widget


def label(text, *styles):
    return Gtk.Label(label=text, xalign=0, css_classes=list(styles), single_line_mode=True,
                     ellipsize=Pango.EllipsizeMode.END, max_width_chars=48)


def logo(size):
    icon = Gtk.Image(icon_name=APP_ID, pixel_size=size)
    if ROOT.name == "src":
        icon.set_from_file(str(ROOT.parent / "assets" / (APP_ID + ".svg")))
        icon.set_pixel_size(size)
    return icon


def thumbnail(color):
    rgb = bytes.fromhex(color[1:])
    texture = Gdk.MemoryTexture.new(1, 1, Gdk.MemoryFormat.R8G8B8, GLib.Bytes.new(rgb), 3)
    panel = Gtk.Overlay(valign=Gtk.Align.CENTER, width_request=40, height_request=40,
                        overflow=Gtk.Overflow.HIDDEN, css_classes=["preview"])
    panel.set_child(Gtk.Image(paintable=texture, pixel_size=40))
    stripes = Gtk.Box(orientation=VERTICAL, spacing=5)
    for i in range(3):
        stripes.append(Gtk.Box(css_classes=["preview-line"], margin_end=7 if i == 2 else 0))
    panel.add_overlay(inset(stripes, 8, 12))
    return panel


class Manager(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=_("Notes Manager"), default_width=870,
                         default_height=590, width_request=360, height_request=360)
        self.add_css_class("waraq-manager")
        self.app = app
        self.source = 0
        self.filters_updating = False
        self.selected = set()
        self.results = []
        self.limit = 80
        self.views = {
            "all": (_("All notes"), "view-grid-symbolic"),
            "visible": (_("Visible"), "view-reveal-symbolic"),
            "hidden": (_("Hidden"), "view-conceal-symbolic"),
            "starred": (_("Starred"), "starred-symbolic"),
            "archived": (_("Archived"), "folder-symbolic"),
            "trash": (_("Trash"), "user-trash-symbolic"),
        }
        self.view = "all"
        self.overlay = Adw.ToastOverlay()
        self.split = Adw.OverlaySplitView(min_sidebar_width=210, max_sidebar_width=260,
                                          sidebar_width_fraction=.27)
        self.set_content(self.overlay)
        self.overlay.set_child(self.split)
        self.split.set_sidebar(self.sidebar())
        self.split.set_content(self.content_panel())
        bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 690sp"))
        bp.add_setter(self.split, "collapsed", True)
        bp.add_setter(self.toggle, "visible", True)
        self.add_breakpoint(bp)
        for name, key, callback in [
            ("search", "<Control>f", self.search.grab_focus),
            ("close", "<Control>w", self.close),
            ("select", "<Control>e", lambda: self.multi.set_active(not self.multi.get_active())),
        ]:
            self.action(name, callback)
            app.set_accels_for_action("win." + name, [key])
        self.refresh()

    def action(self, name, callback):
        action = Gio.SimpleAction.new(name, None)
        action.connect("activate", lambda *_: callback())
        self.add_action(action)

    def sidebar(self):
        pane = Adw.ToolbarView(css_classes=["side"])
        header = Adw.HeaderBar()
        brand = Gtk.Box(spacing=9)
        brand.append(logo(26))
        brand.append(Gtk.Label(label="WARAQPAD", css_classes=["brand"]))
        header.set_title_widget(brand)
        pane.add_top_bar(header)
        stack = Gtk.Box(orientation=VERTICAL, spacing=8)
        self.nav = Gtk.ListBox(css_classes=["navigation-sidebar"], selection_mode=Gtk.SelectionMode.SINGLE)
        self.counts = {}
        for key, (title, icon) in self.views.items():
            box = Gtk.Box(spacing=10)
            box.append(Gtk.Image(icon_name=icon))
            box.append(Gtk.Label(label=title, hexpand=True, xalign=0))
            count = Gtk.Label(css_classes=["dim-label", "caption"])
            self.counts[key] = count
            box.append(count)
            self.nav.append(box)
        self.nav.select_row(self.nav.get_row_at_index(0))
        self.nav.connect("row-activated", self.navigate)
        stack.append(self.nav)
        stack.append(inset(Gtk.Separator(), 18, 3))
        self.group_filter = self.make_filter(_("All groups"))
        self.tag_filter = self.make_filter(_("All tags"))
        stack.append(inset(self.group_filter, 10, 0))
        stack.append(inset(self.tag_filter, 10, 0))
        pane.set_content(Gtk.ScrolledWindow(child=stack, hscrollbar_policy=Gtk.PolicyType.NEVER))
        prefs = Gtk.Button(child=Adw.ButtonContent(icon_name="preferences-system-symbolic",
                                                    label=_("Preferences")),
                           css_classes=["flat"], action_name="app.preferences")
        pane.add_bottom_bar(inset(prefs, 12, 12))
        return pane

    def make_filter(self, name):
        widget = Gtk.DropDown(model=Gtk.StringList.new([name]), enable_search=True,
                              tooltip_text=name, css_classes=["filter"])
        widget.connect("notify::selected", self.filter_changed)
        return widget

    def main_menu(self):
        from . import dialogs
        menu = Gio.Menu()
        for items in [
            [("show-all", _("Open matching notes"), lambda: self.batch(False)),
             ("hide-all", _("Hide matching notes"), lambda: self.batch(True))],
            [("backup", _("Create local backup"), self.backup),
             ("restore", _("Restore backup…"), lambda: dialogs.choose(self, "restore")),
             ("export", _("Export JSON…"), lambda: dialogs.choose(self, "export")),
             ("import", _("Import JSON…"), lambda: dialogs.choose(self, "import"))],
            [("session", _("Test session"), lambda: dialogs.recorder(self)),
             ("diagnostics", _("Save diagnostics…"), lambda: dialogs.choose(self, "diagnostics")),
             ("help", _("Shortcuts and windows"), lambda: dialogs.shortcuts(self)),
             ("about", _("About WARAQPAD"), lambda: dialogs.about(self))],
        ]:
            section = Gio.Menu()
            for name, title, callback in items:
                self.action(name, callback)
                section.append(title, "win." + name)
            menu.append_section(None, section)
        menu.append(_("Quit"), "app.quit")
        return menu

    def recording_status(self):
        self.title_label.set_subtitle(_("Recording locally") if self.app.session.recording else "")

    def content_panel(self):
        pane = Adw.ToolbarView()
        header = Adw.HeaderBar()
        self.toggle = icon_button("sidebar-show-symbolic", _("Show sidebar"),
                                  lambda: self.split.set_show_sidebar(True))
        self.toggle.set_visible(False)
        header.pack_start(self.toggle)
        self.title_label = Adw.WindowTitle()
        self.recording_status()
        header.set_title_widget(self.title_label)
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text=_("Main menu"),
                                       menu_model=self.main_menu()))
        header.pack_end(Gtk.Button(child=Adw.ButtonContent(icon_name="list-add-symbolic",
                                                            label=_("New note")),
                                   action_name="app.new", css_classes=["suggested-action"]))
        pane.add_top_bar(header)
        self.banner = Adw.Banner(button_label=_("Review"))
        self.banner.connect("button-clicked", self.review)
        pane.add_top_bar(self.banner)
        controls = Gtk.Box(spacing=8)
        self.search = Gtk.SearchEntry(placeholder_text=_("Search notes and tasks"), hexpand=True)
        self.search.connect("search-changed", self.filter_changed)
        controls.append(self.search)
        self.sort = Gtk.DropDown.new_from_strings([_("Last edited"), _("Created"), _("Title"), _("Priority")])
        self.sort.set_tooltip_text(_("Sort by"))
        self.sort.connect("notify::selected", self.filter_changed)
        controls.append(self.sort)
        self.multi = Gtk.ToggleButton(icon_name="selection-mode-symbolic", tooltip_text=_("Select notes"))
        self.multi.connect("toggled", self.filter_changed)
        controls.append(self.multi)
        pane.add_top_bar(inset(controls, 16, 10))
        self.container = Gtk.Box(orientation=VERTICAL, spacing=12, vexpand=True)
        self.container.set_margin_top(4)
        self.container.set_margin_bottom(16)
        self.listbox = Gtk.ListBox(css_classes=["boxed-list", "note-list"],
                                   selection_mode=Gtk.SelectionMode.NONE)
        self.listbox.connect("row-activated", self.activate_row)
        self.container.append(self.listbox)
        self.more = Gtk.Button(label=_("Show more"), halign=Gtk.Align.CENTER)
        self.more.connect("clicked", self.show_more)
        self.container.append(self.more)
        self.empty = Adw.StatusPage(vexpand=True, css_classes=["compact"])
        self.empty.set_child(Gtk.Button(label=_("New note"), css_classes=["pill", "suggested-action"],
                                        halign=Gtk.Align.CENTER, action_name="app.new"))
        self.container.append(self.empty)
        self.scroll = Gtk.ScrolledWindow(child=inset(self.container, 16, 0),
                                         hscrollbar_policy=Gtk.PolicyType.NEVER)
        pane.set_content(self.scroll)
        self.bar = Gtk.Box(spacing=8, css_classes=["select-bar"], halign=Gtk.Align.CENTER)
        self.n_selected = Gtk.Label()
        self.bar.append(self.n_selected)
        for title, hide in [(_("Open"), False), (_("Hide"), True)]:
            button = Gtk.Button(label=title)
            button.connect("clicked", lambda b, hidden=hide: self.batch(hidden, True))
            self.bar.append(button)
        pane.add_bottom_bar(self.bar)
        return pane

    def navigate(self, box, row):
        self.view = list(self.views)[row.get_index()]
        if self.split.get_collapsed():
            self.split.set_show_sidebar(False)
        self.filter_changed()

    def filter_changed(self, *_args):
        if self.filters_updating:
            return
        self.limit = 80
        self.selected.clear()
        self.scroll.get_vadjustment().set_value(0)
        self.queue_refresh()

    def queue_refresh(self):
        if not self.source:
            self.source = GLib.timeout_add(90, self.refresh)

    def dispose_sources(self):
        if self.source:
            GLib.source_remove(self.source)
            self.source = 0

    def detach(self):
        # Break native signal cycles after the last close animation.
        self.dispose_sources()
        self.set_focus(None)
        self.set_content(None)
        for name in self.list_actions():
            self.remove_action(name)
        self.counts.clear()
        self.results.clear()
        for name, child in list(vars(self).items()):
            if isinstance(child, Gtk.Widget):
                delattr(self, name)
        return False

    def show_more(self, *_args):
        self.limit += 80
        self.queue_refresh()

    def update_filter(self, dropdown, items):
        model = dropdown.get_model()
        values = sorted(set(filter(bool, items)), key=str.casefold)
        current = dropdown.get_selected_item().get_string() if dropdown.get_selected() else ""
        if values != [model.get_string(i) for i in range(1, len(model))]:
            model.splice(1, len(model) - 1, values)
            dropdown.set_selected(values.index(current) + 1 if current in values else 0)
        dropdown.set_sensitive(bool(values))
        return current if current in values else ""

    def refresh(self):
        self.source = 0
        try:
            notes = self.app.store.overview(bool(self.search.get_text().strip()))
        except ERRORS as error:
            self.app.report(error, _("Unable to read the notes database."), parent=self)
            return False
        self.filters_updating = True
        group = self.update_filter(self.group_filter, (n.group for n in notes))
        tag = self.update_filter(self.tag_filter, (t.strip() for n in notes for t in n.tags.split(",")))
        self.filters_updating = False
        counts = dict.fromkeys(self.views, 0)
        for note in notes:
            counts[note.state] += 1
            if note.state in ("visible", "hidden"):
                counts["all"] += 1
                counts["starred"] += int(note.starred)
        for key, count in counts.items():
            self.counts[key].set_label(str(count))
        self.title_label.set_title(self.views[self.view][0])
        query = self.search.get_text()
        self.results = select(notes, self.view, query, SORT[self.sort.get_selected()], group, tag)
        active = self.view not in ("archived", "trash")
        self.multi.set_sensitive(active)
        for action in ("show-all", "hide-all"):
            self.lookup_action(action).set_enabled(active and bool(self.results))
        self.bar.set_visible(active and self.multi.get_active())
        self.selected.intersection_update(n.id for n in self.results)
        self.update_selected()
        self.banner.set_title(_("Reminders due · {count}").format(count=len(self.app.due)))
        self.banner.set_revealed(bool(self.app.due))
        self.listbox.remove_all()
        for note in self.results[:self.limit]:
            self.listbox.append(self.make_row(note))
        self.listbox.set_visible(bool(self.results))
        self.more.set_visible(len(self.results) > self.limit)
        self.empty.set_visible(not self.results)
        if not self.results:
            welcome = not notes and self.view == "all" and not query
            self.empty.set_title(_("A place for your thoughts") if welcome else _("No notes here"))
            if welcome:
                self.empty.set_paintable(logo(96).get_paintable())
                if not self.empty.get_paintable():
                    self.empty.set_icon_name(APP_ID)
            else:
                self.empty.set_icon_name("system-search-symbolic" if query else self.views[self.view][1])
            self.empty.set_description(_("Write a note, add tasks or set a reminder.") if welcome
                                       else _("Try another filter or search.") if group or tag or query else "")
            self.empty.get_child().set_visible(welcome)
        return False

    def make_row(self, note):
        key = note.id
        row = Gtk.ListBoxRow()
        row.key = key
        box = Gtk.Box(spacing=10)
        row.set_child(box)
        if self.bar.get_visible():
            row.check = Gtk.CheckButton(active=key in self.selected, tooltip_text=_("Select note"))
            row.check.connect("toggled", self.check_row, key)
            box.append(row.check)
        box.append(thumbnail(note.color))
        text = Gtk.Box(orientation=VERTICAL, hexpand=True, spacing=3)
        text.append(label(note.heading or _("Untitled"), "row-title"))
        lines = note.body.strip()[:260].splitlines()
        preview = " ".join(lines if note.title.strip() else lines[1:])
        if preview:
            text.append(label(preview, "dim-label", "summary"))
        details = []
        if note.priority:
            details.append([None, _("Medium"), _("High")][note.priority])
        if note.tasks:
            details.append(f"✓ \u2066{sum(t['done'] for t in note.tasks)}/{len(note.tasks)}\u2069")
        if note.reminder:
            details.append("◷ " + datetime.fromtimestamp(note.reminder).strftime("%d/%m %H:%M"))
        details.extend(filter(None, (note.group, note.tags)))
        details.append(datetime.fromtimestamp(note.updated).strftime("%Y-%m-%d"))
        text.append(label("  ·  ".join(details), "caption", "dim-label"))
        box.append(text)
        if note.state in ("visible", "hidden"):
            star = icon_button("starred-symbolic" if note.starred else "non-starred-symbolic",
                               _("Unstar") if note.starred else _("Star"),
                               lambda: self.app.set_metadata(key, starred=not note.starred))
            if note.starred:
                star.add_css_class("pin-active")
            box.append(star)
            if note.state == "visible":
                box.append(icon_button("view-reveal-symbolic", _("Hide"),
                                       lambda: self.app.transition(key, "hidden")))
            else:
                box.append(icon_button("view-conceal-symbolic", _("Open"),
                                       lambda: self.app.present_note(key)))
        else:
            box.append(icon_button("edit-undo-symbolic", _("Restore"),
                                   lambda: self.app.transition(key, "hidden")))
        box.append(self.row_menu(key, note.state))
        return row

    def row_menu(self, key, state):
        popover = Gtk.Popover()
        items = Gtk.Box(orientation=VERTICAL, spacing=2)
        popover.set_child(items)

        def option(title, callback):
            button = Gtk.Button(child=Gtk.Label(label=title, xalign=0), css_classes=["flat"])
            button.connect("clicked", lambda b: (b.get_ancestor(Gtk.Popover).popdown(), callback()))
            items.append(button)

        if state in ("visible", "hidden"):
            option(_("Reminder…"), lambda: self.app.edit_reminder(key))
            option(_("Duplicate"), lambda: self.app.duplicate(key))
            option(_("Archive"), lambda: self.app.transition(key, "archived"))
        if state == "trash":
            option(_("Delete permanently…"), lambda: self.purge(key))
        else:
            option(_("Move to trash"), lambda: self.app.transition(key, "trash"))
        return Gtk.MenuButton(icon_name="view-more-symbolic", popover=popover, css_classes=["flat"],
                              tooltip_text=_("Note actions"), valign=Gtk.Align.CENTER)

    def activate_row(self, box, row):
        if self.bar.get_visible():
            row.check.set_active(not row.check.get_active())
        elif self.view in ("trash", "archived"):
            self.app.transition(row.key, "visible")
        else:
            self.app.present_note(row.key)

    def check_row(self, button, key):
        (self.selected.add if button.get_active() else self.selected.discard)(key)
        self.update_selected()

    def update_selected(self):
        self.n_selected.set_label(_("Selected · {count}").format(count=len(self.selected)))

    def batch(self, hide, selected_only=False):
        keys = [n.id for n in self.results if not selected_only or n.id in self.selected]
        def apply():
            for key in keys:
                if hide:
                    self.app.transition(key, "hidden")
                else:
                    self.app.present_note(key)
            self.multi.set_active(False)
        if len(keys) > 25 and not hide:
            from .dialogs import confirm
            confirm(self, _("Open {count} windows?").format(count=len(keys)),
                    _("Large batches can use considerable memory."), _("Open"), apply)
        else:
            apply()

    def review(self, *_args):
        from .dialogs import review
        if self.app.due:
            review(self, self.app.due[0])

    def purge(self, key):
        from .dialogs import confirm
        def apply():
            try:
                self.app.store.purge(key)
                self.queue_refresh()
            except ERRORS as error:
                self.app.report(error)
        confirm(self, _("Delete permanently?"), _("This note cannot be recovered from the trash."),
                _("Delete"), apply, destructive=True)

    def toast(self, title):
        self.overlay.add_toast(Adw.Toast(title=title))

    def backup(self):
        if not self.app.flush():
            return
        try:
            name = self.app.backup()
            self.toast(_("Backup saved · {name}").format(name=name))
        except ERRORS as error:
            self.app.report(error)
