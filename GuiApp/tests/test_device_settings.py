"""Tests for device-local hardware settings."""

import json
import os

import pytest

from device_settings import (
    DEFAULT_DEVICE_SETTINGS,
    DEFAULT_DEVICE_SETTINGS_PATH,
    DeviceSettings,
    PROJECT_ROOT,
)


def test_defaults_when_file_missing(tmp_path):
    settings = DeviceSettings(str(tmp_path / "device_settings.json"))

    assert settings.as_dict() == DEFAULT_DEVICE_SETTINGS
    assert settings.get("display_rotation") == 180
    assert settings.get("touch_rotation") == 0
    assert settings.get("brightness_percent") == 100


def test_default_path_is_absolute_and_in_project_root():
    assert os.path.isabs(DEFAULT_DEVICE_SETTINGS_PATH)
    assert DEFAULT_DEVICE_SETTINGS_PATH == os.path.join(
        PROJECT_ROOT, "device_settings.json"
    )


def test_partial_and_unknown_keys_are_merged(tmp_path):
    path = tmp_path / "device_settings.json"
    path.write_text(
        json.dumps({"display_rotation": 90, "unknown_setting": "ignored"}),
        encoding="utf-8",
    )

    settings = DeviceSettings(str(path))

    assert settings.get("display_rotation") == 90
    assert settings.get("brightness_percent") == 100
    assert "unknown_setting" not in settings.as_dict()


def test_corrupt_json_falls_back_to_defaults(tmp_path):
    path = tmp_path / "device_settings.json"
    path.write_text("{not valid json", encoding="utf-8")

    settings = DeviceSettings(str(path))

    assert settings.as_dict() == DEFAULT_DEVICE_SETTINGS


def test_non_object_json_falls_back_to_defaults(tmp_path):
    path = tmp_path / "device_settings.json"
    path.write_text("[1, 2, 3]", encoding="utf-8")

    settings = DeviceSettings(str(path))

    assert settings.as_dict() == DEFAULT_DEVICE_SETTINGS


def test_invalid_values_on_load_fall_back_to_defaults(tmp_path):
    path = tmp_path / "device_settings.json"
    path.write_text(
        json.dumps(
            {
                "display_rotation": 45,
                "touch_rotation": "90",
                "touch_invert_x": 1,
                "brightness_percent": True,
            }
        ),
        encoding="utf-8",
    )

    settings = DeviceSettings(str(path))

    assert (
        settings.get("display_rotation") == DEFAULT_DEVICE_SETTINGS["display_rotation"]
    )
    assert settings.get("touch_rotation") == DEFAULT_DEVICE_SETTINGS["touch_rotation"]
    assert settings.get("touch_invert_x") is False
    assert settings.get("brightness_percent") == 100


def test_brightness_is_clamped_on_load_and_set(tmp_path):
    path = tmp_path / "device_settings.json"
    path.write_text(json.dumps({"brightness_percent": 1}), encoding="utf-8")

    settings = DeviceSettings(str(path))
    assert settings.get("brightness_percent") == 5

    assert settings.set("brightness_percent", 250) == 100
    assert settings.set("brightness_percent", -20) == 5
    assert settings.set("brightness_percent", 42.6) == 43


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_all_four_rotations_are_accepted(tmp_path, angle):
    settings = DeviceSettings(str(tmp_path / "device_settings.json"))

    assert settings.set("display_rotation", angle) == angle
    assert settings.set("touch_rotation", angle) == angle


@pytest.mark.parametrize("bad_angle", [-90, 45, 360, "180", True])
def test_invalid_rotation_rejected(tmp_path, bad_angle):
    settings = DeviceSettings(str(tmp_path / "device_settings.json"))

    with pytest.raises(ValueError):
        settings.set("display_rotation", bad_angle)


def test_boolean_settings_require_bools(tmp_path):
    settings = DeviceSettings(str(tmp_path / "device_settings.json"))

    assert settings.set("touch_invert_x", True) is True
    with pytest.raises(ValueError):
        settings.set("touch_invert_x", "true")


def test_unknown_key_raises_key_error(tmp_path):
    settings = DeviceSettings(str(tmp_path / "device_settings.json"))

    with pytest.raises(KeyError):
        settings.get("missing")
    with pytest.raises(KeyError):
        settings.set("missing", 1)


def test_save_and_reload_round_trip(tmp_path):
    path = tmp_path / "nested" / "device_settings.json"
    settings = DeviceSettings(str(path))
    settings.set("display_rotation", 270)
    settings.set("brightness_percent", 35)
    settings.set("touch_invert_y", True)

    settings.save()

    assert path.exists()
    assert json.loads(path.read_text(encoding="utf-8"))["display_rotation"] == 270
    reloaded = DeviceSettings(str(path))
    assert reloaded.as_dict() == settings.as_dict()
    assert not list(path.parent.glob(".device_settings.*"))


def test_save_replaces_existing_file_atomically(tmp_path):
    path = tmp_path / "device_settings.json"
    path.write_text(json.dumps({"brightness_percent": 10}), encoding="utf-8")
    settings = DeviceSettings(str(path))
    settings.set("brightness_percent", 55)

    settings.save()

    assert DeviceSettings(str(path)).get("brightness_percent") == 55
