"""Application-space touch calibration applied to Kivy window touch events."""

from time import monotonic as time_monotonic
from typing import Dict, Optional, Tuple

from logger import get_logger

logger = get_logger(__name__)

_CALIBRATION: Optional[Dict] = None
_INSTALLED = False

# Touch deduplication state — shared via module-level refs so the
# Window.on_touch_down monkey-patch can consume duplicates before
# they reach any widget (fixes mtdev + hidinput overlap on Pi).
_DEDUP_MAX_INTERVAL = (
    0.08  # seconds — provider overlap is typically <10ms; human double-tap is >200ms
)
_DEDUP_MAX_DISTANCE = (
    30  # pixels — jitter radius for same-physical-tap across multiple providers
)
_touch_dedup_state = {"time": 0.0, "pos": (0.0, 0.0)}
# Keyed by touch uid, or id(touch) when the provider gives no uid, mapped to
# (monotonic consumption time, touch reference) so a live entry keeps an
# uid-less touch object alive and its id cannot be reused.
_ignored_touch_uids: Dict[object, Tuple[float, object]] = {}
_IGNORED_TOUCH_TTL = 10.0
_screen_manager_ref = None
_touch_dedup_installed = False
_dedup_hit_count = 0
_DEDUP_LOG_INITIAL = 5  # log each of the first N dedups to confirm it's working
_DEDUP_LOG_INTERVAL = 100  # thereafter, log every Nth dedup as a heartbeat


def _touch_key(touch):
    uid = getattr(touch, "uid", None)
    return uid if uid is not None else id(touch)


def _prune_ignored_touches(now: float) -> None:
    expired = [
        key
        for key, (ignored_at, _touch) in _ignored_touch_uids.items()
        if now - ignored_at > _IGNORED_TOUCH_TTL
    ]
    for key in expired:
        del _ignored_touch_uids[key]


def set_touch_screen_manager(screen_manager) -> None:
    """Register the screen manager whose idle timer genuine touches reset."""
    global _screen_manager_ref  # pylint: disable=global-statement
    _screen_manager_ref = screen_manager


def install_touch_dedup(window=None) -> None:
    """Wrap window touch events to filter duplicate touches from overlapping
    Kivy input providers (e.g. mtdev + hidinput on Raspberry Pi). Consumes
    the duplicate's full touch sequence so widgets never see its moves or
    release either."""
    global _touch_dedup_installed  # pylint: disable=global-statement
    if _touch_dedup_installed:
        return
    if window is None:
        from kivy.core.window import (  # pylint: disable=import-outside-toplevel
            Window,
        )

        window = Window

    original_down = window.on_touch_down
    original_move = window.on_touch_move
    original_up = window.on_touch_up

    def _is_ignored(touch):
        return _touch_key(touch) in _ignored_touch_uids

    def _dedup_on_touch_down(touch):
        now = time_monotonic()
        _prune_ignored_touches(now)
        if _is_ignored(touch):
            return True
        x, y = touch.x, touch.y
        lx, ly = _touch_dedup_state["pos"]
        elapsed = now - _touch_dedup_state["time"]
        dist = ((x - lx) ** 2 + (y - ly) ** 2) ** 0.5
        # Same physical tap detected by overlapping providers (mtdev + hidinput)
        if elapsed < _DEDUP_MAX_INTERVAL and dist < _DEDUP_MAX_DISTANCE:
            global _dedup_hit_count  # pylint: disable=global-statement
            _dedup_hit_count += 1
            if _dedup_hit_count <= _DEDUP_LOG_INITIAL:
                logger.debug(
                    "Touch dedup #%d consumed duplicate (%.2fms, %.0fpx)",
                    _dedup_hit_count,
                    elapsed * 1000,
                    dist,
                )
            elif _dedup_hit_count % _DEDUP_LOG_INTERVAL == 0:
                logger.debug(
                    "Touch dedup active — %d duplicates consumed so far",
                    _dedup_hit_count,
                )
            _ignored_touch_uids[_touch_key(touch)] = (now, touch)
            return True  # Consume duplicate so it never reaches widgets
        _touch_dedup_state["time"] = now
        _touch_dedup_state["pos"] = (x, y)
        # Reset the idle timer on genuine touches.
        if _screen_manager_ref is not None:
            # pylint: disable-next=protected-access
            _screen_manager_ref._reset_idle_timer()
        return original_down(touch)

    def _dedup_on_touch_move(touch):
        if _is_ignored(touch):
            return True
        return original_move(touch)

    def _dedup_on_touch_up(touch):
        now = time_monotonic()
        key = _touch_key(touch)
        if key in _ignored_touch_uids:
            del _ignored_touch_uids[key]
            _prune_ignored_touches(now)
            return True
        _prune_ignored_touches(now)
        return original_up(touch)

    window.on_touch_down = _dedup_on_touch_down
    window.on_touch_move = _dedup_on_touch_move
    window.on_touch_up = _dedup_on_touch_up
    _touch_dedup_installed = True
    logger.info(
        "Touch dedup installed (max interval=%.0fms, max distance=%.0fpx)",
        _DEDUP_MAX_INTERVAL * 1000,
        _DEDUP_MAX_DISTANCE,
    )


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
