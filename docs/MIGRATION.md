# Data integrity and rollback · 1.0.0

Version 1.0.0 uses the same SQLite and JSON schema v2 as RC2 and RC3.
An upgrade from either version needs no database migration. To return to
RC3, quit fully, preserve an independent backup and use the verified RC3
package. RC1 recovery requires the original v1 snapshot.

## Before upgrading

Quit all WARAQPAD windows with **Ctrl+Q**, including any instance holding
reminders. Save an independent manual backup before upgrading if possible.
Keep the RC1 package and its original checksum manifest. Confirm adequate
free space for a database copy and SQLite journal. The data folder must be
on a local filesystem that supports locking, hard links and directory
synchronization. Notes and backups contain unencrypted personal data.

The Debian package does not open the account's library. The first **application
launch with a v1 database**, including login startup or launching from a checkout,
performs the migration under that account. Running the development
executable with the normal XDG profile would trigger this step too.

## What changes on first launch

1. The app locks the data directory. SQLite reserves the writer using
   `BEGIN IMMEDIATE`. WARAQPAD checks the application ID, schema version and
   exact table definition. Unknown formats stop here.
2. For v1 only, a separate read-only connection uses SQLite's online backup
   API while the writer reservation is held. It includes committed changes
   in the write-ahead log. SQLite checks the integrity of the private v1
   copy. WARAQPAD validates its schema and every note and task.
3. The app synchronizes the private snapshot, publishes it under a new name
   without overwriting an existing file and synchronizes the containing
   directory. The default location is
   `~/.local/share/waraqpad/backups/waraqpad-pre-v2-YYYYMMDD-HHMMSS-ffffff.sqlite3`.
   The timestamp is local time. An absolute `XDG_DATA_HOME` replaces
   `~/.local/share`. The snapshot is readable by its owner only (0600).
4. Only after successful backup, four additive `ALTER TABLE` statements
   and `PRAGMA user_version = 2` execute within the transaction. The app
   checks schema and integrity again before committing. It preserves
   original IDs, the autoincrement counter, timestamps, note content,
   colors, task order, completion times, due dates and reminder anchors.
   Preferences and the login entry live separately and remain unchanged.

| Field | RC1 notes after migration or import | New notes |
|---|---|---|
| `layout` | `classic` | `smart` |
| `split` | 50% for text | 50% for text |
| `task_sort` | `manual` | `manual` |
| `hide_done` | false | false |

The layout accepts `classic`, `split`, `tasks`, `text`, `left`, `right`
and `smart`. Left and right identify the physical task side. The saved
text percentage ranges from 10 through 90. Task presentation can sort by
status, priority or due date. Changing these display settings preserves
the note's edit timestamp.

Backup failure aborts migration. A failed schema change rolls back. Keep
the entire data directory and any journal files intact after an unexpected
exit. SQLite can recover the transaction on the next launch. A retry may
leave another verified pre-upgrade snapshot. Opening a v2 library does
not trigger another migration.

## Exchange or exact recovery

- **Import JSON** and **Restore backup** in the manager add copies in a
  single transaction. Existing notes stay intact. Copies have new IDs.
  Previously visible copies become hidden. Imported reminders can produce
  duplicate alerts. Use these operations to merge records.
- WARAQPAD 1.0.0 reads v1 and v2 files. JSON v2 adds `application_version` and
  `exported_at` in UTC. The envelope's `version` identifies the exchange
  format. Each note contains the four view fields. A malformed record
  aborts the whole import. A pending task requires `done=false` and
  `completed=0`. A completed task requires `done=true` and a positive
  completion timestamp. Older SQLite libraries and snapshots remain
  readable even if an earlier import stored contradictory fields. If such
  an export fails validation, preserve the original and verify task states
  before correcting a copy. See [file limits](KNOWN_LIMITATIONS.md).
- An **exact recovery** uses a verified, standalone SQLite snapshot as
  `notes.sqlite3` in a **new, empty** data directory while the app is
  stopped. It preserves IDs and the state at snapshot time. Any changes
  after that snapshot remain in the original directory. Copy the whole
  snapshot, never just the main file of an active SQLite database.

## Returning to RC1

RC1 cannot open schema v2 or import v2 JSON. Changing the package alone
will leave the database at v2. Do not edit the schema version manually.

1. Quit fully and retain a separate backup of your current library. Preserve the complete
   original data directory, including sidecars, along with the config
   directory. Prevent a new login launch during the switch.
2. Verify the saved RC1 package against its preserved `SHA256SUMS`. After
   checking the proposed downgrade, switch to that package. Before starting the app,
   prepare a fresh private directory outside the repository with a
   `waraqpad` subdirectory (0700). Copy the verified **pre-v2** snapshot
   into the subdirectory as `notes.sqlite3` (0600).
3. Set `XDG_DATA_HOME` to that fresh absolute parent for the RC1 launch.
   Use the matching user configuration or a separate private copy.
   Verify your notes, tasks, reminders and sizes. Overdue alerts may appear.
4. Keep the newer library safe until any later edits have been reconciled.
   For a permanent switch, quit again, preserve the old directories
   under distinct names and use the verified restored folder at the
   normal XDG location. Never overlay files in a live database directory.
