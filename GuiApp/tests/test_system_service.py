"""Tests for device system time, power and information services."""

# pylint: disable=duplicate-code

import json
import re

import pytest

from device.errors import DeviceError
from device.runner import CommandResult
from device.system import PowerService, SystemInfoService, TimeService
from device_settings import DEFAULT_DEVICE_SETTINGS_PATH, PROJECT_ROOT
from version import APP_VERSION

TIME_STATUS_COMMAND = (
    "timedatectl",
    "show",
    "--property=Timezone",
    "--property=NTP",
    "--property=NTPSynchronized",
    "--property=TimeUSec",
)
LIST_TIMEZONES_COMMAND = ("timedatectl", "list-timezones")
INFO_LABELS = [
    "App version",
    "Device",
    "OS",
    "IP address",
    "Disk free",
    "Uptime",
    "Screen orientation",
    "Screen brightness",
]


class FakeRunner:
    """Command runner stub that records calls and returns configured results."""

    def __init__(self, available=("timedatectl", "systemctl"), results=None):
        self.available = set(available)
        self.results = dict(results or {})
        self.calls = []

    def which(self, name):
        return f"/usr/bin/{name}" if name in self.available else None

    def run(self, args, timeout=15, env=None, stdin_text=None):
        command = tuple(str(arg) for arg in args)
        self.calls.append(command)
        returncode, stdout, stderr = self.results.get(command, (0, "", ""))
        return CommandResult(command, returncode, stdout, stderr)


def test_time_status_parses_yes_and_no_values():
    runner = FakeRunner(
        results={
            TIME_STATUS_COMMAND: (
                0,
                "Timezone=Europe/Stockholm\n"
                "NTP=yes\n"
                "NTPSynchronized=yes\n"
                "TimeUSec=Thu 2026-12-17 12:34:56 CET\n",
                "",
            )
        }
    )
    service = TimeService(runner)

    assert service.available()
    status = service.status()

    assert status.timezone == "Europe/Stockholm"
    assert status.ntp is True
    assert status.synchronized is True
    assert status.local_time == "Thu 2026-12-17 12:34:56 CET"
    assert runner.calls == [TIME_STATUS_COMMAND]


def test_time_status_parses_no_values_and_defaults():
    runner = FakeRunner(
        results={
            TIME_STATUS_COMMAND: (
                0,
                "Timezone=UTC\nNTP=no\nNTPSynchronized=no\n",
                "",
            )
        }
    )

    status = TimeService(runner).status()

    assert status.timezone == "UTC"
    assert status.ntp is False
    assert status.synchronized is False
    assert status.local_time == ""


def test_time_status_unavailable_raises():
    runner = FakeRunner(available=())
    service = TimeService(runner)

    assert not service.available()
    with pytest.raises(DeviceError, match="not available"):
        service.status()
    assert not runner.calls


def test_time_status_command_failure_raises_with_detail():
    runner = FakeRunner(
        results={TIME_STATUS_COMMAND: (1, "", "Failed to connect to bus")}
    )

    with pytest.raises(DeviceError, match="Failed to connect to bus"):
        TimeService(runner).status()


def test_list_timezones_strips_lines_and_caches():
    runner = FakeRunner(
        results={LIST_TIMEZONES_COMMAND: (0, "Europe/Stockholm\n\n  UTC  \n", "")}
    )
    service = TimeService(runner)

    zones = service.list_timezones()
    assert zones == ["Europe/Stockholm", "UTC"]
    zones.append("Mutated/Zone")

    assert service.list_timezones() == ["Europe/Stockholm", "UTC"]
    assert runner.calls == [LIST_TIMEZONES_COMMAND]


def test_list_timezones_failure_is_not_cached():
    runner = FakeRunner(results={LIST_TIMEZONES_COMMAND: (1, "", "dbus unavailable")})
    service = TimeService(runner)

    with pytest.raises(DeviceError, match="dbus unavailable"):
        service.list_timezones()
    runner.results[LIST_TIMEZONES_COMMAND] = (0, "UTC\n", "")

    assert service.list_timezones() == ["UTC"]
    assert len(runner.calls) == 2


def test_list_timezones_unavailable_raises():
    runner = FakeRunner(available=())
    service = TimeService(runner)

    with pytest.raises(DeviceError, match="not available"):
        service.list_timezones()
    assert not runner.calls


def test_set_ntp_passes_true_and_false():
    runner = FakeRunner()
    service = TimeService(runner)

    service.set_ntp(True)
    service.set_ntp(False)

    assert runner.calls == [
        ("timedatectl", "set-ntp", "true"),
        ("timedatectl", "set-ntp", "false"),
    ]


def test_set_ntp_failure_raises():
    runner = FakeRunner(
        results={("timedatectl", "set-ntp", "true"): (1, "", "Access denied")}
    )

    with pytest.raises(DeviceError, match="Access denied"):
        TimeService(runner).set_ntp(True)


def test_set_timezone_valid_zone_runs_command():
    runner = FakeRunner(
        results={LIST_TIMEZONES_COMMAND: (0, "Europe/Stockholm\nUTC\n", "")}
    )
    service = TimeService(runner)

    service.set_timezone("Europe/Stockholm")

    assert runner.calls == [
        LIST_TIMEZONES_COMMAND,
        ("timedatectl", "set-timezone", "Europe/Stockholm"),
    ]


def test_set_timezone_rejects_unknown_zone():
    runner = FakeRunner(
        results={LIST_TIMEZONES_COMMAND: (0, "Europe/Stockholm\nUTC\n", "")}
    )

    with pytest.raises(DeviceError, match="Unknown timezone: Mars/Olympus"):
        TimeService(runner).set_timezone("Mars/Olympus")
    assert runner.calls == [LIST_TIMEZONES_COMMAND]


def test_set_timezone_rejects_empty_zone():
    runner = FakeRunner()

    with pytest.raises(DeviceError, match="Unknown timezone"):
        TimeService(runner).set_timezone("   ")
    assert not runner.calls


def test_set_timezone_failure_raises():
    runner = FakeRunner(
        results={
            LIST_TIMEZONES_COMMAND: (0, "UTC\n", ""),
            ("timedatectl", "set-timezone", "UTC"): (
                1,
                "",
                "Failed to set time zone: Access denied",
            ),
        }
    )

    with pytest.raises(DeviceError, match="Could not set timezone"):
        TimeService(runner).set_timezone("UTC")


def test_set_time_valid_format_runs_command():
    runner = FakeRunner()
    service = TimeService(runner)

    service.set_time("2026-12-17 12:34:56")

    assert runner.calls == [("timedatectl", "set-time", "2026-12-17 12:34:56")]


@pytest.mark.parametrize(
    "value",
    ["", "   ", "not-a-date", "2026-12-17T12:34:56", "2026-12-17 25:00:00"],
)
def test_set_time_rejects_empty_or_malformed_input(value):
    runner = FakeRunner()
    service = TimeService(runner)

    with pytest.raises(DeviceError):
        service.set_time(value)
    assert not runner.calls


def test_set_time_failure_reports_ntp_error():
    command = ("timedatectl", "set-time", "2026-12-17 12:34:56")
    runner = FakeRunner(
        results={
            command: (
                1,
                "",
                "Failed to set time: Automatic time synchronization is enabled",
            )
        }
    )

    with pytest.raises(DeviceError, match="Automatic time synchronization is enabled"):
        TimeService(runner).set_time("2026-12-17 12:34:56")


def test_time_commands_unavailable_raise():
    runner = FakeRunner(available=())
    service = TimeService(runner)

    with pytest.raises(DeviceError, match="not available"):
        service.set_ntp(True)
    with pytest.raises(DeviceError, match="not available"):
        service.set_timezone("UTC")
    with pytest.raises(DeviceError, match="not available"):
        service.set_time("2026-12-17 12:34:56")
    assert not runner.calls


def test_power_controls_run_systemctl_actions():
    runner = FakeRunner()
    service = PowerService(runner)

    assert service.available()
    service.reboot()
    service.poweroff()

    assert runner.calls == [
        ("systemctl", "reboot"),
        ("systemctl", "poweroff"),
    ]


def test_power_controls_unavailable_raise():
    runner = FakeRunner(available=())
    service = PowerService(runner)

    assert not service.available()
    with pytest.raises(DeviceError, match="not available"):
        service.reboot()
    with pytest.raises(DeviceError, match="not available"):
        service.poweroff()
    assert not runner.calls


def test_power_command_failures_raise():
    runner = FakeRunner(
        results={
            ("systemctl", "reboot"): (1, "", "Access denied"),
            ("systemctl", "poweroff"): (1, "", "Access denied"),
        }
    )
    service = PowerService(runner)

    with pytest.raises(DeviceError, match="Could not reboot: Access denied"):
        service.reboot()
    with pytest.raises(DeviceError, match="Could not power off: Access denied"):
        service.poweroff()


def test_system_info_collects_all_fields(tmp_path):
    model_path = tmp_path / "model"
    model_path.write_text("Raspberry Pi 4 Model B\x00\n", encoding="utf-8")
    release_path = tmp_path / "os-release"
    release_path.write_text(
        'NAME="Raspberry Pi OS"\n'
        'PRETTY_NAME="Raspberry Pi OS (bookworm)"\n'
        "ID=debian\n",
        encoding="utf-8",
    )
    uptime_path = tmp_path / "uptime"
    uptime_path.write_text("183840.52 12345.67\n", encoding="utf-8")
    settings_path = tmp_path / "device_settings.json"
    settings_path.write_text(
        json.dumps({"display_rotation": 270, "brightness_percent": 65}),
        encoding="utf-8",
    )
    project_root = tmp_path / "project"
    project_root.mkdir()
    runner = FakeRunner(
        results={("hostname", "-I"): (0, "192.168.0.83 2001:db8::1\n", "")}
    )
    service = SystemInfoService(
        runner=runner,
        project_root=str(project_root),
        device_settings_path=str(settings_path),
        model_path=str(model_path),
        os_release_path=str(release_path),
        uptime_path=str(uptime_path),
    )

    info = service.collect()
    values = dict(info)

    assert [label for label, _ in info] == INFO_LABELS
    assert values["App version"] == APP_VERSION
    assert values["Device"] == "Raspberry Pi 4 Model B"
    assert values["OS"] == "Raspberry Pi OS (bookworm)"
    assert values["IP address"] == "192.168.0.83 2001:db8::1"
    assert re.fullmatch(
        r"\d+(?:\.\d+)? (?:B|KB|MB|GB|TB) free of \d+(?:\.\d+)? (?:B|KB|MB|GB|TB)",
        values["Disk free"],
    )
    assert values["Uptime"] == "2d 3h 4m"
    assert values["Screen orientation"] == "270°"
    assert values["Screen brightness"] == "65%"
    assert runner.calls == [("hostname", "-I")]


def test_system_info_default_paths():
    service = SystemInfoService()

    assert service.project_root == PROJECT_ROOT
    assert service.device_settings_path == DEFAULT_DEVICE_SETTINGS_PATH


def test_system_info_missing_files_fall_back(tmp_path):
    missing = tmp_path / "missing"
    runner = FakeRunner(
        results={("hostname", "-I"): (1, "", "hostname: Name or service not known")}
    )
    service = SystemInfoService(
        runner=runner,
        project_root=str(missing / "project"),
        device_settings_path=str(missing / "device_settings.json"),
        model_path=str(missing / "model"),
        os_release_path=str(missing / "os-release"),
        uptime_path=str(missing / "uptime"),
    )

    values = dict(service.collect())

    assert values["App version"] == APP_VERSION
    assert values["Device"] == "Unknown"
    assert values["OS"] == "Unknown"
    assert values["IP address"] == "Not available"
    assert values["Disk free"] == "Not available"
    assert values["Uptime"] == "Unknown"
    assert values["Screen orientation"] == "180°"
    assert values["Screen brightness"] == "100%"


def test_system_info_ignores_empty_values(tmp_path):
    model_path = tmp_path / "model"
    model_path.write_text("\x00  \n", encoding="utf-8")
    release_path = tmp_path / "os-release"
    release_path.write_text("ID=debian\n", encoding="utf-8")
    uptime_path = tmp_path / "uptime"
    uptime_path.write_text("not-a-number 0\n", encoding="utf-8")
    project_root = tmp_path / "project"
    project_root.mkdir()
    runner = FakeRunner(results={("hostname", "-I"): (0, "  \n", "")})
    service = SystemInfoService(
        runner=runner,
        project_root=str(project_root),
        device_settings_path=str(tmp_path / "missing.json"),
        model_path=str(model_path),
        os_release_path=str(release_path),
        uptime_path=str(uptime_path),
    )

    values = dict(service.collect())

    assert values["Device"] == "Unknown"
    assert values["OS"] == "Unknown"
    assert values["IP address"] == "Not available"
    assert values["Uptime"] == "Unknown"


def test_system_info_uptime_formats_hours_and_minutes(tmp_path):
    model_path = tmp_path / "model"
    model_path.write_text("Model\n", encoding="utf-8")
    release_path = tmp_path / "os-release"
    release_path.write_text('PRETTY_NAME="OS"\n', encoding="utf-8")
    uptime_path = tmp_path / "uptime"
    uptime_path.write_text("11040.00 0.00\n", encoding="utf-8")
    project_root = tmp_path / "project"
    project_root.mkdir()
    service = SystemInfoService(
        runner=FakeRunner(),
        project_root=str(project_root),
        device_settings_path=str(tmp_path / "missing.json"),
        model_path=str(model_path),
        os_release_path=str(release_path),
        uptime_path=str(uptime_path),
    )

    values = dict(service.collect())

    assert values["Uptime"] == "3h 4m"


@pytest.mark.parametrize(
    "settings, orientation, brightness",
    [
        ({"display_rotation": 0, "brightness_percent": 5}, "0°", "5%"),
        ({"display_rotation": 90, "brightness_percent": 40}, "90°", "40%"),
        ({"display_rotation": 270, "brightness_percent": 100}, "270°", "100%"),
    ],
)
def test_system_info_formats_orientation_and_brightness(
    tmp_path, settings, orientation, brightness
):
    settings_path = tmp_path / "device_settings.json"
    settings_path.write_text(json.dumps(settings), encoding="utf-8")
    project_root = tmp_path / "project"
    project_root.mkdir()
    service = SystemInfoService(
        runner=FakeRunner(),
        project_root=str(project_root),
        device_settings_path=str(settings_path),
        model_path=str(tmp_path / "missing-model"),
        os_release_path=str(tmp_path / "missing-os-release"),
        uptime_path=str(tmp_path / "missing-uptime"),
    )

    values = dict(service.collect())

    assert values["Screen orientation"] == orientation
    assert values["Screen brightness"] == brightness
