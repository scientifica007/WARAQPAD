from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from waraqpad.store import Store, select


class LibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = Store(self.root / "notes.sqlite3")
        self.addCleanup(self.store.close)

    def test_preview_limits_memory_without_truncating_search(self):
        note = self.store.create(body="x" * 2000 + "تجربة")
        self.assertLess(len(self.store.overview()[0].body), 400)
        self.assertEqual(select(self.store.overview(True), query="تجربة"), [note])
        self.assertEqual(self.store.get(note.id), note)
        self.assertEqual(self.store.counts(), dict(hidden=0, visible=1, archived=0, trash=0))

    def test_managed_backup_survives_exchange_limits(self):
        backup = self.root / "backups/snapshot.sqlite3"
        with patch("waraqpad.store._MAX_NOTES", 1), patch("waraqpad.store._DB_BYTES", 64):
            a = self.store.create(title="First")
            self.store.create(title="Second")
            with self.assertRaises(ValueError):
                self.store.export_json(self.root / "notes.json")
            self.store.backup(backup)
            self.assertEqual(self.store.restore(backup), 2)
            self.assertEqual(self.store.all()[2].title, a.title)

    def test_alarm_anchor_backed_up_and_duplicated_safely(self):
        note = self.store.create(reminder=20000, anchor=15000, repeat="weekly")
        duplicate = self.store.duplicate(note.id)
        self.assertEqual((duplicate.reminder, duplicate.anchor, duplicate.repeat), (0, 0, "none"))
        self.store.export_json(self.root / "data.json")
        self.store.import_json(self.root / "data.json")
        self.assertEqual(self.store.all()[2].anchor, note.anchor)
        with self.assertRaises(ValueError):
            self.store.update(note.id, reminder=10000)
