"""Tests for panel profiles, native resolution, touch config and brightness backends."""

# pylint: disable=redefined-outer-name,protected-access,duplicate-code

import json
from types import SimpleNamespace

import pytest

from device import touch as touch_module
from device.display import (
    DisplayService,
    DdcBacklightBackend,
    PwmBacklightBackend,
    SoftwareBrightnessBackend,
    SysfsBacklightBackend,
    create_display_service,
    register_software_brightness_callback,
    touch_provider_config,
)
from device.errors import DeviceError
from device.panel import (
    PanelProfile,
    load_panel_profile,
    normalize_touch_calibration,
    resolve_display_size,
)
from device.runner import CommandResult
from device_settings import DeviceSettings
from widgets.deviceSettingsSection import compute_touch_calibration

CALIBRATION = {
    "rotation": 180,
    "a": 1.0,
    "b": 0.0,
    "c": 0.0,
    "d": 0.0,
    "e": 1.0,
    "f": 0.0,
}


def _write_profile(tmp_path, payload):
    path = tmp_path / "panel_profile.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return str(path)


def test_default_panel_profile_when_missing(tmp_path):
    profile = load_panel_profile(path=str(tmp_path / "missing.json"))
    assert profile.width is None
    assert profile.height is None
    assert profile.display_rotation == 180
    assert profile.touch_rotation == 0
    assert profile.touch_provider == "mtdev"
    assert profile.touch_type == "capacitive"
    assert profile.has_touch is True
    assert profile.backlight_backend == "auto"


def test_panel_profile_loads_and_validates_fields(tmp_path):
    path = _write_profile(
        tmp_path,
        {
            "name": "waveshare-7",
            "width": 1024,
            "height": 600,
            "display_rotation": 90,
            "touch_rotation": 270,
            "touch_invert_x": True,
            "touch_invert_y": True,
            "touch_provider": "hidinput",
            "touch_device": "/dev/input/event4",
            "touch_type": "resistive",
            "touch_calibration": CALIBRATION,
            "backlight_backend": "pwm",
            "backlight_device": "pwm-backlight",
            "pwm_path": "/sys/class/pwm/pwmchip0/pwm0",
            "ddc_display": 2,
            "unknown": "ignored",
        },
    )
    profile = load_panel_profile(path=path)
    assert profile.name == "waveshare-7"
    assert (profile.width, profile.height) == (1024, 600)
    assert profile.display_rotation == 90
    assert profile.touch_rotation == 270
    assert profile.touch_invert_x is True
    assert profile.touch_invert_y is True
    assert profile.touch_provider == "hidinput"
    assert profile.touch_device == "/dev/input/event4"
    assert profile.touch_type == "resistive"
    assert profile.touch_calibration == CALIBRATION
    assert profile.backlight_backend == "pwm"
    assert profile.backlight_device == "pwm-backlight"
    assert profile.pwm_path == "/sys/class/pwm/pwmchip0/pwm0"
    assert profile.ddc_display == 2


def test_panel_profile_ignores_invalid_values(tmp_path):
    path = _write_profile(
        tmp_path,
        {
            "width": -1,
            "height": "bad",
            "display_rotation": 45,
            "touch_provider": "wacom",
            "touch_type": "optical",
            "touch_invert_x": 1,
            "backlight_backend": "magic",
            "touch_calibration": {"rotation": 45},
            "ddc_display": 0,
        },
    )
    profile = load_panel_profile(path=path)
    assert profile.width is None
    assert profile.height is None
    assert profile.display_rotation == 180
    assert profile.touch_provider == "mtdev"
    assert profile.touch_type == "capacitive"
    assert profile.touch_invert_x is False
    assert profile.backlight_backend == "auto"
    assert profile.touch_calibration is None
    assert profile.ddc_display is None


def test_panel_profile_without_touch_disables_provider(tmp_path):
    path = _write_profile(tmp_path, {"has_touch": False, "touch_provider": "mtdev"})
    profile = load_panel_profile(path=path)
    assert profile.has_touch is False
    assert profile.touch_provider == "none"
    assert profile.touch_device is None


def test_panel_profile_env_override(tmp_path):
    path = _write_profile(tmp_path, {"width": 640, "height": 480})
    profile = load_panel_profile(env={"SNACKATTACK_PANEL_PROFILE": path})
    assert (profile.width, profile.height) == (640, 480)


def test_panel_profile_corrupt_file_falls_back(tmp_path):
    path = tmp_path / "panel_profile.json"
    path.write_text("{bad json", encoding="utf-8")
    profile = load_panel_profile(path=str(path))
    assert profile.display_rotation == 180


def test_touch_calibration_validation():
    assert normalize_touch_calibration(CALIBRATION) == CALIBRATION
    assert normalize_touch_calibration(None) is None
    assert normalize_touch_calibration({**CALIBRATION, "rotation": 45}) is None
    assert normalize_touch_calibration({**CALIBRATION, "a": "bad"}) is None
    assert normalize_touch_calibration({**CALIBRATION, "a": True}) is None
    assert normalize_touch_calibration({**CALIBRATION, "a": 99.0}) is None
    assert normalize_touch_calibration({"rotation": 0}) is None


def test_device_settings_merges_panel_profile_defaults(tmp_path):
    profile = PanelProfile(
        display_rotation=90,
        touch_rotation=180,
        touch_invert_x=True,
        touch_type="resistive",
        touch_calibration=CALIBRATION,
    )
    path = tmp_path / "device_settings.json"
    path.write_text(json.dumps({"brightness_percent": 40}), encoding="utf-8")
    settings = DeviceSettings(str(path), panelProfile=profile)
    assert settings.get("display_rotation") == 90
    assert settings.get("touch_rotation") == 180
    assert settings.get("touch_invert_x") is True
    assert settings.get("brightness_percent") == 40
    assert settings.get("touch_calibration") == CALIBRATION


def test_device_settings_user_values_override_profile(tmp_path):
    profile = PanelProfile(display_rotation=90, touch_calibration=CALIBRATION)
    path = tmp_path / "device_settings.json"
    path.write_text(
        json.dumps({"display_rotation": 270, "touch_calibration": None}),
        encoding="utf-8",
    )
    settings = DeviceSettings(str(path), panelProfile=profile)
    assert settings.get("display_rotation") == 270
    assert settings.get("touch_calibration") is None


def test_device_settings_calibration_round_trip_and_clear(tmp_path):
    settings = DeviceSettings(str(tmp_path / "device_settings.json"))
    assert settings.set("touch_calibration", CALIBRATION) == CALIBRATION
    settings.save()
    reloaded = DeviceSettings(str(tmp_path / "device_settings.json"))
    assert reloaded.get("touch_calibration") == CALIBRATION
    assert reloaded.set("touch_calibration", None) is None
    reloaded.save()
    assert (
        DeviceSettings(str(tmp_path / "device_settings.json")).get("touch_calibration")
        is None
    )
    with pytest.raises(ValueError):
        settings.set("touch_calibration", {"rotation": 0})


def test_resolve_display_size_prefers_profile(tmp_path):
    profile = PanelProfile(width=1024, height=600)
    assert resolve_display_size(
        profile, drm_root=str(tmp_path), fb_root=str(tmp_path)
    ) == (
        1024,
        600,
    )


def test_resolve_display_size_env_override(tmp_path):
    size = resolve_display_size(
        None,
        drm_root=str(tmp_path / "none"),
        fb_root=str(tmp_path / "none"),
        env={"SNACKATTACK_DISPLAY_SIZE": "1280x720"},
    )
    assert size == (1280, 720)


def test_resolve_display_size_detects_connected_drm_connector(tmp_path):
    drm_root = tmp_path / "drm"
    disconnected = drm_root / "card0-HDMI-A-1"
    disconnected.mkdir(parents=True)
    (disconnected / "status").write_text("disconnected\n", encoding="utf-8")
    (disconnected / "modes").write_text("1920x1080\n", encoding="utf-8")
    connected = drm_root / "card0-DSI-1"
    connected.mkdir(parents=True)
    (connected / "status").write_text("connected\n", encoding="utf-8")
    (connected / "modes").write_text("1024x600\n800x480\n", encoding="utf-8")
    assert resolve_display_size(
        None,
        drm_root=str(drm_root),
        fb_root=str(tmp_path / "fb"),
        env={},
    ) == (1024, 600)


def test_resolve_display_size_falls_back_to_framebuffer(tmp_path):
    fb0 = tmp_path / "fb" / "fb0"
    fb0.mkdir(parents=True)
    (fb0 / "virtual_size").write_text("800,480\n", encoding="utf-8")
    assert resolve_display_size(
        None,
        drm_root=str(tmp_path / "drm"),
        fb_root=str(tmp_path / "fb"),
        env={},
    ) == (800, 480)


def test_resolve_display_size_default_fallback(tmp_path):
    assert resolve_display_size(
        None,
        drm_root=str(tmp_path / "drm"),
        fb_root=str(tmp_path / "fb"),
        env={},
    ) == (800, 480)


def test_touch_provider_config_probesysfs_and_explicit_device():
    assert touch_provider_config(rotation=90, invert_x=True, invert_y=False) == (
        "probesysfs,provider=mtdev,param=rotation=90,"
        "param=invert_x=1,param=invert_y=0"
    )
    assert (
        touch_provider_config(
            provider="hidinput",
            rotation=180,
            invert_x=False,
            invert_y=True,
            device="/dev/input/event4",
        )
        == "hidinput,/dev/input/event4,rotation=180,invert_x=0,invert_y=1"
    )
    assert touch_provider_config(provider="none") == ""
    assert "provider=mtdev" in touch_provider_config(provider="invalid", rotation=45)


def test_sysfs_backend_explicit_device_choice(tmp_path):
    backlight_root = tmp_path / "backlight"
    for name, value in (("panel", "100"), ("kbd", "50")):
        directory = backlight_root / name
        directory.mkdir(parents=True)
        (directory / "brightness").write_text(value, encoding="utf-8")
        (directory / "max_brightness").write_text("255", encoding="utf-8")
    backend = SysfsBacklightBackend(str(backlight_root), device_name="kbd")
    assert backend.get_percent() == 20
    missing = SysfsBacklightBackend(str(backlight_root), device_name="missing")
    assert missing.available() is False


def test_pwm_backend_reads_and_sets_duty_cycle(tmp_path):
    pwm_root = tmp_path / "pwm"
    channel = pwm_root / "pwmchip0" / "pwm0"
    channel.mkdir(parents=True)
    (channel / "period").write_text("1000", encoding="utf-8")
    (channel / "duty_cycle").write_text("250", encoding="utf-8")
    (channel / "enable").write_text("0", encoding="utf-8")
    backend = PwmBacklightBackend(str(pwm_root))
    assert backend.available() is True
    assert backend.get_percent() == 25
    assert backend.set_percent(40) == 40
    assert (channel / "duty_cycle").read_text(encoding="utf-8") == "400"
    assert (channel / "enable").read_text(encoding="utf-8") == "1"
    missing = PwmBacklightBackend(str(tmp_path / "missing"))
    assert missing.available() is False
    with pytest.raises(DeviceError):
        missing.set_percent(50)


class _FakeRunner:
    def __init__(self, available=True, ok=True, stdout="", detail=""):
        self.available = available
        self.ok = ok
        self.stdout = stdout
        self.detail = detail
        self.calls = []

    def which(self, _command):
        return "/usr/bin/ddcutil" if self.available else None

    def run(self, args, timeout=None, stdin_text=None):
        self.calls.append(args)
        return CommandResult(
            args=tuple(args),
            returncode=0 if self.ok else 1,
            stdout=self.stdout,
            stderr=self.detail,
        )


def test_ddc_backend_reads_and_sets_with_fake_runner():
    runner = _FakeRunner(
        stdout="VCP 10 C 50 100\ncurrent value = 42, max value = 100\n"
    )
    backend = DdcBacklightBackend(runner=runner, display_number=2)
    assert backend.available() is True
    assert backend.get_percent() == 42
    assert runner.calls[0] == ["ddcutil", "--display", "2", "getvcp", "10"]
    assert backend.set_percent(70) == 70
    assert runner.calls[1] == ["ddcutil", "--display", "2", "setvcp", "10", "70"]
    runner.ok = False
    runner.detail = "DDC communication failed"
    with pytest.raises(DeviceError, match="DDC communication failed"):
        backend.set_percent(70)
    assert DdcBacklightBackend(runner=_FakeRunner(available=False)).available() is False


def test_software_backend_uses_registered_callback():
    values = []
    register_software_brightness_callback(values.append)
    try:
        backend = SoftwareBrightnessBackend()
        assert backend.available() is True
        assert backend.set_percent(35) == 35
        assert backend.get_percent() == 35
        assert values == [35]
    finally:
        register_software_brightness_callback(None)
    assert SoftwareBrightnessBackend().available() is False
    with pytest.raises(DeviceError):
        SoftwareBrightnessBackend().set_percent(50)


def test_display_service_backend_selection(tmp_path):
    root = tmp_path / "backlight"
    directory = root / "panel"
    directory.mkdir(parents=True)
    (directory / "brightness").write_text("128", encoding="utf-8")
    (directory / "max_brightness").write_text("255", encoding="utf-8")
    automatic = DisplayService(sysfs_root=str(root), pwm_root=str(tmp_path / "pwm"))
    assert automatic.backend_name() == "sysfs"
    assert automatic.available() is True
    assert automatic.set_brightness_percent(25) == 25
    assert DisplayService(sysfs_root=str(root), backend="none").available() is False
    software = DisplayService(sysfs_root=str(root), backend="software")
    assert software.available() is False
    profile = PanelProfile(backlight_backend="sysfs", backlight_device="panel")
    configured = create_display_service(
        profile, sysfs_root=str(root), pwm_root=str(tmp_path / "pwm")
    )
    assert configured.backend_name() == "sysfs"


def test_touch_calibration_transform_and_rotation_gate():
    calibration = {
        "rotation": 180,
        "a": 1.5,
        "b": 0.0,
        "c": 0.15,
        "d": 0.0,
        "e": 1.0,
        "f": 0.25,
    }
    assert touch_module.transform_point(400, 240, 800, 480, 180, calibration) == (
        720.0,
        360.0,
    )
    assert touch_module.transform_point(400, 240, 800, 480, 0, calibration) == (
        400,
        240,
    )
    identity = {**CALIBRATION, "rotation": 0}
    touch_module.set_touch_calibration(identity)
    try:
        touch = SimpleNamespace(x=100.0, y=200.0, pos=(0.0, 0.0))
        touch_module.apply_touch_calibration(touch, 800, 480, 0)
        assert touch.x == 100.0
        assert touch.y == 200.0
    finally:
        touch_module.set_touch_calibration(None)
    assert touch_module.get_touch_calibration() is None


def test_touch_transform_wraps_window_events(monkeypatch):
    calls = []

    class FakeWindow:
        width = 800
        height = 480
        rotation = 0

        def on_touch_down(self, touch):
            calls.append(("down", touch.x, touch.y))
            return True

        def on_touch_move(self, touch):
            calls.append(("move", touch.x, touch.y))

        def on_touch_up(self, touch):
            calls.append(("up", touch.x, touch.y))

    monkeypatch.setattr(touch_module, "_INSTALLED", False)
    touch_module.set_touch_calibration(
        {
            "rotation": 0,
            "a": 0.5,
            "b": 0.0,
            "c": 0.5,
            "d": 0.0,
            "e": 0.5,
            "f": 0.5,
        }
    )
    window = FakeWindow()
    try:
        touch_module.install_touch_transform(window)
        touch_module.install_touch_transform(window)
        window.on_touch_down(SimpleNamespace(x=0.0, y=0.0, pos=(0.0, 0.0)))
        window.on_touch_move(SimpleNamespace(x=0.0, y=0.0, pos=(0.0, 0.0)))
        window.on_touch_up(SimpleNamespace(x=0.0, y=0.0, pos=(0.0, 0.0)))
    finally:
        touch_module.set_touch_calibration(None)
    assert calls == [
        ("down", 400.0, 240.0),
        ("move", 400.0, 240.0),
        ("up", 400.0, 240.0),
    ]


def test_touch_dedup_runs_inside_transform_wrapper(monkeypatch):
    calls = []
    now = [1000.0]

    class FakeWindow:
        width = 800
        height = 480
        rotation = 0

        def on_touch_down(self, touch):
            calls.append((touch.x, touch.y))
            return True

        def on_touch_move(self, touch):
            calls.append(("move", touch.x, touch.y))

        def on_touch_up(self, touch):
            calls.append(("up", touch.x, touch.y))

    monkeypatch.setattr(touch_module, "_INSTALLED", False)
    monkeypatch.setattr(touch_module, "_touch_dedup_installed", False)
    monkeypatch.setattr(
        touch_module, "_touch_dedup_state", {"time": 0.0, "pos": (0.0, 0.0)}
    )
    monkeypatch.setattr(touch_module, "_ignored_touch_uids", {})
    monkeypatch.setattr(touch_module, "_dedup_hit_count", 0)
    monkeypatch.setattr(touch_module, "_screen_manager_ref", None)
    monkeypatch.setattr(touch_module, "time_monotonic", lambda: now[0])
    touch_module.set_touch_calibration(
        {
            "rotation": 0,
            "a": 0.5,
            "b": 0.0,
            "c": 0.5,
            "d": 0.0,
            "e": 0.5,
            "f": 0.5,
        }
    )
    window = FakeWindow()
    try:
        touch_module.install_touch_dedup(window)
        touch_module.install_touch_transform(window)

        first = SimpleNamespace(x=0.0, y=0.0, pos=(0.0, 0.0))
        duplicate = SimpleNamespace(x=10.0, y=0.0, pos=(0.0, 0.0))
        later = SimpleNamespace(x=0.0, y=400.0, pos=(0.0, 0.0))
        window.on_touch_down(first)
        now[0] = 1000.01
        window.on_touch_down(duplicate)
        window.on_touch_move(duplicate)
        window.on_touch_up(duplicate)
        now[0] = 1000.2
        window.on_touch_down(later)
    finally:
        touch_module.set_touch_calibration(None)

    assert calls[0] == pytest.approx((400.0, 240.0))
    assert calls[1] == pytest.approx((400.0, 440.0))


def test_compute_touch_calibration_fits_shifted_corners():
    pairs = [
        ((0.1, 0.9), (0.1, 0.9)),
        ((0.9, 0.9), (0.9, 0.9)),
        ((0.9, 0.1), (0.9, 0.1)),
        ((0.1, 0.1), (0.1, 0.1)),
    ]
    calibration = compute_touch_calibration(pairs, rotation=180)
    assert calibration["rotation"] == 180
    assert calibration["a"] == pytest.approx(1.0)
    assert calibration["c"] == pytest.approx(0.0)
    assert calibration["e"] == pytest.approx(1.0)
    scaled = [
        ((0.0, 0.0), (0.25, 0.25)),
        ((0.5, 0.0), (0.5, 0.25)),
        ((0.5, 0.5), (0.5, 0.5)),
        ((0.0, 0.5), (0.25, 0.5)),
    ]
    fitted = compute_touch_calibration(scaled, rotation=0)
    assert fitted["a"] == pytest.approx(0.5)
    assert fitted["b"] == pytest.approx(0.0)
    assert fitted["c"] == pytest.approx(0.25)
    assert fitted["e"] == pytest.approx(0.5)


def test_compute_touch_calibration_rejects_bad_input():
    assert compute_touch_calibration([((0.5, 0.5), (0.5, 0.5))], 0) is None
    singular = [((0.1, 0.1), (0.1, 0.1))] * 4
    assert compute_touch_calibration(singular, 0) is None
    inconsistent = [
        ((0.1, 0.9), (0.1, 0.9)),
        ((0.9, 0.9), (0.9, 0.1)),
        ((0.9, 0.1), (0.1, 0.1)),
        ((0.1, 0.1), (0.9, 0.9)),
    ]
    assert compute_touch_calibration(inconsistent, 0) is None
