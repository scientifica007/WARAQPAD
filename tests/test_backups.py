"""Bounded backup rotation with a temporary synthetic library only."""
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from waraqpad.backups import automatic
from waraqpad.store import Store


class RotationTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.folder = self.root / "backups"
        self.store = Store(self.root / "test.sqlite3")
        self.addCleanup(self.store.close)
        self.note = self.store.create(title="نسخة 2027", layout="tasks", hide_done=True, split=36)
        self.now = datetime(2027, 5, 15, 8, 0, 0)

    def run_policy(self, days, frequency="daily", retention=2):
        return automatic(self.store, self.folder, {"backup": frequency, "retention": retention},
                         self.now + timedelta(days=days))

    def test_off_weekly_retention_and_verified_reopen(self):
        self.assertFalse(self.run_policy(0, "off"))
        self.assertFalse(self.folder.exists())
        self.assertTrue(self.run_policy(0, "weekly"))
        self.assertFalse(self.run_policy(0.5, "weekly"))
        self.assertFalse(self.run_policy(6, "weekly"))
        self.assertTrue(self.run_policy(7, "weekly"))
        self.assertTrue(self.run_policy(19, "weekly"))
        self.assertTrue(self.run_policy(5, "weekly"))
        self.assertFalse(self.run_policy(5, "weekly"))
        self.assertEqual(len(list(self.folder.iterdir())), 2)
        for path in self.folder.iterdir():
            self.assertEqual(self.store.restore(path), 1)
            restored = self.store.all()[-1]
            self.assertTrue(restored.hide_done)
            self.assertEqual((restored.layout, restored.split), ("tasks", 36))

    def test_only_automatic_backups_rotate_after_publish(self):
        self.folder.mkdir()
        keep = [self.folder / name for name in ("waraqpad-20270101-120000-123456.sqlite3",
                "waraqpad-pre-v2-20270101-120001-123456.sqlite3", "other",
                "waraqpad-auto-20271499-000000-000000.sqlite3")]
        for path in keep:
            path.write_text("synthetic marker")
        self.assertTrue(self.run_policy(0))
        self.assertFalse(self.run_policy(0))
        self.assertTrue(self.run_policy(1))
        previous = sorted(self.folder.iterdir())
        with patch.object(self.store, "backup", side_effect=OSError("no space")):
            with self.assertRaises(OSError):
                self.run_policy(2, retention=1)
        self.assertEqual(sorted(self.folder.iterdir()), previous)
        self.assertTrue(self.run_policy(3, retention=1))
        self.assertEqual(len(list(self.folder.iterdir())), len(keep) + 1)
        for path in keep:
            self.assertEqual(path.read_text(), "synthetic marker")

    def test_invalid_retention_and_symlink_abort(self):
        for invalid in (0, -1, True, 31, "5"):
            with self.assertRaises(ValueError):
                self.run_policy(1, retention=invalid)
        self.folder.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.run_policy(1)
        self.assertFalse(list(self.root.glob("waraqpad-auto-*")))
