# Local Raspberry Pi image build

`scripts/build_pi_image.sh` builds a Raspberry Pi OS Lite (Bookworm arm64)
image from the current checkout. It does not tag, push or publish anything.

## Requirements

- Docker Desktop with Linux containers (Windows) or Docker on Linux/Ubuntu.
- The privileged build container needs loop devices and arm64 binfmt emulation.
  Verify once before the first build:

```bash
docker run --rm --privileged debian:bookworm bash -c '
  set -e
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq qemu-user-static binfmt-support arch-test e2fsprogs dosfstools parted >/dev/null
  (mount binfmt_misc -t binfmt_misc /proc/sys/fs/binfmt_misc || true)
  dpkg-reconfigure qemu-user-static
  arch-test arm64
  truncate -s 32M /tmp/loop-test.img
  LOOP=$(losetup --find --show /tmp/loop-test.img)
  losetup -d "$LOOP"
  echo PREFLIGHT_OK
'
```

Expected final line: `PREFLIGHT_OK`.

- At least 15 GB free in the work directory (pass `--work-dir` on another drive).

## Build

```bash
bash scripts/build_pi_image.sh --work-dir D:/snackattack-pi-build
```

Outputs:

- `dist/pi-image/snackattack-local-<sha>[-dirty].img.xz`
- `dist/pi-image/snackattack-local-<sha>[-dirty].img.xz.sha256`

Options:

- `--name NAME` — image name (default `snackattack-local-<sha>[-dirty]`)
- `--output-dir DIR` — final artifact directory (default `dist/pi-image`)
- `--work-dir DIR` — build workspace (default `.pi-image-build`, or `SNACKATTACK_PI_BUILD_DIR`; must not contain spaces)
- `--mode MODE` — `auto`, `docker` or `native` (default `auto`; Docker is used on this PC)
- `--keep-work` — keep pi-gen work/deploy directories after a successful build
- `--dry-run` — stage the checkout and config, print the paths, do not build

Default credentials in the image are `pi` / `snackattack` with SSH enabled for
debugging; override the password at build time with `SNACKATTACK_PI_USER_PASS`.
The image name/source commit/branch/dirty/build time are recorded in
`/etc/snackattack-image` on the device.

The image contains the minimal Raspberry Pi OS Lite runtime, Python/Kivy and
RFID dependencies, the app checkout at `/home/pi/snackAttackTrack` with its
venv, KMSDRM boot settings, cron kiosk autostart, device polkit/udev rules,
backlight support and the USB mount helper at
`/usr/local/bin/snackattack-mount.sh`.

## What the stage configures

- Boot config: `dtparam=spi=on`, display auto-detect, `vc4-kms-v3d`,
  `max_framebuffers=2`, `lcd_rotate=2`, `disable_fw_kms_setup=1`,
  `arm_64bit=1`, overscan/boost settings, `gpu_mem=256`, plus
  `fbcon=rotate:2` and `cfg80211.ieee80211_regdom=SE` in `cmdline.txt`.
- Kiosk autostart: `pi` crontab `@reboot /home/pi/snackAttackTrack/run.sh`,
  cron/NetworkManager/udisks2 enabled, groups for SPI/I2C/GPIO/video/input/render.
- Device rules: NetworkManager/timedate/logind/udisks2 polkit rules (so the
  in-app Device section works without a desktop), backlight/PWM udev rule,
  and the USB udev rule + mount helper mounting `/dev/sd*` under
  `/media/snackattack_usb` (auto/vfat/exfat/ntfs).
- Cleanup: build compilers/dev headers, apt lists/caches, docs/man,
  `kivy_examples` and bytecode caches are removed to reduce image size.

## Flash and smoke-test on the Pi

1. Flash the `.img.xz` with Raspberry Pi Imager (choose "Use custom image") or
   `xzcat ... | sudo dd of=/dev/sdX bs=4M status=progress`.
2. Boot the Pi with the display/touch panel attached. Expected: the app starts
   fullscreen without a desktop; screen is rotated 180° and touch lands correctly.
3. Open **System Settings -> Device**: orientation, touch test, brightness,
   Wi-Fi, Date & time and System info rows are present.
4. Plug in a FAT32/exFAT/NTFS USB stick and verify it mounts at
   `/media/snackattack_usb`; run a backup from System Settings and confirm a
   zip appears under `snackattack_backups/`.
5. SSH check: `ssh pi@snackattack.local` (or the router-assigned IP):
   `cat /etc/snackattack-image`, `crontab -l`,
   `systemctl is-enabled cron udisks2 NetworkManager`, `cat /boot/firmware/config.txt`,
   `cat /boot/firmware/cmdline.txt`.
6. Power -> Reboot and Power -> Shut down work from the app; logs contain no
   startup errors.

## Verified local build (2026-12-18)

- Built locally from `feat/pi-image-build` commit `72e9602` on Docker Desktop
  (Windows): `dist/pi-image/snackattack-local-72e9602f99ea.img.xz`, **544 MB**
  compressed (2.84 GiB raw), build time ~25 minutes, `sha256sum -c` OK.
- Inspected the image before flashing: `/home/pi/snackAttackTrack` contains the
  app payload + venv with Kivy (all 320 Python modules incl. `kivy/config.py`),
  RPi.GPIO/mfrc522/spidev, `/etc/snackattack-image` records the source commit,
  crontab has the kiosk `@reboot` line, polkit/udev rules and
  `/usr/local/bin/snackattack-mount.sh` are present with normal permissions,
  and `config.txt`/`cmdline.txt` contain the KMSDRM/SPI/rotate/SE settings.
- Avoid `pip uninstall kivy_examples` in cleanup: it removes Kivy's `.py` files
  (overlapping RECORD) and leaves the image with `No module named kivy.config`.
  Examples are deleted directly instead.
- On-device flash/boot smoke test is the remaining validation step.

## Future release builds

The reusable stage lives at `pi-image/stage-snackattack/`. A future release
workflow can call the same script (or run pi-gen with the stage directly),
pin the pi-gen commit, and upload the `.img.xz` + `.sha256` to a GitHub
Release. Bump `GuiApp/version.py` and tag the release with a semantic version
(see [`docs/updates.md`](updates.md)) so installed devices can discover the
update through System Settings. **Every GitHub release must include the
preloaded Pi image and checksum assets**; follow
[`docs/release-checklist.md`](release-checklist.md) and run
`scripts/verify_release.py vX.Y.Z` (also checked by the CI **Release assets**
workflow). Publishing, version tagging and automated release uploads are out of
scope for this local build script.
