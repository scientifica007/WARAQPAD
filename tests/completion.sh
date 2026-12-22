#!/bin/sh
# Run through scripts/wayland-test.sh. Two fresh app processes share one trial DB.
set -eu
: "${WARAQ_TEST_PROFILE:?Use scripts/wayland-test.sh}"
test "$WARAQ_TEST_PROFILE" = "$HOME"
test "$WAYLAND_DISPLAY" = wayland-waraq-test
release=${1:-source}
case "$release" in
    source) ;;
    stable)
        version=$(sed -n '1s/^waraqpad (\([^)]*\)).*/\1/p' packaging/changelog)
        deb=dist/waraqpad_${version}_all.deb
        ;;
    rc2|rc3)
        version=1.0.0~$release
        deb=dist/$release/waraqpad_${version}_all.deb
        if ! test -f "$deb"; then deb=dist/waraqpad_${version}_all.deb; fi
        ;;
    *) exit 2 ;;
esac
if [ "$release" != source ]; then
    test "$(dpkg-deb -f "$deb" Version)" = "$version"
    stage=$(mktemp -d "$HOME/completion.XXXXXXXX")
    dpkg-deb -x "$deb" "$stage"
    export PYTHONPATH="$stage/usr/share/waraqpad" XDG_DATA_DIRS="$stage/usr/share:/usr/share"
    release=$(echo "$version" | tr '~' '-')
fi
export GSK_RENDERER=cairo
for lang in ar en fr; do
    export XDG_DATA_HOME="$HOME/completion-$lang/data" XDG_CONFIG_HOME="$HOME/completion-$lang/config"
    for step in exercise restart; do
        /usr/bin/python3 tests/completion.py "$lang" "$step" "$release"
    done
done
