"""Check the staged package, never a user's active WARAQPAD profile."""

from contextlib import closing
from dataclasses import asdict
import json
import os
import pty
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

root = Path(sys.argv[1]).resolve()
if root == Path("/") or root / "fixture" != Path.home().resolve():
    sys.exit("Expected a private test root")
sys.path.insert(0, str(root / "usr/share/waraqpad"))
from waraqpad import APP_ID, VERSION, i18n
from waraqpad.paths import Paths
from waraqpad.store import Store
try:
    from gi.repository.GioUnix import DesktopAppInfo
except ImportError:  # Older GLib releases
    from gi.repository.Gio import DesktopAppInfo


def check_desktop():
    desktop = DesktopAppInfo.new(f"{APP_ID}.desktop")
    assert desktop.get_commandline() == "waraqpad"
    assert APP_ID in desktop.get_icon().get_names()
    assert set(desktop.list_actions()) == {"new-note", "manager"}
    assert (root / f"usr/share/icons/hicolor/scalable/apps/{APP_ID}.svg").is_file()
    for language in ("ar", "fr"):
        i18n.configure(language)
        assert i18n._("New note") not in ("New note", "")


def check_retention(paths, create):
    db = Store(paths.db)
    if create:
        db.create(body="Synthetic • تجريبي • Démo")
        paths.save({"language": "ar"})
        paths.autostart(True)
    assert [note.body for note in db.all()] == ["Synthetic • تجريبي • Démo"]
    assert paths.read()["language"] == "ar" and paths.startup.exists()
    db.close()


def check_upgrade(paths, phase):
    legacy = paths.data / "rc1.json"
    current = paths.data / "v2.json"
    if phase in ("seed-rc1", "seed-rc2", "seed-rc3"):
        assert VERSION == "1.0.0-" + phase[5:] and not paths.db.exists()
        with closing(Store(paths.db)) as db:
            tasks = [dict(text=f"مهمة تجريبية {i} · Vérifier les détails et les dates",
                          done=i < 2, priority=i % 3, due="2028-02-29",
                          completed=1700000000 + i if i < 2 else 0) for i in range(11)]
            tasks[1]["text"] += "\nSecond line"
            note = db.create(title="قائمة تجريبية طويلة لمراجعة المواعيد والمهام اليومية",
                             tasks=tasks, starred=True, priority=2, tags="test, essai", group="Notes",
                             reminder=1800000600, repeat="weekly", anchor=1800000000)
            if phase != "seed-rc1":
                db.update(note.id, layout="left", split=41, task_sort="status", hide_done=True)
            for state in ("hidden", "archived", "trash"):
                db.create(body="Synthetic • تجريبي • Démo", state=state)
            db.export_json(legacy if phase == "seed-rc1" else current)
        paths.save({"language": "ar", "theme": "dark"})
        paths.autostart(True)
        return

    assert paths.read()["language"] == "ar" and paths.read()["theme"] == "dark"
    assert paths.startup.is_file()
    if phase in ("verify-rc2", "verify-rc3"):
        with closing(Store(paths.db)) as db:
            assert db.migration_backup is None
            assert [asdict(note) for note in db.all()] == json.loads(current.read_text())["notes"]
        return

    old = json.loads(legacy.read_text())["notes"]
    if phase == "rollback":
        assert VERSION == "1.0.0-rc1"
        snapshot, = paths.backups.glob("waraqpad-pre-v2-*.sqlite3")
        # Give RC1 a separate, pristine copy. Never open the v2 file with RC1.
        with TemporaryDirectory(dir=root) as fresh:
            copy = shutil.copy2(snapshot, Path(fresh) / "notes.sqlite3")
            with closing(Store(copy)) as db:
                assert [asdict(note) for note in db.all()] == old
        return

    assert phase in ("migrate", "restart")
    with closing(sqlite3.connect(paths.db.as_uri() + "?mode=ro", uri=True)) as db:
        # Only the first launch should perform the migration.
        assert db.execute("PRAGMA user_version").fetchone()[0] == (1 if phase == "migrate" else 2)
    with closing(Store(paths.db)) as db:
        snapshot, = paths.backups.glob("waraqpad-pre-v2-*.sqlite3")
        if phase == "migrate":
            assert db.migration_backup == snapshot
            defaults = dict(layout="classic", split=50, hide_done=False, task_sort="manual")
            assert [asdict(note) for note in db.all()] == [row | defaults for row in old]
            db.update(old[0]["id"], layout="right", split=28, task_sort="due", hide_done=True)
            assert db.create().layout == "smart"
            db.export_json(current)
        else:
            assert db.migration_backup is None
            assert [asdict(note) for note in db.all()] == json.loads(current.read_text())["notes"]
            assert db.get(old[0]["id"]).tasks == old[0]["tasks"]
            assert db.alarms() == [(old[0]["id"], 1800000600, "weekly")]


def check_erase(home):
    # A second, disposable profile lets us also check purge retention on the first.
    os.environ.update(HOME=home, XDG_DATA_HOME=f"{home}/data", XDG_CONFIG_HOME=f"{home}/config")
    paths = Paths()
    assert paths.db.is_relative_to(home) and paths.startup.is_relative_to(home)
    db = Store(paths.db)
    db.create(body="Test")
    paths.save({"theme": "dark"})
    paths.autostart(True)
    copies = [paths.backups / f"waraqpad-{prefix}20261220-120000-000000.sqlite3"
              for prefix in ("", "auto-", "pre-v2-")]
    for backup in copies:
        db.backup(backup)
    db.close()
    unrelated = paths.backups / "other.txt"
    unrelated.write_text("keep")

    def erase(answer):
        master, slave = pty.openpty()
        try:
            os.write(master, answer + b"\n")
            return subprocess.run([root / "usr/bin/waraqpad", "--erase-data"],
                                  stdin=slave, capture_output=True, timeout=10).returncode
        finally:
            os.close(slave)
            os.close(master)

    assert erase(b"Cancel") == 1 and paths.db.exists()
    paths.lock()
    try:
        assert erase(b"ERASE WARAQPAD") == 1 and paths.db.exists()
    finally:
        paths.unlock()
    assert erase(b"ERASE WARAQPAD") == 0
    assert not any(p.exists() for p in (paths.db, paths.preferences, paths.startup, *copies))
    assert unrelated.read_text() == "keep"
    print("PASS: erase cancellation, lock, confirmation and preservation of unrelated files")


operation, target = sys.argv[2:]
if not operation.startswith("seed-") and operation != "rollback":
    assert VERSION == target.replace("~", "-")
check_desktop()
profile = Paths()
assert profile.data.resolve().is_relative_to(root) and profile.config.resolve().is_relative_to(root)
if operation in ("create", "verify"):
    check_retention(profile, create=operation == "create")
else:
    check_upgrade(profile, operation)
if operation == "verify":
    with TemporaryDirectory(dir=root / "fixture") as home:
        check_erase(home)
