# Privacy and storage

WARAQPAD runs without accounts, telemetry, analytics, advertising, sync or a
network service. It uses local desktop IPC for windows, notifications, the
clipboard and file selection. The application asks for local paths. Avoid
network-mounted folders and synchronized directories if you want local-only
storage. The user chooses import and export locations.

| Data | Default path |
|---|---|
| Notes, tasks, trash and alerts | `~/.local/share/waraqpad/notes.sqlite3` |
| Local SQLite snapshots | `~/.local/share/waraqpad/backups/` |
| Preferences | `~/.config/waraqpad/preferences.json` |
| Optional startup entry | `~/.config/autostart/io.github.scientifica007.WaraqPad.desktop` |
| Exports and diagnostics | A new file chosen by the user |

Absolute `XDG_DATA_HOME` and `XDG_CONFIG_HOME` override the respective bases.
There is no application-owned cache or log. GTK and the desktop may maintain
their own caches, file history, previews and clipboard. WARAQPAD creates
private application directories (0700) and data files (0600). **Notes,
snapshots and JSON exports are unencrypted.** Anyone with access to your
account may be able to read them. Note titles can appear in the window
switcher. Notification requests use a generic message and a numeric ID.

Backup scheduling is optional and disabled initially. Retention applies only
to automatically named copies. Manual and pre-upgrade snapshots persist.
A verified pre-upgrade snapshot is required to migrate an RC1 database.

**Save diagnostics** creates an optional JSON file with system ID and version,
display family, desktop family, dependency versions, memory, note counts,
window dimensions and states, and up to twelve recent error class names.
The tests field is null in ordinary sessions. No text, titles, tags, task
data, filenames, home directories, credentials or raw exception messages
are included. The optional [WTSR recorder](DIAGNOSTICS.md) holds at most
1,024 technical events and 120 resource samples in memory. It starts off.
Clear or quit discards the recording. Exports persist until removed. Usage
counts and timings may still reveal patterns. Review a report before sharing it. Nothing is uploaded.

Moving a note to Trash keeps it recoverable. Permanent removal does not
rewrite old backups or guarantee forensic erasure. Uninstalling preserves
account data. See [explicit erasure](UNINSTALLATION.md).
