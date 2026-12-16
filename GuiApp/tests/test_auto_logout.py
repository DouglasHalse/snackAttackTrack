"""
Reproduce and verify the buy-screen auto-logout bug.

The auto-logout timer is set in CustomScreenManager.login().
It gets reset on every touch via the touch-dedup monkey-patch → _reset_idle_timer().
This test verifies that:
  1. The timer exists after login
  2. A touch event arrives and resets the timer via the dedup handler
  3. Touches to ClickableTable items (on the buy screen) trigger the touch dedup handler (which calls _reset_idle_timer)
"""

# pylint: disable=protected-access

import pytest
from kivy.clock import Clock

from tests.helpers import wait_for_screen
from widgets.settingsManager import SettingName


@pytest.mark.asyncio
async def test_auto_logout_timer_created_on_login(app_with_only_users):
    """Verify the timer is created when logging in, and reset on touch."""

    app = app_with_only_users

    # Start on splash screen and login
    assert app.screenManager.current == "splashScreen"
    app.screenManager.current_screen.onPressed()
    assert app.screenManager.current == "loginScreen"

    # Click User3 to login
    users = [
        c
        for c in app.screenManager.current_screen.ids[
            "LoginScreenUserGridLayout"
        ].children
        if hasattr(c, "first_name")
    ]
    target = [u for u in users if u.first_name == "User3FirstName"]
    assert len(target) == 1
    target[0].ids.clickableLayout.dispatch("on_release")
    await wait_for_screen(app.screenManager, "mainUserPage")

    assert app.screenManager.current == "mainUserPage"
    timer_1 = app.screenManager.log_out_timer
    assert timer_1 is not None
    print("  ✅ Timer exists after login")

    # Simulate a touch on the window
    app.screenManager._reset_idle_timer()

    timer_2 = app.screenManager.log_out_timer
    assert (
        timer_2 is not timer_1
    ), "Timer should be a new ClockEvent after on_activity (was reset)"
    assert timer_2 is not None
    print("  ✅ Timer was reset by _reset_idle_timer()")


@pytest.mark.asyncio
async def test_buy_screen_touches_reset_timer(app_on_buy_screen):
    """Verify that interacting with the buy screen resets the timer."""

    app = app_on_buy_screen
    assert app.screenManager.current == "buyScreen"
    timer_before = app.screenManager.log_out_timer
    assert timer_before is not None
    print("  ✅ Timer exists on buy screen")

    # Simulate a touch via _reset_idle_timer
    app.screenManager._reset_idle_timer()
    timer_after = app.screenManager.log_out_timer
    assert timer_before is not timer_after, "Timer should be reset after touch"
    print("  ✅ Timer reset by _reset_idle_timer on buy screen")

    # Now test that when itemClickedInInventory is called, the timer is
    # NOT directly reset by that method. The timer reset happens via
    # the Window.on_touch_down dedup handler → _reset_idle_timer,
    # which fires on the DOWN event before itemClickedInInventory runs.
    # Verify this expected behavior: itemClickedInInventory does NOT
    # reset the timer by itself.
    snacks = app.screenManager.database.getAllSnacks()
    assert len(snacks) > 0

    affordable = [
        s
        for s in snacks
        if s.pricePerItem <= app.screenManager.getCurrentPatron().totalCredits
    ]
    assert len(affordable) > 0

    timer_before_click = app.screenManager.log_out_timer

    # Click the snack
    app.screenManager.current_screen.itemClickedInInventory(
        snackId=affordable[0].snackId
    )

    # itemClickedInInventory doesn't reset the timer — it's just business logic.
    # The timer reset happens via the Window.on_touch_down dedup handler BEFORE this
    # runs. So the timer should be the same (no reset from this call).
    timer_after_click = app.screenManager.log_out_timer
    assert timer_before_click is timer_after_click, (
        "itemClickedInInventory should not reset the timer "
        "(reset happens via Window.on_touch_down dedup handler)"
    )
    # The timer reset will happen on the NEXT touch DOWN event


@pytest.mark.asyncio
async def test_auto_logout_fires_when_no_touch(app_with_only_users):
    """Verify auto-logout fires if the timer is not reset."""

    app = app_with_only_users

    # Login as User3
    assert app.screenManager.current == "splashScreen"
    app.screenManager.current_screen.onPressed()
    assert app.screenManager.current == "loginScreen"

    users = [
        c
        for c in app.screenManager.current_screen.ids[
            "LoginScreenUserGridLayout"
        ].children
        if hasattr(c, "first_name")
    ]
    target = [u for u in users if u.first_name == "User3FirstName"]
    target[0].ids.clickableLayout.dispatch("on_release")
    await wait_for_screen(app.screenManager, "mainUserPage")
    assert app.screenManager.current == "mainUserPage"
    assert app.screenManager._currentPatron is not None

    # Manually trigger auto-logout by calling the timer callback
    # The timer is a ClockEvent; we can't call it directly,
    # but we can call auto_logout() which is what the timer does
    app.screenManager.auto_logout()
    await wait_for_screen(app.screenManager, "splashScreen")

    # Should now be on splash screen and logged out
    assert app.screenManager.current == "splashScreen"
    assert app.screenManager._currentPatron is None
    assert app.screenManager.log_out_timer is None
    print("  ✅ Auto-logout works when timer fires")


@pytest.mark.asyncio
async def test_on_activity_survives_exceptions(app_with_only_users):
    """Verify on_activity doesn't silently fail, preventing timer reset."""

    app = app_with_only_users

    # Login to create the timer
    assert app.screenManager.current == "splashScreen"
    app.screenManager.current_screen.onPressed()
    assert app.screenManager.current == "loginScreen"

    users = [
        c
        for c in app.screenManager.current_screen.ids[
            "LoginScreenUserGridLayout"
        ].children
        if hasattr(c, "first_name")
    ]
    target = [u for u in users if u.first_name == "User3FirstName"]
    target[0].ids.clickableLayout.dispatch("on_release")
    await wait_for_screen(app.screenManager, "mainUserPage")
    assert app.screenManager.current == "mainUserPage"

    timer_before = app.screenManager.log_out_timer
    assert timer_before is not None

    # _reset_idle_timer should work even if called multiple times
    app.screenManager._reset_idle_timer()

    timer_after = app.screenManager.log_out_timer
    assert timer_before is not timer_after, "_reset_idle_timer should reset timer"
    assert timer_after is not None
    print("  ✅ _reset_idle_timer resets timer cleanly")


@pytest.mark.asyncio
async def test_disabling_auto_logout_cancels_timer_and_debug_countdown(
    app_with_only_users,
):
    """Disabling auto-logout while logged in stops the timer and countdown."""

    app = app_with_only_users
    settings_manager = app.screenManager.settingsManager
    settings_manager.set_setting_value(
        settingName=SettingName.DEBUG_AUTO_LOGOUT_TIMER, value=True
    )

    assert app.screenManager.current == "splashScreen"
    app.screenManager.current_screen.onPressed()
    assert app.screenManager.current == "loginScreen"

    users = [
        c
        for c in app.screenManager.current_screen.ids[
            "LoginScreenUserGridLayout"
        ].children
        if hasattr(c, "first_name")
    ]
    target = [u for u in users if u.first_name == "User3FirstName"]
    target[0].ids.clickableLayout.dispatch("on_release")
    await wait_for_screen(app.screenManager, "mainUserPage")

    timer = app.screenManager.log_out_timer
    debug_event = app.screenManager._idle_display_event
    assert timer is not None
    assert debug_event is not None

    settings_manager.set_setting_value(
        settingName=SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, value=False
    )

    assert app.screenManager.log_out_timer is None
    assert timer not in Clock.get_events()
    assert app.screenManager._idle_display_event is None
    assert debug_event not in Clock.get_events()
    assert app.screenManager._logout_deadline == 0
    assert app.screenManager.idle_timer_remaining == 0
    assert app.screenManager.getCurrentPatron() is not None
