#!/bin/sh
# Stage only application files. Never read local settings or database contents.
set -eu
umask 022
cd "$(dirname "$0")/.."
export LC_ALL=C.UTF-8 TZ=UTC
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-1797897600}"
app=io.github.scientifica007.WaraqPad
version=$(sed -n '1s/^waraqpad (\([^)]*\)).*/\1/p' packaging/changelog)
dpkg --validate-version "$version"
deb=waraqpad_${version}_all.deb

mkdir -p dist
tmp=$(mktemp -d dist/stage.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
pkg=$tmp/root
share=$pkg/usr/share
doc=$share/doc/waraqpad
install -d "$pkg/DEBIAN" "$share/waraqpad/waraqpad" "$doc/docs"
install -Dm755 waraqpad "$pkg/usr/bin/waraqpad"
install -m644 src/waraqpad/*.py src/waraqpad/*.css "$share/waraqpad/waraqpad/"
install -Dm644 "assets/$app.svg" "$share/icons/hicolor/scalable/apps/$app.svg"
install -Dm644 "packaging/$app.desktop" "$share/applications/$app.desktop"
install -Dm644 "packaging/$app.metainfo.xml" "$share/metainfo/$app.metainfo.xml"

for lang in ar fr; do
    messages="$share/locale/$lang/LC_MESSAGES"
    install -d "$messages"
    pybabel compile -l "$lang" -i "translations/$lang.po" -o "$messages/waraqpad.mo"
    test -s "$messages/waraqpad.mo"
done

install -m644 LICENSE "$doc/copyright"
install -m644 README.md "$doc/"
gzip -n -9 -c packaging/changelog > "$doc/changelog.Debian.gz"
if test -f CHANGELOG.md; then gzip -n -9 -c CHANGELOG.md > "$doc/changelog.gz"; fi
# Ship the guides linked by the installed README.
for guide in docs/USER_GUIDE*.md docs/DEPENDENCIES.md docs/INSTALLATION.md docs/UNINSTALLATION.md \
             docs/KNOWN_LIMITATIONS.md docs/PRIVACY.md docs/DIAGNOSTICS.md docs/MIGRATION.md; do
    if test -f "$guide"; then install -m644 "$guide" "$doc/docs/"; fi
done

# Per-file KiB rounding, plus one KiB for each directory.
size=$(find "$pkg/usr" -printf '%y %s\n' | awk '{s += ($1 == "d" ? 1 : int(($2+1023)/1024))} END {print s}')
sed -e "s/@VERSION@/$version/" -e "s/@SIZE@/$size/" packaging/control.in > "$pkg/DEBIAN/control"
(cd "$pkg" && find usr -type f -print0 | sort -z | xargs -0 md5sum > DEBIAN/md5sums)
find "$pkg" -exec touch -d "@$SOURCE_DATE_EPOCH" {} +
dpkg-deb --root-owner-group --threads-max=1 -Zxz -z9 --build "$pkg" "$tmp/$deb"
# Publish checksums only for the package built from this tree.
mv "$tmp/$deb" dist/
(cd dist && sha256sum "$deb" > SHA256SUMS.new && mv SHA256SUMS.new SHA256SUMS)
(cd dist && sha256sum -c SHA256SUMS)
