#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
cd "$(dirname "$0")/.."
# Optional existing, clean kernel trees: KERNEL_SOURCE_612 and KERNEL_SOURCE_618.
# Network access is needed on the package build host only, never on a DKMS client.
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/vendor"
while read -r series repo tag extra; do
    [[ -z "$series" || "$series" == \#* ]] && continue
    [[ "$series" =~ ^6\.(12|18)$ && -z "${extra:-}" ]] || { echo "Bad sources.tsv line" >&2; exit 1; }
    key=KERNEL_SOURCE_${series/./}
    tree=${!key:-}
    if [[ -z "$tree" ]]; then
        tree="$tmp/linux-$series"
        git clone --quiet --depth=1 --filter=blob:none --sparse --branch "$tag" "$repo" "$tree"
        git -C "$tree" sparse-checkout set drivers/media LICENSES
    else
        tree=$(realpath "$tree")
        [[ -z $(git -C "$tree" status --porcelain --untracked-files=no) ]] || { echo "Source tree must be clean: $tree" >&2; exit 1; }
        [[ $(git -C "$tree" rev-parse HEAD) == $(git -C "$tree" rev-parse "$tag^{commit}") ]] || { echo "Source tree must match $tag" >&2; exit 1; }
    fi
    out="$tmp/vendor/$series"
    mkdir -p "$out/drivers/media/usb" "$out/drivers/media/tuners" "$out/drivers/media/dvb-frontends"
    cp -a "$tree/drivers/media/usb/em28xx" "$out/drivers/media/usb/"
    # Copy only private tuner/frontend headers, including subdirectories.
    for dir in tuners dvb-frontends; do
        (cd "$tree/drivers/media/$dir" && find . -type f -name '*.h' -print0 | tar --null -T - -cf -) | tar -xf - -C "$out/drivers/media/$dir"
    done
    cp -a "$tree/COPYING" "$tree/LICENSES" "$out/"
    printf 'Repository: %s\nTag: %s\nCommit: %s\n' "$repo" "$tag" "$(git -C "$tree" rev-parse HEAD)" > "$out/UPSTREAM"
    python3 scripts/apply-fixes.py "$out/drivers/media/usb/em28xx"
    # Kbuild's srctree is the installed headers tree, not the vendored sources.
    sed -i 's|$(srctree)/drivers/media/|$(src)/../../|g' "$out/drivers/media/usb/em28xx/Makefile"
    printf 'Prepared %s at %s\n' "$series" "$tag"
done < sources.tsv
for series in 6.12 6.18; do [[ -f "$tmp/vendor/$series/UPSTREAM" ]]; done
rm -rf vendor
mv "$tmp/vendor" vendor
