"""Panel profile and native display resolution helpers.

Panel profiles describe the physical display/touch hardware shipped with an
image (resolution, touch provider/device, backlight backend).  Per-device user
choices stay in device_settings.json and override the profile defaults.
"""

import json
import math
import os
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from logger import get_logger

logger = get_logger(__name__)

_GUI_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(_GUI_DIR)
DEFAULT_PANEL_PROFILE_PATH = os.path.join(PROJECT_ROOT, "panel_profile.json")
DEFAULT_DISPLAY_WIDTH = 800
DEFAULT_DISPLAY_HEIGHT = 480

VALID_ROTATIONS = (0, 90, 180, 270)
VALID_TOUCH_PROVIDERS = ("mtdev", "hidinput", "none")
VALID_TOUCH_TYPES = ("capacitive", "resistive")
VALID_BACKLIGHT_BACKENDS = ("auto", "sysfs", "pwm", "ddc", "software", "none")
_CALIBRATION_KEYS = ("rotation", "a", "b", "c", "d", "e", "f")


def normalize_touch_calibration(value: Any) -> Optional[Dict[str, Any]]:
    """Validate the affine touch calibration matrix stored in settings."""
    if not isinstance(value, dict):
        return None
    if any(key not in value for key in _CALIBRATION_KEYS):
        return None
    rotation = value.get("rotation")
    if isinstance(rotation, bool) or rotation not in VALID_ROTATIONS:
        return None
    result: Dict[str, Any] = {"rotation": rotation}
    for key in ("a", "b", "c", "d", "e", "f"):
        raw = value.get(key)
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            return None
        number = float(raw)
        if not math.isfinite(number) or abs(number) > 5.0:
            return None
        result[key] = number
    return result


@dataclass
class PanelProfile:  # pylint: disable=too-many-instance-attributes
    """Hardware capabilities and defaults for the installed LCD panel."""

    version: int = 1
    name: str = "default"
    width: Optional[int] = None
    height: Optional[int] = None
    display_rotation: int = 180
    touch_rotation: int = 0
    touch_invert_x: bool = False
    touch_invert_y: bool = False
    touch_provider: str = "mtdev"
    touch_device: Optional[str] = None
    touch_type: str = "capacitive"
    has_touch: bool = True
    touch_calibration: Optional[Dict[str, Any]] = None
    backlight_backend: str = "auto"
    backlight_device: Optional[str] = None
    pwm_path: Optional[str] = None
    ddc_display: Optional[int] = None

    def as_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "name": self.name,
            "width": self.width,
            "height": self.height,
            "display_rotation": self.display_rotation,
            "touch_rotation": self.touch_rotation,
            "touch_invert_x": self.touch_invert_x,
            "touch_invert_y": self.touch_invert_y,
            "touch_provider": self.touch_provider,
            "touch_device": self.touch_device,
            "touch_type": self.touch_type,
            "has_touch": self.has_touch,
            "touch_calibration": self.touch_calibration,
            "backlight_backend": self.backlight_backend,
            "backlight_device": self.backlight_device,
            "pwm_path": self.pwm_path,
            "ddc_display": self.ddc_display,
        }


def _positive_int(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    return value


def _optional_positive_int(value: Any) -> Tuple[bool, Optional[int]]:
    if value is None:
        return True, None
    parsed = _positive_int(value)
    return parsed is not None, parsed


def _optional_string(value: Any) -> Tuple[bool, Optional[str]]:
    if value is None:
        return True, None
    if not isinstance(value, str):
        return False, None
    cleaned = value.strip()
    return True, cleaned or None


def _parse_profile(  # pylint: disable=too-many-branches,too-many-statements
    raw: Dict[str, Any]
) -> PanelProfile:
    profile = PanelProfile()
    if isinstance(raw.get("version"), int) and not isinstance(raw.get("version"), bool):
        profile.version = raw["version"]
    if isinstance(raw.get("name"), str) and raw["name"].strip():
        profile.name = raw["name"].strip()
    for key in ("width", "height"):
        if key in raw:
            parsed = _positive_int(raw[key])
            if parsed is not None:
                setattr(profile, key, parsed)
            else:
                logger.warning("Ignoring invalid panel_profile %s=%r", key, raw[key])
    for key in ("display_rotation", "touch_rotation"):
        if key in raw:
            value = raw[key]
            if (
                isinstance(value, int)
                and not isinstance(value, bool)
                and value in VALID_ROTATIONS
            ):
                setattr(profile, key, value)
            else:
                logger.warning("Ignoring invalid panel_profile %s=%r", key, value)
    for key in ("touch_invert_x", "touch_invert_y", "has_touch"):
        if key in raw:
            value = raw[key]
            if isinstance(value, bool):
                setattr(profile, key, value)
            else:
                logger.warning("Ignoring invalid panel_profile %s=%r", key, value)
    if "touch_provider" in raw:
        value = raw["touch_provider"]
        if isinstance(value, str) and value.lower() in VALID_TOUCH_PROVIDERS:
            profile.touch_provider = value.lower()
        else:
            logger.warning("Ignoring invalid panel_profile touch_provider=%r", value)
    for key in ("touch_device", "backlight_device", "pwm_path"):
        if key in raw:
            valid, value = _optional_string(raw[key])
            if valid:
                setattr(profile, key, value)
            else:
                logger.warning("Ignoring invalid panel_profile %s=%r", key, raw[key])
    if "touch_type" in raw:
        value = raw["touch_type"]
        if isinstance(value, str) and value.lower() in VALID_TOUCH_TYPES:
            profile.touch_type = value.lower()
        else:
            logger.warning("Ignoring invalid panel_profile touch_type=%r", value)
    if "backlight_backend" in raw:
        value = raw["backlight_backend"]
        if isinstance(value, str) and value.lower() in VALID_BACKLIGHT_BACKENDS:
            profile.backlight_backend = value.lower()
        else:
            logger.warning("Ignoring invalid panel_profile backlight_backend=%r", value)
    if "ddc_display" in raw:
        valid, value = _optional_positive_int(raw["ddc_display"])
        if valid:
            profile.ddc_display = value
        else:
            logger.warning(
                "Ignoring invalid panel_profile ddc_display=%r", raw["ddc_display"]
            )
    if "touch_calibration" in raw and raw["touch_calibration"] is not None:
        calibration = normalize_touch_calibration(raw["touch_calibration"])
        if calibration is not None:
            profile.touch_calibration = calibration
        else:
            logger.warning("Ignoring invalid panel_profile touch_calibration")
    if not profile.has_touch:
        profile.touch_provider = "none"
        profile.touch_device = None
    return profile


def load_panel_profile(
    path: Optional[str] = None, env: Optional[Dict[str, str]] = None
) -> PanelProfile:
    """Load the optional panel_profile.json, falling back to built-in defaults."""
    environment = os.environ if env is None else env
    profile_path = (
        path
        or environment.get("SNACKATTACK_PANEL_PROFILE")
        or DEFAULT_PANEL_PROFILE_PATH
    )
    if not profile_path:
        return PanelProfile()
    try:
        with open(profile_path, "r", encoding="utf-8") as profile_file:
            raw = json.load(profile_file)
    except FileNotFoundError:
        return PanelProfile()
    except (OSError, ValueError) as error:
        logger.warning("Could not read panel profile %s: %s", profile_path, error)
        return PanelProfile()
    if not isinstance(raw, dict):
        logger.warning("Invalid panel profile %s: not an object", profile_path)
        return PanelProfile()
    return _parse_profile(raw)


def _read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as value_file:
            return value_file.read().strip()
    except OSError:
        return ""


def _parse_size(text: str) -> Optional[Tuple[int, int]]:
    if "x" in text:
        parts = text.split("x", 1)
    elif "," in text:
        parts = text.split(",", 1)
    else:
        return None
    try:
        width = int(parts[0].strip())
        height = int(parts[1].strip())
    except (TypeError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return None
    return width, height


def _detect_drm_size(drm_root: str) -> Optional[Tuple[int, int]]:
    try:
        names = sorted(os.listdir(drm_root))
    except OSError:
        return None
    for name in names:
        if "-" not in name:
            continue
        directory = os.path.join(drm_root, name)
        if not os.path.isdir(directory):
            continue
        status = _read_text(os.path.join(directory, "status")).lower()
        if status and status != "connected":
            continue
        modes = _read_text(os.path.join(directory, "modes")).splitlines()
        for mode in modes:
            size = _parse_size(mode)
            if size is not None:
                return size
    return None


def _detect_framebuffer_size(fb_root: str) -> Optional[Tuple[int, int]]:
    size = _parse_size(_read_text(os.path.join(fb_root, "fb0", "virtual_size")))
    return size


def resolve_display_size(
    profile: Optional[PanelProfile] = None,
    drm_root: str = "/sys/class/drm",
    fb_root: str = "/sys/class/graphics",
    env: Optional[Dict[str, str]] = None,
) -> Tuple[int, int]:
    """Return the panel's native size: profile, then DRM/EDID, then framebuffer."""
    environment = os.environ if env is None else env
    if profile is not None and profile.width and profile.height:
        return profile.width, profile.height
    env_size = _parse_size(environment.get("SNACKATTACK_DISPLAY_SIZE", ""))
    if env_size is not None:
        return env_size
    detected = _detect_drm_size(drm_root)
    if detected is not None:
        return detected
    detected = _detect_framebuffer_size(fb_root)
    if detected is not None:
        return detected
    return DEFAULT_DISPLAY_WIDTH, DEFAULT_DISPLAY_HEIGHT
