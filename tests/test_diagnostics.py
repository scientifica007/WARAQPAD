"""Synthetic Diagnostics v2 and WTSR regression tests, without a live display."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch
import json
import os
import unittest

from waraqpad import diagnostics, VERSION


SECRET = "synthetic-private-value"


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.enterContext(patch.dict(os.environ, {
            "HOME": folder.name, "XDG_RUNTIME_DIR": folder.name,
            "XDG_CONFIG_HOME": str(root / "config"), "XDG_DATA_HOME": str(root / "data"),
            "XDG_CURRENT_DESKTOP": f"{SECRET}:GNOME", "GSK_RENDERER": "vulkan",
        }))
        self.enterContext(patch.object(diagnostics, "_runtime", return_value=("wayland", {"gtk": "4.22.4"})))
        self.timer_api = Mock()
        self.timer_api.timeout_add_seconds.return_value = 1
        self.enterContext(patch.object(diagnostics, "_timer_api", return_value=self.timer_api))
        self.session = diagnostics.Session()
        self.addCleanup(self.session.stop)
        database = root / SECRET
        database.write_text(SECRET)
        store = SimpleNamespace(counts=lambda: {"visible": 1, "hidden": 4, SECRET: 1})
        renderer = type("CairoRenderer", (), {})()
        self.clock = Mock()
        self.window = SimpleNamespace(get_mapped=lambda: True, get_renderer=lambda: renderer,
                                      get_frame_clock=lambda: self.clock, is_maximized=lambda: False,
                                      get_width=lambda: 360, get_height=lambda: 340,
                                      note_id=777888999, title=SECRET, body=SECRET, tasks=[SECRET])
        self.app = SimpleNamespace(
            session=self.session, store=store, paths=SimpleNamespace(db=database),
            manager=None, editors={777888999: self.window}, settings={"credential": SECRET},
            error_types=[SECRET, "ValueError", Exception(SECRET)],
        )

    def test_schema_and_renderer_from_realized_window(self):
        self.session.ready(self.app)
        self.assertIsNone(self.session.first_frame_ms)
        signal, painted = self.clock.connect.call_args.args
        self.assertEqual(signal, "after-paint")
        painted(self.clock)
        self.clock.disconnect.assert_called_once()
        self.session.ready(self.app)
        self.clock.connect.assert_called_once()
        result = diagnostics.report(self.app)
        self.assertEqual(result["schema_version"], 2)
        self.assertEqual(result["version"], VERSION)
        self.assertEqual(result["installation"], "source")
        self.assertEqual(result["notes"], 5)
        self.assertEqual(result["window_count"], 1)
        self.assertEqual(result["database_bytes"], len(SECRET))
        self.assertEqual(result["renderer_configured"], "vulkan")
        self.assertEqual(result["renderer_actual"], "cairo")
        self.assertGreaterEqual(result["first_frame_ms"], result["startup_ms"])
        self.assertEqual(result["desktop"], "gnome")
        self.assertFalse(result["background"])
        encoded = json.dumps(result, allow_nan=False)
        self.assertNotIn(SECRET, encoded)
        self.assertNotIn("777888999", encoded)
        self.assertNotIn(os.environ["HOME"], encoded)
        self.assertEqual(result["errors"], ["other", "ValueError", "other"])

    def test_background_unknown_metrics_and_system_redaction(self):
        self.app.editors.clear()
        self.app.paths.db.unlink()
        self.session.ready(self.app)
        with patch("pathlib.Path.read_text", side_effect=PermissionError(SECRET)), \
             patch("platform.release", return_value=f"6.8.0-106-{SECRET}"), \
             patch("platform.freedesktop_os_release", return_value={"ID": SECRET, "VERSION_ID": SECRET}), \
             patch.dict(os.environ, {"GSK_RENDERER": SECRET, "XDG_CURRENT_DESKTOP": SECRET}):
            result = diagnostics.report(self.app)
        self.assertNotIn(SECRET, json.dumps(result))
        self.assertTrue(result["background"])
        self.assertEqual(result["os"]["kernel"], "6.8.0-106")
        for field in ("database_bytes", "renderer_configured", "renderer_actual", "first_frame_ms"):
            self.assertIsNone(result[field])
        for field in ("rss", "pss", "uss"):
            self.assertIsNone(result["memory_kib"][field])

    def test_samples_and_intervals(self):
        fake = "Rss: 99 kB\nPss: 45 kB\nPrivate_Clean: 3 kB\nPrivate_Dirty: 30 kB\nPrivate_Hugetlb: 2 kB\n"
        with patch("pathlib.Path.read_text", return_value=fake):
            self.assertEqual(diagnostics._memory(), {"rss": 99, "pss": 45, "uss": 35})
        with patch.object(diagnostics, "_memory", side_effect=[{"pss": 7}, {"pss": 5}]), \
             patch("time.monotonic", side_effect=[12., 14.]), patch("time.process_time", side_effect=[1., 1.5]):
            self.session.metrics()
            snapshot = self.session.metrics()
        self.assertEqual(snapshot["memory_kib"]["pss"], 5)
        self.assertEqual(snapshot["memory_kib"]["sampled_peak_pss"], 7)
        self.assertEqual(snapshot["cpu"], {"interval_s": 2., "percent_one_core": 25.})

    def test_recorder_opt_in_clear_and_counter_scope(self):
        self.assertFalse(self.session.recording)
        for name in ("manager_opened", "note_created", "note_opened", "note_hidden", "note_closed"):
            self.session.event(name)
        self.assertEqual(self.session.export()["events"], [])
        self.assertEqual(self.session.export()["samples_kib"], [])
        self.timer_api.timeout_add_seconds.assert_not_called()
        self.session.start()
        self.timer_api.timeout_add_seconds.assert_called_once_with(5, self.session._sample)
        self.session.event("save_succeeded", duration_ms=1.23)
        self.session.event("save_failed")
        self.session.event("reminder_missed", count=4)
        self.session.event("notification_requested")
        self.session.stop()
        self.timer_api.source_remove.assert_called_once_with(1)
        self.assertFalse(self.session.recording)
        self.session.event("manager_closed")
        snapshot = self.session.export()
        self.assertEqual([item["success"] for item in snapshot["events"]], [True, False, True, True])
        self.assertEqual(snapshot["events"][0]["duration_ms"], 1.23)
        self.assertEqual(snapshot["events"][2]["count"], 4)
        self.assertEqual(len(snapshot["samples_kib"]), 2)
        self.session.clear()
        self.assertFalse(self.session.recording)
        self.assertEqual(self.session.export()["events"], [])
        self.assertEqual(self.session.export()["samples_kib"], [])
        counters = self.session.metrics()["counters"]
        self.assertEqual(counters["windows_opened"], 2)
        self.assertEqual(counters["windows_closed"], 2)
        self.assertEqual(counters["reminder_missed"], 4)
        self.assertEqual(counters["notification_requested"], 1)

    def test_recorder_rejects_text_and_nonfinite_numbers(self):
        self.session.start()
        self.assertFalse(self.session.event(SECRET))
        self.assertFalse(self.session.event([SECRET]))
        self.assertFalse(self.session.event("error", count=SECRET))
        self.assertFalse(self.session.event("task_completed", count=True))
        for value in (SECRET, Exception(SECRET), float("nan"), float("inf"), -1, 10**350):
            self.session.event("error", duration_ms=value)
        snapshot = self.session.export()
        self.assertNotIn(SECRET, json.dumps(snapshot, allow_nan=False))
        self.assertFalse(any("duration_ms" in row for row in snapshot["events"]))
        self.assertNotIn("events", diagnostics.report(self.app))
        self.session.clear()
        self.assertFalse(self.session.recording)

    def test_recorder_ring_buffers_and_restart(self):
        with patch.object(diagnostics, "_memory", return_value={"rss": 10, "pss": 7, "uss": 5}):
            self.session.start()
            for i in range(diagnostics._EVENT_LIMIT + 3):
                self.session.event("layout_changed", duration_ms=i)
            for i in range(diagnostics._SAMPLE_LIMIT + 6):
                self.session._sample()
            snapshot = self.session.export()
            self.assertEqual(snapshot["events_dropped"], 3)
            self.assertEqual(snapshot["samples_dropped"], 7)
            self.assertEqual(len(snapshot["events"]), snapshot["event_limit"])
            self.assertEqual(len(snapshot["samples_kib"]), snapshot["sample_limit"])
            snapshot["events"][0]["event"] = SECRET
            self.assertEqual(self.session.export()["events"][0]["event"], "layout_changed")
            self.session.stop()
            self.session.start()
            self.assertEqual(self.session.export()["events_dropped"], 0)
            self.assertEqual(self.session.export()["events"], [])
