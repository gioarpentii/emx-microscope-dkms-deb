#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(cat VERSION)
[[ "$version" == "$(dpkg-parsechangelog -SVersion)" ]] || { echo 'VERSION and debian/changelog disagree' >&2; exit 1; }
# Re-vendor old caches rather than packaging a pre-exposure-control driver.
markers=('MT9M001: ALT 4 Bayer isoc quirk'
         'MT9M001: raw sensor exposure/gain controls'
         'Skip unregistered VBI queue')
needs_vendor=0
for series in 6.12 6.18; do
    if [[ ! -f vendor/$series/UPSTREAM ]]; then
        needs_vendor=1
    fi
    for marker in "${markers[@]}"; do
        if ! grep -Fq "$marker" "vendor/$series/drivers/media/usb/em28xx/em28xx-video.c"; then
            needs_vendor=1
        fi
    done
done
if [[ $needs_vendor == 1 ]]; then
    scripts/vendor-sources.sh
fi
# Build in a temporary directory, leaving no generated Debian files in the repo.
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
src="$root/em28xx-microscope-$version"
mkdir -p "$src" dist
for entry in VERSION LICENSE README.md sources.tsv debian dkms scripts tests docs patches .github .gitignore .gitattributes vendor; do
    cp -a "$entry" "$src/"
done
# Includes the actual patched C sources and all private headers used in the DEB.
tar -C "$root" -cJf "dist/em28xx-microscope-${version}-source.tar.xz" "$(basename "$src")"
(cd "$src" && dpkg-buildpackage -us -uc -b)
deb="$root/em28xx-microscope-dkms_${version}_all.deb"
[[ $(dpkg-deb -f "$deb" Architecture) == all ]]
cp "$deb" dist/
# Inspect the actual installed payload and version substitution.
mkdir "$root/check"
dpkg-deb -x "$deb" "$root/check"
installed="$root/check/usr/src/em28xx-microscope-$version"
grep -Fx "PACKAGE_VERSION=\"$version\"" "$installed/dkms.conf"
for series in 6.12 6.18; do
    grep -Fq 'case 0x8421:' "$installed/vendor/$series/drivers/media/usb/em28xx/em28xx-camera.c"
    grep -Fq 'MT9M001: skipping decoder media graph creation' "$installed/vendor/$series/drivers/media/usb/em28xx/em28xx-video.c"
    for marker in "${markers[@]}"; do
        grep -Fq "$marker" "$installed/vendor/$series/drivers/media/usb/em28xx/em28xx-video.c"
    done
done
(cd dist && sha256sum "em28xx-microscope-dkms_${version}_all.deb" "em28xx-microscope-${version}-source.tar.xz" > SHA256SUMS)
ls -lh dist/
