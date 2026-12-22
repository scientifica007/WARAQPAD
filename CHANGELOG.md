# Changelog

## 1.0.0 · 2026-12-22

- First stable version with native sticky notes, checklists, local reminders
  and backups in Arabic, English and French.
- WP-QA-DATA-001. JSON v1 and v2 imports now reject an entire batch if a
  task's completion flag and timestamp disagree. Existing SQLite records
  and snapshots remain readable. The database schema is unchanged from RC3.

## 1.0.0-rc3 · 2026-12-21 · Unpublished

- WP-BUG-001. Keep task opacity and full-text strikethrough synchronized with
  completion when toggling, editing and recycling checklist rows. Reopening
  restores normal ink immediately. No database or exchange format changes.

## 1.0.0-rc2 · 2026-12-21 · Unpublished

- Seven per-note layouts, adjustable text share and explicit task sides in RTL and LTR. Existing notes open in Classic. New notes use Smart.
- Wrapped task editing, keyboard navigation, manual movement, optional filters and ordering, and a progress count. Recycled rows isolate delayed clipboard edits.
- Verified SQLite snapshot before transactional v1 migration. Additive v1/v2 imports, v2 JSON metadata and opt-in daily or weekly backups with retention.
- Private diagnostics v2, optional bounded WTSR timeline and better cleanup of closed editors.
- Advance queued alerts after snooze when no window is open. Keep desktop requests free of note content.
- Added private upgrade and rollback checks, synthetic Wayland layouts in three languages and comparative resource measurements.

## 1.0.0-rc1 · 2026-12-20 · Unpublished

- Independent GTK4 notes with automatic SQLite saves, eight paper colors, custom ink, bidirectional editing and checklists.
- Searchable manager with groups, tags, favorites, priorities, archive and recoverable trash.
- Local one-time, daily, weekly and monthly reminders. Snooze keeps the recurring schedule.
- Arabic, English and French interface, native desktop actions and optional login startup.
- Validated, additive JSON and SQLite recovery, private diagnostics and Debian packaging.
