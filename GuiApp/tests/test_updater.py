"""Tests for the GitHub release updater service."""

# pylint: disable=duplicate-code,redefined-outer-name

import io
import json
import os
import tarfile
import urllib.error

import pytest

from device import updater as updater_module
from device.runner import CommandResult
from device.update_state import mark_update_healthy
from device.updater import (
    ReleaseInfo,
    UpdateError,
    UpdateService,
    parse_version,
)


class FakeResponse:
    def __init__(self, data, headers=None):
        self._stream = io.BytesIO(data)
        self.headers = headers or {}

    def read(self, size=-1):
        return self._stream.read(size)

    def close(self):
        self._stream.close()


class FakeOpener:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def __call__(self, request, timeout=None):
        self.calls.append((request.full_url, dict(request.headers), timeout))
        key = request.full_url
        response = self.responses[key] if key in self.responses else self.responses
        if isinstance(response, Exception):
            raise response
        return FakeResponse(response) if isinstance(response, bytes) else response


class FakeRunner:
    def __init__(self, result=None, on_run=None):
        self.calls = []
        self.result = result or CommandResult(("pip",), 0, "", "")
        self.on_run = on_run

    def run(self, args, timeout=15, env=None, stdin_text=None):
        self.calls.append((tuple(str(arg) for arg in args), timeout, env))
        if self.on_run is not None:
            self.on_run(args)
        return self.result


def venv_python_path(venv_dir):
    if os.name == "nt":
        return venv_dir / "Scripts" / "python.exe"
    return venv_dir / "bin" / "python"


def make_project(root, version="1.0.0"):
    root.mkdir(parents=True, exist_ok=True)
    app_dir = root / "GuiApp"
    app_dir.mkdir()
    (app_dir / "version.py").write_bytes(f'APP_VERSION = "{version}"\n'.encode("utf-8"))
    (app_dir / "main.py").write_bytes(b"print('old')\n")
    (app_dir / "old_only.py").write_bytes(b"old\n")
    (root / "run.sh").write_bytes(b"#!/bin/bash\nold\n")
    (root / "requirements.txt").write_bytes(b"kivy[base]\n")
    (root / "requirements-raspberry-pi.txt").write_bytes(
        b"-r requirements.txt\nspidev\n"
    )
    venv = root / "venv"
    python_path = venv_python_path(venv)
    python_path.parent.mkdir(parents=True)
    python_path.write_bytes(b"venv-python")
    (venv / "old-venv-marker").write_text("old", encoding="utf-8")
    (root / "database.db").write_bytes(b"database-data")
    (root / "settings.json").write_bytes(b'{"setting": 1}\n')
    (root / "device_settings.json").write_bytes(b'{"rotation": 180}\n')
    logs = root / "logs"
    logs.mkdir()
    (logs / "run.log").write_bytes(b"keep my logs\n")
    return root


def make_release_tarball(
    path,
    version="1.1.0",
    requirements=None,
    missing=(),
    extra_members=(),
    extra_files=None,
):
    requirements = requirements or "kivy[base]\n"
    files = {
        "GuiApp/version.py": f'APP_VERSION = "{version}"\n',
        "GuiApp/main.py": "print('new')\n",
        "run.sh": "#!/bin/bash\nnew\n",
        "requirements.txt": requirements,
        "requirements-raspberry-pi.txt": "-r requirements.txt\nspidev\n",
    }
    files.update(extra_files or {})
    for name in missing:
        files.pop(name, None)
    with tarfile.open(path, "w:gz") as archive:
        for relative, content in files.items():
            data = content.encode("utf-8")
            info = tarfile.TarInfo(f"snackAttackTrack-{version}/{relative}")
            info.size = len(data)
            info.mode = 0o755 if relative == "run.sh" else 0o644
            archive.addfile(info, io.BytesIO(data))
        for info, data in extra_members:
            archive.addfile(info, io.BytesIO(data))
    return path


def make_release(version="1.1.0", tarball_url="https://updates.test/release.tar.gz"):
    return ReleaseInfo(
        version=version,
        tag=f"v{version}",
        name=f"Release {version}",
        tarball_url=tarball_url,
        html_url="https://github.com/DouglasHalse/snackAttackTrack/releases/tag/v1.1.0",
    )


def make_service(project, opener, runner=None, **kwargs):
    return UpdateService(
        project_root=str(project),
        opener=opener,
        runner=runner,
        python_executable="/venv/bin/python",
        current_version=kwargs.pop("current_version", "1.0.0"),
        requirements_file=kwargs.pop(
            "requirements_file", "requirements-raspberry-pi.txt"
        ),
        **kwargs,
    )


def state_path(project):
    return project / ".snackattack-update" / "state.json"


def backup_dir(project):
    return project / ".snackattack-update" / "backup"


def test_parse_version_handles_release_tags_and_names():
    assert parse_version("v1.2.3") == (1, 2, 3)
    assert parse_version("RPI-v1.0.0") == (1, 0, 0)
    assert parse_version("Release-2.0.1") == (2, 0, 1)
    assert parse_version("snackAttackTrack-1.2.3") == (1, 2, 3)
    assert parse_version("Raspberry Pi Image 1.0") is None
    assert parse_version("") is None


def test_check_picks_highest_stable_release_and_caches():
    payload = json.dumps(
        [
            {
                "tag_name": "v9.0.0",
                "prerelease": True,
                "tarball_url": "https://updates.test/prerelease.tar.gz",
            },
            {
                "tag_name": "v8.0.0",
                "draft": True,
                "tarball_url": "https://updates.test/draft.tar.gz",
            },
            {
                "tag_name": "RPI-v1.0.0",
                "name": "Raspberry Pi Image 1.0",
                "tarball_url": "https://updates.test/1.0.0.tar.gz",
            },
            {
                "tag_name": "v1.2.0",
                "name": "Snack Attack 1.2.0",
                "tarball_url": "https://updates.test/1.2.0.tar.gz",
            },
            {
                "tag_name": "v1.1.0",
                "name": "Snack Attack 1.1.0",
                "tarball_url": "https://updates.test/1.1.0.tar.gz",
            },
            {
                "tag_name": "Release-0.1",
                "tarball_url": "https://updates.test/old.tar.gz",
            },
        ]
    ).encode("utf-8")
    opener = FakeOpener({"https://api.test/releases": payload})
    service = UpdateService(
        api_url="https://api.test/releases",
        opener=opener,
        current_version="1.0.0",
        cache_seconds=300,
    )

    status = service.check()

    assert status.current_version == "1.0.0"
    assert status.latest_version == "1.2.0"
    assert status.update_available is True
    assert status.release.tag == "v1.2.0"
    assert status.release.tarball_url == "https://updates.test/1.2.0.tar.gz"
    assert len(opener.calls) == 1
    url, headers, timeout = opener.calls[0]
    assert url == "https://api.test/releases"
    assert headers["User-agent"] == "SnackAttackTrack-Updater"
    assert headers["Accept"] == "application/vnd.github+json"
    assert timeout == 15

    cached = service.check()
    assert cached == status
    assert len(opener.calls) == 1

    service.check(force=True)
    assert len(opener.calls) == 2


def test_check_uses_release_name_fallback_and_handles_up_to_date():
    payload = json.dumps(
        [
            {
                "tag_name": "RPI-build",
                "name": "Version 1.0.0",
                "tarball_url": "https://updates.test/current.tar.gz",
            }
        ]
    ).encode("utf-8")
    service = UpdateService(
        api_url="https://api.test/releases",
        opener=FakeOpener({"https://api.test/releases": payload}),
        current_version="1.0.0",
    )

    status = service.check()

    assert status.latest_version == "1.0.0"
    assert status.update_available is False
    assert status.release is not None


def test_check_returns_no_update_when_no_semver_release_exists():
    payload = json.dumps([{"tag_name": "Release-0.1"}]).encode("utf-8")
    service = UpdateService(
        api_url="https://api.test/releases",
        opener=FakeOpener({"https://api.test/releases": payload}),
        current_version="1.0.0",
    )

    status = service.check()

    assert status.latest_version is None
    assert status.update_available is False
    assert status.release is None


@pytest.mark.parametrize(
    "failure, expected",
    [
        (urllib.error.URLError("offline"), "Could not reach GitHub"),
        (TimeoutError("slow"), "Could not reach GitHub"),
    ],
)
def test_check_wraps_network_errors(failure, expected):
    service = UpdateService(
        api_url="https://api.test/releases",
        opener=FakeOpener({"https://api.test/releases": failure}),
    )
    with pytest.raises(UpdateError, match=expected):
        service.check()


def test_check_wraps_http_and_json_errors():
    http_error = urllib.error.HTTPError(
        "https://api.test/releases", 503, "unavailable", {}, None
    )
    service = UpdateService(
        api_url="https://api.test/releases",
        opener=FakeOpener({"https://api.test/releases": http_error}),
    )
    with pytest.raises(UpdateError, match="GitHub returned an error"):
        service.check()

    bad_json = UpdateService(
        api_url="https://api.test/releases",
        opener=FakeOpener({"https://api.test/releases": b"not json"}),
    )
    with pytest.raises(UpdateError, match="Could not read release information"):
        bad_json.check()


def test_api_url_can_be_overridden_by_environment(monkeypatch):
    monkeypatch.setenv("SNACKATTACK_UPDATE_API_URL", "http://127.0.0.1:9876/releases")
    opener = FakeOpener({"http://127.0.0.1:9876/releases": b"[]"})
    service = UpdateService(opener=opener, current_version="1.0.0")

    service.check()

    assert opener.calls[0][0] == "http://127.0.0.1:9876/releases"


def test_install_replaces_app_keeps_launcher_and_preserves_data(tmp_path):
    project = make_project(tmp_path / "project")
    tarball = make_release_tarball(tmp_path / "release.tar.gz")
    opener = FakeOpener({"https://updates.test/release.tar.gz": tarball.read_bytes()})
    runner = FakeRunner()
    service = make_service(project, opener, runner)
    progress = []

    service.install_update(make_release(), progress=progress.append)

    assert (project / "GuiApp" / "version.py").read_text(
        encoding="utf-8"
    ) == 'APP_VERSION = "1.1.0"\n'
    assert (project / "GuiApp" / "main.py").read_text(encoding="utf-8") == (
        "print('new')\n"
    )
    assert not (project / "GuiApp" / "old_only.py").exists()
    assert (project / "run.sh").read_text(encoding="utf-8") == "#!/bin/bash\nold\n"
    assert (project / "database.db").read_bytes() == b"database-data"
    assert (project / "settings.json").read_text(encoding="utf-8") == '{"setting": 1}\n'
    assert (project / "logs" / "run.log").read_text(encoding="utf-8") == (
        "keep my logs\n"
    )
    assert not runner.calls
    assert progress == ["Downloading update...", "Installing update..."]
    state = json.loads(state_path(project).read_text(encoding="utf-8"))
    assert state["phase"] == "ready_to_start"
    assert state["target_version"] == "1.1.0"
    assert (backup_dir(project) / "GuiApp" / "version.py").read_text(
        encoding="utf-8"
    ) == 'APP_VERSION = "1.0.0"\n'
    assert not list((project / ".snackattack-update").glob("staging-*"))

    assert mark_update_healthy(str(project), "1.1.0") is True
    assert not state_path(project).exists()
    assert (backup_dir(project) / "GuiApp" / "version.py").exists()


def test_install_runs_pip_in_staged_venv_when_requirements_change(tmp_path):
    project = make_project(tmp_path / "project")
    tarball = make_release_tarball(
        tmp_path / "release.tar.gz",
        requirements="kivy[base]\nqrcode\npillow\n",
    )
    opener = FakeOpener({"https://updates.test/release.tar.gz": tarball.read_bytes()})

    def mark_new_venv(args):
        new_venv = updater_module.os.path.dirname(
            updater_module.os.path.dirname(args[0])
        )
        with open(
            updater_module.os.path.join(new_venv, "new-venv-marker"),
            "w",
            encoding="utf-8",
        ) as marker:
            marker.write("new")

    runner = FakeRunner(on_run=mark_new_venv)
    service = make_service(project, opener, runner)
    progress = []

    service.install_update(make_release(), progress=progress.append)

    assert len(runner.calls) == 1
    command, timeout, _env = runner.calls[0]
    assert command[1:] == (
        "-m",
        "pip",
        "install",
        "--no-cache-dir",
        "-r",
        str(project / "requirements-raspberry-pi.txt"),
    )
    assert command[0].endswith(
        os.path.join("venv.new", "Scripts" if os.name == "nt" else "bin")
        + os.sep
        + ("python.exe" if os.name == "nt" else "python")
    )
    assert timeout == 600
    assert progress == [
        "Downloading update...",
        "Installing update...",
        "Preparing updated dependencies...",
        "Installing updated dependencies...",
    ]
    assert (project / "venv" / "new-venv-marker").read_text(encoding="utf-8") == "new"
    assert (backup_dir(project) / "venv" / "old-venv-marker").read_text(
        encoding="utf-8"
    ) == "old"
    assert state_path(project).exists()


def test_install_pip_failure_rolls_back_previous_files(tmp_path):
    project = make_project(tmp_path / "project")
    tarball = make_release_tarball(
        tmp_path / "release.tar.gz",
        requirements="kivy[base]\nqrcode\npillow\n",
    )
    opener = FakeOpener({"https://updates.test/release.tar.gz": tarball.read_bytes()})
    runner = FakeRunner(CommandResult(("pip",), 1, "", "network unreachable"))
    service = make_service(project, opener, runner)

    with pytest.raises(UpdateError, match="Could not install updated dependencies"):
        service.install_update(make_release())

    assert (project / "GuiApp" / "version.py").read_text(encoding="utf-8") == (
        'APP_VERSION = "1.0.0"\n'
    )
    assert (project / "GuiApp" / "old_only.py").exists()
    assert (project / "GuiApp" / "main.py").read_text(encoding="utf-8") == (
        "print('old')\n"
    )
    assert (project / "requirements.txt").read_text(encoding="utf-8") == "kivy[base]\n"
    assert (project / "venv" / "old-venv-marker").read_text(encoding="utf-8") == "old"
    assert not (project / "venv" / "new-venv-marker").exists()
    assert (project / "database.db").read_bytes() == b"database-data"
    assert not state_path(project).exists()
    assert not backup_dir(project).exists()
    assert not list((project / ".snackattack-update").glob("staging-*"))


def test_install_rejects_version_mismatch_before_replacing_files(tmp_path):
    project = make_project(tmp_path / "project")
    tarball = make_release_tarball(tmp_path / "release.tar.gz", version="9.9.9")
    opener = FakeOpener({"https://updates.test/release.tar.gz": tarball.read_bytes()})
    service = make_service(project, opener)

    with pytest.raises(UpdateError, match="version does not match"):
        service.install_update(make_release("1.1.0"))

    assert (project / "GuiApp" / "version.py").read_text(encoding="utf-8") == (
        'APP_VERSION = "1.0.0"\n'
    )
    assert not state_path(project).exists()


def test_install_rejects_missing_required_file(tmp_path):
    project = make_project(tmp_path / "project")
    tarball = make_release_tarball(tmp_path / "release.tar.gz", missing=("run.sh",))
    opener = FakeOpener({"https://updates.test/release.tar.gz": tarball.read_bytes()})
    service = make_service(project, opener)

    with pytest.raises(UpdateError, match="incomplete"):
        service.install_update(make_release())

    assert (project / "run.sh").read_text(encoding="utf-8") == "#!/bin/bash\nold\n"


def test_install_rejects_invalid_python_code(tmp_path):
    project = make_project(tmp_path / "project")
    tarball = make_release_tarball(
        tmp_path / "release.tar.gz",
        extra_files={"GuiApp/bad.py": "def broken(:\n"},
    )
    opener = FakeOpener({"https://updates.test/release.tar.gz": tarball.read_bytes()})
    service = make_service(project, opener)

    with pytest.raises(UpdateError, match="invalid Python code"):
        service.install_update(make_release())

    assert (project / "GuiApp" / "version.py").read_text(encoding="utf-8") == (
        'APP_VERSION = "1.0.0"\n'
    )
    assert not state_path(project).exists()


def test_install_rejects_too_many_archive_members(tmp_path, monkeypatch):
    project = make_project(tmp_path / "project")
    tarball = make_release_tarball(tmp_path / "release.tar.gz")
    monkeypatch.setattr(updater_module, "MAX_ARCHIVE_MEMBERS", 2)
    opener = FakeOpener({"https://updates.test/release.tar.gz": tarball.read_bytes()})
    service = make_service(project, opener)

    with pytest.raises(UpdateError, match="too many files"):
        service.install_update(make_release())

    assert (project / "GuiApp" / "version.py").read_text(encoding="utf-8") == (
        'APP_VERSION = "1.0.0"\n'
    )


def test_install_rejects_oversized_extraction(tmp_path, monkeypatch):
    project = make_project(tmp_path / "project")
    tarball = make_release_tarball(tmp_path / "release.tar.gz")
    monkeypatch.setattr(updater_module, "MAX_EXTRACTED_BYTES", 10)
    opener = FakeOpener({"https://updates.test/release.tar.gz": tarball.read_bytes()})
    service = make_service(project, opener)

    with pytest.raises(UpdateError, match="archive is too large"):
        service.install_update(make_release())

    assert (project / "GuiApp" / "version.py").read_text(encoding="utf-8") == (
        'APP_VERSION = "1.0.0"\n'
    )


def test_install_rejects_oversized_download(tmp_path, monkeypatch):
    project = make_project(tmp_path / "project")
    tarball = make_release_tarball(tmp_path / "release.tar.gz")
    monkeypatch.setattr(updater_module, "MAX_DOWNLOAD_BYTES", 10)
    opener = FakeOpener({"https://updates.test/release.tar.gz": tarball.read_bytes()})
    service = make_service(project, opener)

    with pytest.raises(UpdateError, match="The update archive is too large"):
        service.install_update(make_release())

    assert (project / "GuiApp" / "version.py").read_text(encoding="utf-8") == (
        'APP_VERSION = "1.0.0"\n'
    )


def test_install_rejects_unsafe_tar_paths(tmp_path):
    project = make_project(tmp_path / "project")
    tarball_path = tmp_path / "release.tar.gz"
    with tarfile.open(tarball_path, "w:gz") as archive:
        info = tarfile.TarInfo("snackAttackTrack-1.1.0/../../escape.txt")
        data = b"bad\n"
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))
    opener = FakeOpener(
        {"https://updates.test/release.tar.gz": tarball_path.read_bytes()}
    )
    service = make_service(project, opener)

    with pytest.raises(UpdateError, match="unsafe path"):
        service.install_update(make_release())

    assert not (tmp_path / "escape.txt").exists()
    assert not (project.parent / "escape.txt").exists()
    assert (project / "GuiApp" / "version.py").read_text(encoding="utf-8") == (
        'APP_VERSION = "1.0.0"\n'
    )


def test_install_wraps_download_failure(tmp_path):
    project = make_project(tmp_path / "project")
    opener = FakeOpener(
        {
            "https://updates.test/release.tar.gz": urllib.error.URLError(
                "connection refused"
            )
        }
    )
    service = make_service(project, opener)

    with pytest.raises(UpdateError, match="Could not reach GitHub"):
        service.install_update(make_release())
    assert not state_path(project).exists()
    assert not list((project / ".snackattack-update").glob("staging-*"))


def test_install_wraps_invalid_archive(tmp_path):
    project = make_project(tmp_path / "project")
    opener = FakeOpener({"https://updates.test/release.tar.gz": b"not a gzip"})
    service = make_service(project, opener)

    with pytest.raises(UpdateError, match="not a valid archive"):
        service.install_update(make_release())
    assert not state_path(project).exists()


def test_install_download_timeout(tmp_path):
    project = make_project(tmp_path / "project")
    tarball = make_release_tarball(tmp_path / "release.tar.gz")
    opener = FakeOpener({"https://updates.test/release.tar.gz": tarball.read_bytes()})
    service = make_service(project, opener, download_timeout=-1.0)

    with pytest.raises(UpdateError, match="download timed out"):
        service.install_update(make_release())
    assert not state_path(project).exists()


def test_install_interruption_rolls_back_previous_files(tmp_path, monkeypatch):
    project = make_project(tmp_path / "project")
    tarball = make_release_tarball(tmp_path / "release.tar.gz")
    opener = FakeOpener({"https://updates.test/release.tar.gz": tarball.read_bytes()})
    service = make_service(project, opener)
    real_move = updater_module.shutil.move
    interrupted = {"done": False}

    def interrupt_after_first_move(src, dst):
        result = real_move(src, dst)
        if not interrupted["done"] and str(dst).endswith("old" + os.sep + "GuiApp"):
            interrupted["done"] = True
            raise SystemExit("simulated crash")
        return result

    monkeypatch.setattr(updater_module.shutil, "move", interrupt_after_first_move)

    with pytest.raises(SystemExit):
        service.install_update(make_release())

    assert (project / "GuiApp" / "version.py").read_text(encoding="utf-8") == (
        'APP_VERSION = "1.0.0"\n'
    )
    assert (project / "GuiApp" / "main.py").read_text(encoding="utf-8") == (
        "print('old')\n"
    )
    assert not state_path(project).exists()
    assert not backup_dir(project).exists()
    assert not list((project / ".snackattack-update").glob("staging-*"))


def test_rollback_failure_preserves_state_and_backup_for_recovery(
    tmp_path, monkeypatch
):
    project = make_project(tmp_path / "project")
    tarball = make_release_tarball(
        tmp_path / "release.tar.gz",
        requirements="kivy[base]\nqrcode\n",
    )
    opener = FakeOpener({"https://updates.test/release.tar.gz": tarball.read_bytes()})
    runner = FakeRunner(CommandResult(("pip",), 1, "", "network unreachable"))
    service = make_service(project, opener, runner)
    real_move = updater_module.shutil.move

    def fail_restore(src, dst):
        if ".snackattack-update" in str(src) and str(src).endswith("GuiApp"):
            raise OSError("disk error during restore")
        return real_move(src, dst)

    monkeypatch.setattr(updater_module.shutil, "move", fail_restore)

    with pytest.raises(UpdateError, match="automatic recovery is pending"):
        service.install_update(make_release())

    assert state_path(project).exists()
    assert (backup_dir(project) / "GuiApp" / "version.py").exists()
