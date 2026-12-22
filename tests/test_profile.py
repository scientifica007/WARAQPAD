"""Configuration and source catalog regressions, with no live desktop."""
import ast
import gettext
import os
from pathlib import Path
from string import Formatter
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from waraqpad.i18n import _, configure, ROOT
from waraqpad.paths import Paths, write_private


class ProfileTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        environment = patch.dict(os.environ, {
            "HOME": str(self.root), "XDG_DATA_HOME": str(self.root / "vol"),
            "XDG_CONFIG_HOME": str(self.root / "settings"),
        })
        environment.start()
        self.addCleanup(environment.stop)
        self.paths = Paths()

    def test_xdg_and_lock(self):
        self.assertEqual(self.paths.data, self.root / "vol/waraqpad")
        self.assertEqual(self.paths.config, self.root / "settings/waraqpad")
        self.paths.lock()
        self.addCleanup(self.paths.unlock)
        with self.assertRaises(BlockingIOError):
            Paths().lock()
        with patch.dict(os.environ, {"XDG_DATA_HOME": "relative", "XDG_CONFIG_HOME": ""}):
            self.assertEqual(Paths().config, self.root / ".config/waraqpad")
            self.assertEqual(Paths().data, self.root / ".local/share/waraqpad")

    def test_login_entry_ownership(self):
        self.paths.autostart(True)
        self.assertIn("Exec=waraqpad --background", self.paths.startup.read_text())
        self.paths.autostart(False)
        self.assertFalse(self.paths.startup.exists())
        self.paths.startup.write_text("manual override")
        for mode in (True, False):
            with self.assertRaises(FileExistsError):
                self.paths.autostart(mode)
        self.assertEqual(self.paths.startup.read_text(), "manual override")

    def test_settings_guard_and_atomic_failure(self):
        settings = {"language": "ar", "theme": "dark"}
        self.paths.save(settings)
        self.assertEqual(self.paths.read(), settings)
        with patch.object(os, "fsync", side_effect=OSError("device full")):
            with self.assertRaises(OSError):
                self.paths.save({"theme": "light"})
        self.assertEqual(self.paths.read(), settings)
        self.assertEqual(list(self.paths.config.iterdir()), [self.paths.preferences])
        self.assertEqual(self.paths.preferences.stat().st_mode & 0o777, 0o600)
        self.paths.save({"language": "../anything", "theme": None})
        self.assertEqual(self.paths.read(), {})
        self.paths.preferences.write_bytes(b"invalid")
        self.assertEqual(self.paths.read(), {})

    def test_diagnostics_exclusive_publication(self):
        target = self.root / "info.json"
        write_private(target, "{}")
        with self.assertRaises(FileExistsError):
            write_private(target, "changed")
        self.assertEqual(target.read_text(), "{}")

    def test_translations_complete_and_safe(self):
        messages = set()
        for path in (ROOT / "waraqpad").glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "_":
                    messages.add(ast.literal_eval(node.args[0]))
        self.assertGreater(len(messages), 100)
        for language in ("ar", "fr"):
            self.assertEqual(configure(language), language)
            from waraqpad.i18n import _catalog
            self.assertIsInstance(_catalog, gettext.GNUTranslations)
            for message in messages:
                self.assertIn(message, _catalog._catalog)
                self.assertTrue(_(message))
                self.assertEqual(sorted(f for _, f, _, _ in Formatter().parse(message) if f),
                                 sorted(f for _, f, _, _ in Formatter().parse(_(message)) if f))
        configure("en")
        self.assertEqual(_("New note"), "New note")
