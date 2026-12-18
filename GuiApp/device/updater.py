"""Check GitHub releases and install application updates."""

# pylint: disable=too-many-instance-attributes,too-many-locals

import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Callable, Optional, Tuple

from device.errors import DeviceError
from device.runner import CommandRunner
from device_settings import PROJECT_ROOT
from logger import get_logger
from version import APP_VERSION

logger = get_logger(__name__)

GITHUB_RELEASES_URL = (
    "https://api.github.com/repos/DouglasHalse/snackAttackTrack/releases?per_page=20"
)
USER_AGENT = "SnackAttackTrack-Updater"
MAX_DOWNLOAD_BYTES = 100 * 1024 * 1024
REQUIRED_FILES = (
    "GuiApp",
    "run.sh",
    "requirements.txt",
    "requirements-raspberry-pi.txt",
)
RELEASE_FILE_PREFIX = ".snackattack-update-"
_SEMVER_RE = re.compile(r"(?<![0-9A-Za-z])v?(\d+)\.(\d+)\.(\d+)(?![0-9A-Za-z])")
_APP_VERSION_RE = re.compile(r"""\bAPP_VERSION\s*=\s*["']([^"']+)["']""")


class UpdateError(DeviceError):
    """A user-facing update check or installation failure."""


@dataclass(frozen=True)
class ReleaseInfo:
    version: str
    tag: str
    name: str
    tarball_url: str
    html_url: str = ""


@dataclass(frozen=True)
class UpdateStatus:
    current_version: str
    latest_version: Optional[str] = None
    update_available: bool = False
    release: Optional[ReleaseInfo] = None


def parse_version(text: str) -> Optional[Tuple[int, int, int]]:
    """Return (major, minor, patch) from a release tag or name, or None."""
    match = _SEMVER_RE.search(text or "")
    if match is None:
        return None
    major, minor, patch = (int(part) for part in match.groups())
    return major, minor, patch


def _format_version(version: Tuple[int, int, int]) -> str:
    return ".".join(str(part) for part in version)


def _release_version(release: dict) -> Optional[Tuple[int, int, int]]:
    return parse_version(str(release.get("tag_name") or "")) or parse_version(
        str(release.get("name") or "")
    )


def _release_from_json(release: dict) -> Optional[Tuple[str, ReleaseInfo]]:
    if (
        not isinstance(release, dict)
        or release.get("draft")
        or release.get("prerelease")
    ):
        return None
    parsed = _release_version(release)
    if parsed is None:
        return None
    tag = str(release.get("tag_name") or "")
    name = str(release.get("name") or tag)
    tarball_url = str(release.get("tarball_url") or "")
    if not tarball_url and tag:
        tarball_url = (
            "https://github.com/DouglasHalse/snackAttackTrack/"
            f"archive/refs/tags/{tag}.tar.gz"
        )
    if not tarball_url:
        return None
    version = _format_version(parsed)
    return version, ReleaseInfo(
        version=version,
        tag=tag,
        name=name,
        tarball_url=tarball_url,
        html_url=str(release.get("html_url") or ""),
    )


class UpdateService:  # pylint: disable=too-many-instance-attributes
    """Query GitHub Releases and install the matching source release."""

    def __init__(
        self,
        project_root: Optional[str] = None,
        api_url: Optional[str] = None,
        opener: Optional[Callable] = None,
        timeout: float = 15,
        runner: Optional[CommandRunner] = None,
        python_executable: Optional[str] = None,
        cache_seconds: float = 300,
        current_version: Optional[str] = None,
    ):
        self.project_root = os.path.abspath(project_root or PROJECT_ROOT)
        self.api_url = (
            api_url
            or os.environ.get("SNACKATTACK_UPDATE_API_URL")
            or GITHUB_RELEASES_URL
        )
        self._opener = opener or urllib.request.urlopen
        self.timeout = timeout
        self.runner = runner or CommandRunner()
        self.python_executable = python_executable or sys.executable
        self.cache_seconds = cache_seconds
        self.current_version = current_version or APP_VERSION
        self._cached_status: Optional[UpdateStatus] = None
        self._cached_at = 0.0

    def check(
        self, force: bool = False
    ) -> UpdateStatus:  # pylint: disable=too-many-locals
        """Return the latest release compared with the running version."""
        now = time.monotonic()
        if (
            not force
            and self._cached_status is not None
            and now - self._cached_at < self.cache_seconds
        ):
            return self._cached_status

        response = self._open(self.api_url, accept="application/vnd.github+json")
        try:
            payload = json.loads(response.read().decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as error:
            raise UpdateError(
                "Could not read release information from GitHub."
            ) from error
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()

        releases = payload if isinstance(payload, list) else [payload]
        candidates = []
        for item in releases:
            parsed = _release_from_json(item)
            if parsed is None:
                continue
            version, release = parsed
            version_tuple = parse_version(version)
            if version_tuple is not None:
                candidates.append((version_tuple, release))

        current_tuple = parse_version(self.current_version) or (0, 0, 0)
        if not candidates:
            status = UpdateStatus(
                current_version=self.current_version,
                latest_version=None,
                update_available=False,
                release=None,
            )
        else:
            version_tuple, release = max(candidates, key=lambda item: item[0])
            status = UpdateStatus(
                current_version=self.current_version,
                latest_version=release.version,
                update_available=version_tuple > current_tuple,
                release=release,
            )

        self._cached_status = status
        self._cached_at = now
        logger.info(
            "Update check: current=%s latest=%s update_available=%s",
            status.current_version,
            status.latest_version,
            status.update_available,
        )
        return status

    def install_update(
        self,
        release: ReleaseInfo,
        progress: Optional[Callable[[str], None]] = None,
    ) -> None:
        """Download and install *release*, preserving user data files."""
        logger.info("Installing update %s from %s", release.version, release.tag)
        try:
            staging_dir = tempfile.mkdtemp(
                prefix=RELEASE_FILE_PREFIX, dir=self.project_root
            )
        except OSError as error:
            raise UpdateError(f"Could not prepare the update: {error}") from error

        try:
            archive_path = os.path.join(staging_dir, "release.tar.gz")
            self._download(release.tarball_url, archive_path, progress)
            self._notify(progress, "Installing update...")
            extract_dir = os.path.join(staging_dir, "extract")
            os.makedirs(extract_dir)
            self._extract_tarball(archive_path, extract_dir)
            source_root = self._find_source_root(extract_dir)
            self._validate_release(source_root, release)
            self._replace_application(source_root, staging_dir, progress)
        finally:
            shutil.rmtree(staging_dir, ignore_errors=True)
        logger.info("Update installed: %s", release.version)

    def _open(self, url: str, accept: Optional[str] = None):
        headers = {"User-Agent": USER_AGENT}
        if accept:
            headers["Accept"] = accept
        request = urllib.request.Request(url, headers=headers)
        try:
            return self._opener(request, timeout=self.timeout)
        except urllib.error.HTTPError as error:
            raise UpdateError(
                f"GitHub returned an error while checking for updates ({error.code})."
            ) from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise UpdateError(
                "Could not reach GitHub. Check the internet connection and try again."
            ) from error

    def _download(
        self,
        url: str,
        destination: str,
        progress: Optional[Callable[[str], None]],
    ) -> None:
        if not url:
            raise UpdateError("The release has no downloadable update archive.")
        self._notify(progress, "Downloading update...")
        response = self._open(url)
        try:
            length = response.headers.get("Content-Length")
            if length is not None and int(length) > MAX_DOWNLOAD_BYTES:
                raise UpdateError("The update archive is too large.")
            written = 0
            with open(destination, "wb") as archive_file:
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > MAX_DOWNLOAD_BYTES:
                        raise UpdateError("The update archive is too large.")
                    archive_file.write(chunk)
        except UpdateError:  # pylint: disable=try-except-raise
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise UpdateError(f"Could not download the update: {error}") from error
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()

    @staticmethod
    def _notify(progress: Optional[Callable[[str], None]], message: str) -> None:
        if progress is not None:
            progress(message)

    @staticmethod
    def _extract_tarball(archive_path: str, extract_dir: str) -> None:
        try:
            archive = tarfile.open(archive_path, "r:gz")
        except (tarfile.TarError, OSError) as error:
            raise UpdateError(
                "The downloaded update is not a valid archive."
            ) from error
        with archive:
            for member in archive.getmembers():
                name = member.name.replace("\\", "/")
                parts = name.split("/")
                if (
                    name.startswith("/")
                    or ".." in parts
                    or not name
                    or member.issym()
                    or member.islnk()
                ):
                    raise UpdateError("The downloaded update contains an unsafe path.")
                if not (member.isfile() or member.isdir()):
                    continue
                destination = os.path.abspath(os.path.join(extract_dir, *parts))
                if os.path.commonpath([destination, extract_dir]) != extract_dir:
                    raise UpdateError("The downloaded update contains an unsafe path.")
                if member.isdir():
                    os.makedirs(destination, exist_ok=True)
                    continue
                os.makedirs(os.path.dirname(destination), exist_ok=True)
                source = archive.extractfile(member)
                if source is None:
                    raise UpdateError(
                        "The downloaded update contains an unreadable file."
                    )
                with source, open(destination, "wb") as output:
                    shutil.copyfileobj(source, output)
                os.chmod(destination, member.mode & 0o777 or 0o644)

    @staticmethod
    def _find_source_root(extract_dir: str) -> str:
        matches = []
        for root, _directories, _files in os.walk(extract_dir):
            if os.path.isfile(os.path.join(root, "GuiApp", "version.py")):
                matches.append(root)
        if len(matches) != 1:
            raise UpdateError("The downloaded update does not contain the application.")
        return matches[0]

    @staticmethod
    def _read_version(source_root: str) -> Optional[str]:
        version_path = os.path.join(source_root, "GuiApp", "version.py")
        try:
            with open(version_path, "r", encoding="utf-8") as version_file:
                content = version_file.read()
        except OSError:
            return None
        match = _APP_VERSION_RE.search(content)
        return match.group(1) if match else None

    def _validate_release(self, source_root: str, release: ReleaseInfo) -> None:
        missing = [
            item
            for item in REQUIRED_FILES
            if not os.path.exists(os.path.join(source_root, item))
        ]
        if missing:
            raise UpdateError(
                f"The downloaded update is incomplete: missing {missing[0]}."
            )
        archive_version = self._read_version(source_root)
        expected = parse_version(release.version)
        if archive_version is None or parse_version(archive_version) != expected:
            raise UpdateError(
                "The downloaded update version does not match the release version."
            )

    @staticmethod
    def _remove_path(path: str) -> None:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        elif os.path.exists(path) or os.path.islink(path):
            os.remove(path)

    def _requirements_changed(self, source_root: str, backup_dir: str) -> bool:
        for name in ("requirements.txt", "requirements-raspberry-pi.txt"):
            new_path = os.path.join(source_root, name)
            old_path = os.path.join(backup_dir, name)
            try:
                with open(new_path, "rb") as new_file:
                    new_content = new_file.read().replace(b"\r\n", b"\n")
            except OSError:
                return True
            try:
                with open(old_path, "rb") as old_file:
                    old_content = old_file.read().replace(b"\r\n", b"\n")
            except OSError:
                return True
            if new_content != old_content:
                return True
        return False

    def _replace_application(
        self,
        source_root: str,
        staging_dir: str,
        progress: Optional[Callable[[str], None]],
    ) -> None:
        backup_dir = os.path.join(staging_dir, "backup")
        os.makedirs(backup_dir)
        backed_up = []
        installed = []
        try:
            for item in REQUIRED_FILES:
                current = os.path.join(self.project_root, item)
                if os.path.exists(current):
                    shutil.move(current, os.path.join(backup_dir, item))
                    backed_up.append(item)
            requirements_changed = self._requirements_changed(source_root, backup_dir)
            for item in REQUIRED_FILES:
                shutil.move(
                    os.path.join(source_root, item),
                    os.path.join(self.project_root, item),
                )
                installed.append(item)
            os.chmod(os.path.join(self.project_root, "run.sh"), 0o755)
            if requirements_changed:
                self._notify(progress, "Installing updated dependencies...")
                result = self.runner.run(
                    [
                        self.python_executable,
                        "-m",
                        "pip",
                        "install",
                        "--no-cache-dir",
                        "-r",
                        os.path.join(
                            self.project_root, "requirements-raspberry-pi.txt"
                        ),
                    ],
                    timeout=300,
                )
                if not result.ok:
                    raise UpdateError(
                        "Could not install updated dependencies: "
                        f"{result.detail or f'exit status {result.returncode}'}"
                    )
        except Exception as error:
            for item in installed:
                self._remove_path(os.path.join(self.project_root, item))
            for item in backed_up:
                backup_path = os.path.join(backup_dir, item)
                if os.path.exists(backup_path):
                    shutil.move(backup_path, os.path.join(self.project_root, item))
            if isinstance(error, UpdateError):
                raise
            raise UpdateError(f"Could not install the update: {error}") from error
