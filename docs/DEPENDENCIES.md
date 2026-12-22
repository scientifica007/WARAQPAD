# WARAQPAD 1.0.0 dependencies

The Debian package is architecture independent. The test platform is
Ubuntu 26.04.1 LTS amd64 with GNOME. These are the declared minimums.
Testing on that platform does not establish compatibility with every
older combination or Linux distribution.

| Debian package | Requirement | Purpose |
|---|---|---|
| `python3` | 3.12 or newer | Interpreter, sqlite3, gettext and JSON |
| `python3-gi` | Distribution version | Python bindings for GObject introspection |
| `gir1.2-gtk-4.0` | 4.14 or newer | GTK and GDK, with their distribution dependencies including Pango |
| `gir1.2-adw-1` | 1.5 or newer | libadwaita windows, preferences and dialogs |
| `libsqlite3-0` | 3.37 or newer | SQLite STRICT tables and local transactions |

The package uses distribution libraries. Download and disk costs depend on
what is already installed. [Simulate installation](INSTALLATION.md) to check.
Allow space for notes, backups and a database copy and journal during migration.

## Building and testing

Use the system Python. The build needs dpkg, coreutils, findutils, sed,
awk, gzip and python3-babel. Babel compiles the Arabic and French catalogs.
It is also used when running translated source checkouts. The installed
application reads compiled catalogs.

The private package test needs desktop-file-utils and appstream. Archived
candidate upgrades run only when those DEBs and their manifests are staged.
The optional headless tests use GNOME Shell, Bash, a private D-Bus session
and GTK introspection. The packaged smoke test also uses strace, dbus-monitor
and gdbus. These tools are separate from the application runtime.
