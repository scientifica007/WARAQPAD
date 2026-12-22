"""WP-BUG-001. Verify actual GTK ink and full tag coverage against task state."""
import os
from pathlib import Path
import re
import sys
import traceback

root = Path(os.environ["WARAQ_TEST_PROFILE"])
assert root == Path.home() and root != Path("/") and os.environ["WAYLAND_DISPLAY"] == "wayland-waraq-test"
assert all(root in Path(os.environ[k]).parents for k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME"))

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk
from waraqpad import VERSION
from waraqpad.app import WaraqPad
from waraqpad.paths import Paths
from waraqpad.taskrow import TaskRow

lang, step, release = sys.argv[1:]
assert release == "source" or VERSION == release
paths = Paths()
if step == "exercise":
    assert not paths.db.exists()
    paths.save({"language": lang, "theme": "light"})
else:
    assert step == "restart" and paths.db.is_file()
app = WaraqPad(paths)
output = Path("build/wp001") / release
output.mkdir(parents=True, exist_ok=True)
texts = [
    "مراجعة عيّنات الألوان ومطابقة العناوين العربية مع النسخة الفرنسية قبل الطباعة",
    "Vérifier les couleurs et les marges",
    "Check the page numbers\nReview the final PDF",
    "إعداد PDF · Réunion 10:30",
    "Finished",
    "Clôturer",
]


def snapshot(widget):
    paintable = Gtk.WidgetPaintable.new(widget)
    snap = Gtk.Snapshot()
    paintable.snapshot(snap, widget.get_width(), widget.get_height())
    node = snap.to_node()
    assert node is not None
    return widget.get_native().get_renderer().render_texture(node, None)


def capture(window, name):
    assert snapshot(window).save_to_png(str(output / f"{lang}-{name}.png"))


def check_ink(view, done):
    # The unfocused task background is transparent. A continuous horizontal
    # stroke is wider than the individual glyphs in these fixed fixtures.
    image = snapshot(view)
    downloader = Gdk.TextureDownloader.new(image)
    downloader.set_format(Gdk.MemoryFormat.R8G8B8A8)
    pixels, stride = downloader.download_bytes()
    alpha = pixels.get_data()[3::4]
    assert (140 <= max(alpha) <= 180 if done else max(alpha) > 230), max(alpha)
    bands = []
    for y in range(image.get_height()):
        line = alpha[y * (stride // 4):y * (stride // 4) + image.get_width()]
        if re.search(rb"[\x25-\xff]{40,}", line):
            # Adjacent pixels and runs in different fonts can share one line.
            if not bands or y - bands[-1] > 5:
                bands.append(y)
    it = view.get_buffer().get_start_iter()
    lines = 1
    while view.forward_display_line(it):
        lines += 1
    assert len(bands) == (lines if done else 0), (view.get_text(), done, lines, bands)
    return lines


def check_binding(row):
    task = row.task
    buf = row.entry.get_buffer()
    assert row.check.get_active() == row.entry.has_css_class("completed") == task["done"]
    assert row.entry.get_text() == task["text"]
    # Every character, including the last one and the newline, must match.
    it = buf.get_start_iter()
    while not it.is_end():
        assert [tag.props.strikethrough for tag in it.get_tags()] == ([True] if task["done"] else [])
        it.forward_char()


def rows(w):
    result = []
    child = w.task_view.get_first_child()
    while child:
        row = child.get_first_child()
        if isinstance(row, TaskRow) and row.task is not None:
            result.append(row)
        child = child.get_next_sibling()
    return result


def check_all(w, ink=False):
    bound = rows(w)
    assert len(bound) == w.task_model.get_n_items()
    for index, row in enumerate(bound):
        assert row.task is w.task_model.get_item(index).data
        if ink:
            lines = check_ink(row.entry, row.task["done"])
            if row.task["text"] in (texts[0], texts[2]):
                assert lines >= 2
        check_binding(row)


def checks():
    yield 150
    if step == "restart":
        note, = app.store.all()
        assert [t["done"] for t in note.tasks] == [False, True, False, True, False, True]
        assert note.tasks[1]["text"].endswith("Final review") and note.tasks[0]["text"].startswith("تحديث")
        assert all(bool(t["completed"]) == t["done"] for t in note.tasks)
        w = app.editors[note.id]
        yield 430
        assert w.tasks == note.tasks
        check_all(w, ink=True)
        capture(w, "restart")
        print("PASS", VERSION, lang, "new process, SQLite and rendered state")
        return

    data = [dict(text=t, done=i % 2 == 0, completed=1700000000 if i % 2 == 0 else 0,
                 due=f"2027-02-{10-i:02}" if i in (0, 2) else "", priority=i % 3) for i, t in enumerate(texts)]
    key = app.store.create(title="تجربة إنجاز المهام", width=484, height=730,
                           layout="tasks", tasks=data).id
    app.present_note(key)
    w = app.editors[key]
    yield 430
    assert w.get_direction() == (Gtk.TextDirection.RTL if lang == "ar" else Gtk.TextDirection.LTR)
    # Start with both states. The first reversal reliably exposes RC2's stale
    # line-through even though its checkbox and opacity are both correct.
    for turn in range(5):
        for row in rows(w):
            row.check.set_active(not row.check.get_active())
        yield 140
        if turn == 0:
            capture(w, "toggle")
        check_all(w, ink=True)
        assert app.store.get(key).tasks == w.tasks

    # Exercise the same six rows across theme changes, including a dark
    # sheet with light ink. The paper color is independent of the theme.
    w.appearance.popup()
    yield 200
    w.appearance.popdown()
    for theme, paper in (("dark", "#34363c"), ("light", "#fff2b3")):
        app.settings["theme"] = theme
        app.apply_theme()
        w.swatches[paper].emit("clicked")
        yield 400
        assert Adw.StyleManager.get_default().get_dark() == (theme == "dark")
        check_all(w, ink=True)
        for done in (True, False):
            for row in rows(w):
                row.check.set_active(done)
                check_binding(row)
            yield 210
            check_all(w, ink=True)
            stored = app.store.get(key).tasks
            assert stored == w.tasks and all(t["done"] == bool(t["completed"]) == done for t in stored)
            capture(w, theme + ("-done" if done else "-pending"))

    for i, row in enumerate(rows(w)):
        row.check.set_active(bool(i % 2))
    yield 180
    check_all(w, ink=True)

    pending, completed = rows(w)[:2]
    for row in (pending, completed):
        buf = row.entry.get_buffer()
        buf.begin_user_action()
        buf.insert(buf.get_start_iter(), "تحديث · ")
        buf.insert(buf.get_end_iter(), "\nFinal review")
        buf.end_user_action()
        check_binding(row)
        buf.undo()
        check_binding(row)
        buf.redo()
        check_binding(row)
        # A pasted foreign tag must not override the decoration.
        other = buf.create_tag(None, strikethrough=not row.task["done"])
        buf.apply_tag(other, *buf.get_bounds())
        check_binding(row)
    yield 230
    check_all(w, ink=True)
    original = pending.task
    detached = pending.entry.get_buffer()
    for task in (completed.task, original, completed.task, original):
        pending.bind(task)
        check_binding(pending)
        yield 100
        check_ink(pending.entry, task["done"])
    detached.insert_at_cursor("Delayed edit")
    check_all(w, ink=True)
    assert w.tasks[0]["text"].startswith("تحديث") and "Delayed" not in w.tasks[0]["text"]

    w.move_task(original, 1)
    yield 180
    assert w.tasks[1] is original
    check_all(w, ink=True)
    w.move_task(original, -1)
    yield 180
    for mode in ("status", "priority", "due", "manual"):
        w.set_task_sort(mode)
        yield 150
        check_all(w, ink=True)
        if mode == "status":
            assert [r.task["done"] for r in rows(w)] == [False] * 3 + [True] * 3
            capture(w, "sorted-after-reuse")
    times = [t["completed"] for t in w.tasks]
    w.set_hide_done(True)
    yield 160
    assert len(rows(w)) == 3 and all(not row.task["done"] for row in rows(w))
    check_all(w, ink=True)
    w.set_hide_done(False)
    yield 160
    check_all(w, ink=True)
    assert [t["completed"] for t in w.tasks] == times

    w.buffer.set_text("Programme · جدول")
    w.set_default_size(810, 730)
    yield 240
    for mode in ("classic", "split", "text", "right", "left", "smart", "tasks"):
        w.set_layout(mode)
        yield 170
        assert w.layout == mode
        if mode == "text":
            assert not w.task_box.get_visible()
        else:
            assert w.task_box.get_visible()
            check_all(w)
    w.set_default_size(484, 730)
    yield 300
    check_all(w, ink=True)
    w.close()
    assert key not in app.editors
    app.present_note(key)
    yield 420
    w = app.editors[key]
    check_all(w, ink=True)
    assert app.store.get(key).tasks == w.tasks
    capture(w, "reopen")
    print("PASS", VERSION, lang, "toggle, ink, dark/light, edit, reuse, reorder, sort, filter, layouts, reopen")


failed = False
steps = checks()


def fail(*exc):
    global failed
    failed = True
    traceback.print_exception(*exc)
    app.quit()


def tick():
    try:
        GLib.timeout_add(next(steps), tick)
    except StopIteration:
        app.quit_safely()
    except Exception:
        fail(*sys.exc_info())
    return False


sys.excepthook = fail
GLib.timeout_add(120, tick)
status = app.run(["waraqpad", "--manager"])
sys.exit(1 if failed else status)
