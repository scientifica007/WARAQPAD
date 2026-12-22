#!/bin/bash
# Disposable Wayland session. Only use synthetic profiles inside this runner.
set -eu
cd "$(dirname "$0")/.."
if [ "${1:-}" != --inside ]; then
    root=$(mktemp -d)
    trap 'rm -rf -- "$root"' EXIT
    env -i HOME="$root" XDG_RUNTIME_DIR="$root" XDG_CONFIG_HOME="$root/config" \
        XDG_CACHE_HOME="$root/cache" XDG_DATA_HOME="$root/data" XDG_STATE_HOME="$root/state" \
        XDG_CURRENT_DESKTOP=GNOME XDG_SESSION_TYPE=wayland LANG=C.UTF-8 PATH=/usr/bin:/bin \
        GSETTINGS_BACKEND=memory GIO_USE_VFS=local GTK_A11Y=none \
        dbus-run-session -- "$0" --inside "$@" 2>"$root/bus.log" || {
        grep -vE 'dbus-daemon|Lost connection to Wayland|Error reading events from display' "$root/bus.log" | tail -50
        exit 1
    }
    exit 0
fi
shift
export WAYLAND_DISPLAY=wayland-waraq-test GDK_BACKEND=wayland
gnome-shell --headless --no-x11 --wayland-display="$WAYLAND_DISPLAY" --virtual-monitor=1440x900 >"$HOME/shell.log" 2>&1 &
shell=$!
trap 'kill "$shell" 2>/dev/null || true; wait "$shell" || true' EXIT
for i in {1..100}; do
    if [ -S "$HOME/$WAYLAND_DISPLAY" ]; then break; fi
    sleep 0.1
done
if ! kill -0 "$shell"; then tail -20 "$HOME/shell.log"; exit 1; fi
sleep 1
export PYTHONPATH="$PWD/src" PYTHONDONTWRITEBYTECODE=1 WARAQ_TEST_PROFILE="$HOME"
if [ $# = 0 ]; then set -- /usr/bin/python3 tests/gui.py; fi
"$@" 2>&1
