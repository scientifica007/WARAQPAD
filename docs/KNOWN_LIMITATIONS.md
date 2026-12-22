# Known limits of 1.0.0

- These are regular application windows. GTK4 on GNOME Wayland leaves absolute
  placement, workspace assignment and stacking to the compositor. [GTK's
  migration guide](https://docs.gtk.org/gtk4/migrating-3to4.html) explains the
  window API changes. Use the [GNOME window controls](USER_GUIDE.md#windows-and-backups).
  Normal dimensions are saved. Maximized state and monitor layout are not restored.
- Local GNOME notifications need a running instance. Login startup is opt-in.
  A 30-second maximum timer interval bounds normal clock resynchronization.
  Suspend, system load, desktop policy or notification muting can delay alerts.
  Multiple missed events share one notification and a queue. A recurring note
  waits for review before advancing. A skipped or ambiguous local hour can
  shift an occurrence. Task dates alone do not send alerts.
- Text is plain Unicode with a title, bullets and separate checklists. Inline
  rich text, automatic list continuation, attachments, transparency, advanced
  recurrence rules and device sync are outside this release. System calendars,
  file pickers and built-in GTK controls use installed system translations.
- Limits per note are 8,388,608 body characters, 256 title and group characters,
  4,096 tag characters, and 4,096 tasks of 4,096 characters each. Large pastes,
  full-text searches and large imports run on the UI thread and can stall it.
  The manager initially displays 80 matches. Select **Show more** for another page.
- JSON exchange accepts WARAQPAD v1 and v2 up to 10,000 notes and 64 MiB. Large
  libraries can use streaming SQLite snapshots. External SQLite restores are
  limited to 128 MiB. Place larger trusted snapshots in the managed backups
  folder. Both imports append copies, including archived and trashed records.
  Reminders are copied too. Choose a fresh export filename on a local
  filesystem that supports hard links. Scheduled backups require the app to
  run. They check on launch or enablement and about hourly while active.
- RC1 cannot read v2 databases or JSON. Preserve the [pre-upgrade snapshot](MIGRATION.md).
  Additive restore can repeat alerts. Exact rollback requires a separate
  private data directory. It cannot convert subsequent v2 edits to RC1.
- Manual splits use one text percentage per note, subject to minimum pane
  sizes. At narrow widths the chosen side returns when there is space.
  Title entry is single-line and can scroll. Only task text wraps in the list.
  Focus changes, screen readers and physical keyboard shortcuts need desktop review.
- A crash can lose edits that have not yet reached the database. Normal
  typing is batched for 300 ms. Saved changes use SQLite transactions.
  A damaged or unknown schema is refused. Preserve the original files and
  follow the [recovery procedure](MIGRATION.md).
- Memory use depends on the renderer, window count and shared libraries.
  Interactive behavior can vary with display scale, input method and
  desktop notification settings.
