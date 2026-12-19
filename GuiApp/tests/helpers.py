"""Shared helpers for deterministic GUI tests."""

# pylint: disable=import-outside-toplevel
import asyncio
import time


class FakeTouch:  # pylint: disable=too-many-instance-attributes
    """Minimal stand-in for a Kivy touch event.

    Carries the attributes widget touch handlers read (uid, x, y, pos, ox, oy)
    plus the push/pop transform stack used by RelativeLayout, without going
    through Kivy's input provider machinery.
    """

    _PUSH_ATTRS = ("x", "y", "pos", "px", "py", "ox", "oy", "dx", "dy")
    is_mouse_scrolling = False
    grab_current = None
    device = "fake-touch"
    button = "left"
    profile = ("pos",)

    def __init__(self, x=0.0, y=0.0, uid="fake-touch", *, ox=None, pos=None):
        self.uid = uid
        self.x = x
        self.y = y
        self.pos = (x, y) if pos is None else pos
        self.ox = x if ox is None else ox
        self.oy = y
        self.px = x
        self.py = y
        self.dx = 0.0
        self.dy = 0.0
        self.ud = {}
        self._stack = []

    def move_to(self, x, y):
        """Update the current position, keeping ``pos`` in sync."""
        self.x = x
        self.y = y
        self.pos = (x, y)

    def push(self, attrs=None):
        """Save touch coordinates so a parent-to-local transform can be undone."""
        attrs = self._PUSH_ATTRS if attrs is None else attrs
        self._stack.append((list(attrs), [getattr(self, name) for name in attrs]))

    def pop(self):
        """Restore coordinates saved by ``push()``."""
        attrs, values = self._stack.pop()
        for name, value in zip(attrs, values):
            setattr(self, name, value)

    def apply_transform_2d(self, transform):
        """Apply *transform* to the point, initial and previous coordinates."""
        self.x, self.y = transform(self.x, self.y)
        self.pos = (self.x, self.y)
        self.px, self.py = transform(self.px, self.py)
        self.ox, self.oy = transform(self.ox, self.oy)
        self.dx = self.x - self.px
        self.dy = self.y - self.py


async def wait_for(predicate, timeout=5.0, message=None):
    """Poll ``predicate`` until it is truthy, yielding to the event loop.

    Kivy's Clock ticks from the same asyncio loop, so sleeping between polls
    lets pending callbacks, animations and layout passes run.
    """
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError(message or f"Condition not met within {timeout:.1f}s")
        await asyncio.sleep(0.01)


async def wait_frames(frames=2, timeout=2.0):
    """Wait until the Kivy Clock has advanced by ``frames`` frames."""
    from kivy.clock import Clock

    target = Clock.frames + frames
    await wait_for(
        lambda: Clock.frames >= target,
        timeout=timeout,
        message=f"Kivy clock did not advance {frames} frames within {timeout:.1f}s",
    )


async def wait_until_stable(read, frames=3, timeout=3.0, message=None):
    """Wait until ``read()`` keeps the same value across ``frames`` Kivy frames."""
    from kivy.clock import Clock

    deadline = time.monotonic() + timeout
    last_frame = Clock.frames
    last_value = read()
    stable = 0
    while stable < frames:
        if time.monotonic() >= deadline:
            raise AssertionError(
                message or f"Value did not stabilise within {timeout:.1f}s"
            )
        await asyncio.sleep(0.01)
        if Clock.frames == last_frame:
            continue
        last_frame = Clock.frames
        value = read()
        stable = stable + 1 if value == last_value else 0
        last_value = value


def find_popup(popup_class):
    """Return the open popup of ``popup_class`` attached to the window, if any."""
    from kivy.core.window import Window

    return next(
        (child for child in Window.children if isinstance(child, popup_class)), None
    )


async def assert_error_popup_message(expected_message):
    """Wait for an ``ErrorMessagePopup``, assert its message, then dismiss it."""
    from widgets.popups.errorMessagePopup import ErrorMessagePopup

    await wait_for(
        lambda: find_popup(ErrorMessagePopup) is not None,
        message="error popup did not open",
    )
    popup = find_popup(ErrorMessagePopup)
    assert popup.ids.errorMessagePopupLabel.text == expected_message
    popup.dismiss(animation=False)


async def wait_for_screen(screen_manager, name, timeout=5.0):
    """Wait until the screen manager shows ``name`` with no active transition."""

    def _settled():
        if screen_manager.current != name:
            return False
        transition = getattr(screen_manager, "transition", None)
        return not getattr(transition, "is_active", False)

    await wait_for(
        _settled,
        timeout=timeout,
        message=(
            f"Expected screen {name!r} without an active transition, "
            f"got {screen_manager.current!r}"
        ),
    )
