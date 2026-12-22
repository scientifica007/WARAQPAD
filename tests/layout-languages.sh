#!/bin/sh
# One private GTK app for each script direction, separate from the installed app.
set -eu
: "${WARAQ_TEST_PROFILE:?Run under scripts/wayland-test.sh}"
test "$HOME" = "$WARAQ_TEST_PROFILE"
for language in ar en fr; do
    XDG_DATA_HOME="$HOME/$language/data" XDG_CONFIG_HOME="$HOME/$language/config" \
        WARAQ_TEST_LANG=$language /usr/bin/python3 tests/layouts.py
done
