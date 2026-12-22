"""Run against fresh temporary databases, never the user's application paths."""

import json
import os
import sqlite3
import subprocess
import sys
import time
import unittest
from contextlib import closing
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from waraqpad.store import Note, Store, next_reminder, select


def task():
    return {"text": "Réviser الورقة", "done": False, "priority": 2,
            "due": "2028-02-29", "completed": 0}


class StoreTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.db = self.root / "data" / "notes.sqlite"
        self.backup = self.root / "نسخة ? #1.sqlite"
        self.export = self.root / "export.json"
        self.store = Store(self.db)
        self.addCleanup(lambda: self.store.close())

    def reopen(self):
        self.store.close()
        self.store = Store(self.db)

    def test_many_notes_edit_duplicate_restart(self):
        notes = [self.store.create(title=f"Item {n}") for n in range(50)]
        self.assertEqual(self.store.visible_ids(), [n.id for n in notes])
        text = "ورقة 2026\nCafé ☀️ – Plan\nمختبر ABC (12)\n<b>plain</b>\n' OR 1=1"
        notes[0] = self.store.update(
            notes[0].id, body=text, size=22, color="#456DEF", ink="#121212",
            tasks=[task()], state="hidden", width=380, height=412,
            reminder=1800000000, repeat="weekly",
        )
        self.reopen()
        self.assertEqual(self.store.all(), notes)
        copy = self.store.duplicate(notes[0].id)
        self.assertNotEqual(copy.id, notes[0].id)
        self.assertEqual((copy.state, copy.reminder, copy.repeat), ("visible", 0, "none"))
        self.assertEqual(copy.body, text)
        self.assertEqual(copy.tasks, [task()])
        self.assertEqual(self.db.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.db.parent.stat().st_mode & 0o777, 0o700)

    def test_trash_restore_and_purge(self):
        note = self.store.create(body="First")
        with self.assertRaises(ValueError):
            self.store.purge(note.id)
        deleted = self.store.update(note.id, state="trash")
        self.assertEqual(select(self.store.all(), "trash"), [deleted])
        self.assertEqual(select(self.store.all()), [])
        self.assertEqual(self.store.update(note.id, state="visible"), note)
        self.store.update(note.id, state="trash")
        self.store.purge(note.id)
        self.assertIsNone(self.store.get(note.id))
        self.assertGreater(self.store.create().id, note.id)
        with self.assertRaises(KeyError):
            self.store.update(note.id, body="Stale")

    def test_lookup_and_sort(self):
        a = Note(id=1, title="Beta", body="مختبر ABC", tags="red, bleu", group="B",
                 priority=2, starred=True, created=10, updated=10)
        b = Note(id=2, body=" \n alpha\nNew", tasks=[task()], state="hidden", created=5, updated=15)
        c = Note(id=3, state="archived", starred=True)
        d = Note(id=4, state="trash", starred=True)
        notes = [a, b, c, d]
        self.assertEqual(b.heading, "alpha")
        self.assertEqual(select(notes, query="RE\u0301VISER"), [b])
        self.assertEqual(select(notes, query="مختبر abc"), [a])
        self.assertEqual(select(notes, tag="blu"), [])
        self.assertEqual(select(notes, tag="bleu", group="B"), [a])
        self.assertEqual(select(notes, "starred"), [a])
        self.assertEqual(select(notes, "visible"), [a])
        self.assertEqual(select(notes, "hidden"), [b])
        self.assertEqual(select(notes, "archived"), [c])
        self.assertEqual(select(notes), [b, a])
        self.assertEqual(select(notes, sort="priority"), [a, b])
        self.assertEqual(select(notes, sort="title"), [b, a])
        self.assertEqual(select(notes, sort="created"), [a, b])

    def test_task_completion_and_reactivation(self):
        note = self.store.create(tasks=[task()])
        done = task() | {"done": True, "completed": 1800000000}
        self.store.update(note.id, tasks=[done])
        self.reopen()
        self.assertEqual(self.store.get(note.id).tasks, [done])
        self.store.update(note.id, tasks=[task()])
        self.assertEqual(self.store.get(note.id).tasks, [task()])

    def test_alarms_pause_in_archive_and_trash(self):
        a = self.store.create(reminder=42, repeat="daily", state="hidden")
        b = self.store.create(reminder=5)
        self.store.create()
        self.store.create(reminder=1, state="archived")
        self.store.create(reminder=2, state="trash")
        self.assertEqual(self.store.alarms(), [(b.id, 5, "none"), (a.id, 42, "daily")])
        self.store.update(b.id, reminder=0)
        self.assertEqual(self.store.alarms(), [(a.id, 42, "daily")])

    def test_backup_and_json_round_trip_append_new_ids(self):
        original = self.store.create(
            title="مثال", body="باللغات الثلاث – Français, English", starred=True,
            priority=2, tasks=[task()], reminder=10245, repeat="monthly", tags="École", group="Team",
        )
        trash = self.store.create(body="recoverable", state="trash")
        self.store.backup(self.backup)
        self.store.export_json(self.export)
        for path in (self.export, self.backup):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        protected = self.store.update(original.id, body="Do not overwrite")
        self.assertEqual(self.store.restore(self.backup), 2)
        self.assertEqual(self.store.import_json(self.export, quiet=True), 2)
        self.reopen()
        self.assertEqual(self.store.all(), [
            protected, trash, replace(original, id=3), replace(trash, id=4),
            replace(original, id=5, state="hidden"), replace(trash, id=6),
        ])

    def test_import_is_all_or_nothing(self):
        note = self.store.create(body="Unchanged")
        self.store.export_json(self.export)
        data = json.loads(self.export.read_text())
        first = data["notes"][0]
        for invalid in (
            {"id": first["id"]}, {"id": 0}, {"starred": 1}, {"tags": ["red"]},
            {"body": "test\0"}, {"body": "\ud800"},
            {"width": -1}, {"height": 50000}, {"color": "red; border: 0"},
            {"state": "invalid"}, {"extra": 1}, {"reminder": -1}, {"repeat": "yearly"},
            {"priority": True}, {"tasks": [{}]}, {"tasks": [task() | {"due": "2026-02-29"}]},
            {"tasks": [task() | {"completed": "later"}]},
        ):
            with self.subTest(invalid=invalid):
                data["notes"] = [first, first | {"id": 2} | invalid]
                self.export.write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    self.store.import_json(self.export)
                self.assertEqual(self.store.all(), [note])

    def test_invalid_json(self):
        for invalid in (
            b"", b"*", b"[]", b"\xff", b"{", b"[" * 2000 + b"]" * 2000,
            b'{"format":"waraqpad","version":2,"notes":[]}',
            b'{"format":"waraqpad","version":true,"notes":[]}',
            b'{"format":"waraqpad","version":2,"version":1,"notes":[]}',
            b'{"format":"waraqpad","version":1,"notes":[{}]}',
        ):
            self.export.write_bytes(invalid)
            with self.assertRaises(ValueError):
                self.store.import_json(self.export)
        with self.export.open("wb") as stream:
            stream.truncate((64 << 20) + 1)
        with self.assertRaises(ValueError):
            self.store.import_json(self.export)
        self.assertEqual(self.store.all(), [])

    def test_invalid_snapshot_cannot_overwrite_database(self):
        existing = self.store.create(body="Intact")
        self.store.create()
        self.store.backup(self.backup)
        with closing(sqlite3.connect(self.backup)) as db:
            db.execute("UPDATE notes SET tasks = 'broken' WHERE id = 2")
            db.commit()
        for path in (self.db, self.backup):
            with self.assertRaises(ValueError):
                self.store.restore(path)
        self.backup.write_bytes(b"broken SQLite database")
        with self.assertRaises((ValueError, sqlite3.Error)):
            self.store.restore(self.backup)
        self.assertEqual(len(self.store.all()), 2)
        self.assertEqual(self.store.get(existing.id), existing)

    def test_foreign_schema_and_symlinks_refused(self):
        with closing(sqlite3.connect(self.backup)) as db:
            db.execute(f"PRAGMA application_id = {int.from_bytes(b'WARA')}")
            db.execute("PRAGMA user_version = 1")
            db.execute("CREATE VIEW notes AS SELECT 'unrelated' AS body")
        with self.assertRaises(ValueError):
            self.store.restore(self.backup)
        self.export.symlink_to(self.backup)
        with self.assertRaises(ValueError):
            self.store.import_json(self.export)
        with self.assertRaises(ValueError):
            Store(self.export)
        self.assertEqual(self.store.all(), [])

    def test_restore_quiet_and_preserve_original_alarms(self):
        note = self.store.create(reminder=1800000000, repeat="weekly")
        self.store.backup(self.backup)
        self.assertEqual(self.store.restore(self.backup, quiet=True), 1)
        self.assertEqual(self.store.visible_ids(), [note.id])
        self.assertEqual(self.store.alarms(), [(1, 1800000000, "weekly"), (2, 1800000000, "weekly")])

    def test_future_schema_rejected_unchanged(self):
        self.store.create(body="Preserve")
        self.store.close()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("PRAGMA user_version = 99")
        original = self.db.read_bytes()
        with self.assertRaises(ValueError):
            Store(self.db)
        self.assertEqual(self.db.read_bytes(), original)

    def test_atomic_publish_never_clobbers(self):
        self.store.create()
        self.export.write_bytes(b"Existing")
        for publish in (self.store.backup, self.store.export_json):
            with self.assertRaises(FileExistsError):
                publish(self.export)
            self.assertEqual(self.export.read_bytes(), b"Existing")
            with patch("os.link", side_effect=OSError("Synthetic failure")):
                with self.assertRaises(OSError):
                    publish(self.backup)
            self.assertFalse(self.backup.exists())
            self.assertFalse(list(self.root.glob(".waraqpad-*")))

    def test_abrupt_exit_rolls_back_only_uncommitted_work(self):
        self.store.close()
        child = """
import os, sys
from waraqpad.store import Store
db = Store(sys.argv[1])
note = db.create(body='Committed')
db._db.execute('PRAGMA cache_size=8')
db._db.execute('UPDATE notes SET body=?', ('Z'*2000000,))
os._exit(17)
"""
        env = os.environ | {"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
        result = subprocess.run([sys.executable, "-c", child, str(self.db)], env=env, timeout=10)
        self.assertEqual(result.returncode, 17)
        self.reopen()
        self.assertEqual([n.body for n in self.store.all()], ["Committed"])
        self.assertEqual(self.store._db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_large_unicode_note(self):
        body = "اختبار / Test\n" * 100_000
        note = self.store.create(body=body)
        self.reopen()
        self.assertEqual(self.store.get(note.id).body, body)
        with self.assertRaises(ValueError):
            self.store.update(note.id, body="x" * ((8 << 20) + 1))
        self.assertEqual(self.store.get(note.id), note)


class RecurrenceTests(unittest.TestCase):
    def test_skip_old_intervals_and_clamp_month_end(self):
        def stamp(year, month, day, hour=9):
            return int(datetime(year, month, day, hour).timestamp())

        start = stamp(2024, 1, 31)
        self.assertEqual(next_reminder(start, "none", start), 0)
        self.assertEqual(next_reminder(start, "monthly", start), stamp(2024, 2, 29))
        self.assertEqual(next_reminder(start, "monthly", stamp(2026, 12, 31)), stamp(2027, 1, 31))
        self.assertEqual(next_reminder(start, "weekly", stamp(2024, 2, 14)), stamp(2024, 2, 21))
        self.assertEqual(next_reminder(start, "daily", stamp(2026, 5, 12, 8)), stamp(2026, 5, 12))

    def test_local_time_across_dst(self):
        try:
            with patch.dict(os.environ, TZ="CET-1CEST,M3.5.0,M10.5.0/3"):
                time.tzset()
                start = int(datetime(2026, 3, 28, 9, 30).timestamp())
                due = next_reminder(start, "daily", start)
                self.assertEqual(due - start, 23 * 3600)
                self.assertEqual(datetime.fromtimestamp(due), datetime(2026, 3, 29, 9, 30))
        finally:
            time.tzset()
