"""Shared async helpers for deterministic GUI test waits."""

# pylint: disable=import-outside-toplevel
import asyncio
import time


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
