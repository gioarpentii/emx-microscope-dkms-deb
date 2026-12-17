# EM28xx microscope DKMS

**Experimental driver packaging for the Empia EM2750 (USB `eb1a:2750`) / Micron MT9M001 (chip ID `0x8421`) USB microscope.**

This repository packages two targeted fixes to the existing Linux EM28xx driver. It does not replace the entire kernel. Install one architecture-independent DKMS `.deb` on Debian ARM64 or AMD64; the package carries the patched source and builds only the EM28xx modules against each installed kernel's headers. There is no network access or full kernel source download during DKMS builds.

## Compatibility

| Target | Status |
| --- | --- |
| Debian 13 Trixie AMD64, Linux 6.12 | Native CI compilation target; earlier manually patched 6.12.95 detected sensor and registered V4L2 |
| Debian 13 Trixie ARM64, Linux 6.12 | Native CI compilation target |
| Raspberry Pi ARM64, Linux 6.18 | Source baseline included; previous locally patched Pi 6.18.35 streamed frames; this package and the Pi kernel variant still need testing |
| Other kernel series | Intentionally excluded until reviewed |

The target kernel must have `CONFIG_VIDEO_EM28XX=m` and `CONFIG_VIDEO_EM28XX_V4L2=m`. An enabled built-in companion module is not supported. The package replaces the stock `em28xx` and `em28xx-v4l` modules and any modular EM28xx ALSA/DVB/RC companions to avoid mixing their private internal structures. Other EM28xx devices may therefore also use these modules; use a test machine first. Linux internal APIs and structures can change within a stable series or downstream kernel. Rebuilds can fail or need new source baselines. Do not treat compilation alone as hardware qualification.

## Install on Debian

Download the `em28xx-microscope-dkms_<version>_all.deb` release asset and `SHA256SUMS` from this repository's Releases page. Verify its checksum against the corresponding entry.

```sh
sha256sum --ignore-missing -c SHA256SUMS
sudo apt update
sudo apt install linux-headers-$(uname -r)
sudo apt install ./em28xx-microscope-dkms_0.1.0_all.deb
sudo reboot
```

Keep the appropriate kernel-header metapackage installed for future OS upgrades, e.g. `linux-headers-amd64` or `linux-headers-arm64` on stock Debian. On Raspberry Pi, keep the header metapackage matching your actual Pi kernel flavour, not the generic ARM64 one. A reboot avoids mixing loaded stock modules and replacement modules. DKMS normally signs modules with a local key; Secure Boot requires an enrolled/accepted signing key (`mokutil --sb-state`, check Debian's DKMS documentation). Never disable Secure Boot just to install the driver.

After reboot, connect the microscope:

```sh
dkms status
modinfo -n em28xx
modinfo -n em28xx-v4l
lsusb -d eb1a:2750
v4l2-ctl --list-devices
```

The active module path should be in `/lib/modules/<kernel>/updates/dkms/` (depending on distribution). Identify the microscope's actual `/dev/videoX` before streaming:

```sh
v4l2-ctl -d /dev/videoX --list-formats-ext
v4l2-ctl -d /dev/videoX --stream-mmap=3 --stream-count=30 --stream-to=/tmp/em2750.raw
```

If it fails, run `sudo bash scripts/diagnose.sh` from the repository. See [validation](docs/VALIDATION.md).

### Remove/restore the distribution driver

```sh
sudo apt purge em28xx-microscope-dkms
sudo reboot
modinfo -n em28xx
```

The distribution's modules are retained; DKMS removes its replacement and rebuilds module dependency indexes. No files in the distribution kernel source are modified.

## Build your own `.deb`

On a Debian 13 build host:

```sh
sudo apt update
sudo apt install git ca-certificates python3 build-essential debhelper dh-dkms xz-utils
./scripts/build-deb.sh
```

The first build retrieves two source snapshots from the official stable Linux mirror using the release tags recorded in `sources.tsv`. Each snapshot records its resolved commit in `UPSTREAM`, retains the original license notices and includes only EM28xx and its needed private tuner/frontend headers. `scripts/apply-fixes.py` applies the two changes using exact anchors; unexpected source changes fail instead of silently publishing an unmodified driver. The source versions are maintained independently of the Debian package version. To refresh after reviewing a baseline, update `sources.tsv`, run `scripts/vendor-sources.sh`, bump `VERSION` and `debian/changelog` and rerun all checks.

If you already have clean Git checkouts of the specified tags, you can avoid network use even on the build host:

```sh
KERNEL_SOURCE_612=/path/to/linux-6.12 KERNEL_SOURCE_618=/path/to/linux-6.18 ./scripts/vendor-sources.sh
./scripts/build-deb.sh
```

Outputs under `dist/`:

- `em28xx-microscope-dkms_0.1.0_all.deb` — installable source package (both architectures).
- `em28xx-microscope-0.1.0-source.tar.xz` — complete source distribution, including both patched baselines.
- `SHA256SUMS` — release integrity checksums.

## GitHub Actions / releases

The included workflow builds the `.deb` once and then compiles its DKMS modules on native `ubuntu-24.04` (AMD64) and `ubuntu-24.04-arm` (ARM64) runners inside Debian Trixie containers, against installed Debian headers. It verifies module ABI strings. It never loads a kernel module on a hosted runner. On a tag push, only after both compilation jobs succeed, a **prerelease** is created with the installable `.deb`, full source archive, checksum file, and two ABI-specific compiled `.ko` archives. Those binary archives are for validation or expert inspection, not interchangeable with modules for other kernels.

Create a release after committing a matching `VERSION` and changelog version:

```sh
git tag -a v0.1.0 -m 'Initial experimental DKMS package'
git push origin v0.1.0
```

For Raspberry Pi-specific kernels, run the same package build test on a dedicated ARM64 test machine with the exact Pi headers. The default CI jobs only validate stock Debian headers; do not mark Raspberry Pi supported until actual testing succeeds.

## Driver fixes and provenance

1. Accept MT9M001 ID `0x8421` beside `0x8431`. Bypass mirrored register `0xff` checking only for those IDs at 7-bit I²C address `0x5d` (8-bit write address `0xba`). The ordinary mirrored-ID check is preserved for other sensors.
2. Skip the generic decoder media-graph creation for the direct-initialized MT9M001 legacy path, while preserving all existing error cleanup for other devices.

`patches/recovered-linux-6.12.patch.txt` preserves the previously generated diff for reference. Its original hunk counts are invalid, so it is **not** fed to `patch`; the validated transformation script is authoritative. No new exposure or gain controls, full sensor subdevice implementation or image-processing features are claimed.

Original Linux driver code remains under its existing licenses. New packaging and fix scripts are GPL-2.0-only. See `LICENSE`, `debian/copyright` and the vendored notices in the full source release. The initial maintainer identity in `debian/control` and `debian/changelog` is a placeholder for the repository owner to replace before wider distribution.
