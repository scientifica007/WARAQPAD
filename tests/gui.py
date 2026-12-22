"""Real GTK integration on a disposable display. Run with scripts/wayland-test.sh."""
import gc
import json
import weakref
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback

os.environ.setdefault("GSK_RENDERER", "cairo")
import gi
gi.require_version('Adw', '1')
gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
from gi.repository import Adw, Gdk, GLib, Gtk
from waraqpad.app import WaraqPad
from waraqpad.paths import Paths
from waraqpad import diagnostics, dialogs
from waraqpad.editor import palette, _light, text_color

root = Path(os.environ["WARAQ_TEST_PROFILE"])
assert root == Path.home() and root in Paths().data.parents
assert "wayland" in type(Gdk.Display.get_default()).__name__.lower()
lang = os.environ.get("WARAQ_TEST_LANG", "en")
paths = Paths()
paths.save(dict(language=lang))
app = WaraqPad(paths)
errors = []
images = Path("build/screens")
images.mkdir(exist_ok=True, parents=True)


def capture(window, name):
    paintable = Gtk.WidgetPaintable.new(window)
    width, height = window.get_width(), window.get_height()
    snapshot = Gtk.Snapshot()
    paintable.snapshot(snapshot, width, height)
    node = snapshot.to_node()
    texture = window.get_renderer().render_texture(node, None)
    assert texture.save_to_png(str(images / f"{name}-{lang}.png"))


def children(widget):
    child = widget.get_first_child()
    while child:
        yield child
        yield from children(child)
        child = child.get_next_sibling()


def checks():
    yield 500
    m = app.manager
    assert m and m.get_mapped()
    assert (m.get_direction() == Gtk.TextDirection.RTL) == (lang == "ar")
    capture(m, "welcome")
    assert app.get_accels_for_action("app.new") and app.get_accels_for_action("win.search")
    assert m.activate_action("win.search", None)
    assert m.get_focus().is_ancestor(m.search)
    for color, _ in palette():
        shades = sorted((_light(text_color(color, color)), _light(color)))
        assert (shades[1] + .05) / (shades[0] + .05) >= 4.5
    app.activate_action("new", None)
    yield 220
    w = next(iter(app.editors.values()))
    key = w.note_id
    title = {"en":"Field notes", "fr":"Notes de terrain", "ar":"ملاحظات ميدانية"}[lang]
    body = "Rabat · 10:30\nمراجعة الملاحظات مع الفريق\nRésumé de la réunion"
    w.title_entry.set_text(title)
    w.buffer.set_text(body)
    w.set_default_size(408, 402)
    yield 600
    note = app.store.get(key)
    assert note.body == body and note.title == title, "autosave"
    print("saved size", note.width, note.height, flush=True)
    assert note.width == 408 and note.height == 402
    assert w.get_direction() == m.get_direction()
    w.buffer.place_cursor(w.buffer.get_start_iter())
    w.get_clipboard().set("Plain <b>ملف</b>")
    w.buffer.paste_clipboard(w.get_clipboard(), None, True)
    yield 250
    assert w.buffer.get_text(*w.buffer.get_bounds(), True) == "Plain <b>ملف</b>" + body
    w.buffer.undo()
    w.buffer.select_range(*w.buffer.get_bounds())
    w.activate_action("win.bullets", None)
    assert w.buffer.get_text(*w.buffer.get_bounds(), True).startswith("•")
    w.buffer.undo()
    assert w.buffer.get_text(*w.buffer.get_bounds(), True) == body
    w.buffer.redo()
    w.buffer.undo()
    w.buffer.place_cursor(w.buffer.get_end_iter())
    w.activate_action("win.task", None)
    yield 180
    row = next(child for child in children(w.task_view) if hasattr(child, "check"))
    row.entry.set_text("Relire le compte rendu")
    row.check.set_active(True)
    yield 420
    assert app.store.get(key).tasks[0]["completed"]
    assert app.store.get(key).tasks[0]["text"] == "Relire le compte rendu"
    row.check.set_active(False)
    w.star_button.emit("clicked")
    w.details(w.tasks[0])
    yield 300
    task_dialog = w.get_visible_dialog()
    due = next(widget for widget in children(task_dialog) if isinstance(widget, Gtk.Entry))
    due.set_text("2026-02-30")
    assert not task_dialog.get_response_enabled("apply")
    due.set_text("2027-02-10")
    assert task_dialog.get_response_enabled("apply")
    task_dialog.emit("response", "apply")
    task_dialog.force_close()
    yield 320
    assert app.store.get(key).tasks[0]["due"] == "2027-02-10"
    yield 450
    assert app.store.get(key).starred and not app.store.get(key).tasks[0]["done"]
    capture(w, "note")
    w.appearance.popup()
    yield 250
    w.swatches["#34363c"].emit("clicked")
    w.spin.set_value(17)
    w.appearance.popdown()
    yield 400
    capture(w, "gray")
    assert app.store.get(key).size == 17 and w.color == "#34363c"
    w.maximize()
    yield 500
    assert w.is_maximized()
    w.unmaximize()
    yield 500
    assert not w.is_maximized()
    print("restored size", w.get_default_size(), flush=True)
    w.activate_action("win.toggle-toolbar", None)
    assert not w.toolbar.get_visible()
    w.activate_action("win.toggle-toolbar", None)
    w.details()
    yield 300
    assert w.get_visible_dialog()
    w.get_visible_dialog().force_close()
    yield 350
    app.edit_reminder(key)
    yield 400
    dialog = w.get_visible_dialog()
    assert dialog
    capture(w, "reminder")
    next(b for b in children(dialog) if isinstance(b, Gtk.Button) and
         b.has_css_class("suggested-action")).emit("clicked")
    yield 350
    assert app.store.get(key).reminder > time.time()
    app.set_metadata(key, reminder=int(time.time())+1, repeat="daily")
    yield 2200
    assert app.due == [key]
    app.snooze(key)
    assert not app.due and app.store.get(key).reminder > time.time()+590
    assert app.store.get(key).anchor < app.store.get(key).reminder
    app.set_metadata(key, reminder=int(time.time())-90000, anchor=0)
    assert app.due
    app.acknowledge(key)
    assert not app.due and app.store.get(key).reminder > time.time()
    app.set_metadata(key, reminder=0, repeat="none", anchor=0)
    w.close()
    assert key not in app.editors and app.store.get(key).state == "hidden"
    app.present_note(key)
    w = app.editors[key]
    assert w.get_default_size() == (408, 402)
    assert w.buffer.get_text(*w.buffer.get_bounds(), True) == body
    app.duplicate(key)
    assert len(app.editors) == 2
    copy = max(app.editors)
    app.transition(copy, "trash")
    assert copy not in app.editors
    app.transition(copy, "hidden")
    app.transition(copy, "archived")
    assert app.store.get(copy).state == "archived"
    for title, color, group in [("قراءة الأسبوع", "#cbe6ff", "Book club"),
                                 ("Marché du dimanche", "#cbeed6", "Weekend"),
                                 ("Project sketches", "#fff2b3", "Studio")]:
        app.store.create(title=title, color=color, tags="été, work", group=group, state="hidden")
    app.changed()
    yield 420
    capture(m, "manager")
    assert len(m.results) == 4
    m.group_filter.set_selected(1)
    yield 220
    assert len(m.results) == 1
    m.group_filter.set_selected(0)
    m.tag_filter.set_selected(1)
    yield 220
    assert len(m.results) == 3
    m.tag_filter.set_selected(0)
    m.search.set_text("résumé")
    yield 550
    assert len(m.results) == 1
    m.search.set_text("")
    m.sort.set_selected(2)
    m.multi.set_active(True)
    yield 550
    m.listbox.get_row_at_index(0).check.set_active(True)
    m.listbox.get_row_at_index(1).check.set_active(True)
    assert len(m.selected) == 2
    m.batch(False, True)
    yield 350
    assert len(app.editors) >= 2
    diag = diagnostics.report(app)
    assert diag['display'] == 'wayland' and diag['notes'] == 5
    assert all(s not in json.dumps(diag, ensure_ascii=False) for s in
               ["Rabat", "الفريق", "terrain", "Studio", str(root)])
    m.backup()
    assert list(paths.backups.glob("*.sqlite3"))
    app.preferences()
    yield 350
    top = app.get_active_window()
    assert top.get_visible_dialog()
    top.get_visible_dialog().force_close()
    yield 350
    app.settings["theme"] = "dark"
    app.apply_theme()
    yield 500
    capture(m, "dark")
    m.close()
    ref = weakref.ref(m)
    del m
    yield 350
    gc.collect()
    assert ref() is None, "closed manager remained alive"
    assert app.manager is None and app.editors
    child = subprocess.Popen(["./waraqpad", "--manager"])
    yield 950
    assert child.poll() == 0 and app.manager and app.manager.get_mapped()
    m = app.manager
    dialogs.shortcuts(m)
    yield 320
    m.get_visible_dialog().force_close()
    yield 350
    dialogs.about(m)
    yield 350
    m.get_visible_dialog().force_close()
    yield 350
    m.set_default_size(440, 470)
    yield 400
    assert m.split.get_collapsed()
    capture(m, "compact")
    app.new_note()
    yield 220
    last = max(app.editors)
    edge = app.editors[last]
    edge.buffer.set_text("Écrire • ملاحظة 123\n" * 6000)
    yield 650
    assert len(app.store.get(last).body) > 100000
    edge.buffer.insert_at_cursor("Final")
    edge.close()
    assert app.store.get(last).body.endswith("Final")
    app.new_note()
    failed = app.editors[max(app.editors)]
    failed.buffer.set_text("Pending")
    real_update = app.store.update

    def full(*args, **kwargs):
        raise OSError("Disk full")

    app.store.update = full
    failed.close()
    assert failed.note_id in app.editors and failed.get_visible()
    app.store.update = real_update
    yield 250
    active = app.get_active_window()
    if active.get_visible_dialog():
        active.get_visible_dialog().force_close()
    yield 350
    failed.close()
    assert app.store.get(failed.note_id).body == "Pending"
    print("PASS GUI", lang, diag["display"], diag["dependencies"], flush=True)


def failure(*exc):
    traceback.print_exception(*exc)
    errors.append("failure")
    app.quit()


def tick():
    try:
        GLib.timeout_add(next(steps), tick)
    except StopIteration:
        app.quit_safely()
    except Exception:
        failure(*sys.exc_info())
    return False


steps = checks()
sys.excepthook = failure
GLib.timeout_add(200, tick)
result = app.run(["waraqpad", "--manager"])
sys.exit(1 if errors else result)
