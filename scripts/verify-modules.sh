#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Validate and collect DKMS's persisted module outputs (not the transient build tree).
set -euo pipefail

compiled=${1:?DKMS module directory required}
kernel=${2:?exact target kernel release required}
work=${3:?archive staging directory required}
config=${4:?target kernel auto.conf required}

[[ -d "$compiled" ]] || { echo "Cannot locate DKMS output: $compiled" >&2; exit 1; }
[[ -r "$config" ]] || { echo "Cannot read target kernel configuration: $config" >&2; exit 1; }
mkdir -p "$work"
printf 'DKMS persisted output for %s:\n' "$kernel"
ls -l -- "$compiled"

expected=(em28xx em28xx-v4l)
for entry in VIDEO_EM28XX_ALSA:em28xx-alsa VIDEO_EM28XX_DVB:em28xx-dvb VIDEO_EM28XX_RC:em28xx-rc; do
    if grep -qx "CONFIG_${entry%:*}=m" "$config"; then
        expected+=("${entry#*:}")
    fi
done

for name in "${expected[@]}"; do
    # DKMS may compress installed modules or use underscore-normalized names.
    candidates=()
    bases=("$name")
    [[ "$name" != "${name//-/_}" ]] && bases+=("${name//-/_}")
    for base in "${bases[@]}"; do
        for suffix in .ko .ko.gz .ko.xz .ko.zst; do
            file="$compiled/$base$suffix"
            [[ -f "$file" ]] && candidates+=("$file")
        done
    done
    if (( ${#candidates[@]} != 1 )); then
        printf 'Expected exactly one module for %s, found %s in %s\n' "$name" "${#candidates[@]}" "$compiled" >&2
        exit 1
    fi
    ko=${candidates[0]}
    [[ -s "$ko" ]] || { echo "Empty module: $ko" >&2; exit 1; }
    if ! vermagic=$(modinfo -F vermagic "$ko"); then
        echo "Cannot read module metadata: $ko" >&2
        exit 1
    fi
    # Read the first field rather than relying on a particular space delimiter.
    read -r actual_kernel _ <<< "$vermagic"
    printf '%s: vermagic=%s\n' "$(basename "$ko")" "$vermagic"
    if [[ "$actual_kernel" != "$kernel" ]]; then
        printf 'Kernel ABI mismatch for %s: expected %s, got %s\n' "$ko" "$kernel" "${actual_kernel:-<empty>}" >&2
        exit 1
    fi
    cp -- "$ko" "$work/"
done
printf 'Verified %s modules for %s\n' "${#expected[@]}" "$kernel"
