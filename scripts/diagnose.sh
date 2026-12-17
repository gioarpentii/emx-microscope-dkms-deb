#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
set -u
printf '=== Kernel and architecture ===\n'
uname -a
cat /etc/os-release
printf '\n=== USB microscope ===\n'
lsusb -d eb1a:2750
lsusb -t
printf '\n=== DKMS ===\n'
dkms status
printf '\n=== Module paths and ABI ===\n'
for name in em28xx em28xx-v4l em28xx-rc em28xx-alsa em28xx-dvb; do
    modinfo -n "$name" 2>/dev/null || true
    modinfo -F vermagic "$name" 2>/dev/null || true
done
printf '\n=== Secure Boot ===\n'
if command -v mokutil >/dev/null; then mokutil --sb-state; fi
printf '\n=== Video devices ===\n'
v4l2-ctl --list-devices
printf '\n=== Driver logs ===\n'
dmesg | grep -Ei 'em28|em27|2750|mt9m|micron|module verification|unknown symbol' | tail -n 150
