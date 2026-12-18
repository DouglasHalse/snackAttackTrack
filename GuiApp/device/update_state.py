"""Helpers for confirming a pending update reached a healthy startup."""

# pylint: disable=duplicate-code

import json
import os

from logger import get_logger

logger = get_logger(__name__)

STATE_DIR_NAME = ".snackattack-update"
STATE_FILE_NAME = "state.json"


def _state_path(project_root: str) -> str:
    return os.path.join(project_root, STATE_DIR_NAME, STATE_FILE_NAME)


def has_pending_update(project_root: str) -> bool:
    """Return True when an update transaction still awaits confirmation."""
    return os.path.exists(_state_path(project_root))


def mark_update_healthy(project_root: str, version: str) -> bool:
    """Clear a pending update state once the new version is running."""
    state_path = _state_path(project_root)
    if not os.path.exists(state_path):
        return False
    try:
        with open(state_path, "r", encoding="utf-8") as state_file:
            state = json.load(state_file)
    except (OSError, ValueError):
        logger.warning("Could not read update state at %s", state_path)
        return False
    if not isinstance(state, dict) or state.get("target_version") != version:
        logger.warning(
            "Update state target %r does not match running version %r",
            state.get("target_version") if isinstance(state, dict) else None,
            version,
        )
        return False
    try:
        os.remove(state_path)
    except FileNotFoundError:
        return True
    except OSError as error:
        logger.warning("Could not clear update state %s: %s", state_path, error)
        return False
    try:
        descriptor = os.open(os.path.dirname(state_path), os.O_RDONLY)
    except OSError:
        descriptor = None
    if descriptor is not None:
        try:
            os.fsync(descriptor)
        except OSError:
            pass
        finally:
            os.close(descriptor)
    logger.info("Update %s marked healthy", version)
    return True
