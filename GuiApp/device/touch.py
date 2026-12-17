"""Application-space touch calibration applied to Kivy window touch events."""

from typing import Dict, Optional, Tuple

_CALIBRATION: Optional[Dict] = None
_INSTALLED = False


def set_touch_calibration(calibration: Optional[Dict]) -> None:
    """Set the active affine calibration (normalized coordinates)."""
    global _CALIBRATION  # pylint: disable=global-statement
    _CALIBRATION = dict(calibration) if calibration is not None else None


def get_touch_calibration() -> Optional[Dict]:
    return dict(_CALIBRATION) if _CALIBRATION is not None else None


def transform_point(
    x: float,
    y: float,
    width: float,
    height: float,
    rotation: int,
    calibration: Optional[Dict],
) -> Tuple[float, float]:
    """Apply a normalized affine correction in the given display rotation."""
    if calibration is None or calibration.get("rotation") != rotation:
        return x, y
    if width <= 0 or height <= 0:
        return x, y
    norm_x = x / width
    norm_y = y / height
    mapped_x = calibration["a"] * norm_x + calibration["b"] * norm_y + calibration["c"]
    mapped_y = calibration["d"] * norm_x + calibration["e"] * norm_y + calibration["f"]
    mapped_x = max(0.0, min(1.0, mapped_x))
    mapped_y = max(0.0, min(1.0, mapped_y))
    return mapped_x * width, mapped_y * height


def apply_touch_calibration(touch, width: float, height: float, rotation: int) -> None:
    """Transform a Kivy touch object in place when calibration is active."""
    calibration = _CALIBRATION
    if calibration is None or calibration.get("rotation") != rotation:
        return
    new_x, new_y = transform_point(
        touch.x, touch.y, width, height, rotation, calibration
    )
    touch.x = new_x
    touch.y = new_y
    touch.pos = (new_x, new_y)


def install_touch_transform(window=None) -> None:
    """Wrap window touch events so calibration runs before widget dispatch."""
    global _INSTALLED  # pylint: disable=global-statement
    if _INSTALLED:
        return
    if window is None:
        from kivy.core.window import (  # pylint: disable=import-outside-toplevel
            Window,
        )

        window = Window

    for event_name in ("on_touch_down", "on_touch_move", "on_touch_up"):
        original = getattr(window, event_name)

        def _wrapped(touch, _original=original, _window=window):
            rotation = getattr(_window, "rotation", 0) or 0
            apply_touch_calibration(touch, _window.width, _window.height, rotation)
            return _original(touch)

        setattr(window, event_name, _wrapped)
    _INSTALLED = True
