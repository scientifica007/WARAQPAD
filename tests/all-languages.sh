#!/bin/sh
# Each test application has its own configuration and private database.
set -eu
: "${WARAQ_TEST_PROFILE:?Run under scripts/wayland-test.sh}"
for language in en ar fr; do
    XDG_DATA_HOME="$HOME/$language/data" XDG_CONFIG_HOME="$HOME/$language/config" \
        WARAQ_TEST_LANG=$language /usr/bin/python3 tests/gui.py
done
