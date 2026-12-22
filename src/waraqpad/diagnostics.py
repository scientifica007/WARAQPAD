"""Local aggregate diagnostics and opt-in, strictly bounded technical event recording."""
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
import os
import re
import time

from . import STARTED_AT, VERSION

BUILD_ID = f"waraqpad-{VERSION}"

# These are the only possible event payloads, apart from numeric measurements.
_EVENTS = (
    "note_created", "note_opened", "note_closed", "note_hidden",
    "manager_opened", "manager_closed", "layout_changed",
    "save_succeeded", "save_failed", "task_created", "task_completed",
    "task_reopened", "task_reordered", "task_deleted", "reminder_scheduled",
    "reminder_triggered", "reminder_missed", "notification_requested",
    "backup_completed", "backup_failed", "error",
)
_FAILURES = {"save_failed", "backup_failed", "error"}
_ERROR_TYPES = {
    "OSError", "FileExistsError", "FileNotFoundError", "PermissionError", "BlockingIOError",
    "ValueError", "KeyError", "OverflowError", "DatabaseError", "OperationalError",
    "IntegrityError", "DataError", "Error", "JSONDecodeError", "UnicodeDecodeError",
}
_EVENT_LIMIT = 1024
_SAMPLE_LIMIT = 120
_PERIOD_SECONDS = 5


def _memory():
    """Linux smaps_rollup reports KiB. Keep missing metrics distinct from zero."""
    fields = {}
    try:
        for line in Path("/proc/self/smaps_rollup").read_text(encoding="ascii").splitlines():
            name, _, value = line.partition(":")
            if name in ("Rss", "Pss", "Private_Clean", "Private_Dirty", "Private_Hugetlb"):
                fields[name] = int(value.split()[0])
    except (OSError, ValueError, IndexError):
        fields.clear()
    uss = None
    if "Private_Clean" in fields and "Private_Dirty" in fields:
        uss = fields["Private_Clean"] + fields["Private_Dirty"] + fields.get("Private_Hugetlb", 0)
    return {"rss": fields.get("Rss"), "pss": fields.get("Pss"), "uss": uss}


def _cpu(previous, current):
    interval = current[0] - previous[0]
    elapsed = current[1] - previous[1]
    percent = round(100 * elapsed / interval, 3) if interval > 0 and elapsed >= 0 else None
    return {"interval_s": round(interval, 6), "percent_one_core": percent}


def _timer_api():
    from gi.repository import GLib
    return GLib


class Session:
    """One per primary app. No periodic work until recording is explicitly enabled."""

    def __init__(self):
        self._cpu_at = (time.monotonic(), time.process_time())
        self._start = STARTED_AT
        self.startup_ms = None
        self.first_frame_ms = None
        self._pss_peak = None
        self._counts = dict.fromkeys(_EVENTS, 0)
        self._events = deque(maxlen=_EVENT_LIMIT)
        self._samples = deque(maxlen=_SAMPLE_LIMIT)
        self._record_at = self._stopped_at = self._sample_at = None
        self._total_events = self._total_samples = 0
        self._timer = 0

    def _read_memory(self):
        memory = _memory()
        if memory["pss"] is not None:
            self._pss_peak = max(self._pss_peak or 0, memory["pss"])
        return memory

    def ready(self, app):
        """Called once after the first command has restored windows and alarms."""
        if self.startup_ms is not None:
            return
        self.startup_ms = round((time.monotonic() - self._start) * 1000, 2)
        self._read_memory()
        window = app.manager or next(iter(app.editors.values()), None)
        if window is None:
            return
        clock = window.get_frame_clock()
        if clock is not None:
            def painted(frame_clock):
                self.first_frame_ms = round((time.monotonic() - self._start) * 1000, 2)
                frame_clock.disconnect(handler)
            handler = clock.connect("after-paint", painted)

    @property
    def recording(self):
        return bool(self._timer)

    def event(self, name, duration_ms=None, count=1):
        # Never log arbitrary parameters, paths, IDs, messages or exception objects.
        if type(name) is not str or name not in self._counts:
            return False
        if type(count) is not int or not 0 < count < 2**31:
            return False
        self._counts[name] += count
        if self.recording:
            entry = {"t_ms": self._relative_ms(), "event": name, "success": name not in _FAILURES}
            if count > 1:
                entry["count"] = count
            if type(duration_ms) in (int, float) and 0 <= duration_ms < 2**53:
                entry["duration_ms"] = round(duration_ms, 3)
            self._events.append(entry)
            self._total_events += 1
        return True

    def _relative_ms(self):
        if self._record_at is None:
            return 0
        end = time.monotonic() if self._stopped_at is None else self._stopped_at
        return round((end - self._record_at) * 1000)

    def _sample(self):
        now = (time.monotonic(), time.process_time())
        sample = {"t_ms": self._relative_ms(), **self._read_memory()}
        if self._sample_at is not None:
            sample.update(_cpu(self._sample_at, now))
        self._sample_at = now
        self._samples.append(sample)
        self._total_samples += 1
        return True

    def start(self):
        if self.recording:
            return
        self.clear()
        self._record_at = time.monotonic()
        self._sample()
        self._timer = _timer_api().timeout_add_seconds(_PERIOD_SECONDS, self._sample)

    def stop(self):
        if self.recording:
            _timer_api().source_remove(self._timer)
            self._timer = 0
            self._sample()
            self._stopped_at = time.monotonic()

    def clear(self):
        self.stop()
        self._record_at = self._stopped_at = self._sample_at = None
        self._events.clear()
        self._samples.clear()
        self._total_events = self._total_samples = 0

    def export(self):
        """Return a snapshot independent of the recorder's own buffers."""
        return {
            "format": "WTSR", "schema_version": 1, "version": VERSION,
            "recording": self.recording, "duration_ms": self._relative_ms(),
            "event_limit": _EVENT_LIMIT, "sample_limit": _SAMPLE_LIMIT,
            "sample_period_s": _PERIOD_SECONDS,
            "events_dropped": self._total_events - len(self._events),
            "samples_dropped": self._total_samples - len(self._samples),
            "events": [row.copy() for row in self._events],
            "samples_kib": [row.copy() for row in self._samples],
        }

    def metrics(self):
        import resource
        now = (time.monotonic(), time.process_time())
        cpu = _cpu(self._cpu_at, now)
        self._cpu_at = now
        memory = self._read_memory()
        memory["peak_rss"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        memory["sampled_peak_pss"] = self._pss_peak
        counts = self._counts.copy()
        counts["windows_opened"] = counts["manager_opened"] + counts["note_opened"]
        counts["windows_closed"] = counts["manager_closed"] + counts["note_closed"]
        return {
            "uptime_s": round(now[0] - self._start, 3), "memory_kib": memory, "cpu": cpu,
            "startup_ms": self.startup_ms,
            "startup_definition": "Application initialization through first command and scheduling",
            "first_frame_ms": self.first_frame_ms, "counters": counts,
        }


def _runtime():
    import gi
    import sqlite3
    import platform
    from gi.repository import Adw, Gdk, Gtk

    display = type(Gdk.Display.get_default()).__name__.lower()
    protocol = next((p for p in ("wayland", "x11", "broadway") if p in display), None)
    versions = {}
    for name, module in (("gtk", Gtk), ("libadwaita", Adw)):
        versions[name] = ".".join(map(str, (module.get_major_version(), module.get_minor_version(),
                                            module.get_micro_version())))
    versions.update(python=platform.python_version(), pygobject=gi.__version__,
                    sqlite=sqlite3.sqlite_version)
    return protocol, versions


def _system():
    import platform
    try:
        os_info = platform.freedesktop_os_release()
    except (OSError, ValueError):
        os_info = {}
    distro = os_info.get("ID", "")
    release = os_info.get("VERSION_ID", "")
    # Strip arbitrary local kernel build suffixes and custom OS identifiers.
    kernel = re.match(r"\d+\.\d+(?:\.\d+)?(?:-\d+)?", platform.release())
    return {
        "ID": distro if distro in ("ubuntu", "debian", "fedora", "arch", "linuxmint",
                                   "pop", "opensuse", "manjaro", "elementary") else None,
        "VERSION_ID": release if re.fullmatch(r"\d+(?:\.\d+){0,3}", release) else None,
        "kernel": kernel.group() if kernel else None,
    }


def _renderer(window):
    if not window.get_mapped():
        return None
    renderer = window.get_renderer()
    kind = type(renderer).__name__.lower().removeprefix("gsk")
    return {"cairorenderer": "cairo", "vulkanrenderer": "vulkan", "glrenderer": "gl",
            "nglrenderer": "ngl", "broadwayrenderer": "broadway"}.get(kind)


def _process_count():
    """This process and its direct children. No process enumeration outside the app."""
    try:
        children = set()
        for thread in Path("/proc/self/task").iterdir():
            children.update((thread / "children").read_text(encoding="ascii").split())
        return 1 + len(children)
    except OSError:
        return None


def report(app):
    """Build JSON from a closed set of technical values. WTSR is a separate export."""
    metrics = app.session.metrics()
    display, versions = _runtime()
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":")
    config = os.environ.get("GSK_RENDERER", "").lower()
    location = Path(__file__).resolve().parents[1].name
    states = app.store.counts()
    totals = {name: states.get(name, 0) for name in ("visible", "hidden", "archived", "trash")}
    editors = list(app.editors.values())
    windows = ([app.manager] if app.manager else []) + editors
    renderers = {_renderer(w) for w in windows if w.get_mapped()}
    try:
        db_size = app.paths.db.stat().st_size
    except OSError:
        db_size = None
    return {
        "schema_version": 2, "version": VERSION, "build_id": BUILD_ID,
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "installation": {"src": "source", "waraqpad": "package"}.get(location),
        "os": _system(), "display": display,
        "desktop": next((key for key in ("gnome", "kde", "xfce", "cinnamon", "mate")
                         if key in desktop), None),
        "dependencies": versions,
        "renderer_configured": config if config in ("cairo", "gl", "ngl", "vulkan", "broadway") else None,
        "renderer_actual": next(iter(renderers)) if len(renderers) == 1 else None,
        "process_count": _process_count(), "database_bytes": db_size,
        "notes": sum(totals.values()), "states": totals,
        "manager_open": app.manager is not None, "background": not windows,
        "window_count": len(windows),
        "windows": [{"mapped": w.get_mapped(), "maximized": w.is_maximized(),
                     "width": w.get_width(), "height": w.get_height()} for w in editors],
        "errors": [name if type(name) is str and name in _ERROR_TYPES else "other"
                   for name in app.error_types[-12:]],
        "tests": None, **metrics,
    }
