# WARAQPAD

**Small footprint. Clear mind.**

Keep a note beside your work, check off tasks and set reminders. WARAQPAD
opens each note in its own GTK window. It runs offline and saves your work
automatically in a local SQLite database. The interface is available in
Arabic, English and French.

## Install or upgrade to 1.0.0

The target desktop is **Ubuntu 26.04 LTS with GNOME**. Tests include
Ubuntu 26.04.1 on amd64 and an isolated headless GNOME Wayland session.
Window placement and workspace controls depend on your desktop.

Get the DEB and its trusted checksum file from
[the project releases](https://github.com/scientifica007/WARAQPAD/releases).
If upgrading, make a separate backup and quit with **Ctrl+Q** first.
RC2 and RC3 use the current database format. Opening an RC1 library creates
a verified snapshot before migration. Read the [rollback guide](docs/MIGRATION.md).

In the download directory, verify the DEB and review the proposed changes.

```sh
grep -F '  waraqpad_1.0.0_all.deb' SHA256SUMS | sha256sum -c -
apt-get --simulate install ./waraqpad_1.0.0_all.deb
```

Proceed only if the checksum passes and the proposed changes are acceptable.

```sh
sudo apt install ./waraqpad_1.0.0_all.deb
```

APT supplies Python 3.12+, python3-gi, GTK 4.14+ and libadwaita 1.5+
introspection packages, and SQLite 3.37+ as needed.
See [dependencies](docs/DEPENDENCIES.md) and [installation](docs/INSTALLATION.md).

## Use WARAQPAD

Open WARAQPAD from Activities or run `waraqpad --manager` as your normal user.

- **Ctrl+N** creates a note. **Ctrl+T** adds a task.
- **Ctrl+Shift+L** chooses a layout. Give a long checklist the whole note,
  move tasks to either side or drag the divider. Hidden text stays saved.
- **Ctrl+R** sets a reminder. Closing the manager leaves notes open. Closing
  the last window keeps reminders running. **Ctrl+Q** quits the application.
  Missed alerts return at the next launch.
- **Ctrl+W** hides a note. Use the manager to search by text or tag,
  restore items from Trash, and create or restore backups.

Notes, JSON exports and backups are unencrypted. Protect your account
and any copies you make. [Privacy](docs/PRIVACY.md) ·
[Diagnostics](docs/DIAGNOSTICS.md) · [Limitations](docs/KNOWN_LIMITATIONS.md)

**Guides** · [العربية](docs/USER_GUIDE.ar.md) ·
[English](docs/USER_GUIDE.md) · [Français](docs/USER_GUIDE.fr.md)

## Remove the package

Quit fully, review `apt-get --simulate remove waraqpad`, then use
`sudo apt remove waraqpad` if you approve. Notes and preferences remain.
See [removal and optional erasure](docs/UNINSTALLATION.md).

## Build from source

Install the [build dependencies](docs/DEPENDENCIES.md) and run these
commands from the repository root as a regular user.

```sh
scripts/unit-tests.sh
scripts/build-deb.sh
(cd dist && sha256sum -c SHA256SUMS)
scripts/test-package.sh
```

[Project and contributions](https://github.com/scientifica007/WARAQPAD) ·
[MIT license](https://github.com/scientifica007/WARAQPAD/blob/main/LICENSE)
