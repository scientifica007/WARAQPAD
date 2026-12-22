# Diagnostics v2 and WARAQPAD Test Session Recorder

## Choose a report

Use **Save diagnostics** in the manager menu for a snapshot of the running application. For an intermittent issue, open the test session recorder (WTSR), start recording, reproduce the problem, stop and export the session. Choose a fresh local filename. You can review both JSON files before deciding whether to share them. WARAQPAD never uploads either report.

Recording is **off by default**. WTSR keeps its timeline in memory. Starting a new recording replaces a stopped session. Export before starting another or quitting. Clear stops recording and erases the retained timeline and samples. It leaves previously exported files and application-wide counters intact. Recording adds no background process and does not keep the application alive.

## Interpreting the snapshot

`schema_version` is 2. The report includes the application version, release build label, UTC export time, source or package installation, desktop and display families, OS ID, numeric OS and kernel versions, and Python, GTK, libadwaita, PyGObject and SQLite versions. The build label identifies a release. Compare the package against SHA256SUMS to verify the exact artifact.

| Fields | Meaning |
|---|---|
| `uptime_s`, `startup_ms` | Monotonic elapsed time since importing the application package. Startup ends when the initial launch command has restored the windows and scheduled reminders. This excludes interpreter startup. |
| `first_frame_ms` | First GTK frame-clock after-paint signal observed on the initial manager or first editor. A background launch has no initial frame. Display latency is outside this measurement. |
| `renderer_configured`, `renderer_actual` | Recognized GSK setting and the GTK renderer class observed on mapped windows. The actual value is null if unavailable, unknown or inconsistent. |
| `memory_kib` | Linux resident memory (RSS), proportionally shared memory (PSS) and private pages (USS, private clean + dirty + private huge pages). Avoid adding these overlapping measures. |
| `peak_rss`, `sampled_peak_pss` inside `memory_kib` | Kernel high-water RSS and highest PSS observed at initial readiness, diagnostic exports or WTSR samples. A short spike can fall between samples. |
| `cpu.interval_s`, `cpu.percent_one_core` | Process CPU time divided by monotonic elapsed time since the previous diagnostic snapshot or session initialization. 100% is one fully occupied core. The first interval includes initialization work. |
| `process_count`, `window_count` | Primary process plus direct children at sampling time. Window count includes the manager and open note windows. `windows` gives editor dimensions and mapped/maximized flags. |
| `manager_open`, `background`, `states`, `notes`, `database_bytes` | Manager presence, no open application windows, aggregate state counts, note count and logical database file size excluding journals, backups and exports. |
| `errors`, `tests` | Up to twelve allowlisted error class names. Unknown classes become `other`. The application runs no automated test suite during normal use, so `tests` is null. |

Unavailable measurements are null. For example, access restrictions on Linux process statistics may prevent sampling PSS. Compare snapshots under similar conditions, including window count, renderer, uptime, display and whether you just opened the file picker. Exporting a snapshot can itself load GTK resources.

## Counters and reminders

`counters` covers this application run, even with WTSR disabled. Creation includes duplicates. Manager and editor lifecycle counts reflect openings and closings. Task counters cover creation, completion, reopening, reordering and deletion. Save, error, layout and backup counters describe application operations. A failed save can also produce an error. An edit can be batched with other edits into one save.

`reminder_triggered` counts newly due occurrences. `reminder_missed` counts the overdue subset found at startup or more than 30 seconds late. Multiple occurrences can share one `notification_requested` event. This records a request through the desktop notification API. Only a human can confirm that a banner appeared.

## WTSR format and privacy

The separate `WTSR` JSON document uses schema 1. Events have an allowlisted type, relative milliseconds (`t_ms`), a success flag and optional duration or aggregate count. WTSR retains the latest 1,024 events and 120 resource samples. Sampling occurs at start, about every five seconds while recording and at stop. The first sample has no preceding CPU interval. The `events_dropped` and `samples_dropped` fields count entries evicted from the two bounded buffers.

Neither report includes note or task content, titles, permanent record IDs, input text, keystrokes, clipboard data, backup contents, personal filenames, credentials, raw error messages, screenshots or activity outside WARAQPAD. Aggregate counts, timestamps and technical details may still reveal usage patterns. Treat exported files as private.
