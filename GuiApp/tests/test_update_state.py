"""Tests for pending update state confirmation."""

import json

from device.update_state import has_pending_update, mark_update_healthy


def write_state(project, target_version="1.1.0", phase="ready_to_start"):
    state_dir = project / ".snackattack-update"
    state_dir.mkdir(parents=True, exist_ok=True)
    state_file = state_dir / "state.json"
    state_file.write_text(
        json.dumps(
            {
                "phase": phase,
                "target_version": target_version,
                "previous_version": "1.0.0",
            }
        ),
        encoding="utf-8",
    )
    return state_file


def test_mark_update_healthy_clears_matching_state(tmp_path):
    state_file = write_state(tmp_path)

    assert has_pending_update(str(tmp_path)) is True
    assert mark_update_healthy(str(tmp_path), "9.9.9") is False
    assert state_file.exists()
    assert mark_update_healthy(str(tmp_path), "1.1.0") is True
    assert not state_file.exists()
    assert has_pending_update(str(tmp_path)) is False
    assert mark_update_healthy(str(tmp_path), "1.1.0") is False


def test_mark_update_healthy_ignores_invalid_state(tmp_path):
    state_file = tmp_path / ".snackattack-update" / "state.json"
    state_file.parent.mkdir()
    state_file.write_text("not json", encoding="utf-8")

    assert mark_update_healthy(str(tmp_path), "1.1.0") is False
    assert state_file.exists()
