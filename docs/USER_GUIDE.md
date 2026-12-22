# WARAQPAD · Quick guide

[العربية](USER_GUIDE.ar.md) · [Français](USER_GUIDE.fr.md)

## Make a note

Launch WARAQPAD and choose **New note**. Type a title or leave it empty. The
manager uses the first line if you leave the title blank. Pasted markup
stays plain text. Changes save automatically.

Use the color button for eight paper colors, custom paper or ink, and text
size. A low-contrast choice falls back to legible ink. The star marks a
favorite. **Note details** sets the priority, group and comma-separated tags.

| Shortcut | Action |
|---|---|
| Ctrl+N / Ctrl+M | New note / open manager |
| Ctrl+W / Ctrl+Q | Hide note or close manager / save and quit |
| Ctrl+D / Ctrl+I | Duplicate without reminder / details |
| Ctrl+L / Ctrl+T | Toggle bullets on selected lines / add task |
| Ctrl+R / Ctrl+H | Reminder / toggle bottom toolbar |
| Ctrl++ / Ctrl+− / Ctrl+0 | Enlarge / reduce / reset font |
| Ctrl+Z / Ctrl+Shift+Z | Undo / redo text edits |
| Ctrl+F / Ctrl+E | Search / select multiple notes in the manager |
| Ctrl+, / F10 | Preferences / note menu |

## Make room for tasks

Press **Ctrl+Shift+L** or use the two-pane button near the menu. Each note
remembers its layout, divider, order and completed-task filter.

| Layout | Behavior |
|---|---|
| Smart layout | New notes start here. Empty notes with tasks give most space to the list. A wide window can switch to columns. Changes wait for resize, task changes or leaving the editor. |
| Classic | RC1 notes retain text above the list. |
| Adjustable split | Drag up to enlarge the checklist. **Reset divider** centers the split. |
| Tasks only / Text only | Keep the title. Show one part and preserve the other. |
| Tasks on the right / left | Choose the physical side in any language. Below 470 pixels, panes stack temporarily. |

Dragging in Smart layout selects a manual split. Return to Smart for automatic
sizing. **Ctrl+T** from Text only switches back to Smart. Use **Enter** after
typing to add a task, **Shift+Enter** for a line break, **Ctrl+Up/Down** to
navigate, **Ctrl+Space** to toggle and **Alt+Up/Down** to move a task in manual
order. Movement is also available in Task details.

Choose pending first, priority or due date in the layout menu. Choose manual
order to return to your original sequence. Hide completed tasks without losing
their completion dates. The counter includes hidden tasks.

Check a task to complete it or uncheck to reopen. Task details show priority,
due date and completion time. Enter dates as `YYYY-MM-DD` or use the calendar.
Task dates are labels. Set a note reminder for an alert.

## Find and recover

Closing the manager leaves visible notes on screen. Open **Hidden** to
retrieve a closed note. Search within the current view by text, task or tag.
Clear filters to see more results. The main menu can open every matching
note. Use selection mode to open or hide just a few.

**Restore** in Trash or Archived returns a note to Hidden. Activating the
row restores and opens it. Permanent deletion requires confirmation.

## Reminders

Choose the date button, local 24-hour time and a repeat interval. The
manager's **Review** button shows pending reminders. **Open** and **Dismiss**
advance a repeating reminder or clear a one-time alert. Snoozing adds ten
minutes without changing the regular schedule. Archived and trashed notes
pause alerts. Closing a GNOME banner alone leaves the alert pending. Use Review to open, snooze or dismiss it so the next queued alert can appear. Duplicate imports can produce extra reminders.

WARAQPAD stays running with all windows closed while reminders are active.
**Quit** stops notifications. Overdue reminders appear on the next launch.
Enable **Start at login** in Preferences after installing. Check desktop
notification permissions if alerts are silent. Language changes require a full quit.

## Windows and backups

[Drag the header or edges](https://help.gnome.org/gnome-help/shell-windows-states.html).
On GNOME try **Alt+Space** for always-on-top or all-workspace options when
available. **Super+Shift+Page Up/Down** [moves the focused window to another
workspace](https://help.gnome.org/gnome-help/shell-workspaces-movewindow.html).
Wayland handles placement. WARAQPAD restores normal window dimensions.

Use the manager menu to **Create local backup**. Snapshots go to
`$XDG_DATA_HOME/waraqpad/backups/`, usually `~/.local/share/waraqpad/backups/`.
Keep a copy on another local device. JSON export includes trash and archive.
Always choose a fresh filename. **Restore backup** and **Import JSON** add
copies with new IDs and hide previously visible copies. Existing notes stay
intact. If a task's completion flag and timestamp disagree, the whole JSON
import is rejected. Keep the original file and check a copy against the
[format rules](MIGRATION.md). See [limits](KNOWN_LIMITATIONS.md) before importing large files.

Enable daily or weekly backups in Preferences. They are off by default.
Keep 1–30 automatic snapshots (default 7). A due backup is checked when the
app starts and periodically while it runs. Retention leaves manual and
[pre-upgrade](MIGRATION.md) copies alone. Protect unencrypted backup files.

Use **Save diagnostics** for a technical snapshot or the manager's test
session controls to start, stop, export or clear a local recording. Recording
is off initially. See [diagnostics and WTSR](DIAGNOSTICS.md) for privacy and limits.
