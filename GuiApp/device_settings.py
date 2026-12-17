"""Device-local settings for the Raspberry Pi hardware.

These settings belong to the device, not to the store database: they are
stored separately from settings.json so store backups and restores never carry
display orientation or brightness to another machine.
"""

import json
import os
import tempfile
from typing import Any, Dict

from logger import get_logger

logger = get_logger(__name__)

_GUI_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(_GUI_DIR)
DEFAULT_DEVICE_SETTINGS_PATH = os.path.join(PROJECT_ROOT, "device_settings.json")

DEFAULT_DEVICE_SETTINGS: Dict[str, Any] = {
    "version": 1,
    "display_rotation": 180,
    "touch_rotation": 0,
    "touch_invert_x": False,
    "touch_invert_y": False,
    "brightness_percent": 100,
}

VALID_ROTATIONS = (0, 90, 180, 270)
MIN_BRIGHTNESS_PERCENT = 5
MAX_BRIGHTNESS_PERCENT = 100


class DeviceSettings:
    """Load, validate and save hardware settings for this device."""

    def __init__(self, path: str = DEFAULT_DEVICE_SETTINGS_PATH):
        self.path = os.path.abspath(path)
        self._values: Dict[str, Any] = dict(DEFAULT_DEVICE_SETTINGS)
        self.load()

    def load(self) -> None:
        """Reload values from disk, falling back to defaults on errors."""
        self._values = dict(DEFAULT_DEVICE_SETTINGS)
        try:
            with open(self.path, "r", encoding="utf-8") as settings_file:
                raw = json.load(settings_file)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as error:
            logger.warning(
                "Could not read device settings from %s: %s", self.path, error
            )
            return

        if not isinstance(raw, dict):
            logger.warning("Invalid device settings in %s: not an object", self.path)
            return

        merged = dict(DEFAULT_DEVICE_SETTINGS)
        for key in DEFAULT_DEVICE_SETTINGS:
            if key in raw:
                merged[key] = raw[key]
        self._values = self._validate_loaded(merged)

    def get(self, key: str) -> Any:
        if key not in DEFAULT_DEVICE_SETTINGS:
            raise KeyError(key)
        return self._values[key]

    def as_dict(self) -> Dict[str, Any]:
        return dict(self._values)

    def set(self, key: str, value: Any) -> Any:
        """Set one setting, validating it and returning the normalized value."""
        if key not in DEFAULT_DEVICE_SETTINGS:
            raise KeyError(key)
        normalized = self._normalize(key, value)
        if normalized is None:
            raise ValueError(f"Invalid value for {key}: {value!r}")
        self._values[key] = normalized
        return normalized

    def save(self) -> None:
        """Write settings atomically so a power cut cannot truncate the file."""
        directory = os.path.dirname(self.path)
        os.makedirs(directory, exist_ok=True)
        payload = json.dumps(self._values, indent=2, sort_keys=True) + "\n"
        descriptor, temp_path = tempfile.mkstemp(
            dir=directory, prefix=".device_settings.", suffix=".tmp"
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as temp_file:
                temp_file.write(payload)
                temp_file.flush()
                os.fsync(temp_file.fileno())
            os.replace(temp_path, self.path)
        except OSError:
            try:
                os.unlink(temp_path)
            except OSError:
                pass
            raise

    def _validate_loaded(self, raw: Dict[str, Any]) -> Dict[str, Any]:
        result = dict(DEFAULT_DEVICE_SETTINGS)
        result["version"] = DEFAULT_DEVICE_SETTINGS["version"]
        for key, value in raw.items():
            if key not in DEFAULT_DEVICE_SETTINGS or key == "version":
                continue
            normalized = self._normalize(key, value)
            if normalized is None:
                logger.warning(
                    "Invalid device setting %s=%r; using default %r",
                    key,
                    value,
                    DEFAULT_DEVICE_SETTINGS[key],
                )
            else:
                result[key] = normalized
        return result

    @staticmethod
    def _normalize(key: str, value: Any) -> Any:
        if key in ("display_rotation", "touch_rotation"):
            if isinstance(value, bool) or not isinstance(value, int):
                return None
            return value if value in VALID_ROTATIONS else None
        if key in ("touch_invert_x", "touch_invert_y"):
            return value if isinstance(value, bool) else None
        if key == "brightness_percent":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return None
            return int(
                max(
                    MIN_BRIGHTNESS_PERCENT,
                    min(MAX_BRIGHTNESS_PERCENT, round(value)),
                )
            )
        return None
