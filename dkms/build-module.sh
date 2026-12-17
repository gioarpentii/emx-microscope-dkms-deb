#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -euo pipefail
kernel=${1:?kernel release required}
headers=${2:?kernel headers directory required}
shift 2
cd "$(dirname "$0")"
case "$kernel" in
    6.12|6.12.*|6.12-*) series=6.12;;
    6.18|6.18.*|6.18-*) series=6.18;;
    *) echo "Unsupported kernel: $kernel" >&2; exit 1;;
esac
config="$headers/include/config/auto.conf"
[[ -f "$config" && -r "$headers/Module.symvers" ]] || { echo "Incomplete kernel headers for $kernel" >&2; exit 1; }
for symbol in VIDEO_EM28XX VIDEO_EM28XX_V4L2; do
    grep -qx "CONFIG_$symbol=m" "$config" || { echo "CONFIG_$symbol must be modular" >&2; exit 1; }
done
expected=(em28xx em28xx-v4l)
for entry in VIDEO_EM28XX_ALSA:em28xx-alsa VIDEO_EM28XX_DVB:em28xx-dvb VIDEO_EM28XX_RC:em28xx-rc; do
    symbol=${entry%:*}; name=${entry#*:}
    if grep -qx "CONFIG_$symbol=y" "$config"; then
        echo "Cannot replace a built-in companion module: CONFIG_$symbol" >&2; exit 1
    fi
    if grep -qx "CONFIG_$symbol=m" "$config"; then expected+=("$name"); fi
done
[[ -f "vendor/$series/drivers/media/usb/em28xx/Makefile" ]] || { echo "Missing packaged source for $series" >&2; exit 1; }
rm -rf work output
mkdir -p work output
cp -a "vendor/$series/drivers" work/
module_dir="$PWD/work/drivers/media/usb/em28xx"
make -C "$headers" M="$module_dir" "$@" modules
for module in "${expected[@]}"; do
    test -s "$module_dir/$module.ko"
    cp "$module_dir/$module.ko" output/
done
printf 'Built: %s\n' "${expected[*]}"
