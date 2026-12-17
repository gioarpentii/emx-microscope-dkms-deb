#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Run in a disposable Debian environment with dkms and the target kernel headers.
set -euo pipefail
if [[ $EUID -ne 0 ]]; then echo 'Run as root inside a test VM/container' >&2; exit 1; fi
package=$(realpath "${1:?path to DKMS .deb required}")
kernel=${2:?exact target kernel release required}
version=$(dpkg-deb -f "$package" Version)
module=em28xx-microscope
arch=$(uname -m)
[[ -r /lib/modules/$kernel/build/Module.symvers ]] || { echo "Missing matching headers: $kernel" >&2; exit 1; }
# Use a clean, disposable environment. Register and build the real packaged source.
dpkg-deb -x "$package" /
dkms add -m "$module" -v "$version"
dkms build -m "$module" -v "$version" -k "$kernel"
dkms status -m "$module" -v "$version" -k "$kernel"
compiled="/var/lib/dkms/$module/$version/$kernel/$arch/module"
[[ -d "$compiled" ]] || { echo "Cannot locate DKMS output: $compiled" >&2; exit 1; }
mkdir -p dist
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
for name in em28xx em28xx-v4l; do test -s "$compiled/$name.ko"; done
for ko in "$compiled/"*.ko; do
    [[ $(modinfo -F vermagic "$ko" | cut -d' ' -f1) == "$kernel" ]]
    cp "$ko" "$work/"
done
printf 'Kernel ABI: %s\nMachine: %s\nPackage: %s\nThese test binaries are not a portable installation package.\n' "$kernel" "$arch" "$version" > "$work/BUILD.txt"
tar -C "$work" -cJf "dist/em28xx-${version}-${kernel}-${arch}-modules.tar.xz" .
