# Installing WARAQPAD 1.0.0

This release targets Ubuntu 26.04 LTS with GNOME. Use an ordinary
desktop account. Save a backup and quit any running copy before upgrading.

Version 1.0.0 keeps the RC2 and RC3 database format. Opening an RC1 database creates
a verified backup before upgrading it. This applies to login startup and
source launches too. RC1 cannot open the new format.
Keep the earlier package and read [migration and rollback](MIGRATION.md).

## Check the local package

From the checkout, enter `dist/`. If you received the package separately,
put the DEB and its trusted `SHA256SUMS` in the same directory and open it.

```sh
grep -F '  waraqpad_1.0.0_all.deb' SHA256SUMS | sha256sum -c -
dpkg-deb --info ./waraqpad_1.0.0_all.deb
apt-get --simulate install ./waraqpad_1.0.0_all.deb
```

Stop on a checksum mismatch. The checksum detects changes relative to
the supplied manifest. Obtain both files from a trusted source.

Review the proposed downloads and disk space before installing. WARAQPAD
uses system packages `python3` (3.12+), `python3-gi`, `gir1.2-gtk-4.0`
(4.14+), `gir1.2-adw-1` (1.5+) and `libsqlite3-0` (3.37+). Python supplies
the SQLite bindings and gettext. APT may need an internet connection to fetch
missing dependencies. The application runs offline.

## Install after reviewing the simulation

The following command changes the system and requires administrator approval.

```sh
sudo apt install ./waraqpad_1.0.0_all.deb
```

Open **WARAQPAD** from GNOME Activities or run `waraqpad --manager` as your
regular user. Run `waraqpad --new` for a fresh note or `waraqpad --version`
to check the version. Read the [user guide](USER_GUIDE.md) in the checkout
or at `/usr/share/doc/waraqpad/docs/USER_GUIDE.md` after installation.
Login startup is optional.

## Build from source

Install the [build and test dependencies](DEPENDENCIES.md). Run these
commands as an ordinary user from the repository root.

```sh
scripts/build-deb.sh
scripts/test-package.sh
```

The build uses the release timestamp by default. Keep `SOURCE_DATE_EPOCH`
and the build tools unchanged for a byte-for-byte comparison. The test uses
a temporary dpkg root, synthetic data and the host's runtime dependency
records. It does not register anything in the host package database.
