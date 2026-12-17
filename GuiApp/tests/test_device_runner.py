"""Tests for the device command runner."""

import sys

from device.runner import CommandRunner


def test_run_returns_stdout_for_success():
    runner = CommandRunner()

    result = runner.run([sys.executable, "-c", "print('hello')"])

    assert result.ok
    assert result.returncode == 0
    assert result.stdout.strip() == "hello"


def test_run_sets_c_locale_environment():
    runner = CommandRunner()

    result = runner.run(
        [
            sys.executable,
            "-c",
            "import os; print(os.environ['LC_ALL'], os.environ['LANG'])",
        ]
    )

    assert result.ok
    assert result.stdout.strip() == "C C"


def test_run_does_not_use_shell_interpolation():
    runner = CommandRunner()

    result = runner.run(
        [
            sys.executable,
            "-c",
            "import sys; print(sys.argv[1])",
            "a; echo injected",
        ]
    )

    assert result.ok
    assert result.stdout.strip() == "a; echo injected"


def test_missing_executable_returns_127():
    runner = CommandRunner()

    result = runner.run(["definitely-not-a-real-command-xyz"])

    assert not result.ok
    assert result.returncode == 127
    assert result.detail


def test_timeout_returns_124_and_detail():
    runner = CommandRunner()

    result = runner.run(
        [sys.executable, "-c", "import time; time.sleep(2)"], timeout=0.2
    )

    assert not result.ok
    assert result.returncode == 124
    assert "Timed out" in result.detail


def test_stdin_text_is_delivered():
    runner = CommandRunner()

    result = runner.run(
        [sys.executable, "-c", "import sys; print(sys.stdin.read())"],
        stdin_text="secret-from-stdin",
    )

    assert result.ok
    assert result.stdout.strip() == "secret-from-stdin"


def test_which_uses_injected_finder():
    runner = CommandRunner(
        which=lambda name: f"/fake/{name}" if name == "nmcli" else None
    )

    assert runner.which("nmcli") == "/fake/nmcli"
    assert runner.which("missing") is None
