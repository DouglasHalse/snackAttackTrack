"""Display hardware services: backlight brightness and orientation helpers."""

import os
from typing import Optional

from device.errors import DeviceError


def clamp_brightness_percent(percent) -> int:
    try:
        value = round(float(percent))
    except (TypeError, ValueError):
        return 100
    return int(max(5, min(100, value)))


def mtdev_provider_config(
    rotation: int = 0,
    invert_x: bool = False,
    invert_y: bool = False,
) -> str:
    """Build the Kivy probesysfs input-provider line for the touchscreen."""
    if rotation not in (0, 90, 180, 270):
        rotation = 0
    return (
        "probesysfs,provider=mtdev,"
        f"param=rotation={rotation},"
        f"param=invert_x={1 if invert_x else 0},"
        f"param=invert_y={1 if invert_y else 0}"
    )


class DisplayService:
    """Read and write the sysfs backlight exposed by the DSI panel."""

    def __init__(self, sysfs_root: str = "/sys/class/backlight"):
        self.sysfs_root = sysfs_root

    def backlight_dir(self) -> Optional[str]:
        try:
            names = sorted(os.listdir(self.sysfs_root))
        except OSError:
            return None
        for name in names:
            directory = os.path.join(self.sysfs_root, name)
            brightness = os.path.join(directory, "brightness")
            maximum = os.path.join(directory, "max_brightness")
            if os.path.isfile(brightness) and os.path.isfile(maximum):
                return directory
        return None

    def available(self) -> bool:
        return self.backlight_dir() is not None

    def get_brightness_percent(self) -> Optional[int]:
        directory = self.backlight_dir()
        if not directory:
            return None
        raw = self._read_int(os.path.join(directory, "brightness"))
        maximum = self._read_int(os.path.join(directory, "max_brightness"))
        if raw is None or not maximum:
            return None
        return clamp_brightness_percent(raw * 100 / maximum)

    def set_brightness_percent(self, percent) -> int:
        directory = self.backlight_dir()
        if not directory:
            raise DeviceError("Screen brightness is not available on this device")
        maximum = self._read_int(os.path.join(directory, "max_brightness"))
        if not maximum or maximum <= 0:
            raise DeviceError("Screen brightness is not available on this device")
        clamped = clamp_brightness_percent(percent)
        raw = max(1, round(clamped * maximum / 100))
        try:
            with open(
                os.path.join(directory, "brightness"), "w", encoding="utf-8"
            ) as brightness_file:
                brightness_file.write(str(raw))
        except OSError as error:
            raise DeviceError(f"Could not change screen brightness: {error}") from error
        return clamped

    @staticmethod
    def _read_int(path: str) -> Optional[int]:
        try:
            with open(path, "r", encoding="utf-8") as value_file:
                return int(value_file.read().strip())
        except (OSError, ValueError):
            return None
