# Device settings on the Raspberry Pi kiosk

Facts verified on the production Pi (Raspberry Pi 3 Model B+ Rev 1.3, Debian 12
Bookworm arm64 Lite, Kivy 2.3.1, 800×480 DSI touchscreen, KMSDRM with no X
server) while implementing the device settings section.

## Display and touch orientation

- Kiosk launch: `run.sh` runs `update_guard.py --launch` (system Python), which
  recovers interrupted updates and supervises the app launched as
  `python GuiApp/main.py -- --no-inspector --hide-cursor`.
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
  Its profile name is not the SSID, so `NetworkService.saved_profiles()` reads
  `802-11-wireless.ssid` per profile (`nmcli -t -g 802-11-wireless.ssid
  connection show uuid <uuid>`); the Wi-Fi section matches saved profiles by
  SSID as well as name, so the Forget button appears for the connected row
  even when the profile was created outside the app.
- Ethernet and Wi-Fi are both first-class options. The Device section has a
  **Network** row instead of a Wi-Fi-only row; `NetworkPopup` shows an
  **Ethernet** / **Wi-Fi** selector and a summary line naming the active
  connection types (for example `Connected via Ethernet and Wi-Fi`).
  `NetworkService.capabilities()` maps `nmcli device status` interface types
  to the available options: both options are enabled when both interface
  types exist, a wired-only device keeps Ethernet and disables Wi-Fi, and a
  Wi-Fi-only device disables Ethernet. `status()` parses wired rows with the
  same escape-aware terse parser (`EthernetInterface`: state, device,
  connection name and IPv4 from `nmcli device show`); a connected wired
  interface is preferred when several exist.
- The Ethernet section shows the state NetworkManager reports (`connected`,
  `disconnected`, `unplugged`, `unavailable`, …), interface name, active
  connection name and IPv4 address. Its Connect / Disconnect button runs
  `nmcli --wait 45 device connect <iface>` or `nmcli device disconnect
  <iface>` in a worker thread with an inline busy spinner; `setup_pi.sh`'s
  existing `org.freedesktop.NetworkManager.*` polkit rule covers both.
- Wi-Fi rows in the network popup keep a fixed 80 px row geometry: the Forget
  button and the connecting/forgetting spinner are overlaid inside the right
  edge of the row.
  After a successful connect the list scrolls back to the top so the
  reordered connected row is visible, and forgetting the active network clears
  the connected state on its row immediately. A failed Wi-Fi scan only sets
  the Wi-Fi section status; Ethernet details stay usable.

## Time and power

- `timedatectl` reports timezone `Europe/Stockholm (CET)`, NTP active,
  synchronized; `RTC time: n/a` (the Pi 3B+ has no hardware clock, so offline
  manual time is lost on power loss until NTP syncs).
- Date & time covers this with two mutually exclusive modes: **Automatic
  (internet)** enables NTP and shows sync state, while **Manual** disables NTP
  and shows the clock field. The app never offers the manual field while
  automatic time is active, so setting a manual time does not fail with an
  NTP-enabled error.
- Unprivileged write attempts fail: `timedatectl set-ntp true` as `pi`
  returns `Interactive authentication required`. `setup_pi.sh` installs
  `/etc/polkit-1/rules.d/50-snackattack-system.rules` for
  `org.freedesktop.timedate1.set-{time,timezone,ntp}` and
  `org.freedesktop.login1.{power-off,reboot}` (+ `-multiple-sessions`).

## Device settings storage

- `device_settings.json` lives in the repo root, is gitignored, and is
  excluded from store backups (which archive `settings.json`, `database.db`,
  logs and manifest only).
- `GuiApp/device_settings.py` owns user overrides, validation, brightness
  clamping (5–100 %) and atomic saves. `touch_calibration` stores the
  four-corner affine calibration produced by the in-app wizard.

## Panel profiles and native resolution

- An optional gitignored `panel_profile.json` in the repo root describes the
  installed hardware: `width`/`height`, default `display_rotation`/touch
  orientation, `touch_provider` (`mtdev`/`hidinput`/`none`), optional
  `touch_device` (e.g. `/dev/input/event2`), `touch_type`
  (`capacitive`/`resistive`), `has_touch`, optional default
  `touch_calibration`, and backlight settings (`backlight_backend`:
  `auto`/`sysfs`/`pwm`/`ddc`/`software`/`none`, `backlight_device`,
  `pwm_path`, `ddc_display`). See `docs/panel_profile.example.json`.
  `SNACKATTACK_PANEL_PROFILE` can point at an alternate profile; the built-in
  default matches the production 800×480 DSI panel.
- User values in `device_settings.json` override profile defaults; the two
  files are merged when `DeviceSettings` loads.
- `GuiApp/device/panel.py:resolve_display_size` chooses the native window
  size: explicit profile `width`/`height` → `SNACKATTACK_DISPLAY_SIZE` →
  connected DRM connector mode (`/sys/class/drm/card*-*/modes`) → framebuffer
  `virtual_size` → 800×480 fallback. `main.py` no longer hard-codes 800×480.
- `touch_provider_config` builds either a `probesysfs` entry or an explicit
  provider/device line (`mtdev,/dev/input/event2,...` or
  `hidinput,/dev/input/event2,...`). The app configures only the selected
  provider; the duplicate-event filter remains as a safety net.
- Capability-driven settings: the Device section omits Network, Date & time,
  brightness, and touch calibration rows whose service/panel does not support
  them; the Power section keeps Restart application and hides Reboot/Shut down
  when `systemctl` power actions are unavailable. The orientation picker
  disables Test touch when the profile has no touchscreen.
- Touch calibration: when `touch_type` is `resistive` (or a calibration is
  already saved), a Touch calibration row opens a four-corner wizard. The
  wizard fits a normalized affine matrix from observed tap positions to
  target positions and stores it in `device_settings.json`; `device/touch.py`
  wraps `Window.on_touch_down/move/up` to apply it before widget dispatch.
  A saved calibration only applies in the display rotation it was captured in.
- Brightness backends: `DisplayService` selects the first available backend
  (sysfs backlight, PWM sysfs channel, DDC-CI via `ddcutil`) or an explicit
  `software` dimming overlay (`GuiApp/widgets/brightnessOverlay.py`); the
  configured backend is chosen from the panel profile. Startup re-applies the
  saved brightness. DDC-CI requires `ddcutil` and i2c permissions; PWM
  backlights need a kernel PWM channel exposed under `/sys/class/pwm`.
  `setup_pi.sh` includes a udev rule for backlight and PWM group permissions.
