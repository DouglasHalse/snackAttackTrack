"""Display hardware services: backlight brightness and orientation helpers."""

import os
import re
from typing import Callable, Optional

from device.errors import DeviceError
from device.panel import PanelProfile, load_panel_profile
from device.runner import CommandRunner

DEFAULT_SYSFS_ROOT = "/sys/class/backlight"
DEFAULT_PWM_ROOT = "/sys/class/pwm"
BRIGHTNESS_UNAVAILABLE = "Screen brightness is not available on this device"

_SOFTWARE_BRIGHTNESS_CALLBACK: Optional[Callable[[int], None]] = None
_SOFTWARE_BRIGHTNESS_PERCENT = 100


def register_software_brightness_callback(
    callback: Optional[Callable[[int], None]],
) -> None:
    """Register the UI dimming overlay used by the software brightness backend."""
    global _SOFTWARE_BRIGHTNESS_CALLBACK  # pylint: disable=global-statement
    _SOFTWARE_BRIGHTNESS_CALLBACK = callback


def clamp_brightness_percent(percent) -> int:
    try:
        value = round(float(percent))
    except (TypeError, ValueError):
        return 100
    return int(max(5, min(100, value)))


def touch_provider_config(
    provider: str = "mtdev",
    rotation: int = 0,
    invert_x: bool = False,
    invert_y: bool = False,
    device: Optional[str] = None,
) -> str:
    """Build the Kivy input-provider config line for the panel's touchscreen."""
    provider_name = (provider or "mtdev").strip().lower()
    if provider_name == "none":
        return ""
    if provider_name not in ("mtdev", "hidinput"):
        provider_name = "mtdev"
    if rotation not in (0, 90, 180, 270):
        rotation = 0
    options = [
        f"rotation={rotation}",
        f"invert_x={1 if invert_x else 0}",
        f"invert_y={1 if invert_y else 0}",
    ]
    if device:
        return f"{provider_name},{device}," + ",".join(options)
    return f"probesysfs,provider={provider_name}," + ",".join(
        f"param={option}" for option in options
    )


def mtdev_provider_config(
    rotation: int = 0,
    invert_x: bool = False,
    invert_y: bool = False,
) -> str:
    """Compatibility wrapper for the original mtdev probesysfs helper."""
    return touch_provider_config("mtdev", rotation, invert_x, invert_y)


def _read_int(path: str) -> Optional[int]:
    try:
        with open(path, "r", encoding="utf-8") as value_file:
            return int(value_file.read().strip())
    except (OSError, ValueError):
        return None


def _write_value(path: str, value: int) -> None:
    try:
        with open(path, "w", encoding="utf-8") as value_file:
            value_file.write(str(value))
    except OSError as error:
        raise DeviceError(f"Could not change screen brightness: {error}") from error


class BrightnessBackend:
    name = "none"

    def available(self) -> bool:
        raise NotImplementedError

    def get_percent(self) -> Optional[int]:
        raise NotImplementedError

    def set_percent(self, percent: int) -> int:
        raise NotImplementedError


class SysfsBacklightBackend(BrightnessBackend):
    name = "sysfs"

    def __init__(
        self,
        sysfs_root: str = DEFAULT_SYSFS_ROOT,
        device_name: Optional[str] = None,
    ):
        self.sysfs_root = sysfs_root
        self.device_name = device_name

    def backlight_dir(self) -> Optional[str]:
        if self.device_name:
            directory = os.path.join(self.sysfs_root, self.device_name)
            if self._is_backlight_dir(directory):
                return directory
            return None
        try:
            names = sorted(os.listdir(self.sysfs_root))
        except OSError:
            return None
        for name in names:
            directory = os.path.join(self.sysfs_root, name)
            if self._is_backlight_dir(directory):
                return directory
        return None

    @staticmethod
    def _is_backlight_dir(directory: str) -> bool:
        return os.path.isfile(os.path.join(directory, "brightness")) and os.path.isfile(
            os.path.join(directory, "max_brightness")
        )

    def available(self) -> bool:
        return self.backlight_dir() is not None

    def get_percent(self) -> Optional[int]:
        directory = self.backlight_dir()
        if not directory:
            return None
        raw = _read_int(os.path.join(directory, "brightness"))
        maximum = _read_int(os.path.join(directory, "max_brightness"))
        if raw is None or not maximum:
            return None
        return clamp_brightness_percent(raw * 100 / maximum)

    def set_percent(self, percent: int) -> int:
        directory = self.backlight_dir()
        if not directory:
            raise DeviceError(BRIGHTNESS_UNAVAILABLE)
        maximum = _read_int(os.path.join(directory, "max_brightness"))
        if not maximum or maximum <= 0:
            raise DeviceError(BRIGHTNESS_UNAVAILABLE)
        clamped = clamp_brightness_percent(percent)
        raw = max(1, round(clamped * maximum / 100))
        _write_value(os.path.join(directory, "brightness"), raw)
        return clamped


class PwmBacklightBackend(BrightnessBackend):
    name = "pwm"

    def __init__(
        self,
        pwm_root: str = DEFAULT_PWM_ROOT,
        pwm_path: Optional[str] = None,
    ):
        self.pwm_root = pwm_root
        self.pwm_path = pwm_path

    def _channel_dir(self) -> Optional[str]:
        candidates = []
        if self.pwm_path:
            candidates = [self.pwm_path]
        else:
            try:
                chips = sorted(os.listdir(self.pwm_root))
            except OSError:
                chips = []
            for chip in chips:
                if not chip.startswith("pwmchip"):
                    continue
                chip_path = os.path.join(self.pwm_root, chip)
                try:
                    channels = sorted(os.listdir(chip_path))
                except OSError:
                    continue
                candidates.extend(
                    os.path.join(chip_path, channel)
                    for channel in channels
                    if channel.startswith("pwm")
                    and os.path.isdir(os.path.join(chip_path, channel))
                )
        for directory in candidates:
            if os.path.isfile(os.path.join(directory, "period")) and os.path.isfile(
                os.path.join(directory, "duty_cycle")
            ):
                return directory
        return None

    def available(self) -> bool:
        return self._channel_dir() is not None

    def get_percent(self) -> Optional[int]:
        directory = self._channel_dir()
        if not directory:
            return None
        period = _read_int(os.path.join(directory, "period"))
        duty_cycle = _read_int(os.path.join(directory, "duty_cycle"))
        if not period or duty_cycle is None:
            return None
        return clamp_brightness_percent(duty_cycle * 100 / period)

    def set_percent(self, percent: int) -> int:
        directory = self._channel_dir()
        if not directory:
            raise DeviceError(BRIGHTNESS_UNAVAILABLE)
        period = _read_int(os.path.join(directory, "period"))
        if not period or period <= 0:
            raise DeviceError(BRIGHTNESS_UNAVAILABLE)
        clamped = clamp_brightness_percent(percent)
        duty_cycle = max(1, round(clamped * period / 100))
        enable_path = os.path.join(directory, "enable")
        if os.path.isfile(enable_path):
            _write_value(enable_path, 1)
        _write_value(os.path.join(directory, "duty_cycle"), duty_cycle)
        return clamped


class DdcBacklightBackend(BrightnessBackend):
    name = "ddc"

    def __init__(
        self,
        runner: Optional[CommandRunner] = None,
        display_number: Optional[int] = None,
    ):
        self.runner = runner or CommandRunner()
        self.display_number = display_number

    def available(self) -> bool:
        return self.runner.which("ddcutil") is not None

    def _command(self, *args: str):
        command = ["ddcutil"]
        if self.display_number is not None:
            command.extend(["--display", str(self.display_number)])
        command.extend(args)
        return self.runner.run(command)

    def get_percent(self) -> Optional[int]:
        if not self.available():
            return None
        result = self._command("getvcp", "10")
        if not result.ok:
            return None
        match = re.search(r"current value\s*=\s*(\d+)", result.stdout, re.IGNORECASE)
        if match is None:
            return None
        return clamp_brightness_percent(match.group(1))

    def set_percent(self, percent: int) -> int:
        if not self.available():
            raise DeviceError(BRIGHTNESS_UNAVAILABLE)
        clamped = clamp_brightness_percent(percent)
        result = self._command("setvcp", "10", str(clamped))
        if not result.ok:
            detail = result.detail or f"exit status {result.returncode}"
            raise DeviceError(f"Could not change screen brightness: {detail}")
        return clamped


class SoftwareBrightnessBackend(BrightnessBackend):
    name = "software"

    def available(self) -> bool:
        return _SOFTWARE_BRIGHTNESS_CALLBACK is not None

    def get_percent(self) -> Optional[int]:
        return _SOFTWARE_BRIGHTNESS_PERCENT

    def set_percent(self, percent: int) -> int:
        global _SOFTWARE_BRIGHTNESS_PERCENT  # pylint: disable=global-statement
        if not self.available():
            raise DeviceError(BRIGHTNESS_UNAVAILABLE)
        clamped = clamp_brightness_percent(percent)
        _SOFTWARE_BRIGHTNESS_PERCENT = clamped
        _SOFTWARE_BRIGHTNESS_CALLBACK(clamped)
        return clamped


class DisplayService:
    """Facade selecting the panel's brightness backend (sysfs/PWM/DDC/software)."""

    def __init__(
        self,
        sysfs_root: str = DEFAULT_SYSFS_ROOT,
        backend: str = "auto",
        device_name: Optional[str] = None,
        pwm_path: Optional[str] = None,
        pwm_root: str = DEFAULT_PWM_ROOT,
        ddc_display: Optional[int] = None,
        ddc_runner: Optional[CommandRunner] = None,
    ):
        self.sysfs_root = sysfs_root
        self.device_name = device_name
        self._backend = self._select_backend(
            backend,
            pwm_path=pwm_path,
            pwm_root=pwm_root,
            ddc_display=ddc_display,
            ddc_runner=ddc_runner,
        )

    def _select_backend(
        self,
        requested: str,
        pwm_path: Optional[str],
        pwm_root: str,
        ddc_display: Optional[int],
        ddc_runner: Optional[CommandRunner],
    ) -> Optional[BrightnessBackend]:
        requested = (requested or "auto").lower()
        if requested == "none":
            return None
        factories = {
            "sysfs": lambda: SysfsBacklightBackend(self.sysfs_root, self.device_name),
            "pwm": lambda: PwmBacklightBackend(pwm_root, pwm_path),
            "ddc": lambda: DdcBacklightBackend(ddc_runner, ddc_display),
            "software": SoftwareBrightnessBackend,
        }
        if requested in factories:
            candidate = factories[requested]()
            return candidate if candidate.available() else None
        for name in ("sysfs", "pwm", "ddc"):
            candidate = factories[name]()
            if candidate.available():
                return candidate
        return None

    def backend_name(self) -> str:
        return self._backend.name if self._backend is not None else "none"

    def available(self) -> bool:
        return self._backend is not None and self._backend.available()

    def backlight_dir(self) -> Optional[str]:
        if isinstance(self._backend, SysfsBacklightBackend):
            return self._backend.backlight_dir()
        return None

    def get_brightness_percent(self) -> Optional[int]:
        if not self.available():
            return None
        try:
            return self._backend.get_percent()
        except (DeviceError, OSError):
            return None

    def set_brightness_percent(self, percent) -> int:
        if not self.available():
            raise DeviceError(BRIGHTNESS_UNAVAILABLE)
        return self._backend.set_percent(percent)


def create_display_service(
    profile: Optional[PanelProfile] = None,
    sysfs_root: str = DEFAULT_SYSFS_ROOT,
    pwm_root: str = DEFAULT_PWM_ROOT,
    ddc_runner: Optional[CommandRunner] = None,
) -> DisplayService:
    """Build the brightness service configured by a panel profile."""
    panel_profile = profile or load_panel_profile()
    return DisplayService(
        sysfs_root=sysfs_root,
        backend=panel_profile.backlight_backend,
        device_name=panel_profile.backlight_device,
        pwm_path=panel_profile.pwm_path,
        pwm_root=pwm_root,
        ddc_display=panel_profile.ddc_display,
        ddc_runner=ddc_runner,
    )
