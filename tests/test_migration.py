"""Frozen RC1 fixtures. No checkout history, real profile or installed app required."""
from contextlib import closing
from dataclasses import asdict, replace
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from waraqpad import VERSION
from waraqpad import store
from waraqpad.paths import Paths
from waraqpad.store import Note, Store


# Exact SQL as persisted by RC1. Do not construct it from the current model.
RC1_SQL = """CREATE TABLE notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, body TEXT NOT NULL, color TEXT NOT NULL, ink TEXT NOT NULL,
    size INTEGER NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
    state TEXT NOT NULL, starred INTEGER NOT NULL, priority INTEGER NOT NULL,
    tags TEXT NOT NULL, "group" TEXT NOT NULL, tasks TEXT NOT NULL,
    reminder INTEGER NOT NULL, repeat TEXT NOT NULL, anchor INTEGER NOT NULL,
    created INTEGER NOT NULL, updated INTEGER NOT NULL
) STRICT"""


def legacy_records():
    tasks = [
        dict(text=f"مهمة تجريبية {i} – rapport de synthèse / checklist",
             done=i < 2, priority=i % 3, due="2028-02-29",
             completed=1700000000 + i if i < 2 else 0)
        for i in range(11)
    ]
    sample = dict(id=7, title="قائمة تجريبية طويلة لمراجعة توزيع المهام باللغة العربية",
                  body="", color="#e2d6ff", ink="#302e2a", size=14, width=524, height=481,
                  state="visible", starred=True, priority=2, tags="école, تعليم", group="Test",
                  tasks=tasks, reminder=1800000600, repeat="weekly", anchor=1800000000,
                  created=1600000000, updated=1700000200)
    return [sample] + [
        sample | dict(id=key, state=state, body="Résumé • نص 123", tasks=[], starred=False)
        for key, state in [(13, "hidden"), (15, "archived"), (21, "trash")]
    ]


def create_rc1(path, rows):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(RC1_SQL)
        db.execute(f"PRAGMA application_id = {int.from_bytes(b'WARA')}")
        db.execute("PRAGMA user_version = 1")
        for record in rows:
            values = dict(record, tasks=json.dumps(record["tasks"], ensure_ascii=False))
            keys = ", ".join(f'"{key}"' for key in values)
            placeholders = ", ".join(f":{key}" for key in values)
            db.execute(f"INSERT INTO notes ({keys}) VALUES ({placeholders})", values)
        # Preserve the high-water mark after a deleted note.
        db.execute("UPDATE sqlite_sequence SET seq=37 WHERE name='notes'")


def read_rc1(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("SELECT sql FROM sqlite_schema WHERE name='notes'").fetchone()[0] == RC1_SQL
        db.row_factory = sqlite3.Row
        return [dict(row, starred=bool(row["starred"]), tasks=json.loads(row["tasks"]))
                for row in db.execute("SELECT * FROM notes ORDER BY id")]


class MigrationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "notes #1 ?.sqlite3"
        self.folder = self.root / "backups"
        self.file = self.root / "exchange.json"
        self.rows = legacy_records()
        create_rc1(self.path, self.rows)

    def test_old_and_new_layouts_ids_content_alarms_and_backup(self):
        expected = [Note(**row, layout="classic") for row in self.rows]
        with closing(Store(self.path)) as db:
            backup = db.migration_backup
            self.assertEqual(backup.parent, self.folder)
            self.assertRegex(backup.name, r"^waraqpad-pre-v2-\d{8}-\d{6}-\d{6}\.sqlite3$")
            self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
            self.assertEqual(self.folder.stat().st_mode & 0o777, 0o700)
            self.assertEqual(read_rc1(backup), self.rows)
            self.assertEqual(db.all(), expected)
            self.assertEqual(db.visible_ids(), [7])
            self.assertEqual(db.alarms(), [(7, 1800000600, "weekly"), (13, 1800000600, "weekly")])
            new = db.create()
            self.assertEqual((new.id, new.layout), (38, "smart"))
            self.assertEqual(db._db.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertEqual(db.update(7, state="hidden", layout="left", split=29,
                                       task_sort="due", hide_done=True).updated, expected[0].updated)
        with closing(Store(self.path)) as db:
            self.assertIsNone(db.migration_backup)
            self.assertEqual(list(self.folder.iterdir()), [backup])
            self.assertEqual(db.update(7, state="visible"), replace(expected[0], layout="left",
                             split=29, task_sort="due", hide_done=True))
            self.assertEqual(db.all()[1:], expected[1:] + [new])
        self.assertEqual(read_rc1(backup), self.rows)

    def test_empty_rc1_and_fresh_rc2(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM notes")
        with closing(Store(self.path)) as db:
            self.assertEqual(read_rc1(db.migration_backup), [])
            self.assertEqual(db.create().layout, "smart")
        with closing(Store(self.root / "new.sqlite3")) as db:
            self.assertIsNone(db.migration_backup)
            self.assertEqual(db.create().layout, "smart")

    def test_preferences_and_login_entry_unchanged(self):
        with patch.dict(os.environ, HOME=str(self.root), XDG_DATA_HOME=str(self.root / "data"),
                        XDG_CONFIG_HOME=str(self.root / "config")):
            paths = Paths()
            paths.lock()
            self.addCleanup(paths.unlock)
            create_rc1(paths.db, self.rows)
            paths.save({"language": "ar", "theme": "dark"})
            paths.autostart(True)
            preferences = paths.preferences.read_bytes()
            startup = paths.startup.read_bytes()
            with closing(Store(paths.db)) as db:
                self.assertEqual(db.migration_backup.parent, paths.backups)
            self.assertEqual(paths.preferences.read_bytes(), preferences)
            self.assertEqual(paths.startup.read_bytes(), startup)
            self.assertEqual(paths.read()["language"], "ar")
            self.assertEqual(paths.read()["theme"], "dark")

    def test_online_backup_includes_committed_wal(self):
        with closing(sqlite3.connect(self.path)) as writer:
            writer.execute("PRAGMA journal_mode=WAL")
            writer.execute("PRAGMA wal_autocheckpoint=0")
            writer.execute("UPDATE notes SET title='After checkpoint' WHERE id=7")
            writer.commit()
            self.rows[0]["title"] = "After checkpoint"
            with closing(Store(self.path)) as db:
                self.assertEqual(read_rc1(db.migration_backup), self.rows)
                self.assertEqual(db.get(7).title, self.rows[0]["title"])

    def test_failed_backup_refuses_migration(self):
        for operation in ("os.link", "os.fsync"):
            with self.subTest(operation=operation), patch(operation, side_effect=OSError("full")):
                with self.assertRaises(OSError):
                    Store(self.path)
                self.assertEqual(read_rc1(self.path), self.rows)
                self.assertEqual(list(self.folder.iterdir()), [])

    def test_refuse_symlink_for_backup_directory(self):
        self.folder.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            Store(self.path)
        self.assertEqual(read_rc1(self.path), self.rows)
        self.assertEqual(list(self.root.glob("waraqpad-pre-*.sqlite3")), [])

    def test_corrupt_legacy_data_refuses_migration(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE notes SET tasks='malformed' WHERE id=21")
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            Store(self.path)
        self.assertEqual(before, self.path.read_bytes())
        self.assertFalse(list(self.folder.iterdir()))

    def test_failure_after_ddl_rolls_back_and_retains_snapshot(self):
        apply = store._upgrade_layout

        def fail_after_schema_change(db):
            apply(db)
            raise sqlite3.OperationalError("synthetic rollback")

        with patch.object(store, "_upgrade_layout", fail_after_schema_change):
            with self.assertRaises(sqlite3.OperationalError):
                Store(self.path)
        self.assertEqual(read_rc1(self.path), self.rows)
        first, = self.folder.iterdir()
        self.assertEqual(read_rc1(first), self.rows)
        with closing(Store(self.path)) as db:
            self.assertNotEqual(db.migration_backup, first)
            self.assertEqual(db.get(7).tasks, self.rows[0]["tasks"])

    def test_crash_before_commit_then_retry(self):
        script = """
import os, sys
from waraqpad import store
apply = store._upgrade_layout
def crash(db):
    apply(db)
    os._exit(44)
store._upgrade_layout = crash
store.Store(sys.argv[1])
"""
        env = os.environ | {"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
        child = subprocess.run([sys.executable, "-c", script, self.path], timeout=10, env=env)
        self.assertEqual(child.returncode, 44)
        # Open read-write, allowing SQLite to recover any hot journal first.
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
        self.assertEqual(read_rc1(self.path), self.rows)
        with closing(Store(self.path)) as db:
            self.assertEqual(db.all(), [Note(**r, layout="classic") for r in self.rows])

    def test_rc1_import_and_restore_append_copies(self):
        self.file.write_text(json.dumps({"format": "waraqpad", "version": 1, "notes": self.rows}))
        original = self.path.read_bytes()
        with closing(Store(self.root / "target.db")) as db:
            first = db.create(title="Keep me")
            self.assertEqual(db.import_json(self.file), 4)
            self.assertEqual(db.restore(self.path, quiet=True), 4)
            self.assertEqual(db.get(first.id), first)
            for index, row in enumerate(self.rows):
                expected = Note(**row, layout="classic")
                self.assertEqual(db.get(index + 2), replace(expected, id=index + 2))
                state = "hidden" if expected.state == "visible" else expected.state
                self.assertEqual(db.get(index + 6), replace(expected, id=index + 6, state=state))
        self.assertEqual(self.path.read_bytes(), original)

    def test_rc2_all_modes_persist_duplicate_and_transfer(self):
        with closing(Store(self.path)) as db:
            modes = ["left", "right", "tasks", "text", "split", "smart", "classic"]
            for i, mode in enumerate(modes):
                db.create(layout=mode, task_sort=["manual", "status", "priority", "due"][i % 4],
                          split=12 + 10 * i, hide_done=bool(i % 2), tasks=self.rows[0]["tasks"])
            copy = db.duplicate(38)
            self.assertEqual(replace(copy, id=38, created=db.get(38).created,
                                     updated=db.get(38).updated), db.get(38))
            expected = db.all()
            db.export_json(self.file)
            snapshot = self.root / "v2.sqlite3"
            db.backup(snapshot)
        payload = json.loads(self.file.read_text())
        self.assertEqual(payload["version"], 2)
        self.assertEqual(payload["application_version"], VERSION)
        self.assertEqual(datetime.fromisoformat(payload["exported_at"]).tzinfo, UTC)
        self.assertEqual(payload["notes"], [asdict(note) for note in expected])
        with closing(Store(self.path)) as db:
            self.assertEqual(db.all(), expected)
            self.assertEqual(db.import_json(self.file), len(expected))
            self.assertEqual(db.restore(snapshot), len(expected))
            self.assertEqual([replace(n, id=0) for n in db.all()],
                             [replace(n, id=0) for n in expected] * 3)

    def test_json_completion_mismatch_rolls_back_entire_batch(self):
        """WP-QA-DATA-001: reject a contradictory task after three valid notes."""
        with closing(Store(self.path)) as db:
            original = db.all()
            db.export_json(self.file)
        v1 = {"format": "waraqpad", "version": 1, "notes": self.rows}
        v2 = json.loads(self.file.read_text())
        for payload in (v1, v2):
            rows = payload["notes"]
            for done, stamp in ((False, 1700000000), (True, 0)):
                with self.subTest(version=payload["version"], done=done):
                    tasks = rows[0]["tasks"]
                    invalid = tasks[-1] | {"done": done, "completed": stamp}
                    last = rows[-1] | {"tasks": tasks[:-1] + [invalid]}
                    self.file.write_text(json.dumps(payload | {"notes": rows[:-1] + [last]}))
                    with closing(Store(self.path)) as db:
                        with self.assertRaises(ValueError):
                            db.import_json(self.file, quiet=True)
                        self.assertEqual(db.all(), original)
                    with closing(Store(self.path)) as reopened:
                        self.assertEqual(reopened.all(), original)
                        self.assertEqual(reopened._db.execute(
                            "SELECT seq FROM sqlite_sequence WHERE name='notes'").fetchone()[0], 37)

    def test_legacy_completion_metadata_remains_readable(self):
        # Earlier imports could persist contradictory metadata. Preserve it on recovery.
        self.rows[0]["tasks"][0]["done"] = False
        self.rows[0]["tasks"][1]["completed"] = 0
        legacy = self.root / "legacy.sqlite3"
        create_rc1(legacy, self.rows)
        snapshot = self.root / "preserved.sqlite3"
        with closing(Store(legacy)) as db:
            expected = self.rows[0]["tasks"]
            self.assertEqual(db.get(7).tasks, expected)
            db.backup(snapshot)
        with closing(Store(self.path)) as db:
            self.assertEqual(db.restore(snapshot, quiet=True), 4)
            self.assertEqual(db.all()[-4].tasks, expected)

    def test_malformed_rc2_rejected_atomically(self):
        with closing(Store(self.path)) as db:
            original = db.all()
            db.export_json(self.file)
            data = json.loads(self.file.read_text())
            first, last = data["notes"][:2]
            for fields in ({"layout": "bad"}, {"layout": []}, {"split": 9}, {"split": 91},
                           {"split": 50.0}, {"hide_done": 1}, {"task_sort": "newest"}):
                with self.subTest(fields=fields):
                    data["notes"] = [first, last | fields]
                    self.file.write_text(json.dumps(data))
                    with self.assertRaises(ValueError):
                        db.import_json(self.file)
                    with self.assertRaises(ValueError):
                        db.update(7, **fields)
                    self.assertEqual(db.all(), original)
            for invalid in ({"version": 1}, {"version": 9}, {"exported_at": "2026-04-31T00:00:00Z"},
                            {"application_version": ""}, {"application_version": None},
                            {"notes": [first, {k: v for k, v in last.items() if k != "layout"}]}):
                self.file.write_text(json.dumps(data | {"notes": [first, last]} | invalid))
                with self.assertRaises(ValueError):
                    db.import_json(self.file)
                self.assertEqual(db.all(), original)
