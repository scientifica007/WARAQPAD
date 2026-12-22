# Removing WARAQPAD

## Keep your notes

Quit WARAQPAD with **Ctrl+Q**. Disable login startup in Preferences first
if you do not want it to resume on reinstall. Check the proposed changes
with `apt-get --simulate remove waraqpad`. Once approved, remove the package
with

```sh
sudo apt remove waraqpad
```

Removal and package purge leave each account's notes, trash, backups and
preferences in place. If enabled, the login entry uses `TryExec=waraqpad`
and stays inactive while the executable is absent. Install the package again
and launch it under the same user and XDG settings to resume.

## Permanently erase this account's data

**This step destroys local notes, trash, reminders and managed backups,
including manual, automatic and pre-upgrade copies.**
First export anything you plan to keep to a separate location. Check that
export, then quit WARAQPAD in all sessions. Before uninstalling the package,
run the following command in a terminal **as the account that owns the data**.

```sh
waraqpad --erase-data
```

To confirm, type `ERASE WARAQPAD` exactly. Enter anything else to cancel.
The command checks for an active instance. It also removes preferences and
the application's own login entry. It leaves external exports, copies of
backups and unrelated files alone. Once complete, remove the package as above.
If WARAQPAD is already uninstalled, the same command is available as
`./waraqpad --erase-data` from a trusted checkout.

The default data directory is `~/.local/share/waraqpad/`, with the
database `notes.sqlite3` and managed backups in `backups/`.
Settings are in `~/.config/waraqpad/`, and the optional login entry is
`~/.config/autostart/io.github.scientifica007.WaraqPad.desktop`.
Absolute `XDG_DATA_HOME` and `XDG_CONFIG_HOME` values override the
respective base directories.
