# Release checklist

Every GitHub release **must include the preloaded Raspberry Pi image** as a
release asset. A release without both of these files is incomplete:

- `snackattack-<version>.img.xz`
- `snackattack-<version>.img.xz.sha256`

The in-app updater uses GitHub's source archive, but fresh installs, SD-card
recovery and launcher/guard/OS changes require the image.

## 1. Prepare the version commit

- [ ] Bump `APP_VERSION` in `GuiApp/version.py` (semantic version, for example
      `0.1.1`).
- [ ] Update any version expectations in tests and docs.
- [ ] Run `venv/Scripts/python.exe -m pytest --schema-version=v3`.
- [ ] Run `venv/Scripts/python.exe -m pre_commit run --all-files`.
- [ ] Commit (`chore(release): :bookmark: Release version X.Y.Z`) and push to
      `main`; wait for Pytest, Pre-commit and Coverage to pass.

## 2. Tag the release commit

- [ ] Confirm the working tree is clean and `HEAD` is the version commit.
- [ ] Create and push the tag:

  ```bash
  git tag -a vX.Y.Z -m "Snack Attack Track X.Y.Z"
  git push origin vX.Y.Z
  ```

## 3. Build the Raspberry Pi image from that exact tag

- [ ] Check out the tag in a clean checkout (or confirm `git describe --tags
      --exact-match HEAD` prints `vX.Y.Z`).
- [ ] Ensure Docker Desktop is running.
- [ ] Build:

  ```bash
  bash scripts/build_pi_image.sh --name snackattack-X.Y.Z \
      --work-dir D:/snackattack-pi-build \
      --output-dir dist/pi-image
  ```

  The build takes about 25 minutes. Do not rename or rebuild the image from a
  different commit afterward.
- [ ] Verify the checksum and inspect the image before uploading:

  ```bash
  (cd dist/pi-image && sha256sum -c snackattack-X.Y.Z.img.xz.sha256)
  ```

  Check the mounted image's `/etc/snackattack-image` has the tag's `git_commit`,
  `git_dirty=false`, and `image_name=snackattack-X.Y.Z`; check
  `/home/pi/snackAttackTrack/GuiApp/version.py` says `X.Y.Z`, and confirm
  `run.sh`, `update_guard.py`, the venv and the Kivy `.py` modules are present.

## 4. Publish the GitHub release with the image assets

- [ ] Write release notes (highlights, installing, updating, known issues).
- [ ] Create the release with both image assets included in the same command:

  ```bash
  gh release create vX.Y.Z --verify-tag \
      --title "Snack Attack Track X.Y.Z" \
      --notes-file release-notes.md --latest \
      dist/pi-image/snackattack-X.Y.Z.img.xz \
      dist/pi-image/snackattack-X.Y.Z.img.xz.sha256
  ```

  If a release was created separately, upload the assets with
  `gh release upload vX.Y.Z dist/pi-image/... --clobber` before calling it
  done.
- [ ] Run the asset check locally and confirm the CI **Release assets**
  workflow passes:

  ```bash
  python scripts/verify_release.py vX.Y.Z
  ```

  The check requires both assets, non-empty sizes and a valid `.sha256` naming
  the image. Do not announce the release until it passes.

## 5. Device and update check

- [ ] Flash the image and verify the kiosk boots, System Settings shows
      `Version X.Y.Z`, and Updates says `Up to date`.
- [ ] Optional future-release test: publish `vX.Y.(Z+1)` (for example
      `v0.1.1` after `v0.1.0`), open System Settings on the Pi, tap the green
      Update button and verify it restarts into the new version and clears the
      update journal.

## Notes

- `run.sh` and `update_guard.py` are stable image files and are not replaced by
  the in-app updater; changes to them require a new image release.
- The old `Release-0.1` tag was removed; release tags use `vX.Y.Z` only.
