"""Tests for crash-safe update startup recovery and supervision."""

# pylint: disable=redefined-outer-name,wrong-import-position,wrong-import-order

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import update_guard  # noqa: E402


def make_pending_project(tmp_path):
    project = tmp_path / "project"
    state_dir = project / ".snackattack-update"
    backup = state_dir / "backup"
    (backup / "GuiApp").mkdir(parents=True)
    (backup / "GuiApp" / "version.py").write_text(
        'APP_VERSION = "1.0.0"\n', encoding="utf-8"
    )
    (backup / "GuiApp" / "main.py").write_text("print('old')\n", encoding="utf-8")
    (backup / "requirements.txt").write_text("kivy[base]\n", encoding="utf-8")
    (backup / "requirements-raspberry-pi.txt").write_text(
        "-r requirements.txt\nspidev\n", encoding="utf-8"
    )
    (backup / "venv" / "bin").mkdir(parents=True)
    (backup / "venv" / "bin" / "python").write_text("old-venv", encoding="utf-8")
    (backup / "venv" / "old-venv-marker").write_text("old", encoding="utf-8")
    (project / "GuiApp").mkdir()
    (project / "GuiApp" / "version.py").write_text(
        'APP_VERSION = "1.1.0"\n', encoding="utf-8"
    )
    (project / "GuiApp" / "main.py").write_text("print('new')\n", encoding="utf-8")
    (project / "requirements.txt").write_text("new\n", encoding="utf-8")
    (project / "requirements-raspberry-pi.txt").write_text("new\n", encoding="utf-8")
    (project / "venv" / "bin").mkdir(parents=True)
    (project / "venv" / "bin" / "python").write_text("new-venv", encoding="utf-8")
    (project / "venv" / "new-venv-marker").write_text("new", encoding="utf-8")
    (project / "run.sh").write_text("#!/bin/bash\n", encoding="utf-8")
    (state_dir / "state.json").write_text(
        json.dumps(
            {
                "phase": "installing",
                "target_version": "1.1.0",
                "previous_version": "1.0.0",
            }
        ),
        encoding="utf-8",
    )
    (state_dir / "staging-abandoned").mkdir()
    (state_dir / "staging-abandoned" / "junk").write_text("junk", encoding="utf-8")
    return project


def test_restore_pending_update_restores_previous_release(tmp_path):
    project = make_pending_project(tmp_path)

    restored = update_guard.restore_pending_update(str(project))

    assert restored is True
    assert (project / "GuiApp" / "version.py").read_text(
        encoding="utf-8"
    ) == 'APP_VERSION = "1.0.0"\n'
    assert (project / "GuiApp" / "main.py").read_text(encoding="utf-8") == (
        "print('old')\n"
    )
    assert not (project / "GuiApp" / "old_only.py").exists()
    assert (project / "requirements.txt").read_text(encoding="utf-8") == "kivy[base]\n"
    assert (project / "venv" / "old-venv-marker").read_text(encoding="utf-8") == "old"
    assert not (project / "venv" / "new-venv-marker").exists()
    assert not (project / ".snackattack-update" / "state.json").exists()
    assert not (project / ".snackattack-update" / "backup").exists()
    assert not list((project / ".snackattack-update").glob("staging-*"))
    assert update_guard.restore_pending_update(str(project)) is False


def test_restore_pending_update_is_false_without_state(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    assert update_guard.restore_pending_update(str(project)) is False


def test_launch_restores_pending_update_before_starting_app(tmp_path):
    project = make_pending_project(tmp_path)
    started = []

    class FakeProcess:
        def __init__(self):
            self.returncode = None

        def poll(self):
            self.returncode = 0
            return 0

        def terminate(self):
            self.returncode = -15

        def wait(self, timeout=None):
            return self.returncode

        def kill(self):
            self.returncode = -9

    def fake_popen(command, cwd=None):
        started.append((command, cwd))
        return FakeProcess()

    returncode = update_guard.launch(
        str(project),
        popen_factory=fake_popen,
        sleep=lambda _seconds: None,
        monotonic=lambda: 0.0,
    )

    assert returncode == 0
    assert len(started) == 1
    assert (project / "GuiApp" / "version.py").read_text(
        encoding="utf-8"
    ) == 'APP_VERSION = "1.0.0"\n'
    assert not (project / ".snackattack-update" / "state.json").exists()


class FakeProcess:
    def __init__(self, outcomes, on_poll=None):
        self.outcomes = list(outcomes)
        self.on_poll = on_poll
        self.returncode = None
        self.terminated = False
        self.killed = False

    def poll(self):
        if self.on_poll is not None:
            self.on_poll()
        if self.outcomes:
            value = self.outcomes.pop(0)
            if value is not None:
                self.returncode = value
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def wait(self, timeout=None):
        return self.returncode

    def kill(self):
        self.killed = True
        self.returncode = -9


def test_supervise_restores_when_updated_app_exits_before_health(tmp_path):
    project = make_pending_project(tmp_path)
    processes = []

    def popen_factory(_command, cwd=None):
        process = FakeProcess([1] if not processes else [0])
        processes.append(process)
        return process

    returncode = update_guard.supervise_app(
        str(project),
        command=["python", "GuiApp/main.py"],
        popen_factory=popen_factory,
        sleep=lambda _seconds: None,
        monotonic=lambda: 0.0,
        health_timeout=10.0,
    )

    assert returncode == 0
    assert len(processes) == 2
    assert (project / "GuiApp" / "version.py").read_text(
        encoding="utf-8"
    ) == 'APP_VERSION = "1.0.0"\n'
    assert not (project / ".snackattack-update" / "state.json").exists()


def test_supervise_times_out_unhealthy_update_and_restores(tmp_path):
    project = make_pending_project(tmp_path)
    (project / ".snackattack-update" / "state.json").write_text(
        json.dumps(
            {
                "phase": "ready_to_start",
                "target_version": "1.1.0",
                "previous_version": "1.0.0",
            }
        ),
        encoding="utf-8",
    )
    processes = []
    clocks = iter([0.0, 0.0, 5.0, 10.0, 10.0, 10.0, 10.0, 10.0])

    def popen_factory(_command, cwd=None):
        process = FakeProcess([None] if not processes else [0])
        processes.append(process)
        return process

    returncode = update_guard.supervise_app(
        str(project),
        command=["python", "GuiApp/main.py"],
        popen_factory=popen_factory,
        sleep=lambda _seconds: None,
        monotonic=lambda: next(clocks, 10.0),
        health_timeout=1.0,
    )

    assert returncode == 0
    assert len(processes) == 2
    assert processes[0].terminated is True
    assert (project / "GuiApp" / "version.py").read_text(
        encoding="utf-8"
    ) == 'APP_VERSION = "1.0.0"\n'
    assert not (project / ".snackattack-update" / "state.json").exists()


def test_supervise_keeps_healthy_updated_app_without_restoring(tmp_path):
    project = make_pending_project(tmp_path)
    state_path = project / ".snackattack-update" / "state.json"
    state_path.write_text(
        json.dumps(
            {
                "phase": "ready_to_start",
                "target_version": "1.1.0",
                "previous_version": "1.0.0",
            }
        ),
        encoding="utf-8",
    )
    processes = []

    def clear_state_once():
        if state_path.exists():
            state_path.unlink()

    def popen_factory(_command, cwd=None):
        process = FakeProcess([None, None, 0], on_poll=clear_state_once)
        processes.append(process)
        return process

    returncode = update_guard.supervise_app(
        str(project),
        command=["python", "GuiApp/main.py"],
        popen_factory=popen_factory,
        sleep=lambda _seconds: None,
        monotonic=lambda: 0.0,
        health_timeout=10.0,
    )

    assert returncode == 0
    assert len(processes) == 1
    assert processes[0].terminated is False
    assert (project / "GuiApp" / "version.py").read_text(
        encoding="utf-8"
    ) == 'APP_VERSION = "1.1.0"\n'
