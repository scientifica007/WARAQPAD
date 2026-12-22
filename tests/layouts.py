"""Synthetic layout, task, and session acceptance checks on private Wayland."""
import json
import os
from pathlib import Path
import sys
import time
import traceback

root = Path(os.environ["WARAQ_TEST_PROFILE"])
assert root == Path.home() and root in Path(os.environ["XDG_DATA_HOME"]).parents
os.environ.setdefault("GSK_RENDERER", "cairo")
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk
from waraqpad.app import WaraqPad
from waraqpad import diagnostics
from waraqpad.layout import layouts, ordered
from waraqpad.paths import Paths
from waraqpad.taskrow import TaskRow

language = os.environ.get("WARAQ_TEST_LANG", "ar")
rtl = language == "ar"
paths = Paths()
paths.save({"language": language, "theme": "light"})
app = WaraqPad(paths)
failed = []
images = Path("build/layout-screens")
images.mkdir(exist_ok=True, parents=True)

TITLE = {"ar": "تنظيم يوم العمل ومراجعة مهام الفريق للأسبوع القادم",
         "en": "A day in the studio", "fr": "La journée à l’atelier"}
BODY = {"ar": "برنامج اليوم\n\n• مراجعة الألوان قبل الطباعة\n• الاجتماع الساعة 10:30\n• إرسال ملف PDF للفريق",
        "en": "Studio notes\n\n• Indigo ink on cream paper\n• Review the proof at 10:30\n• Share a PDF with the team",
        "fr": "Notes de l’atelier\n\n• Encre indigo sur papier crème\n• Relire à 10:30\n• Envoyer le PDF à l’équipe"}
TASKS = {
    "ar": ["مراجعة النسخة الأولى من دليل الألوان وإضافة تعليقات فريق التصميم",
           "تجهيز عينات الورق لاجتماع الساعة 10:30",
           "التأكد من تنسيق النص العربي مع العناوين الفرنسية في ملف PDF",
           "مطابقة أرقام الصفحات مع الفهرس قبل إرسال النسخة النهائية للطباعة",
           "إعداد جدول المناوبات للأسبوع المقبل ومراجعة المواعيد مع الزملاء",
           "تحديث قائمة المواد اللازمة للورشة وتجميع الملاحظات في ملف واحد"],
    "en": ["Read through the first proof with the design team", "Prepare paper samples for the 10:30 review",
           "Check Arabic and French headings in the PDF", "Review page numbers against the index",
           "Make a plan for the afternoon workshop", "Share printing notes with the team"],
    "fr": ["Relire les épreuves avec l’équipe de création", "Préparer les échantillons pour la réunion de 10:30",
           "Vérifier les titres en arabe et en français dans le PDF", "Vérifier la pagination et l’index",
           "Organiser l’atelier de cet après-midi", "Transmettre les consignes d’impression à l’équipe"],
}


def tasks(n):
    return [dict(text=TASKS[language][i % 6] + (f" · {i + 1}" if i >= 6 else ""),
                 done=i < 2, completed=1700000000 if i < 2 else 0, priority=2 if i == 2 else 0,
                 due="2027-01-04" if i in (2, 6) else "") for i in range(n)]


def rows(window):
    child = window.task_view.get_first_child()
    while child:
        row = child.get_first_child()
        if isinstance(row, TaskRow):
            yield row
        child = child.get_next_sibling()


def capture(w, name):
    paintable = Gtk.WidgetPaintable.new(w)
    snapshot = Gtk.Snapshot()
    paintable.snapshot(snapshot, w.get_width(), w.get_height())
    node = snapshot.to_node()
    assert node is not None
    texture = w.get_renderer().render_texture(node, None)
    assert texture.save_to_png(str(images / f"{language}-{name}.png"))


def log(w):
    row = next(rows(w))
    print(w.layout, w.effective, 'width', w.get_width(), 'span', w.pane.props.max_position,
          'text', w.text_area.get_width(), w.text_area.get_height(),
          'list', w.task_area.get_width(), w.task_area.get_height(),
          'row', row.get_width(), row.get_height(), 'entry', row.entry.get_width(), row.entry.get_height(),
          'chars', len(row.entry.get_text()), 'ratio', w.split, flush=True)


def checks():
    yield 200
    app.session.start()
    stamp = int(time.time()) + 86000
    key = app.store.create(title=TITLE[language], tasks=tasks(11), width=490, height=580,
                           reminder=stamp, repeat="weekly").id
    app.present_note(key)
    w = app.editors[key]
    yield 530
    assert w.layout == "smart" and w.task_model.get_n_items() == 11
    log(w)
    capture(w, "smart-11")
    assert w.task_box.get_height() > w.pane.get_height() * .77
    assert next(rows(w)).entry.get_text() == tasks(11)[0]["text"]
    # Exercise the same position notification as a drag, including the
    # handoff from automatic to manual sizing. Close before the debounce.
    w.pane.set_position(round(w.pane.props.max_position * .32))
    assert w.layout == "split" and w.split == 32
    w.close()
    app.present_note(key)
    w = app.editors[key]
    yield 320
    assert w.layout == "split" and w.split == 32
    assert w.activate_action("win.layout", GLib.Variant("s", "classic"))
    yield 420
    log(w)
    capture(w, "classic-11")
    assert w.task_box.get_height() < w.pane.get_height() * .72
    w.set_layout("tasks")
    yield 300
    log(w)
    capture(w, "tasks-11")
    assert not w.text_area.get_visible() and w.title_entry.get_visible()
    assert w.task_box.get_height() == w.pane.get_height()
    w.set_layout("split")
    yield 320
    w.pane.set_position(round(.29 * w.pane.props.max_position))
    yield 430
    log(w)
    assert w.split == 29 and app.store.get(key).split == 29
    assert w.task_box.get_height() > w.pane.get_height() * .66
    w.buffer.set_text(BODY[language])
    yield 400
    capture(w, "split")
    w.set_layout("text")
    yield 280
    capture(w, "text")
    assert w.text_area.get_height() == w.pane.get_height()
    w.set_default_size(840, 540)
    yield 430
    for mode in ("left", "right", "smart"):
        w.set_layout(mode)
        yield 310
        log(w)
        capture(w, mode)
        x, _ = w.task_box.translate_coordinates(w.pane, 0, 0)
        assert (x < 1) == (mode == "left" or (mode == "smart" and rtl)), x
        assert w.pane.get_orientation() == Gtk.Orientation.HORIZONTAL
        assert app.store.get(key).reminder == stamp
        assert w.buffer.get_text(*w.buffer.get_bounds(), True) == BODY[language]
    w.set_layout("right")
    yield 200
    w.pane.set_position(round(w.pane.props.max_position * .43))
    yield 350
    assert w.split == 43
    w.set_default_size(365, 540)
    yield 480
    assert w.layout == "right" and w.effective == "split" and w.split == 43
    w.set_default_size(800, 560)
    yield 460
    assert w.effective == "right" and w.split == 43
    w.close()
    app.present_note(key)
    w = app.editors[key]
    yield 350
    assert w.layout == "right" and w.split == 43
    assert abs(w.pane.get_position() / w.pane.props.max_position - .43) < .01
    w.reset_split()
    w.set_task_sort("priority")
    yield 220
    assert w.task_model.get_item(0).data["priority"] == 2 and w.split == 50
    w.set_task_sort("due")
    assert w.task_model.get_item(0).data["due"]
    w.set_task_sort("status")
    assert not w.task_model.get_item(0).data["done"]
    w.set_task_sort("manual")
    assert w.tasks == tasks(11)
    w.set_hide_done(True)
    assert w.task_model.get_n_items() == 9 and w.tasks[0]["completed"] == 1700000000
    w.move_task(w.tasks[3], -1)
    yield 300
    assert w.tasks[2] == tasks(11)[3] and w.tasks[0] == tasks(11)[0]
    w.set_hide_done(False)
    w.set_layout("tasks")
    yield 320
    row = next(r for r in rows(w) if r.task is w.tasks[0])
    # Simulate completion of a clipboard request in a buffer from a recycled row.
    detached = row.entry.get_buffer()
    row.bind(w.tasks[1])
    detached.insert_at_cursor("Delayed clipboard delivery")
    assert row.entry.get_text() == w.tasks[1]["text"] == tasks(11)[1]["text"]
    row.bind(w.tasks[0])
    row.entry.set_text("Texte modifié • مراجعة")
    row.check.set_active(False)
    yield 430
    assert app.store.get(key).tasks[0]["text"] == "Texte modifié • مراجعة"
    w.set_layout("text")
    w.add_task()
    yield 380
    assert w.task_box.get_visible() and len(w.tasks) == 12
    assert w.tasks[-1]["text"] == ""
    new_row = next(r for r in rows(w) if r.task is w.tasks[-1])
    assert w.get_focus() is new_row.entry
    new_row.entry.set_text("New line")
    assert new_row.entry._key(None, Gdk.KEY_Up, 0, Gdk.ModifierType.CONTROL_MASK)
    yield 220
    target = next(r for r in rows(w) if r.task is w.tasks[-2])
    assert w.get_focus() is target.entry
    assert target.entry._key(None, Gdk.KEY_Up, 0, Gdk.ModifierType.ALT_MASK)
    yield 230
    assert w.tasks[-3] is target.task or w.tasks[-3]["text"] == tasks(11)[10]["text"]
    w.layout_button.popup()
    yield 320
    assert w.layout_button.get_popover() and w.layout_button.get_popover().get_visible()
    w.layout_button.popdown()
    w.add_task()
    w.set_task_sort("priority")
    w.close()
    for count in (1, 5, 20, 50, 100):
        key = app.store.create(title=TITLE[language], body=BODY[language], tasks=tasks(count),
                               layout="tasks", width=495, height=610,
                               color="#34363c" if count == 50 else "#cbe6ff").id
        if count == 50:
            app.settings["theme"] = "dark"
            app.apply_theme()
        app.present_note(key)
        w = app.editors[key]
        yield 460
        log(w)
        assert w.task_model.get_n_items() == count
        assert next(rows(w)).entry.get_height() > 24
        if count == 1:
            capture(w, "single")
            assert w.activate_action("win.hide-done", None)
            yield 180
            assert w.empty_tasks.get_visible() and not w.task_area.get_visible()
            w.empty_tasks.emit("clicked")
            yield 200
            assert not w.hide_done and w.tasks == tasks(1)
            row = next(rows(w))
            buf = row.entry.get_buffer()
            buf.select_range(buf.get_iter_at_offset(3), buf.get_iter_at_offset(10))
            buf.begin_user_action()
            buf.delete_selection(True, True)
            buf.insert_at_cursor("x" * 4097)
            buf.end_user_action()
            assert row.entry.get_text() == tasks(1)[0]["text"]
            assert buf.get_text(*buf.get_selection_bounds(), True) == tasks(1)[0]["text"][3:10]
            assert row.entry._key(None, Gdk.KEY_space, 0, Gdk.ModifierType.CONTROL_MASK)
            assert not w.tasks[0]["done"]
            assert row.entry._key(None, Gdk.KEY_Return, 0, Gdk.ModifierType.SHIFT_MASK) is False
            assert row.entry._key(None, Gdk.KEY_Return, 0, Gdk.ModifierType(0))
            yield 250
            persisted = app.store.get(key).tasks
            assert len(persisted) == 2 and persisted[0]["text"] == tasks(1)[0]["text"]
            assert not persisted[0]["completed"] and not persisted[1]["text"]
        if count == 50:
            capture(w, "dark-tasks-50")
        if count > 10:
            scroll = w.task_area.get_vadjustment()
            assert scroll.get_upper() > scroll.get_page_size()
            w._focus_task_at(count-1)
            yield 450
            assert scroll.get_value() > 0
            assert any(row.task is w.tasks[-1] for row in rows(w))
        w.close()
    app.session.stop()
    diag = diagnostics.report(app)
    assert diag["schema_version"] == 2 and diag["counters"]["layout_changed"] >= 7
    assert diag["renderer_actual"] and diag["startup_ms"] > 0
    assert diag["first_frame_ms"] and diag["counters"]["task_reordered"] >= 2
    assert all(needle not in json.dumps(app.session.export(), ensure_ascii=False)
               for needle in (TITLE[language], str(root), "PDF", "Texte modifié"))
    app.session.clear()
    print("PASS all layouts, task counts, RTL/LTR, diagnostics", language)


def fail(*exc):
    traceback.print_exception(*exc)
    failed.append(True)
    app.quit()


def advance():
    try:
        GLib.timeout_add(next(steps), advance)
    except StopIteration:
        app.quit_safely()
    except Exception:
        fail(*sys.exc_info())
    return False


steps = checks()
sys.excepthook = fail
GLib.timeout_add(120, advance)
code = app.run(["waraqpad", "--manager"])
sys.exit(1 if failed else code)
