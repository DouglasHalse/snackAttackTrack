"""Regression tests for ClickableTable rows leaking outside the scroll viewport."""

# pylint: disable=protected-access,redefined-outer-name,duplicate-code
import pytest
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import StencilPop, StencilUse
from kivy.uix.stencilview import StencilView
from PIL import Image

from app_types import Credits
from tests.helpers import (
    wait_for,
    wait_for_screen,
    wait_frames,
    wait_until_stable,
)
from widgets.uiElements.labels import AutoScrollingLabel

PANEL_SIZE = (800, 480)


async def _use_panel_size():
    original = Window.size
    Window.size = PANEL_SIZE
    await wait_for(lambda: Window.size == PANEL_SIZE, message="window did not resize")
    await wait_until_stable(lambda: Window.size[0], frames=2)
    return original


async def _restore_window_size(original):
    Window.size = original
    await wait_for(lambda: Window.size == original, message="window size not restored")


def _is_teal(pixel):
    red, green, blue = pixel[:3]
    return red < 60 and 90 < green < 170 and 100 < blue < 180


def _window_to_image_box(x, y, width, height):
    return (
        round(x),
        round(Window.height - y - height),
        round(x + width),
        round(Window.height - y),
    )


def _leaked_teal_bbox(image, panel_box, viewport_box):
    """Bounding box of teal row pixels in the panel outside the viewport."""
    scan_left, scan_top, scan_right, _ = panel_box
    view_left, view_top, view_right, view_bottom = viewport_box
    pixels = image.load()
    xs = []
    ys = []
    for y in range(scan_top, image.size[1]):
        for x in range(scan_left, scan_right):
            if view_left <= x < view_right and view_top <= y < view_bottom:
                continue
            if _is_teal(pixels[x, y]):
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


async def _open_edit_snacks_screen(app):
    database = app.screenManager.database
    for index in range(20):
        database.addSnack(
            f"Snack {index:02d}", index + 1, f"Image {index}", Credits("1.10")
        )
    app.screenManager.RFIDReader.triggerFakeRead(card_id="555555555")
    await wait_for_screen(app.screenManager, "mainUserPage")
    app.screenManager.current_screen.ids.header.settings_button.dispatch("on_release")
    await wait_for_screen(app.screenManager, "adminScreen")
    app.screenManager.current_screen.ids.editSnacksOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "editSnacksScreen")
    await wait_frames(6)
    return app.screenManager.current_screen


def _table_geometry(screen):
    table = screen.ids.snacksTable
    recycle_view = table.ids["rw"]
    panel = table.children[0]
    panel_box = _window_to_image_box(panel.x, panel.y, panel.width, panel.height)
    left, bottom = recycle_view.to_window(recycle_view.x, recycle_view.y)
    viewport_box = _window_to_image_box(
        left, bottom, recycle_view.width, recycle_view.height
    )
    return recycle_view, panel_box, viewport_box


async def _scroll_and_assert_no_leaks(screen, tmp_path, start, stop, direction):
    recycle_view, panel_box, viewport_box = _table_geometry(screen)
    recycle_view.scroll_y = start
    await wait_frames(4)
    step_size = -0.04 if stop < start else 0.04
    for step in range(1, 26):
        recycle_view.scroll_y = max(0.0, min(1.0, start + step * step_size))
        await wait_frames(1)
        if step == 1:
            assert recycle_view.scroll_y != start, "scroll did not move the table"
        saved = Window.screenshot(str(tmp_path / f"{direction}_{step:02d}.png"))
        image = Image.open(saved).convert("RGB")
        image.load()
        assert image.size == PANEL_SIZE, f"unexpected screenshot size {image.size}"
        leak = _leaked_teal_bbox(image, panel_box, viewport_box)
        assert leak is None, (
            f"table row leaked outside the viewport scrolling {direction} at step "
            f"{step} (scroll_y={recycle_view.scroll_y:.2f}) at {leak}"
        )


@pytest.mark.asyncio
async def test_scrolled_clickable_table_draws_no_pixels_outside_viewport(app, tmp_path):
    original_size = await _use_panel_size()
    try:
        screen = await _open_edit_snacks_screen(app)
        await _scroll_and_assert_no_leaks(
            screen, tmp_path, start=1.0, stop=0.0, direction="down"
        )
        await _scroll_and_assert_no_leaks(
            screen, tmp_path, start=0.0, stop=1.0, direction="up"
        )
    finally:
        await _restore_window_size(original_size)


@pytest.mark.asyncio
async def test_auto_scrolling_label_ends_stencil_on_use_state(kivy_app):
    label = AutoScrollingLabel(text="A snack name", size=(120, 30))
    try:
        await wait_frames(2)

        stencil_view = next(
            child for child in label.children if isinstance(child, StencilView)
        )
        instructions = list(stencil_view.canvas.after.children)
        pop_indices = [
            index
            for index, instruction in enumerate(instructions)
            if isinstance(instruction, StencilPop)
        ]
        use_indices = [
            index
            for index, instruction in enumerate(instructions)
            if isinstance(instruction, StencilUse)
        ]
        assert pop_indices, "label StencilView no longer pops its stencil"
        assert use_indices, "label StencilView has no StencilUse instruction"
        assert use_indices[-1] > pop_indices[-1]
        assert isinstance(instructions[-1], StencilUse)
    finally:
        Clock.unschedule(label.updateText)
