"""Tests for the application restart helper."""

from app_restart import restart_app


def test_restart_app_execs_python_with_current_arguments():
    calls = []

    restart_app(
        execv=lambda path, args: calls.append((path, args)),
        python_executable="/venv/bin/python",
        argv=["GuiApp/main.py", "--no-inspector"],
    )

    assert calls == [
        (
            "/venv/bin/python",
            ["/venv/bin/python", "GuiApp/main.py", "--", "--no-inspector"],
        )
    ]


def test_restart_app_does_not_duplicate_argument_separator():
    calls = []

    restart_app(
        execv=lambda path, args: calls.append((path, args)),
        python_executable="/venv/bin/python",
        argv=["GuiApp/main.py", "--", "--no-inspector"],
    )

    assert calls == [
        (
            "/venv/bin/python",
            ["/venv/bin/python", "GuiApp/main.py", "--", "--no-inspector"],
        )
    ]
