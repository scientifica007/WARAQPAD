#!/bin/sh
# Exercise dpkg in a private filesystem with synthetic user data. No sudo.
set -eu
cd "$(dirname "$0")/.."
if test "$(id -u)" = 0; then echo "Run as an unprivileged user" >&2; exit 1; fi
version=$(sed -n '1s/^waraqpad (\([^)]*\)).*/\1/p' packaging/changelog)
deb=dist/waraqpad_${version}_all.deb
verify_deb() {
    (cd "$(dirname "$1")" && awk -v name="${1##*/}" '$2 == name' SHA256SUMS | sha256sum -c -)
    test "$(dpkg-deb -f "$1" Package)" = waraqpad
    test "$(dpkg-deb -f "$1" Architecture)" = all
    test "$(dpkg-deb -f "$1" Version)" = "$2"
}
verify_deb "$deb" "$version"

root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
export LC_ALL=C.UTF-8 HOME="$root/fixture"
export XDG_DATA_HOME="$HOME/.local/share" XDG_CONFIG_HOME="$HOME/.config"
export XDG_CACHE_HOME="$HOME/.cache" XDG_STATE_HOME="$HOME/.local/state"
export XDG_RUNTIME_DIR="$root/run" DBUS_SESSION_BUS_ADDRESS="unix:path=$root/run/bus"
mkdir -m 700 "$XDG_RUNTIME_DIR"
unset DISPLAY WAYLAND_DISPLAY
admin=$root/var/lib/dpkg
mkdir -p "$HOME" "$admin/info" "$admin/updates"
# Carry over dependency versions from the host. No host files are installed here.
arch=$(dpkg --print-architecture)
set -- python3 python3-gi "gir1.2-gtk-4.0:$arch" "gir1.2-adw-1:$arch" "libsqlite3-0:$arch"
dpkg-query -s "$@" > "$admin/status"
dpkg-query -W -f='${binary:Package}\n' "$@" |
    while read -r dep; do echo '/.' > "$admin/info/$dep.list"; done
private_dpkg() {
    dpkg --root="$root" --log="$root/dpkg.log" --force-not-root "$@"
}
check_install() {
    set -- /usr/bin/python3 -IB packaging/check-install.py "$root" "$1" "$version"
    if command -v dbus-run-session >/dev/null; then
        dbus-run-session -- "$@"
    else
        # Minimal CI containers have no bus. The private address prevents fallback.
        "$@"
    fi
}
private_dpkg --install "$deb"
private_dpkg --verify waraqpad
(cd "$root" && md5sum --quiet -c "$admin/info/waraqpad.md5sums")
program=$root/usr/bin/waraqpad
test "$("$program" --version)" = "WARAQPAD $(echo "$version" | tr '~' '-')"
share=$root/usr/share
test -s "$share/doc/waraqpad/docs/USER_GUIDE.md"
test -s "$share/doc/waraqpad/copyright"
desktop-file-validate "$share/applications/io.github.scientifica007.WaraqPad.desktop"
appstreamcli validate-tree --no-net --strict "$root"
export XDG_DATA_DIRS="$share" PATH="$root/usr/bin:$PATH"
check_install create
private_dpkg --remove waraqpad
test ! -e "$program"
test ! -e "$share/waraqpad"
test -s "$XDG_DATA_HOME/waraqpad/notes.sqlite3"
private_dpkg --install "$deb"
check_install verify
private_dpkg --purge waraqpad
test ! -e "$program"
test -s "$XDG_DATA_HOME/waraqpad/notes.sqlite3"
echo 'PASS: install, verification, removal, reinstall, data retention and purge in a private dpkg root'

# Historical DEBs stay out of Git. A clean checkout still runs the frozen schema tests.
for rc in rc2 rc3; do
    old_version=1.0.0~$rc
    previous=dist/$rc/waraqpad_${old_version}_all.deb
    if ! test -f "$previous"; then
        echo "SKIP: $rc package upgrade requires the preserved DEB in dist/$rc/"
        continue
    fi
    verify_deb "$previous" "$old_version"
    dpkg --compare-versions "$version" gt "$old_version"
    profile="$HOME/upgrade-$rc"
    export XDG_DATA_HOME="$profile/data" XDG_CONFIG_HOME="$profile/config"
    private_dpkg --install "$previous"
    check_install "seed-$rc"
    (cd "$profile" && find . -type f -print0 | xargs -0 sha256sum > "$root/before-$rc")
    private_dpkg --install "$deb"
    private_dpkg --verify waraqpad
    (cd "$profile" && sha256sum --quiet -c "$root/before-$rc")
    check_install "verify-$rc"
    private_dpkg --purge waraqpad
    echo "PASS: private $rc to $version upgrade retained completion state, layouts and data without migration"
done

previous=dist/rc1/waraqpad_1.0.0~rc1_all.deb
if ! test -f "$previous"; then
    echo 'SKIP: RC1 package upgrade requires the preserved DEB in dist/rc1/'
    exit 0
fi
verify_deb "$previous" '1.0.0~rc1'
dpkg --compare-versions "$version" gt '1.0.0~rc1'
export XDG_DATA_HOME="$HOME/upgrade/data" XDG_CONFIG_HOME="$HOME/upgrade/config"
private_dpkg --install "$previous"
check_install seed-rc1
(cd "$HOME/upgrade" && find . -type f -print0 | xargs -0 sha256sum > "$root/before-upgrade")
private_dpkg --install "$deb"
private_dpkg --verify waraqpad
(cd "$HOME/upgrade" && sha256sum --quiet -c "$root/before-upgrade")
check_install migrate
check_install restart
private_dpkg --remove waraqpad
private_dpkg --install "$deb"
check_install restart
private_dpkg --purge waraqpad
private_dpkg --install "$previous"
check_install rollback
private_dpkg --purge waraqpad
echo "PASS: private RC1 to $version upgrade, verified migration, restart, reinstall and RC1 rollback copy"
