"""Regression tests for settings rows leaking outside the scroll viewport."""

# pylint: disable=duplicate-code,protected-access,redefined-outer-name
import pytest
from kivy.core.window import Window
from kivy.graphics import (
    Color,
    RoundedRectangle,
    SmoothEllipse,
    SmoothQuad,
    SmoothRectangle,
    SmoothRoundedRectangle,
    SmoothTriangle,
)
from PIL import Image, ImageChops

from tests.helpers import wait_for, wait_for_screen, wait_frames, wait_until_stable
from widgets.uiElements.buttons import RedButton
from widgets.uiElements.layouts import ClickableRoundedTwoColorGridLayout
from widgets.uiElements.shadowTexture import ShadowTexture

PANEL_SIZE = (800, 480)
SMOOTH_SHAPES = (
    SmoothRoundedRectangle,
    SmoothRectangle,
    SmoothEllipse,
    SmoothQuad,
    SmoothTriangle,
)


async def _open_system_settings(app):
    app.screenManager.RFIDReader.triggerFakeRead(card_id="555555555")
    await wait_for_screen(app.screenManager, "mainUserPage")
    app.screenManager.current_screen.ids.header.settings_button.dispatch("on_release")
    await wait_for_screen(app.screenManager, "adminScreen")
    app.screenManager.current_screen.ids.systemSettingsOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "editSystemSettingsScreen")
    screen = app.screenManager.current_screen
    await wait_for(
        lambda: any(
            isinstance(widget, RedButton) and widget.text == "Up to date"
            for widget in screen.walk()
        ),
        message="settings screen did not finish the update check",
    )
    return screen


async def _open_login_screen(app):
    for index in range(6):
        app.screenManager.database.addPatron(
            first_name=f"Extra{index}",
            last_name=f"User{index}",
            employee_id=f"9000000{index:02d}",
        )
    app.screenManager.current_screen.onPressed()
    await wait_for_screen(app.screenManager, "loginScreen")
    await wait_frames(4)
    return app.screenManager.current_screen


async def _use_panel_size():
    original = Window.size
    Window.size = PANEL_SIZE
    await wait_for(lambda: Window.size == PANEL_SIZE, message="window did not resize")
    await wait_until_stable(lambda: Window.size[0], frames=2)
    return original


async def _restore_window_size(original):
    Window.size = original
    await wait_for(lambda: Window.size == original, message="window size not restored")


def _capture(path):
    saved = Window.screenshot(str(path))
    assert saved, "window screenshot failed"
    image = Image.open(saved)
    image.load()
    return image.convert("RGB")


def _viewport_image_box(scroll_view, image_size):
    parent = scroll_view.parent
    left, bottom = parent.to_window(scroll_view.x, scroll_view.y)
    scale_x = image_size[0] / Window.width
    scale_y = image_size[1] / Window.height
    return (
        round(left * scale_x),
        round((Window.height - bottom - scroll_view.height) * scale_y),
        round((left + scroll_view.width) * scale_x),
        round((Window.height - bottom) * scale_y),
    )


def _max_channel_difference(first, second):
    difference = ImageChops.difference(first, second)
    red, green, blue = difference.split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def _visible_red_button(scroll_view):
    parent = scroll_view.parent
    view_left, view_bottom = parent.to_window(scroll_view.x, scroll_view.y)
    view_right = view_left + scroll_view.width
    view_top = view_bottom + scroll_view.height
    visible = []
    for widget in scroll_view.walk():
        if not isinstance(widget, RedButton) or widget.disabled:
            continue
        left, bottom = widget.to_window(widget.x, widget.y)
        if (
            left >= view_left
            and bottom >= view_bottom
            and left + widget.width <= view_right
            and bottom + widget.height <= view_top
        ):
            visible.append((bottom, widget))
    assert visible, "no enabled RedButton fully inside the scroll viewport"
    visible.sort(key=lambda item: item[0])
    return visible[0][1]


def _translucent_smooth_shapes(widget):
    """Smooth* instructions drawn with an alpha below 1 (stencil-leaking fringe)."""
    offenders = []
    for canvas in (widget.canvas.before, widget.canvas, widget.canvas.after):
        alpha = 1.0
        for instruction in canvas.children:
            if isinstance(instruction, Color):
                alpha = instruction.rgba[3]
            elif alpha < 1 and isinstance(instruction, SMOOTH_SHAPES):
                offenders.append(instruction)
    return offenders


@pytest.mark.asyncio
async def test_scrolled_settings_draw_no_pixels_outside_scroll_viewport(app, tmp_path):
    original_size = await _use_panel_size()
    try:
        screen = await _open_system_settings(app)
        scroll_view = screen.ids.settingsScrollView
        scroll_view.scroll_y = 1.0
        await wait_frames(6)
        unscrolled = _capture(tmp_path / "settings_unscrolled.png")
        viewport = _viewport_image_box(scroll_view, unscrolled.size)
        scroll_view.scroll_y = 0.82
        await wait_frames(6)
        scrolled = _capture(tmp_path / "settings_scrolled.png")
    finally:
        await _restore_window_size(original_size)

    assert unscrolled.size == PANEL_SIZE
    assert scrolled.size == PANEL_SIZE
    leaked = _max_channel_difference(unscrolled, scrolled)
    leaked.paste(0, viewport)
    assert (
        leaked.getbbox() is None
    ), f"settings content leaked outside the scroll viewport at {leaked.getbbox()}"


def _window_to_image_point(x, y, image_size):
    scale_x = image_size[0] / Window.width
    scale_y = image_size[1] / Window.height
    return round(x * scale_x), round((Window.height - y) * scale_y)


def _assert_button_canvas_style(button):
    assert any(isinstance(i, ShadowTexture) for i in button.canvas.before.children)
    shapes = [i for i in button.canvas.children if isinstance(i, RoundedRectangle)]
    assert len(shapes) == 2
    assert any(isinstance(shape, SmoothRoundedRectangle) for shape in shapes)
    colors = [i for i in button.canvas.children if isinstance(i, Color)]
    assert any(color.rgba[3] == pytest.approx(0.65) for color in colors)
    assert any(color.rgba[3] == pytest.approx(1.0) for color in colors)


def _assert_button_shadow_darker_than_row(app, button, screenshot):
    background = app.colors["secondary_background"]
    left, bottom = button.to_window(button.x, button.y)
    point = _window_to_image_point(left + button.width / 2, bottom - 4, screenshot.size)
    background_rgb = tuple(round(255 * channel) for channel in background[:3])
    pixel = screenshot.getpixel(point)
    assert (
        sum(pixel) < sum(background_rgb) - 10
    ), f"button shadow pixel {pixel} is not darker than {background_rgb}"


def _assert_pressed_rim_uses_translucent_base(app, button, screenshot):
    button_color = app.colors[button.button_color_name]
    background = app.colors["secondary_background"]
    left, top = button.to_window(button.x, button.y + button.height)
    point = _window_to_image_point(left + button.width / 2, top - 2, screenshot.size)
    expected = tuple(
        round(255 * (0.65 * 0.65 * color + 0.35 * back))
        for color, back in zip(button_color[:3], background[:3])
    )
    pixel = screenshot.getpixel(point)
    assert pixel == pytest.approx(
        expected, abs=4
    ), f"pressed rim pixel {pixel} does not match the base layer blend {expected}"


@pytest.mark.asyncio
async def test_visible_settings_button_keeps_shadow_and_two_layer_style(app, tmp_path):
    original_size = await _use_panel_size()
    try:
        screen = await _open_system_settings(app)
        scroll_view = screen.ids.settingsScrollView
        scroll_view.scroll_y = 1.0
        await wait_frames(6)
        button = _visible_red_button(scroll_view)
        unpressed = _capture(tmp_path / "settings_button.png")
        button.press_offset = 4
        await wait_frames(4)
        pressed = _capture(tmp_path / "settings_button_pressed.png")
        button.press_offset = 0
        await wait_frames(2)

        _assert_button_canvas_style(button)
        _assert_button_shadow_darker_than_row(app, button, unpressed)
        _assert_pressed_rim_uses_translucent_base(app, button, pressed)
    finally:
        await _restore_window_size(original_size)


@pytest.mark.asyncio
async def test_scrolled_content_uses_no_translucent_smooth_shapes(app):
    screen = await _open_system_settings(app)
    for widget in screen.ids.settingsLayout.walk():
        assert not _translucent_smooth_shapes(widget), (
            f"{type(widget).__name__} draws an alpha<1 Smooth instruction "
            "inside the settings ScrollView"
        )


@pytest.mark.asyncio
async def test_scrollable_user_carousel_tiles_use_no_translucent_smooth_shapes(app):
    screen = await _open_login_screen(app)
    scroll_view = screen.ids.scrollView
    tiles = [
        widget
        for widget in scroll_view.walk()
        if isinstance(widget, ClickableRoundedTwoColorGridLayout)
    ]
    assert tiles
    for tile in tiles:
        assert not _translucent_smooth_shapes(tile)
        assert any(isinstance(i, ShadowTexture) for i in tile.canvas.before.children)
        assert any(
            isinstance(i, Color) and i.rgba[3] == pytest.approx(0.65)
            for i in tile.canvas.before.children
        )
