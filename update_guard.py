"""Crash-safe launcher and recovery for Snack Attack Track updates.

The updater keeps the previous application files in .snackattack-update/backup
and records a transaction in .snackattack-update/state.json.  If the updated
application exits or fails to report a healthy startup, this guard restores
the backup before relaunching the old version.  On the next boot, any update
that never confirmed a healthy start is rolled back before the app launches.
"""

# pylint: disable=duplicate-code,too-many-locals,too-many-branches

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from typing import Callable, Optional, Sequence

STATE_DIR_NAME = ".snackattack-update"
STATE_FILE_NAME = "state.json"
BACKUP_DIR_NAME = "backup"
STAGING_PREFIX = "staging-"
APP_ITEMS = (
    "GuiApp",
    "requirements.txt",
    "requirements-raspberry-pi.txt",
)
VENV_ITEM = "venv"
HEALTH_TIMEOUT_SECONDS = 120.0
POLL_INTERVAL_SECONDS = 0.2


def log(message: str) -> None:
    """Print a timestamped guard message to the redirected run log."""
    print(f"[update_guard] {message}", flush=True)


def _state_dir(project_root: str) -> str:
    return os.path.join(project_root, STATE_DIR_NAME)


def _state_path(project_root: str) -> str:
    return os.path.join(_state_dir(project_root), STATE_FILE_NAME)


def _backup_dir(project_root: str) -> str:
    return os.path.join(_state_dir(project_root), BACKUP_DIR_NAME)


def _read_state(project_root: str) -> Optional[dict]:
    try:
        with open(_state_path(project_root), "r", encoding="utf-8") as state_file:
            data = json.load(state_file)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _remove_state(project_root: str) -> None:
    try:
        os.remove(_state_path(project_root))
    except FileNotFoundError:
        return
    except OSError as error:
        log(f"Could not remove update state: {error}")
        return
    try:
        descriptor = os.open(_state_dir(project_root), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def cleanup_staging(project_root: str) -> None:
    """Remove abandoned staging directories without touching backups/state."""
    state_dir = _state_dir(project_root)
    if not os.path.isdir(state_dir):
        return
    try:
        entries = os.listdir(state_dir)
    except OSError:
        return
    for name in entries:
        if name.startswith(STAGING_PREFIX):
            shutil.rmtree(os.path.join(state_dir, name), ignore_errors=True)


def _move_into_place(backup_path: str, destination: str) -> None:
    if os.path.isdir(destination) and not os.path.islink(destination):
        shutil.rmtree(destination)
    elif os.path.exists(destination) or os.path.islink(destination):
        os.remove(destination)
    os.makedirs(os.path.dirname(destination), exist_ok=True)
    shutil.move(backup_path, destination)


def restore_pending_update(project_root: str) -> bool:
    """Restore the previous application if a pending update did not finish.

    Returns True when at least one backed-up item was restored.  The state
    file is only cleared after every restoreable backup item has been moved
    back, so an interrupted restore is retried on the next launch.
    """
    state_path = _state_path(project_root)
    if not os.path.exists(state_path):
        return False
    backup_dir = _backup_dir(project_root)
    restored = []
    for item in APP_ITEMS + (VENV_ITEM,):
        backup_path = os.path.join(backup_dir, item)
        if not os.path.exists(backup_path):
            continue
        destination = os.path.join(project_root, item)
        _move_into_place(backup_path, destination)
        restored.append(item)
    if restored:
        log("Restored previous version: " + ", ".join(restored))
    else:
        log("Pending update state found but no backup items were available")
    _remove_state(project_root)
    cleanup_staging(project_root)
    shutil.rmtree(backup_dir, ignore_errors=True)
    return bool(restored)


def _try_restore(project_root: str) -> bool:
    try:
        return restore_pending_update(project_root)
    except OSError as error:
        log(f"Could not restore previous version: {error}")
        return False


def _venv_python(project_root: str) -> Optional[str]:
    candidates = (("bin", "python"), ("Scripts", "python.exe"))
    for parts in candidates:
        path = os.path.join(project_root, VENV_ITEM, *parts)
        if os.path.exists(path):
            return path
    return None


def app_command(project_root: str) -> Optional[Sequence[str]]:
    """Return the command used to launch the application."""
    python = _venv_python(project_root)
    if python is None:
        return None
    return [
        python,
        os.path.join(project_root, "GuiApp", "main.py"),
        "--",
        "--no-inspector",
        "--hide-cursor",
    ]


def _terminate_process(process) -> None:
    try:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        try:
            process.kill()
        except (OSError, AttributeError):
            return
        try:
            process.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return


def supervise_app(
    project_root: str,
    command: Optional[Sequence[str]] = None,
    popen_factory: Callable = subprocess.Popen,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
    health_timeout: float = HEALTH_TIMEOUT_SECONDS,
    poll_interval: float = POLL_INTERVAL_SECONDS,
    max_restore_attempts: int = 2,
) -> int:
    """Launch and monitor the app, restoring the backup if an update fails."""
    launch_command = list(command) if command is not None else None

    def start_app():
        resolved = launch_command or app_command(project_root)
        if resolved is None:
            log("Virtual environment or GuiApp is missing; cannot launch")
            return None
        return popen_factory(resolved, cwd=project_root)

    process = start_app()
    if process is None:
        return 1
    pending_since: Optional[float] = None
    restore_attempts = 0
    while True:
        sleep(poll_interval)
        now = monotonic()
        state_exists = os.path.exists(_state_path(project_root))
        if state_exists:
            state = _read_state(project_root) or {}
            if state.get("phase") == "ready_to_start":
                if pending_since is None:
                    pending_since = now
            else:
                pending_since = None
        else:
            pending_since = None
        returncode = process.poll()
        needs_restore = False
        reason = ""
        if returncode is not None:
            if state_exists:
                needs_restore = True
                reason = (
                    f"Application exited with code {returncode} while an "
                    "update was pending"
                )
            else:
                return int(returncode) if isinstance(returncode, int) else 0
        elif pending_since is not None and now - pending_since > health_timeout:
            needs_restore = True
            reason = "Updated application did not confirm a healthy start"
        if needs_restore:
            restore_attempts += 1
            log(f"{reason}; restoring previous version")
            _terminate_process(process)
            _try_restore(project_root)
            if restore_attempts > max_restore_attempts:
                log("Giving up after repeated failed recovery attempts")
                return 1
            process = start_app()
            pending_since = None
            if process is None:
                return 1


def launch(
    project_root: Optional[str] = None,
    popen_factory: Callable = subprocess.Popen,
    **kwargs,
) -> int:
    """Recover any pending update, then supervise the application."""
    root = os.path.abspath(project_root or os.path.dirname(os.path.abspath(__file__)))
    cleanup_staging(root)
    if os.path.exists(_state_path(root)):
        log("Pending update found at launch; restoring previous version")
        _try_restore(root)
    return supervise_app(root, popen_factory=popen_factory, **kwargs)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Crash-safe launcher and update recovery for Snack Attack Track"
    )
    parser.add_argument(
        "--launch", action="store_true", help="Launch and supervise the application"
    )
    parser.add_argument(
        "--project-root",
        default=None,
        help="Application directory (defaults to the directory of this script)",
    )
    args = parser.parse_args(argv)
    if args.launch:
        return launch(args.project_root)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
