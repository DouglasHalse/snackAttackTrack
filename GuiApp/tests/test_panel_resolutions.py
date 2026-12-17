"""Layout checks at non-800x480 panel resolutions."""

# pylint: disable=redefined-outer-name,protected-access,import-outside-toplevel

import pytest
from kivy.core.window import Window

from tests.helpers import wait_for, wait_for_screen, wait_until_stable


def _assert_inside_window(widget, tolerance=2.0):
    left, bottom = widget.to_window(widget.x, widget.y)
    right = left + widget.width
    top = bottom + widget.height
    assert left >= -tolerance, f"{widget} left {left}"
    assert bottom >= -tolerance, f"{widget} bottom {bottom}"
    assert right <= Window.width + tolerance, f"{widget} right {right} > {Window.width}"
    assert top <= Window.height + tolerance, f"{widget} top {top} > {Window.height}"


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(1024, 600), (480, 320), (1280, 720)])
async def test_main_admin_and_settings_fit_panel_resolutions(app, size):
    original = Window.size
    Window.size = size
    await wait_for(lambda: Window.size == size)
    await wait_until_stable(lambda: Window.size[0], frames=2)
    try:
        if app.screenManager.current != "splashScreen":
            app.screenManager.current = "splashScreen"
            await wait_until_stable(lambda: app.screenManager.current, frames=2)
        app.screenManager.RFIDReader.triggerFakeRead(card_id="555555555")
        await wait_for_screen(app.screenManager, "mainUserPage")
        header = app.screenManager.current_screen.ids.header
        _assert_inside_window(header.ids.logoutButton)
        _assert_inside_window(header.settings_button)
        header.settings_button.dispatch("on_release")
        await wait_for_screen(app.screenManager, "adminScreen")
        admin_screen = app.screenManager.current_screen
        for option in ("systemSettingsOption", "editSnacksOption", "editUsersOption"):
            _assert_inside_window(admin_screen.ids[option])
        admin_screen.ids.systemSettingsOption.dispatch("on_release")
        await wait_for_screen(app.screenManager, "editSystemSettingsScreen")
    finally:
        Window.size = original
        await wait_for(lambda: Window.size == original)
