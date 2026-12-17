"""System time, power control and read-only system information services."""

import shutil
import time
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional, Tuple

from device.errors import DeviceError
from device.runner import CommandResult, CommandRunner
from device_settings import DEFAULT_DEVICE_SETTINGS_PATH, PROJECT_ROOT, DeviceSettings
from version import APP_VERSION

TIME_UNAVAILABLE = "Time settings are not available on this device"
POWER_UNAVAILABLE = "Power controls are not available on this device"
DATE_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def _failure_detail(result: CommandResult) -> str:
    return result.detail or f"exit status {result.returncode}"


@dataclass
class TimeStatus:
    timezone: str
    ntp: bool
    synchronized: bool
    local_time: str = ""


class TimeService:
    """Read and change the system timezone, NTP setting and clock."""

    def __init__(self, runner: Optional[CommandRunner] = None):
        self.runner = runner or CommandRunner()
        self._timezones: Optional[List[str]] = None

    def available(self) -> bool:
        return self.runner.which("timedatectl") is not None

    def status(self) -> TimeStatus:
        self._require_available()
        result = self.runner.run(
            [
                "timedatectl",
                "show",
                "--property=Timezone",
                "--property=NTP",
                "--property=NTPSynchronized",
                "--property=TimeUSec",
            ]
        )
        if not result.ok:
            raise DeviceError(f"Could not read time status: {_failure_detail(result)}")

        values = {}
        for line in result.stdout.splitlines():
            key, separator, value = line.partition("=")
            if separator:
                values[key.strip()] = value.strip()

        return TimeStatus(
            timezone=values.get("Timezone", ""),
            ntp=values.get("NTP", "").lower() == "yes",
            synchronized=values.get("NTPSynchronized", "").lower() == "yes",
            local_time=values.get("TimeUSec", ""),
        )

    def current_time(self) -> str:
        return time.strftime("%a %Y-%m-%d %H:%M:%S %Z")

    def list_timezones(self) -> List[str]:
        self._require_available()
        if self._timezones is not None:
            return list(self._timezones)

        result = self.runner.run(["timedatectl", "list-timezones"])
        if not result.ok:
            raise DeviceError(f"Could not list timezones: {_failure_detail(result)}")

        zones = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        self._timezones = zones
        return list(zones)

    def set_ntp(self, enabled: bool) -> None:
        self._require_available()
        value = "true" if enabled else "false"
        result = self.runner.run(["timedatectl", "set-ntp", value])
        if not result.ok:
            raise DeviceError(
                f"Could not change NTP setting: {_failure_detail(result)}"
            )

    def set_timezone(self, zone: str) -> None:
        value = (zone or "").strip()
        if not value:
            raise DeviceError("Unknown timezone: ")
        if value not in self.list_timezones():
            raise DeviceError(f"Unknown timezone: {value}")

        result = self.runner.run(["timedatectl", "set-timezone", value])
        if not result.ok:
            raise DeviceError(f"Could not set timezone: {_failure_detail(result)}")
        if hasattr(time, "tzset"):
            time.tzset()

    def set_time(self, date_time: str) -> None:
        value = (date_time or "").strip()
        if not value:
            raise DeviceError("Date and time are required")
        try:
            datetime.strptime(value, DATE_TIME_FORMAT)
        except ValueError as error:
            raise DeviceError(
                "Invalid date and time; expected YYYY-MM-DD HH:MM:SS"
            ) from error

        self._require_available()
        result = self.runner.run(["timedatectl", "set-time", value])
        if not result.ok:
            raise DeviceError(f"Could not set time: {_failure_detail(result)}")

    def _require_available(self) -> None:
        if not self.available():
            raise DeviceError(TIME_UNAVAILABLE)


class PowerService:
    """Reboot and power off the device through systemd."""

    def __init__(self, runner: Optional[CommandRunner] = None):
        self.runner = runner or CommandRunner()

    def available(self) -> bool:
        return self.runner.which("systemctl") is not None

    def reboot(self) -> None:
        self._run_power("reboot", "Could not reboot")

    def poweroff(self) -> None:
        self._run_power("poweroff", "Could not power off")

    def _run_power(self, action: str, message: str) -> None:
        if not self.available():
            raise DeviceError(POWER_UNAVAILABLE)
        result = self.runner.run(["systemctl", action])
        if not result.ok:
            raise DeviceError(f"{message}: {_failure_detail(result)}")


class SystemInfoService:
    """Collect a read-only summary of app, OS and hardware information."""

    def __init__(
        self,
        runner: Optional[CommandRunner] = None,
        project_root: Optional[str] = None,
        device_settings_path: Optional[str] = None,
        model_path: str = "/proc/device-tree/model",
        os_release_path: str = "/etc/os-release",
        uptime_path: str = "/proc/uptime",
    ):
        self.runner = runner or CommandRunner()
        self.project_root = project_root or PROJECT_ROOT
        self.device_settings_path = device_settings_path or DEFAULT_DEVICE_SETTINGS_PATH
        self.model_path = model_path
        self.os_release_path = os_release_path
        self.uptime_path = uptime_path

    def collect(self) -> List[Tuple[str, str]]:
        settings = DeviceSettings(self.device_settings_path)
        return [
            ("App version", APP_VERSION),
            ("Device", self._read_device_model()),
            ("OS", self._read_os_name()),
            ("IP address", self._read_ip_address()),
            ("Disk free", self._read_disk_free()),
            ("Uptime", self._read_uptime()),
            ("Screen orientation", f"{settings.get('display_rotation')}°"),
            ("Screen brightness", f"{settings.get('brightness_percent')}%"),
        ]

    @staticmethod
    def _read_text(path: str) -> Optional[str]:
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as value_file:
                return value_file.read()
        except OSError:
            return None

    def _read_device_model(self) -> str:
        content = self._read_text(self.model_path)
        if not content:
            return "Unknown"
        model = content.replace("\x00", "").strip()
        return model or "Unknown"

    def _read_os_name(self) -> str:
        content = self._read_text(self.os_release_path)
        if not content:
            return "Unknown"
        for line in content.splitlines():
            stripped = line.strip()
            if stripped.startswith("PRETTY_NAME="):
                name = stripped.split("=", 1)[1].strip().strip("\"'")
                return name or "Unknown"
        return "Unknown"

    def _read_ip_address(self) -> str:
        result = self.runner.run(["hostname", "-I"])
        if not result.ok:
            return "Not available"
        address = result.stdout.strip()
        return address or "Not available"

    def _read_disk_free(self) -> str:
        try:
            usage = shutil.disk_usage(self.project_root)
        except OSError:
            return "Not available"
        return f"{_format_bytes(usage.free)} free of {_format_bytes(usage.total)}"

    def _read_uptime(self) -> str:
        content = self._read_text(self.uptime_path)
        if not content:
            return "Unknown"
        parts = content.split()
        if not parts:
            return "Unknown"
        try:
            seconds = float(parts[0])
        except ValueError:
            return "Unknown"
        if seconds < 0:
            return "Unknown"
        return _format_uptime(seconds)


def _format_bytes(size: float) -> str:
    units = ("B", "KB", "MB", "GB", "TB")
    value = float(size)
    unit = units[0]
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            break
        value /= 1024.0
    if unit == "B":
        return f"{value:.0f} B"
    return f"{value:.1f} {unit}"


def _format_uptime(seconds: float) -> str:
    total_minutes = int(seconds // 60)
    days, remainder = divmod(total_minutes, 24 * 60)
    hours, minutes = divmod(remainder, 60)
    if days:
        return f"{days}d {hours}h {minutes}m"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"
