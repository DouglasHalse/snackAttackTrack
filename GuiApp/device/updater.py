"""Check GitHub releases and install application updates."""

# pylint: disable=too-many-instance-attributes,too-many-locals,too-many-branches

import json
import os
import re
import shutil
import subprocess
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
MAX_EXTRACTED_BYTES = 500 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 20000
MIN_FREE_BYTES = 64 * 1024 * 1024
EXTRACT_RESERVE_BYTES = 16 * 1024 * 1024
DEFAULT_DOWNLOAD_TIMEOUT = 600.0
UPDATE_STATE_DIR = ".snackattack-update"
UPDATE_STATE_FILE = "state.json"
UPDATE_BACKUP_DIR = "backup"
STAGING_PREFIX = "staging-"
APP_FILES = (
    "GuiApp",
    "requirements.txt",
    "requirements-raspberry-pi.txt",
)
REQUIRED_FILES = APP_FILES + ("run.sh",)
VENV_ITEM = "venv"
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
        requirements_file: Optional[str] = None,
        download_timeout: float = DEFAULT_DOWNLOAD_TIMEOUT,
    ):
        self.project_root = os.path.abspath(project_root or PROJECT_ROOT)
        self.api_url = (
            api_url
            or os.environ.get("SNACKATTACK_UPDATE_API_URL")
            or GITHUB_RELEASES_URL
        )
        self._opener = opener or urllib.request.urlopen
        self.timeout = timeout
        self.download_timeout = download_timeout
        self.runner = runner or CommandRunner()
        self.python_executable = python_executable or sys.executable
        self.cache_seconds = cache_seconds
        self.current_version = current_version or APP_VERSION
        self.requirements_file = requirements_file or (
            "requirements.txt"
            if sys.platform.startswith("win")
            else "requirements-raspberry-pi.txt"
        )
        self._state_dir = os.path.join(self.project_root, UPDATE_STATE_DIR)
        self._state_path = os.path.join(self._state_dir, UPDATE_STATE_FILE)
        self._backup_dir = os.path.join(self._state_dir, UPDATE_BACKUP_DIR)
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
        self._prepare_state_directory()
        self._cleanup_staging()
        self._check_free_space()
        try:
            staging_dir = tempfile.mkdtemp(prefix=STAGING_PREFIX, dir=self._state_dir)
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
            self._backup_current_application()
            self._write_state("installing", release)
            self._apply_release(source_root, staging_dir, release, progress)
        finally:
            shutil.rmtree(staging_dir, ignore_errors=True)
        logger.info(
            "Update installed: %s; awaiting healthy application startup",
            release.version,
        )

    def _prepare_state_directory(self) -> None:
        try:
            os.makedirs(self._state_dir, exist_ok=True)
        except OSError as error:
            raise UpdateError(f"Could not prepare the update: {error}") from error

    def _cleanup_staging(self) -> None:
        if not os.path.isdir(self._state_dir):
            return
        try:
            entries = os.listdir(self._state_dir)
        except OSError:
            return
        for name in entries:
            if name.startswith(STAGING_PREFIX):
                shutil.rmtree(os.path.join(self._state_dir, name), ignore_errors=True)

    def _check_free_space(self) -> None:
        try:
            free = shutil.disk_usage(self.project_root).free
        except OSError:
            return
        if free < MIN_FREE_BYTES:
            raise UpdateError("Not enough free space to install the update.")

    @staticmethod
    def _sync_directory(path: str) -> None:
        try:
            descriptor = os.open(path, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(descriptor)
        except OSError:
            pass
        finally:
            os.close(descriptor)

    def _write_state(self, phase: str, release: ReleaseInfo) -> None:
        payload = {
            "phase": phase,
            "target_version": release.version,
            "previous_version": self.current_version,
        }
        tmp_path = os.path.join(self._state_dir, f"state.{os.getpid()}.tmp")
        try:
            os.makedirs(self._state_dir, exist_ok=True)
            with open(tmp_path, "w", encoding="utf-8") as state_file:
                json.dump(payload, state_file)
                state_file.flush()
                os.fsync(state_file.fileno())
            os.replace(tmp_path, self._state_path)
            self._sync_directory(self._state_dir)
        except OSError as error:
            raise UpdateError(f"Could not record the update state: {error}") from error

    def _clear_state(self) -> None:
        try:
            os.remove(self._state_path)
        except FileNotFoundError:
            return
        except OSError as error:
            logger.warning("Could not clear update state: %s", error)
            return
        self._sync_directory(self._state_dir)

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
        deadline = time.monotonic() + self.download_timeout
        try:
            length = response.headers.get("Content-Length")
            if length is not None:
                try:
                    length_value = int(length)
                except (TypeError, ValueError):
                    length_value = None
                if length_value is not None and length_value > MAX_DOWNLOAD_BYTES:
                    raise UpdateError("The update archive is too large.")
            written = 0
            with open(destination, "wb") as archive_file:
                while True:
                    if time.monotonic() > deadline:
                        raise UpdateError("The update download timed out.")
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
            try:
                members = archive.getmembers()
            except (tarfile.TarError, EOFError, OSError) as error:
                raise UpdateError(
                    "The downloaded update is not a valid archive."
                ) from error
            if len(members) > MAX_ARCHIVE_MEMBERS:
                raise UpdateError("The update archive contains too many files.")
            total_size = 0
            for member in members:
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
                total_size += member.size
                if total_size > MAX_EXTRACTED_BYTES:
                    raise UpdateError("The update archive is too large.")
                try:
                    free = shutil.disk_usage(extract_dir).free
                except OSError:
                    free = None
                if free is not None and member.size + EXTRACT_RESERVE_BYTES > free:
                    raise UpdateError("Not enough free space to extract the update.")
                os.makedirs(os.path.dirname(destination), exist_ok=True)
                try:
                    source = archive.extractfile(member)
                except (tarfile.TarError, EOFError, OSError) as error:
                    raise UpdateError(
                        "The downloaded update contains an unreadable file."
                    ) from error
                if source is None:
                    raise UpdateError(
                        "The downloaded update contains an unreadable file."
                    )
                try:
                    with source, open(destination, "wb") as output:
                        shutil.copyfileobj(source, output)
                except (tarfile.TarError, EOFError) as error:
                    raise UpdateError(
                        "The downloaded update is not a valid archive."
                    ) from error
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

    @staticmethod
    def _validate_python_files(source_root: str) -> None:
        gui_dir = os.path.join(source_root, "GuiApp")
        for root, directories, files in os.walk(gui_dir):
            directories[:] = [name for name in directories if name != "__pycache__"]
            for name in files:
                if not name.endswith(".py"):
                    continue
                path = os.path.join(root, name)
                try:
                    with open(path, "rb") as python_file:
                        source = python_file.read()
                    compile(source, path, "exec")
                except (
                    SyntaxError,
                    ValueError,
                    UnicodeDecodeError,
                    OSError,
                ) as error:
                    relative = os.path.relpath(path, source_root)
                    raise UpdateError(
                        f"The downloaded update contains invalid Python code: {relative}."
                    ) from error

    @staticmethod
    def _validate_run_script(source_root: str) -> None:
        if os.name != "posix":
            return
        bash = shutil.which("bash")
        if not bash:
            return
        run_sh = os.path.join(source_root, "run.sh")
        try:
            result = subprocess.run(
                [bash, "-n", run_sh],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return
        if result.returncode != 0:
            raise UpdateError("The downloaded update contains an invalid run.sh.")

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
        self._validate_python_files(source_root)
        self._validate_run_script(source_root)

    @staticmethod
    def _remove_path(path: str) -> None:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path)
        elif os.path.lexists(path):
            os.remove(path)

    def _backup_current_application(self) -> None:
        try:
            self._remove_path(self._backup_dir)
            os.makedirs(self._backup_dir)
            for item in APP_FILES:
                source = os.path.join(self.project_root, item)
                if not os.path.lexists(source):
                    continue
                destination = os.path.join(self._backup_dir, item)
                if os.path.isdir(source) and not os.path.islink(source):
                    shutil.copytree(source, destination, symlinks=True)
                else:
                    shutil.copy2(source, destination, follow_symlinks=False)
        except OSError as error:
            raise UpdateError(
                f"Could not back up the current application: {error}"
            ) from error

    def _requirements_changed(self, source_root: str) -> bool:
        for name in ("requirements.txt", "requirements-raspberry-pi.txt"):
            new_path = os.path.join(source_root, name)
            old_path = os.path.join(self._backup_dir, name)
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

    @staticmethod
    def _venv_python(venv_dir: str) -> Optional[str]:
        candidates = (
            ("Scripts", "python.exe"),
            ("bin", "python"),
        )
        for parts in candidates:
            path = os.path.join(venv_dir, *parts)
            if os.path.exists(path):
                return path
        return None

    def _install_dependencies(
        self,
        staging_dir: str,
        progress: Optional[Callable[[str], None]],
    ) -> None:
        venv_path = os.path.join(self.project_root, VENV_ITEM)
        if not os.path.isdir(venv_path):
            raise UpdateError(
                "Cannot update dependencies because the virtual environment is missing."
            )
        new_venv_path = os.path.join(staging_dir, "venv.new")
        self._notify(progress, "Preparing updated dependencies...")
        try:
            shutil.copytree(venv_path, new_venv_path, symlinks=True)
        except OSError as error:
            raise UpdateError(
                f"Could not stage the updated virtual environment: {error}"
            ) from error
        new_python = self._venv_python(new_venv_path)
        if new_python is None:
            raise UpdateError("Could not prepare the updated virtual environment.")
        self._notify(progress, "Installing updated dependencies...")
        result = self.runner.run(
            [
                new_python,
                "-m",
                "pip",
                "install",
                "--no-cache-dir",
                "-r",
                os.path.join(self.project_root, self.requirements_file),
            ],
            timeout=600,
        )
        if not result.ok:
            raise UpdateError(
                "Could not install updated dependencies: "
                f"{result.detail or f'exit status {result.returncode}'}"
            )
        backup_venv = os.path.join(self._backup_dir, VENV_ITEM)
        try:
            self._remove_path(backup_venv)
            shutil.move(venv_path, backup_venv)
            shutil.move(new_venv_path, venv_path)
        except OSError as error:
            raise UpdateError(
                f"Could not activate the updated virtual environment: {error}"
            ) from error

    def _rollback_application(self) -> None:
        restored = []
        for item in APP_FILES + (VENV_ITEM,):
            backup_path = os.path.join(self._backup_dir, item)
            if not os.path.exists(backup_path):
                continue
            destination = os.path.join(self.project_root, item)
            self._remove_path(destination)
            shutil.move(backup_path, destination)
            restored.append(item)
        if restored:
            logger.info("Rolled back update files: %s", ", ".join(restored))
        shutil.rmtree(self._backup_dir, ignore_errors=True)

    def _apply_release(
        self,
        source_root: str,
        staging_dir: str,
        release: ReleaseInfo,
        progress: Optional[Callable[[str], None]],
    ) -> None:
        requirements_changed = self._requirements_changed(source_root)
        old_dir = os.path.join(staging_dir, "old")
        os.makedirs(old_dir)
        try:
            for item in APP_FILES:
                target = os.path.join(self.project_root, item)
                if os.path.lexists(target):
                    shutil.move(target, os.path.join(old_dir, item))
                shutil.move(os.path.join(source_root, item), target)
            if requirements_changed:
                self._install_dependencies(staging_dir, progress)
            self._write_state("ready_to_start", release)
        except BaseException as error:
            try:
                self._rollback_application()
                self._clear_state()
            except Exception as rollback_error:  # pylint: disable=broad-exception-caught
                logger.exception("Update rollback failed")
                raise UpdateError(
                    "The update failed and automatic recovery is pending; "
                    "restart the app to restore the previous version."
                ) from rollback_error
            if isinstance(error, UpdateError):
                raise
            if isinstance(error, Exception):
                raise UpdateError(f"Could not install the update: {error}") from error
            raise
