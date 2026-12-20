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
  (`v0.1.2`) or release name, and the highest version is compared
  with `APP_VERSION`.
- If a newer release exists, the Update button in the version row lights up
  (green and enabled). Tapping it runs a crash-safe update transaction:
  1. downloads the release's GitHub source tarball (size-capped, with a total
     download deadline) and extracts it with path-traversal, symlink and
     hardlink rejection plus extracted-size, member-count and free-space limits;
  2. validates the release before touching the running app: required files,
     `GuiApp/version.py` matches the release version, every Python file in
     `GuiApp/` compiles, and `run.sh` passes `bash -n`;
  3. persistently backs up the current `GuiApp/`, `requirements.txt` and
     `requirements-raspberry-pi.txt` into `.snackattack-update/backup/`, then
     atomically writes a transaction journal to
     `.snackattack-update/state.json`;
  4. replaces `GuiApp/` and the requirements files atomically per item while
     preserving store and device data (`database.db`, `settings.json`,
     `device_settings.json`, `panel_profile.json`, `logs/` and `venv/`);
  5. if a requirements file changed, copies the current `venv` to a staging
     directory, runs `pip install -r requirements-raspberry-pi.txt` there, and
     only swaps the staged venv into place after pip succeeds; the previous
     venv stays in the backup until the update is healthy;
  6. writes the `ready_to_start` journal phase and restarts the application.
     The new version clears the journal after its startup completes
     successfully.
- **Recovery guard (`update_guard.py`)**: `run.sh` (and `run.bat` on Windows)
  starts the app through this guard. While the app runs, the guard watches the
  update journal and the app process:
  - if the updated app exits before confirming a healthy startup, or does not
    confirm within 120 seconds, the guard restores the backup (including the
    previous venv when dependencies changed) and relaunches the old version;
  - if power is lost or the device is killed during an update, the next launch
    finds the pending journal and restores the backup before starting the app;
  - normal caught failures roll back immediately and show an error popup. If a
    rollback itself fails, the journal and backup are deliberately kept so the
    guard can finish the recovery on the next launch.
- The backup is retained as the last-known-good previous release until the next
  update starts. `run.sh` and `update_guard.py` are stable launcher files and
  are not replaced by the in-app updater; changes to them require a new image.
- A release tarball is trusted by GitHub HTTPS and repository access control;
  the auto-generated source archive has no separate published digest/signature.
- Device settings remain trust-based (no admin login gating).

## Publishing an update

1. Bump `APP_VERSION` in `GuiApp/version.py` and commit it.
2. Build the Raspberry Pi image from the exact release tag with
   `scripts/build_pi_image.sh --name snackattack-X.Y.Z` and verify its checksum.
3. Create a GitHub **Release** with tag `vX.Y.Z` (for example `v0.1.2`) and title
   `Snack Attack Track X.Y.Z`, attaching `snackattack-X.Y.Z.img.xz` and
   `snackattack-X.Y.Z.img.xz.sha256`. The release must not be a draft or marked
   as a prerelease. Follow the full
   [release checklist](release-checklist.md).
4. Devices with an older `APP_VERSION` will show the update button the next
   time System Settings is opened (after the five-minute check cache expires).

Every release must include the preloaded Raspberry Pi image assets; the CI
**Release assets** workflow verifies them with `scripts/verify_release.py`.

The updater installs application code and, when requirements change, staged
dependencies. Raspberry Pi OS image/kernel changes, and changes to `run.sh` or
`update_guard.py`, still require flashing a new image.

## Testing override

For local or on-device testing without publishing a release, set
`SNACKATTACK_UPDATE_API_URL` in the app environment to a releases JSON endpoint
(for example a local HTTP server). Release entries use the GitHub Releases API
shape, including `tag_name` and `tarball_url`. The value is read when the app
starts, so restart the app after changing it.
