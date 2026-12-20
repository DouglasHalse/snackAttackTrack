"""Regression tests for login screen carousel content leaking during transitions."""

# pylint: disable=protected-access,redefined-outer-name,duplicate-code
import pytest
from kivy.core.window import Window
from kivy.uix.screenmanager import SlideTransition
from PIL import Image

from tests.helpers import wait_for, wait_for_screen, wait_frames, wait_until_stable
from widgets.canvasSlideTransition import CanvasSlideTransition

PANEL_SIZE = (800, 480)
BACKGROUND = (165, 231, 234)
SCAN_MARGIN = 40


async def _use_panel_size():
    original = Window.size
    Window.size = PANEL_SIZE
    await wait_for(lambda: Window.size == PANEL_SIZE, message="window did not resize")
    await wait_until_stable(lambda: Window.size[0], frames=2)
    return original


async def _restore_window_size(original):
    Window.size = original
    await wait_for(lambda: Window.size == original, message="window size not restored")


def _close(pixel, reference, tolerance):
    return all(abs(pixel[i] - reference[i]) <= tolerance for i in range(3))


def _leaked_bbox(image, baseline, login_x, splash_x):
    """Bounding box of non-splash pixels left of the login screen in flat areas."""
    baseline_px = baseline.load()
    pixels = image.load()
    scan_right = int(login_x - SCAN_MARGIN)
    xs = []
    ys = []
    for y in range(image.size[1]):
        for x in range(max(0, scan_right)):
            if _close(pixels[x, y], BACKGROUND, 25):
                continue
            base_x = round(x - splash_x)
            if not 0 <= base_x < baseline.size[0]:
                continue
            flat = all(
                _close(
                    baseline_px[min(baseline.size[0] - 1, max(0, base_x + dx)), by],
                    BACKGROUND,
                    8,
                )
                for dx in (-2, 0, 2)
                for by in (max(0, y - 2), y, min(baseline.size[1] - 1, y + 2))
            )
            if flat:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


async def _instant_switch(screen_manager, screen_name):
    screen_manager.transition = SlideTransition(direction="left", duration=0)
    screen_manager.current = screen_name
    await wait_for_screen(screen_manager, screen_name)


def _leaks_in_shots(shots, baseline):
    leaks = []
    for saved, login_x, splash_x in shots:
        image = Image.open(saved).convert("RGB")
        image.load()
        bbox = _leaked_bbox(image, baseline, login_x, splash_x)
        if bbox is not None:
            leaks.append((saved, login_x, splash_x, bbox))
    return leaks


def _screen_offset_x(transition, screen):
    if isinstance(transition, CanvasSlideTransition):
        return screen.x + transition.offset(screen)[0]
    return screen.x


async def _capture_transition_leaks(screen_manager, baseline, tmp_path, transition):
    login_screen = screen_manager.get_screen("loginScreen")
    splash_screen = screen_manager.get_screen("splashScreen")
    shots = []
    state = {
        "active": False,
        "previous": (
            _screen_offset_x(transition, login_screen),
            _screen_offset_x(transition, splash_screen),
        ),
    }

    def on_draw(*_args):
        if not state["active"]:
            return
        previous_login_x, previous_splash_x = state["previous"]
        saved = Window.screenshot(str(tmp_path / f"frame_{len(shots):02d}.png"))
        shots.append((saved, previous_login_x, previous_splash_x))
        state["previous"] = (
            _screen_offset_x(transition, login_screen),
            _screen_offset_x(transition, splash_screen),
        )

    Window.fbind("on_draw", on_draw)
    try:
        screen_manager.transition = transition
        screen_manager.current = "loginScreen"
        state["active"] = True
        await wait_for_screen(screen_manager, "loginScreen", timeout=10)
    finally:
        state["active"] = False
        Window.unbind(on_draw=on_draw)
        transition.duration = 0

    assert len(shots) > 2, "transition did not render any frames"
    return _leaks_in_shots(shots, baseline)


@pytest.mark.parametrize(
    "transition_factory",
    [
        lambda: SlideTransition(direction="left", duration=0.5),
        lambda: CanvasSlideTransition(direction="left", duration=0.5),
    ],
    ids=["slide-transition", "canvas-slide-transition"],
)
@pytest.mark.asyncio
async def test_login_transition_clips_scrolled_carousel(
    app, tmp_path, transition_factory
):
    original_size = await _use_panel_size()
    try:
        database = app.screenManager.database
        for index in range(12):
            database.addPatron(
                first_name=f"Zed{index:02d}",
                last_name=f"Person{index:02d}",
                employee_id=f"11100{index:02d}",
            )
        screen_manager = app.screenManager
        assert screen_manager.current == "splashScreen"

        await _instant_switch(screen_manager, "loginScreen")
        screen_manager.current_screen.ids["scrollView"].scroll_x = 0.5
        await wait_frames(4)

        await _instant_switch(screen_manager, "splashScreen")
        await wait_frames(2)
        # New patron changes the cached tile signature, so entering the
        # login screen rebuilds the tiles and re-renders their shadows.
        database.addPatron(
            first_name="Zed99", last_name="Person99", employee_id="11199"
        )
        baseline_path = Window.screenshot(str(tmp_path / "baseline.png"))
        baseline = Image.open(baseline_path).convert("RGB")
        baseline.load()

        leaks = await _capture_transition_leaks(
            screen_manager, baseline, tmp_path, transition_factory()
        )
        assert not leaks, f"carousel content leaked over the splash screen: {leaks}"
    finally:
        await _restore_window_size(original_size)
