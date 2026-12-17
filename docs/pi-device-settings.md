# Device settings on the Raspberry Pi kiosk

Facts verified on the production Pi (Raspberry Pi 3 Model B+ Rev 1.3, Debian 12
Bookworm arm64 Lite, Kivy 2.3.1, 800×480 DSI touchscreen, KMSDRM with no X
server) while implementing the device settings section.

## Display and touch orientation

- Kiosk launch: `run.sh` runs `python GuiApp/main.py -- --no-inspector --hide-cursor`.
  Display orientation comes from `device_settings.json` (`display_rotation`);
  the old hard-coded `--rotate-screen 180` was removed from `run.sh`.
- Boot config still has `lcd_rotate=2` and `fbcon=rotate:2` in
  `/boot/firmware/config.txt` / `cmdline.txt`; these affect boot console
  output and the legacy firmware path, not Kivy's KMSDRM output.
- Kivy applies `Window.rotation` to **both** rendering and touch input:
  `Window.transform_motion_event_2d()` calls `scale_for_screen(...,
  rotation=self.rotation, ...)`. With `Window.rotation = 180` and the `mtdev`
  provider at rotation 0, touches land correctly on the production Pi.
- The Kivy `mtdev` provider reads `rotation`, `invert_x` and `invert_y` from
  provider arguments. The `probesysfs` prefix expects them as repeated
  `param=...` entries, so `GuiApp/device/display.py:mtdev_provider_config`
  emits:
  `probesysfs,provider=mtdev,param=rotation=0,param=invert_x=0,param=invert_y=0`.
- `device_settings.json` defaults: `display_rotation: 180`, `touch_rotation: 0`,
  `touch_invert_x: false`, `touch_invert_y: false`. `touch_rotation`/invert
  only need changing if a panel reports touch axes that disagree with the
  display rotation; verify with the in-app four-corner touch test.
- Presets exposed in the UI: 0°, 90°, 180°, 270°. 90°/270° give a 480×800
  logical window (`Window.rotation` swaps `Window.size`) and need the
  portrait layout pass before shipping those presets.

## Brightness

- Backlight sysfs node on the production unit: `/sys/class/backlight/10-0045/`
  (`brightness` max 255, file mode `root:video rw-rw-r--`).
- User `pi` is in the `video` group and the brightness node is writable
  directly (`echo 128 > .../brightness` succeeded; restored to 255).
- An udev rule in `setup_pi.sh` keeps a freshly flashed image writable by the
  `video` group.

## Networking (NetworkManager / nmcli)

- NetworkManager is active on Bookworm; `dhcpcd` is inactive. `nmcli 1.42.4`
  is installed.
- Read-only commands work as `pi` over SSH (`nmcli device status`,
  `nmcli device wifi list --rescan no`).
- Write commands are denied without polkit rules: `nmcli connection add ...`
  returns `Insufficient privileges` as `pi` over SSH. `setup_pi.sh` installs
  `/etc/polkit-1/rules.d/40-snackattack-network.rules` allowing `pi` all
  `org.freedesktop.NetworkManager.*` actions. The file must sort **before**
  `/usr/share/polkit-1/rules.d/49-polkit-pkla-compat.rules`; naming it `50-…`
  left `settings.modify.system` denied, while `40-…` makes `nmcli connection
  add/delete` succeed.
- `nmcli device wifi connect` supports `password` or `--ask`; it does **not**
  support `passwd-file` (verified via `nmcli` 1.42 man page: `passwd-file` is
  only for `nmcli connection up`). For secured networks the app runs
  `nmcli --ask ... device wifi connect <SSID>` and feeds the password on
  stdin so it never appears in process arguments or logs.
- Current saved profile on the production Pi is `preconfigured` (Wi-Fi, wlan0).

## Time and power

- `timedatectl` reports timezone `Europe/Stockholm (CET)`, NTP active,
  synchronized; `RTC time: n/a` (the Pi 3B+ has no hardware clock, so offline
  manual time is lost on power loss until NTP syncs).
- Unprivileged write attempts fail: `timedatectl set-ntp true` as `pi`
  returns `Interactive authentication required`. `setup_pi.sh` installs
  `/etc/polkit-1/rules.d/50-snackattack-system.rules` for
  `org.freedesktop.timedate1.set-{time,timezone,ntp}` and
  `org.freedesktop.login1.{power-off,reboot}` (+ `-multiple-sessions`).

## Device settings storage

- `device_settings.json` lives in the repo root, is gitignored, and is
  excluded from store backups (which archive `settings.json`, `database.db`,
  logs and manifest only).
- `GuiApp/device_settings.py` owns defaults, validation, brightness clamping
  (5–100 %), and atomic saves.
