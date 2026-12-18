# Snack Attack Track

[![Coverage](https://img.shields.io/endpoint?url=https://gist.githubusercontent.com/DouglasHalse/96b0d2232509808bb39c8fd3a4435cc3/raw/coverage.json)](https://github.com/DouglasHalse/snackAttackTrack/actions)

Snack Attack Track is a subscription/membership management software meant to run on a raspberry pi with a touchscreen.

## Setup development environment

> [!TIP]
> If you are trying to follow these steps for the first time, PLEASE let us know if you run into any problems so we can update the setup process

### Windows

#### Prerequisites

1. Python 3.9 (preferably installed [from the Microsoft store](ms-windows-store://pdp/?ProductId=9p7qfqmjrfp7))
2. [git](https://git-scm.com/download/win)

#### Recommended dev-tools

1. [GitHub Desktop](https://desktop.github.com/download) (if you prefer GUI for git)
2. [Visual Studio Code](https://code.visualstudio.com/download)

#### Installation

Clone the repository either with GUI or following terminal commands

```shell
git clone https://github.com/DouglasHalse/snackAttackTrack.git
.\setup.bat
```

#### Start GUI with debugging (with Visual Studio Code)

1. In Visual Studio Code: Select `File > Open Folder...` and select the cloned repository
2. Hit <kbd>^ Ctrl</kbd> + <kbd>⇧ Shift</kbd> + <kbd>P</kbd> and write `select interpreter` and click `Python: Select Interpreter`
3. Select the Python executable found in `venv/Scripts/python.exe`
4. Hit <kbd>F5</kbd> to start debugging with the preset `Python: Run Snack Attack Track GUI`

#### Start GUI without debugging

Run `run.bat`

### Linux

#### Prerequisites

1. Python 3.9 or Python 3.10

#### Recommended dev-tools

1. [GitKraken Client](https://www.gitkraken.com/download) if you prefer GUI for git
2. [Visual Studio Code](https://code.visualstudio.com/download)

#### Installation
Clone the repository either with GUI or following terminal commands

```shell
git clone https://github.com/DouglasHalse/snackAttackTrack.git
bash setup_pi.sh
```

#### Start GUI with debugging (with Visual Studio Code)

1. In Visual Studio Code: Select `File > Open Folder...` and select the cloned repository
2. Hit <kbd>^ Ctrl</kbd> + <kbd>⇧ Shift</kbd> + <kbd>P</kbd> and write `select interpreter` and click `Python: Select Interpreter`
3. Select the Python executable found in `venv/bin/python`
4. Hit <kbd>F5</kbd> to start debugging with the preset `Python: Run Snack Attack Track GUI`

#### Start GUI without debugging

1. Run `bash run.sh` in a terminal

### Raspberry Pi

#### Prerequisites

1. Raspberry Pi OS (Lite or Desktop)
2. Python 3.9 or Python 3.10

#### Installation

```shell
git clone https://github.com/DouglasHalse/snackAttackTrack.git
bash setup_pi.sh
```

This installs the Pi-specific dependencies including the RFID reader module.

#### Running on startup (optional)

To start the app automatically on boot, add the following to crontab:

```shell
crontab -e
```

Add the line:

```
@reboot /home/pi/snackAttackTrack/run.sh
```

#### Build a prebuilt Raspberry Pi image locally

Run `bash scripts/build_pi_image.sh --work-dir D:/snackattack-pi-build`.
See [`docs/pi-image-build.md`](docs/pi-image-build.md) for prerequisites, options and
the on-device smoke checklist. Every release must ship the image and checksum
as assets; see [`docs/release-checklist.md`](docs/release-checklist.md).

#### Device settings

System Settings has an **Updates** section showing the app version and GitHub release update checks, **Device** rows for screen orientation (0°/90°/180°/270° with a four-corner touch test), screen brightness, network, date & time and system info, plus **Power** rows to restart the app, reboot or shut down the device. Hardware settings are stored in an untracked `device_settings.json` in the repo root and are not included in store backups. The window size comes from the display's native resolution (DRM/framebuffer detection, or `width`/`height` in an optional `panel_profile.json`; see [`docs/panel_profile.example.json`](docs/panel_profile.example.json)). Brightness, touch provider/calibration and other panel capabilities adapt to the installed hardware; see [`docs/pi-device-settings.md`](docs/pi-device-settings.md) for the verified Raspberry Pi details and polkit/udev rules installed by `setup_pi.sh`, and [`docs/updates.md`](docs/updates.md) for the release update flow.

### Debugging gui layouts
1. Press <kbd>^ Ctrl</kbd> + <kbd>E</kbd> to start kivy inspector

### Tests

```shell
python -m pytest --schema-version=v3
```

The suite runs headless: it uses a hidden Kivy window on Windows and Xvfb in CI.

### Performance benchmark

```shell
python scripts/perf_bench.py
```

Measures startup, every screen transition and per-screen idle work, and writes
`perf-results/perf.json`. See [docs/performance.md](docs/performance.md) for metrics,
comparison and profiling.

### Pre-commit
This will run `pylint` and `black` to format the code and check for any violations of the `PEP 8` Python coding standards.

```shell
pip install black pylint pre-commit
pre-commit install
pre-commit run -a
```
