# Application updates

System Settings → **Updates** shows the running app version in a single
`Version X.Y.Z` row; its **Update** button lights up green when a newer version
is available on GitHub Releases.

## How it works

- `GuiApp/version.py` (`APP_VERSION`) is the single source of truth for the
  version displayed in the UI.
- Opening System Settings starts an asynchronous check of the GitHub Releases
  API for `DouglasHalse/snackAttackTrack` (cached for five minutes). Drafts and
  prereleases are ignored; semantic versions are read from the release tag
  (`v1.2.0`, `RPI-v1.2.0`) or release name, and the highest version is compared
  with `APP_VERSION`.
- If a newer release exists, the Update button in the version row lights up
  (green and enabled). Tapping it:
  1. downloads the release's GitHub source tarball;
  2. validates archive paths and checks that the archive's
     `GuiApp/version.py` matches the release version;
  3. replaces the application files (`GuiApp/`, `run.sh`,
     `requirements.txt`, `requirements-raspberry-pi.txt`) while preserving
     store and device data (`database.db`, `settings.json`,
     `device_settings.json`, `panel_profile.json`, `logs/` and `venv/`);
  4. runs `pip install -r requirements-raspberry-pi.txt` if a requirements
     file changed;
  5. restarts the application process.
- If any step fails, the previous application files are restored and the UI
  shows an error popup; the update row returns to its previous state.
- Device settings remain trust-based (no admin login gating).

## Publishing an update

1. Bump `APP_VERSION` in `GuiApp/version.py` and commit it.
2. Create a GitHub **Release** whose tag contains a semantic version, for
   example `v1.1.0` or `RPI-v1.1.0`. The release must not be a draft or marked
   as a prerelease.
3. Devices with an older `APP_VERSION` will show the update button the next
   time System Settings is opened (after the five-minute check cache expires).

The updater installs application code only; Raspberry Pi OS image/kernel
changes still require flashing a new image.

## Testing override

For local or on-device testing without publishing a release, set
`SNACKATTACK_UPDATE_API_URL` in the app environment to a releases JSON endpoint
(for example a local HTTP server). Release entries use the GitHub Releases API
shape, including `tag_name` and `tarball_url`. The value is read when the app
starts, so restart the app after changing it.
