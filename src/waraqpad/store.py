"""WARAQPAD's local note model, transactions and portable backups."""

import calendar
import json
import os
import re
import sqlite3
import stat
import tempfile
import time
import unicodedata
from contextlib import closing, contextmanager
from dataclasses import dataclass, field, fields, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from . import VERSION


@dataclass(slots=True)
class Note:
    id: int = 0
    title: str = ""
    body: str = ""
    color: str = "#fff2b3"
    ink: str = ""
    size: int = 15
    width: int = 360
    height: int = 340
    state: str = "visible"
    starred: bool = False
    priority: int = 0
    tags: str = ""
    group: str = ""
    tasks: list[dict] = field(default_factory=list)
    reminder: int = 0
    repeat: str = "none"
    anchor: int = 0  # Preserve the original wall time through snoozes and short months.
    created: int = 0
    updated: int = 0
    layout: str = "smart"
    split: int = 50  # Percentage of the available space assigned to the text.
    task_sort: str = "manual"
    hide_done: bool = False

    @property
    def heading(self) -> str:
        if self.title.strip():
            return self.title.strip()
        first = self.body.lstrip()[:120].splitlines()
        return first[0].rstrip() if first else ""


def _fold(value):
    return unicodedata.normalize("NFKC", value).casefold()


def select(notes, view="all", query="", sort="updated", group="", tag="") -> list[Note]:
    """Filter notes. All and Starred exclude archived and trashed items."""
    needle = _fold(query.strip())
    matches = []
    for note in notes:
        if view in ("all", "starred"):
            if note.state not in ("visible", "hidden") or (view == "starred" and not note.starred):
                continue
        elif note.state != view:
            continue
        if group and group != note.group:
            continue
        if tag and tag not in (item.strip() for item in note.tags.split(",")):
            continue
        if needle:
            strings = (note.title, note.tags, note.group, note.body)
            if not (any(needle in _fold(s) for s in strings)
                    or any(needle in _fold(task["text"]) for task in note.tasks)):
                continue
        matches.append(note)
    key = {
        "updated": lambda n: (-n.updated, -n.id),
        "created": lambda n: (-n.created, -n.id),
        "priority": lambda n: (-n.priority, -n.updated, -n.id),
        "title": lambda n: (_fold(n.heading), -n.id),
    }
    return sorted(matches, key=key[sort])


def next_reminder(timestamp, repeat, now) -> int:
    """Next local wall-clock occurrence after now, skipping missed intervals."""
    if not timestamp or repeat == "none":
        return 0
    start = datetime.fromtimestamp(timestamp)
    today = datetime.fromtimestamp(now)
    if repeat == "monthly":
        elapsed = (today.year - start.year) * 12 + today.month - start.month
    else:
        days = {"daily": 1, "weekly": 7}[repeat]
        elapsed = (today.date() - start.date()).days // days
    # At most two candidates are needed, even after a long absence.
    for step in (max(1, elapsed), max(1, elapsed) + 1):
        if repeat == "monthly":
            year, month = divmod(start.month - 1 + step, 12)
            year += start.year
            month += 1
            day = min(start.day, calendar.monthrange(year, month)[1])
            future = start.replace(year=year, month=month, day=day)
        else:
            future = start + timedelta(days=days * step)
        result = int(future.timestamp())
        if result > now:
            return result
    return 0


_VERSION = 2
_APP_ID = int.from_bytes(b"WARA")
_SCHEMA_V1 = """CREATE TABLE notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL, body TEXT NOT NULL, color TEXT NOT NULL, ink TEXT NOT NULL,
    size INTEGER NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL,
    state TEXT NOT NULL, starred INTEGER NOT NULL, priority INTEGER NOT NULL,
    tags TEXT NOT NULL, "group" TEXT NOT NULL, tasks TEXT NOT NULL,
    reminder INTEGER NOT NULL, repeat TEXT NOT NULL, anchor INTEGER NOT NULL,
    created INTEGER NOT NULL, updated INTEGER NOT NULL
) STRICT"""
_ADDITIONS = (
    "layout TEXT NOT NULL DEFAULT 'classic'",
    "split INTEGER NOT NULL DEFAULT 50",
    "task_sort TEXT NOT NULL DEFAULT 'manual'",
    "hide_done INTEGER NOT NULL DEFAULT 0",
)
# Match SQLite's stored SQL after ALTER TABLE, including the original line break.
_SCHEMA = _SCHEMA_V1.removesuffix(") STRICT") + ", " + ", ".join(_ADDITIONS) + ") STRICT"
_SCHEMAS = {1: _SCHEMA_V1, 2: _SCHEMA}
_NAMES = tuple(f.name for f in fields(Note))
_VIEW_FIELDS = frozenset({"layout", "split", "task_sort", "hide_done"})
_KEYS = {1: frozenset(_NAMES) - _VIEW_FIELDS, 2: frozenset(_NAMES)}
_EDITABLE = frozenset(_NAMES) - {"id", "created", "updated"}
_COLUMNS = ", ".join(f'"{name}"' for name in _NAMES[1:])
_VALUES = ", ".join(f":{name}" for name in _NAMES[1:])
_INSERT = f"INSERT INTO notes ({_COLUMNS}) VALUES ({_VALUES})"
_UPDATE = f"UPDATE notes SET ({_COLUMNS}) = ({_VALUES}) WHERE id = :id"
_MAX_NOTES = 10_000
_JSON_BYTES = 64 << 20
_DB_BYTES = 128 << 20
_MAX_TIME = 253370764799  # Last second of 9998 UTC
_RGB = re.compile("#[0-9a-fA-F]{6}")
_INVALID_TEXT = re.compile(r"[\x00\ud800-\udfff]")


def _check(condition):
    if not condition:
        raise ValueError("Invalid WARAQPAD data or unsupported format")


def _number(value, minimum, maximum):
    _check(type(value) is int and minimum <= value <= maximum)


def _text(value, limit):
    _check(isinstance(value, str) and len(value) <= limit and not _INVALID_TEXT.search(value))


def _validate(note):
    _number(note.id, 0, 2**63 - 1)
    _text(note.title, 256)
    _text(note.body, 8 << 20)
    _text(note.tags, 4096)
    _text(note.group, 256)
    _check(isinstance(note.color, str) and _RGB.fullmatch(note.color))
    _check(note.ink == "" or isinstance(note.ink, str) and _RGB.fullmatch(note.ink))
    _number(note.size, 10, 32)
    _number(note.width, 100, 32768)
    _number(note.height, 100, 32768)
    _check(note.layout in ("classic", "split", "tasks", "text", "left", "right", "smart"))
    _number(note.split, 10, 90)
    _check(note.task_sort in ("manual", "status", "priority", "due"))
    _check(type(note.hide_done) is bool)
    _check(note.state in ("visible", "hidden", "archived", "trash"))
    _check(type(note.starred) is bool)
    _number(note.priority, 0, 2)
    for stamp in (note.reminder, note.anchor, note.created, note.updated):
        _number(stamp, 0, _MAX_TIME)
    _check(note.anchor <= note.reminder)
    _check(note.repeat in ("none", "daily", "weekly", "monthly"))
    _check(isinstance(note.tasks, list) and len(note.tasks) <= 4096)
    for item in note.tasks:
        _check(isinstance(item, dict) and item.keys() == {"text", "done", "due", "priority", "completed"})
        _text(item["text"], 4096)
        _check(type(item["done"]) is bool)
        _number(item["priority"], 0, 2)
        _number(item["completed"], 0, _MAX_TIME)
        _text(item["due"], 10)
        if item["due"]:
            _check(date.fromisoformat(item["due"]).isoformat() == item["due"])
    return note


def _parse(text):
    def unique(pairs):
        result = dict(pairs)
        _check(len(result) == len(pairs))
        return result

    try:
        return json.loads(text, object_pairs_hook=unique)
    except RecursionError as exc:
        raise ValueError("Excessive nesting") from exc


def _row(row, version=_VERSION) -> Note:
    data = dict(row)
    _check(data.keys() == _KEYS[version])
    _number(data["id"], 1, 2**63 - 1)
    _number(data["starred"], 0, 1)
    data["starred"] = bool(data["starred"])
    if version == 1:
        data["layout"] = "classic"
    else:
        _number(data["hide_done"], 0, 1)
        data["hide_done"] = bool(data["hide_done"])
    _check(isinstance(data["tasks"], str))
    data["tasks"] = _parse(data["tasks"])
    return _validate(Note(**data))


def _record(note):
    return {name: getattr(note, name) for name in _NAMES}


def _parameters(note):
    values = _record(_validate(note))
    values["tasks"] = json.dumps(note.tasks, ensure_ascii=False)
    return values


@contextmanager
def _new_file(destination):
    """Publish a fully synced private file, atomically and without replacing anything."""
    path = Path(destination)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.path.lexists(path):
        raise FileExistsError(path)
    fd, filename = tempfile.mkstemp(prefix=".waraqpad-", dir=path.parent)
    os.close(fd)
    temp = Path(filename)
    try:
        yield temp
        with temp.open("rb") as stream:
            os.fsync(stream.fileno())
        os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def _file(path, limit):
    path = Path(path)
    info = path.lstat()
    _check(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit)
    return path


def _schema(db, initialize=False):
    """Only initialize a new empty database. Never downgrade or replace a file."""
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA trusted_schema = OFF")
    app = db.execute("PRAGMA application_id").fetchone()[0]
    version = db.execute("PRAGMA user_version").fetchone()[0]
    objects = list(db.execute("SELECT sql FROM sqlite_schema WHERE name NOT GLOB 'sqlite_*' LIMIT 2"))
    if initialize and app == version == 0 and not objects:
        db.execute(_SCHEMA)
        db.execute(f"PRAGMA application_id = {_APP_ID}")
        db.execute(f"PRAGMA user_version = {_VERSION}")
        return _VERSION
    _check(app == _APP_ID and version in _SCHEMAS)
    _check(len(objects) == 1 and objects[0][0] == _SCHEMAS[version])
    return version


def _read_backup(path, *, managed=False, expected_version=None):
    # Managed snapshots are streamed even when the library outgrows the exchange formats.
    uri = _file(path, 2**63 - 1 if managed else _DB_BYTES).absolute().as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        version = _schema(db)
        _check(expected_version is None or version == expected_version)
        _check(db.execute("PRAGMA integrity_check(1)").fetchone()[0] == "ok")
        for row in db.execute("SELECT * FROM notes"):
            yield _row(row, version)


def _snapshot_v1(path):
    """Back up the committed RC1 state while the caller holds BEGIN IMMEDIATE."""
    folder = path.parent / "backups"
    _check(not folder.is_symlink())
    target = folder / datetime.now().strftime("waraqpad-pre-v2-%Y%m%d-%H%M%S-%f.sqlite3")
    with _new_file(target) as temp:
        # A backup cannot use a source connection with an active write transaction.
        # A second read-only connection sees the committed database, including WAL.
        uri = path.absolute().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as source, closing(sqlite3.connect(temp)) as out:
            source.backup(out)
        for _ in _read_backup(temp, managed=True, expected_version=1):
            pass
    return target


def _upgrade_layout(db):
    for definition in _ADDITIONS:
        db.execute(f"ALTER TABLE notes ADD COLUMN {definition}")
    db.execute(f"PRAGMA user_version = {_VERSION}")
    _check(_schema(db) == _VERSION)
    _check(db.execute("PRAGMA integrity_check(1)").fetchone()[0] == "ok")


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.migration_backup = None
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not os.path.lexists(self.path):
            self.path.touch(mode=0o600, exist_ok=False)
        _check(stat.S_ISREG(self.path.lstat().st_mode))
        self._db = sqlite3.connect(self.path, isolation_level="IMMEDIATE",
                                   autocommit=sqlite3.LEGACY_TRANSACTION_CONTROL)
        try:
            with self._db:
                self._db.execute("PRAGMA synchronous = EXTRA")
                self._db.execute("PRAGMA secure_delete = ON")
                self._db.execute("BEGIN IMMEDIATE")
                if _schema(self._db, initialize=True) == 1:
                    self.migration_backup = _snapshot_v1(self.path)
                    _upgrade_layout(self._db)
        except BaseException:
            self.close()
            raise

    def close(self):
        self._db.close()

    def all(self) -> list[Note]:
        return [_row(row) for row in self._db.execute("SELECT * FROM notes ORDER BY id")]

    def overview(self, full_text=False):
        if full_text:
            return self.all()
        # Avoid retaining the entire library in memory for a few lines of preview.
        columns = _COLUMNS.replace('"body"', 'substr("body", 1, 300) AS body')
        return [_row(row) for row in self._db.execute(f"SELECT id, {columns} FROM notes ORDER BY id")]

    def counts(self):
        counts = dict.fromkeys(("visible", "hidden", "archived", "trash"), 0)
        counts.update(self._db.execute("SELECT state, count(*) FROM notes GROUP BY state"))
        return counts

    def visible_ids(self) -> list[int]:
        return [row[0] for row in self._db.execute("SELECT id FROM notes WHERE state = 'visible' ORDER BY id")]

    def alarms(self) -> list[tuple[int, int, str]]:
        rows = self._db.execute("""SELECT id, reminder, repeat FROM notes
            WHERE reminder > 0 AND state IN ('visible', 'hidden') ORDER BY reminder, id""")
        return [tuple(row) for row in rows]

    def get(self, id: int) -> Note | None:
        row = self._db.execute("SELECT * FROM notes WHERE id = ?", (id,)).fetchone()
        return _row(row) if row else None

    def _require(self, id):
        note = self.get(id)
        if note is None:
            raise KeyError(id)
        return note

    def create(self, **fields) -> Note:
        _check(fields.keys() <= _EDITABLE)
        now = int(time.time())
        note = Note(**fields, created=now, updated=now)
        with self._db:
            note.id = self._db.execute(_INSERT, _parameters(note)).lastrowid
        return note

    def update(self, id: int, **fields) -> Note:
        _check(fields.keys() <= _EDITABLE)
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            note = replace(self._require(id), **fields)
            if fields.keys() - _VIEW_FIELDS - {"width", "height", "state"}:
                note.updated = int(time.time())
            self._db.execute(_UPDATE, _parameters(note))
        return note

    def duplicate(self, id: int) -> Note:
        note = self._require(id)
        data = {name: getattr(note, name) for name in _EDITABLE}
        data.update(state="visible", reminder=0, repeat="none", anchor=0)
        return self.create(**data)

    def purge(self, id: int):
        with self._db:
            self._db.execute("BEGIN IMMEDIATE")
            _check(self._require(id).state == "trash")
            self._db.execute("DELETE FROM notes WHERE id = ?", (id,))

    def export_json(self, path):
        with _new_file(path) as temp, temp.open("w", encoding="utf-8") as stream:
            metadata = {
                "format": "waraqpad", "version": _VERSION, "application_version": VERSION,
                "exported_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            stream.write(json.dumps(metadata)[:-1] + ', "notes":[\n')
            for index, row in enumerate(self._db.execute("SELECT * FROM notes ORDER BY id")):
                _check(index < _MAX_NOTES)
                if index:
                    stream.write(",\n")
                json.dump(_record(_row(row)), stream, ensure_ascii=False)
                _check(stream.tell() <= _JSON_BYTES)
            stream.write("\n]}\n")
            _check(stream.tell() <= _JSON_BYTES)

    def backup(self, path):
        with _new_file(path) as temp:
            self._db.execute("VACUUM INTO ?", (str(temp),))
            # Never publish a snapshot we cannot restore.
            for _ in _read_backup(temp, managed=True, expected_version=_VERSION):
                pass

    def _merge(self, notes, quiet, *, from_json=False):
        count = 0
        with self._db:
            for note in notes:
                if quiet and note.state == "visible":
                    note.state = "hidden"
                params = _parameters(note)
                if from_json:
                    # Types are now validated. Keep older SQLite snapshots recoverable.
                    _check(all(task["done"] == bool(task["completed"]) for task in note.tasks))
                self._db.execute(_INSERT, params)
                count += 1
        return count

    def import_json(self, path, *, quiet=False) -> int:
        source = _file(path, _JSON_BYTES)
        with source.open("rb") as stream:
            raw = stream.read(_JSON_BYTES + 1)
        _check(len(raw) <= _JSON_BYTES)
        payload = _parse(raw.decode("utf-8"))
        _check(isinstance(payload, dict) and payload.get("format") == "waraqpad")
        version = payload.get("version")
        _number(version, 1, _VERSION)
        keys = {"format", "version", "notes"}
        if version == 2:
            keys.update({"application_version", "exported_at"})
            producer, stamp = payload.get("application_version"), payload.get("exported_at")
            _text(producer, 64)
            _check(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][a-zA-Z0-9.+-]+)?", producer))
            _text(stamp, 20)
            _check(re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", stamp))
            datetime.fromisoformat(stamp)
        _check(payload.keys() == keys)
        rows = payload["notes"]
        _check(isinstance(rows, list) and len(rows) <= _MAX_NOTES)

        def records():
            ids = set()
            for row in rows:
                _check(isinstance(row, dict) and row.keys() == _KEYS[version])
                _number(row["id"], 1, 2**63 - 1)
                _check(row["id"] not in ids)
                ids.add(row["id"])
                yield Note(**row) if version == 2 else Note(**row, layout="classic")

        return self._merge(records(), quiet, from_json=True)

    def restore(self, path, *, quiet=False) -> int:
        _check(not self.path.samefile(path))
        managed = Path(path).resolve().parent == (self.path.parent / "backups").resolve()
        return self._merge(_read_backup(path, managed=managed), quiet)
