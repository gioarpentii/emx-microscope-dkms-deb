# Validation checklist

## Current evidence

- Prior manually modified Debian `6.12.95+deb13-amd64`: camera initialization, V4L2 registration and formats up to 1280×1024 reported. No confirmed frame capture from that specific AMD64 session.
- Prior manually modified Raspberry Pi `6.18.35-v8+`: `/dev/video0`, streaming and raw BA81 capture reported at approximately 4.73 fps. Prior tree also contained local edits to `em28xx-cards.c`; no separate patch for those edits was available. This project reproduces the two recovered fixes, not undocumented edits.
- Initial local validation: five unit tests passed, Bash scripts parsed successfully, and the camera transformation was checked against the previously saved original Debian camera C source. The workflow YAML parsed locally.
- This project starts as an experimental package. Actual source retrieval, package build, DKMS compilation, signing, installation, upgrade and device behavior must be verified by CI/on physical hardware. The initial local tests covered patch anchors and DKMS configuration only.

- Raspberry Pi ARM64, Debian Trixie, `6.18.65+rpt-rpi-v8`, DKMS 0.1.0 in a Docker test container: manually selected ALT 4 gave zero logged USB packet errors in the 20-frame capture. A subsequent 1000-frame 1280x1024 BA81 raw stream at ALT 4 returned 1000 frame-sized chunks in 212.019 s; 960 had one trailing zero byte and 40 had none. ALT 2 returned up to 465916 trailing zero bytes despite no logged USB errors; ALT 7 had repeated packet-42 `-EXDEV`. Visual confirmation and kernel logs from the longer capture were not supplied. These results validate the workaround, not the rebuilt 0.1.1 module.

### Regression checks for ALT 4

- With the new module loaded and capture stopped, set `alt=0` to test automatic selection. Start BA81 capture and read `bAlternateSetting` from the USB interface behind the video node **during** streaming. Expected: 4 on the identified EM2750/MT9M001 with a 2304-byte endpoint. For example, on `/dev/video0`:
  `cat "$(readlink -f /sys/class/video4linux/video0/device)/bAlternateSetting"`.
- Compare with a valid manual `alt=5` override on a new stream; the actual setting should be 5. Reset to 0 afterwards.
- Repeat the 1000-frame raw tail check and inspect the captured image and new kernel messages. Confirm other devices/modes preserve their normal automatic selection. Do not treat frame length or zero-tail checks alone as proof of picture integrity.
- For 0.1.1, all 13 local tests passed, including the C decision regression test with stubs, and the transformation applied to both pinned source versions. These checks do not compile or exercise the kernel USB driver.

## Build verification

- Run `python3 -m unittest discover -s tests -v`.
- Run `scripts/build-deb.sh` and inspect `dist/`.
- Run `scripts/test-package.sh <deb> <exact-kernel-release>` as root **inside a disposable test VM/container** with DKMS and matching headers (it extracts payload files under `/usr/src` and registers a DKMS module).
- Check `modinfo -F vermagic` against the exact kernel ABI. Ensure every modular EM28xx extension is included. This is not a module-load test.

## Hardware: AMD64 and ARM64, including actual Raspberry Pi kernel

1. Record OS, `uname -r`, `lsusb -d eb1a:2750`, `modinfo -n em28xx`, Secure Boot state and existing devices before installation.
2. Install matching headers and the `.deb`, verify DKMS status and reboot.
3. Plug in microscope, inspect `sudo dmesg` for `sensor MT9M001 detected`, decoder graph skip and V4L2 registration. Check for module verification and unknown-symbol errors.
4. Confirm video device remains registered; enumerate formats and controls with `v4l2-ctl --all` and `--list-formats-ext`.
5. Capture at a supported resolution using the correct `/dev/videoX`; view/decode the resulting frames, check negotiated pixel format, color, size, stability and practical frame rate. Try 1280x1024 where available.
6. Detach and reconnect the device; repeat capture. Check other EM28xx devices if present.
7. Upgrade to a new kernel in the same supported series with its headers installed. Confirm DKMS automatically builds for it, reboot and repeat capture. Test rollback and purge/reboot.
8. Record exact package version, upstream source commit (`/usr/src/em28xx-microscope-<version>/vendor/<series>/UPSTREAM`), kernel release, architecture, logs and results in a GitHub issue. Do not promote the prerelease until relevant checks pass.

Unsupported kernels are intentionally skipped by DKMS and will use the stock module; they do not have the microscope patch. A new kernel can also fail compilation if APIs have changed. Keep a known-good installed kernel available until the upgrade has been tested.
