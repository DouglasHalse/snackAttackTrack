"""Tests for display/backlight and orientation helpers."""

import pytest

from device.display import (
    DisplayService,
    clamp_brightness_percent,
    mtdev_provider_config,
)
from device.errors import DeviceError


def make_backlight(tmp_path, name="10-0045", brightness=255, maximum=255):
    directory = tmp_path / "backlight" / name
    directory.mkdir(parents=True)
    (directory / "brightness").write_text(str(brightness), encoding="utf-8")
    (directory / "max_brightness").write_text(str(maximum), encoding="utf-8")
    return str(tmp_path / "backlight")


def test_backlight_discovery_and_read(tmp_path):
    root = make_backlight(tmp_path, brightness=128, maximum=255)
    service = DisplayService(sysfs_root=root)

    assert service.available()
    assert service.backlight_dir().endswith("10-0045")
    assert service.get_brightness_percent() == 50


def test_set_brightness_writes_raw_value(tmp_path):
    root = make_backlight(tmp_path, brightness=255, maximum=255)
    service = DisplayService(sysfs_root=root)

    assert service.set_brightness_percent(50) == 50
    assert (tmp_path / "backlight" / "10-0045" / "brightness").read_text(
        encoding="utf-8"
    ) == "128"


def test_set_brightness_clamps_minimum_and_maximum(tmp_path):
    root = make_backlight(tmp_path, brightness=255, maximum=255)
    service = DisplayService(sysfs_root=root)

    assert service.set_brightness_percent(0) == 5
    assert (tmp_path / "backlight" / "10-0045" / "brightness").read_text(
        encoding="utf-8"
    ) == "13"
    assert service.set_brightness_percent(500) == 100
    assert (tmp_path / "backlight" / "10-0045" / "brightness").read_text(
        encoding="utf-8"
    ) == "255"


def test_missing_backlight_hardware(tmp_path):
    service = DisplayService(sysfs_root=str(tmp_path / "missing"))

    assert not service.available()
    assert service.get_brightness_percent() is None
    with pytest.raises(DeviceError, match="not available"):
        service.set_brightness_percent(50)


def test_invalid_sysfs_value_returns_none(tmp_path):
    root = make_backlight(tmp_path, brightness="garbage", maximum=255)
    service = DisplayService(sysfs_root=root)

    assert service.get_brightness_percent() is None


def test_clamp_brightness_percent_edge_values():
    assert clamp_brightness_percent(None) == 100
    assert clamp_brightness_percent("bad") == 100
    assert clamp_brightness_percent(-5) == 5
    assert clamp_brightness_percent(101) == 100


def test_mtdev_provider_config_encodes_all_parameters():
    config = mtdev_provider_config(rotation=270, invert_x=True, invert_y=False)

    assert config == (
        "probesysfs,provider=mtdev,param=rotation=270,"
        "param=invert_x=1,param=invert_y=0"
    )


def test_mtdev_provider_config_falls_back_for_invalid_rotation():
    assert "param=rotation=0" in mtdev_provider_config(rotation=45)
