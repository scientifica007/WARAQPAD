"""Private XDG paths and changes that must survive a crash."""
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from . import APP_ID
from .backups import INTERVALS

AUTOSTART = f"""[Desktop Entry]
Type=Application
Name=WARAQPAD
TryExec=waraqpad
Exec=waraqpad --background
Icon={APP_ID}
Terminal=false
X-GNOME-Autostart-enabled=true
"""
LANGUAGES = ("system", "ar", "en", "fr")
THEMES = ("system", "light", "dark")


def base(variable, default):
    path = Path(os.environ.get(variable, ""))
    return path if path.is_absolute() else Path.home() / default


def write_private(path, text, *, replace=False):
    """Publish a complete file in one operation on the same filesystem."""
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        tmp = Path(file.name)
        try:
            file.write(text.encode("utf-8"))
            file.flush()
            os.fsync(file.fileno())
            if replace:
                tmp.replace(path)
            else:
                os.link(tmp, path)
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            tmp.unlink(missing_ok=True)


class Paths:
    def __init__(self):
        config = base("XDG_CONFIG_HOME", ".config")
        self.config = config / "waraqpad"
        self.preferences = self.config / "preferences.json"
        self.startup = config / "autostart" / f"{APP_ID}.desktop"
        self.data = base("XDG_DATA_HOME", ".local/share") / "waraqpad"
        self.db = self.data / "notes.sqlite3"
        self.backups = self.data / "backups"
        self._fd = None

    def lock(self):
        # Also serializes instances on different D-Bus sessions and the erase CLI.
        self.data.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(self.data, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._fd = fd
        except OSError:
            os.close(fd)
            raise

    def unlock(self):
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    def read(self):
        try:
            values = json.loads(self.preferences.read_text(encoding="utf-8"))
            if not isinstance(values, dict):
                return {}
        except (OSError, ValueError, RecursionError):
            return {}
        clean = {key: values[key] for key, options in
                 (("language", LANGUAGES), ("theme", THEMES), ("backup", INTERVALS))
                 if values.get(key) in options}
        if type(values.get("retention")) is int and 1 <= values["retention"] <= 30:
            clean["retention"] = values["retention"]
        return clean

    def save(self, values):
        self.config.mkdir(mode=0o700, exist_ok=True, parents=True)
        write_private(self.preferences, json.dumps(values), replace=True)

    def autostart(self, enabled):
        if self.startup.is_symlink():
            raise FileExistsError
        if self.startup.exists():
            if self.startup.read_bytes() != AUTOSTART.encode():
                raise FileExistsError
            if not enabled:
                self.startup.unlink()
        elif enabled:
            self.startup.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
            write_private(self.startup, AUTOSTART)


def erase(paths):
    print("This permanently erases this account's WARAQPAD notes, trash, reminders, "
          "manual, automatic and pre-upgrade backups, startup entry and preferences. External exports are preserved.")
    try:
        answer = input("Type ERASE WARAQPAD to confirm > ") if sys.stdin.isatty() else ""
    except (EOFError, KeyboardInterrupt):
        answer = ""
    if answer != "ERASE WARAQPAD":
        print("Cancelled.")
        return 1
    try:
        paths.lock()
        if paths.config.is_symlink() or paths.backups.is_symlink():
            raise OSError
        paths.autostart(False)
        paths.preferences.unlink(missing_ok=True)
        for suffix in ("", "-wal", "-shm", "-journal"):
            paths.db.with_name(paths.db.name + suffix).unlink(missing_ok=True)
        if paths.backups.is_dir():
            for path in paths.backups.iterdir():
                if re.fullmatch(r"waraqpad-(?:auto-|pre-v2-)?\d{8}-\d{6}-\d{6}\.sqlite3", path.name):
                    path.unlink()
        for folder in (paths.backups, paths.config, paths.data):
            try:
                folder.rmdir()  # Never remove unrelated files.
            except OSError:
                pass
    except OSError:
        print("Could not finish. Quit WARAQPAD and check permissions and startup entry.", file=sys.stderr)
        return 1
    finally:
        paths.unlock()
    print("WARAQPAD data removed.")
    return 0
