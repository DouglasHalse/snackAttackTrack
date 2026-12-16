from string import ascii_uppercase
import logging
from unittest.mock import patch

import pytest
from kivy.clock import Clock

from app_types import UserData
from tests.helpers import FakeTouch, wait_for, wait_for_screen, wait_frames
from widgets.settingsManager import SettingName
from widgets.uiElements.alphabetStrip import AlphabetStrip


@pytest.mark.asyncio
async def test_login_by_selecting_user(app_with_only_users):

    assert app_with_only_users.screenManager.current == "splashScreen"
    app_with_only_users.screenManager.current_screen.onPressed()
    assert app_with_only_users.screenManager.current == "loginScreen"

    usersOnScreen = [
        c
        for c in app_with_only_users.screenManager.current_screen.ids[
            "LoginScreenUserGridLayout"
        ].children
        if hasattr(c, "first_name")
    ]
    assert len(usersOnScreen) > 0

    for userButton in usersOnScreen:
        if userButton.first_name == "User2FirstName":
            userButton.ids.clickableLayout.dispatch("on_release")
            break

    assert app_with_only_users.screenManager.current == "mainUserPage"
    assert (
        "User2FirstName"
        in app_with_only_users.screenManager.current_screen.ids.header.ids.welcomeTextLabel.text
    )


@pytest.mark.asyncio
async def test_login_from_splash_screen_with_card(app_with_only_users):
    assert app_with_only_users.screenManager.current == "splashScreen"

    app_with_only_users.screenManager.RFIDReader.triggerFakeRead(card_id="555555555")

    assert app_with_only_users.screenManager.current == "mainUserPage"
    assert (
        "User3FirstName"
        in app_with_only_users.screenManager.current_screen.ids.header.ids.welcomeTextLabel.text
    )


@pytest.mark.asyncio
async def test_login_from_login_screen_with_card(app_with_only_users):
    assert app_with_only_users.screenManager.current == "splashScreen"
    app_with_only_users.screenManager.current_screen.onPressed()

    await wait_for_screen(app_with_only_users.screenManager, "loginScreen")
    app_with_only_users.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app_with_only_users.screenManager.current == "mainUserPage"


@pytest.mark.asyncio
async def test_alphabet_scroll_centers_widget(app_with_only_users):
    """Verify tapping a letter scrolls the first matching user to center."""
    app = app_with_only_users
    db = app.screenManager.database

    for i, letter in enumerate(ascii_uppercase):
        db.addPatron(
            first_name=f"{letter}aronFirst",
            last_name=f"{letter}aronLast",
            employee_id=f"T{i:06d}",
        )

    assert app.screenManager.current == "splashScreen"
    app.screenManager.current_screen.onPressed()
    assert app.screenManager.current == "loginScreen"
    await wait_for_screen(app.screenManager, "loginScreen")

    screen = app.screenManager.current_screen
    sv = screen.ids["scrollView"]
    grid = screen.ids["LoginScreenUserGridLayout"]
    await wait_for(
        lambda: sv.width > 0 and grid.width > sv.width,
        message="login user grid did not lay out",
    )

    target_letter = "M"
    target_widget = screen.get_user_widget_for_letter(target_letter)
    assert target_widget is not None

    content_w = max(0, grid.width - sv.width)
    assert content_w > 0, f"Content too narrow: grid={grid.width} sv={sv.width}"
    widget_center = target_widget.x + target_widget.width / 2
    expected = (widget_center - sv.width / 2) / content_w
    expected = max(0, min(expected, 1))

    screen.on_alphabet_letter_selected(target_letter)
    await wait_for(
        lambda: abs(sv.scroll_x - expected) < 0.02,
        timeout=3.0,
        message="letter scroll animation did not finish",
    )

    actual = sv.scroll_x
    assert abs(actual - expected) < 0.02, (
        f"Letter '{target_letter}' not centered: "
        f"expected={expected:.4f}, got {actual:.4f}"
    )


@pytest.mark.asyncio
async def test_alphabet_scroll_missing_letter_does_nothing(app_with_only_users):
    """Tapping a letter with no matching user should not crash."""
    app = app_with_only_users
    assert app.screenManager.current == "splashScreen"
    app.screenManager.current_screen.onPressed()
    assert app.screenManager.current == "loginScreen"
    await wait_for_screen(app.screenManager, "loginScreen")

    screen = app.screenManager.current_screen
    initial = screen.ids["scrollView"].scroll_x

    # "Q" has no user in app_with_only_users fixture
    screen.on_alphabet_letter_selected("Q")
    await wait_frames(3)

    assert screen.ids["scrollView"].scroll_x == initial


@pytest.mark.asyncio
async def test_get_user_widget_for_missing_letter_returns_none(app_with_only_users):
    """Public API should return None for letters with no matching user."""
    app = app_with_only_users
    assert app.screenManager.current == "splashScreen"
    app.screenManager.current_screen.onPressed()
    assert app.screenManager.current == "loginScreen"
    await wait_for_screen(app.screenManager, "loginScreen")

    assert app.screenManager.current_screen.get_user_widget_for_letter("Q") is None


@pytest.mark.asyncio
async def test_back_button_goes_to_splash(app_with_only_users):
    """The ← button should transition to splashScreen."""
    app = app_with_only_users
    assert app.screenManager.current == "splashScreen"
    app.screenManager.current_screen.onPressed()
    assert app.screenManager.current == "loginScreen"
    await wait_for_screen(app.screenManager, "loginScreen")

    app.screenManager.current_screen.back_button_pressed()
    await wait_for_screen(app.screenManager, "splashScreen")


@pytest.mark.asyncio
async def test_do_alphabet_scroll_guards_inactive_screen(app_with_only_users):
    """The deferred scroll callback must no-op when the screen has left."""
    app = app_with_only_users
    assert app.screenManager.current == "splashScreen"
    app.screenManager.current_screen.onPressed()
    assert app.screenManager.current == "loginScreen"
    await wait_for_screen(app.screenManager, "loginScreen")

    screen = app.screenManager.current_screen
    widget = screen.get_user_widget_for_letter(
        "U"  # User1/2/3FirstName all start with U
    )
    assert widget is not None

    # Simulate screen leave
    screen._screen_active = False  # pylint: disable=protected-access

    # Should return silently — no crash
    screen._do_alphabet_scroll(widget)  # pylint: disable=protected-access


def idle_return_events(screen):
    return [
        event
        for event in Clock.get_events()
        if event.get_callback() == screen.goToSplashScreen
    ]


async def wait_for_login_layout(app):
    screen = app.screenManager.current_screen
    sv = screen.ids["scrollView"]
    grid = screen.ids["LoginScreenUserGridLayout"]
    strip = screen.ids["alphabetStrip"]
    await wait_for(
        lambda: sv.width > 0 and grid.width > sv.width and strip.height > 0,
        message="login screen did not lay out",
    )
    return screen, sv, grid, strip


def expected_letter_scroll_x(screen, sv, grid, letter):
    widget = screen.get_user_widget_for_letter(letter)
    assert widget is not None
    content_w = max(0, grid.width - sv.width)
    assert content_w > 0
    widget_center = widget.x + widget.width / 2
    return max(0, min((widget_center - sv.width / 2) / content_w, 1))


@pytest.mark.asyncio
async def test_login_click_rejected_after_scroll(app_with_only_users, caplog):
    app = app_with_only_users
    assert app.screenManager.current == "splashScreen"
    app.screenManager.current_screen.onPressed()
    await wait_for_screen(app.screenManager, "loginScreen")
    screen = app.screenManager.current_screen

    user_widget = next(
        widget
        for widget in screen.ids["LoginScreenUserGridLayout"].children
        if getattr(widget, "first_name", None) == "User2FirstName"
    )

    touch = FakeTouch(x=100.0, y=50.0, ox=80.0)
    with caplog.at_level(logging.DEBUG):
        screen._on_user_list_scrolled(  # pylint: disable=protected-access
            screen.ids["scrollView"], touch
        )
        assert screen.scroll_did_occur is True
        user_widget.Clicked()

    assert app.screenManager.current == "loginScreen"
    assert app.screenManager._currentPatron is None  # pylint: disable=protected-access
    rejected = [r.getMessage() for r in caplog.records if "REJECTED" in r.getMessage()]
    assert len(rejected) == 1
    assert "User2FirstName" in rejected[0]

    # The next touch-down clears the scroll flag, so the click now logs in
    screen.on_touch_down(FakeTouch(x=-100.0, y=-100.0))
    assert screen.scroll_did_occur is False
    user_widget.Clicked()
    await wait_for_screen(app.screenManager, "mainUserPage")
    assert app.screenManager.current == "mainUserPage"


@pytest.mark.asyncio
async def test_scroll_handler_only_flags_drag_past_threshold(
    app_with_only_users, caplog
):
    app = app_with_only_users
    app.screenManager.current_screen.onPressed()
    await wait_for_screen(app.screenManager, "loginScreen")
    screen = app.screenManager.current_screen
    scroll_view = screen.ids["scrollView"]
    assert screen.scroll_did_occur is False

    with caplog.at_level(logging.DEBUG):
        screen._on_user_list_scrolled(  # pylint: disable=protected-access
            scroll_view, FakeTouch(x=100.0, y=50.0, ox=95.0)
        )
        assert screen.scroll_did_occur is False
        assert not [r for r in caplog.records if "Scroll flagged" in r.getMessage()]

        screen._on_user_list_scrolled(  # pylint: disable=protected-access
            scroll_view, FakeTouch(x=100.0, y=50.0, ox=94.0)
        )
        assert screen.scroll_did_occur is True

        # Already flagged: further moves must not log again
        screen._on_user_list_scrolled(  # pylint: disable=protected-access
            scroll_view, FakeTouch(x=120.0, y=50.0, ox=80.0)
        )

    flagged = [
        r.getMessage() for r in caplog.records if "Scroll flagged" in r.getMessage()
    ]
    assert len(flagged) == 1
    assert "drag=6.0 px" in flagged[0]


@pytest.mark.asyncio
async def test_touch_down_resets_scroll_flag_and_idle_timer(app_with_only_users):
    app = app_with_only_users
    settings = app.screenManager.settingsManager
    settings.set_setting_value(SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_ENABLE, True)
    settings.set_setting_value(SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_TIME, 600.0)
    app.screenManager.current_screen.onPressed()
    await wait_for_screen(app.screenManager, "loginScreen")
    screen = app.screenManager.current_screen

    assert len(idle_return_events(screen)) == 1

    screen.scroll_did_occur = True
    with patch("widgets.loginScreen.Clock") as clock_mock:
        screen.on_touch_down(FakeTouch(x=-100.0, y=-100.0))

    assert screen.scroll_did_occur is False
    clock_mock.unschedule.assert_called_once_with(screen.goToSplashScreen)
    clock_mock.schedule_once.assert_called_once_with(screen.goToSplashScreen, 600.0)


@pytest.mark.asyncio
async def test_idle_return_disabled_does_not_schedule_timer(app_with_only_users):
    app = app_with_only_users
    settings = app.screenManager.settingsManager
    settings.set_setting_value(SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_ENABLE, False)
    settings.set_setting_value(SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_TIME, 600.0)

    app.screenManager.current_screen.onPressed()
    await wait_for_screen(app.screenManager, "loginScreen")
    screen = app.screenManager.current_screen
    assert idle_return_events(screen) == []

    with patch("widgets.loginScreen.Clock") as clock_mock:
        screen.on_touch_down(FakeTouch(x=-100.0, y=-100.0))

    clock_mock.schedule_once.assert_not_called()
    clock_mock.unschedule.assert_not_called()


@pytest.mark.asyncio
async def test_go_to_splash_screen_transitions(app_with_only_users):
    app = app_with_only_users
    app.screenManager.current_screen.onPressed()
    await wait_for_screen(app.screenManager, "loginScreen")

    app.screenManager.current_screen.goToSplashScreen()
    await wait_for_screen(app.screenManager, "splashScreen")
    assert app.screenManager.current == "splashScreen"


@pytest.mark.asyncio
async def test_alphabet_scroll_guard_when_content_fits_screen(app_with_only_users):
    app = app_with_only_users
    app.screenManager.current_screen.onPressed()
    await wait_for_screen(app.screenManager, "loginScreen")
    screen = app.screenManager.current_screen
    scroll_view = screen.ids["scrollView"]
    grid = screen.ids["LoginScreenUserGridLayout"]
    await wait_for(
        lambda: scroll_view.width > 0 and grid.width > 0,
        message="login user grid did not lay out",
    )
    assert grid.width <= scroll_view.width
    widget = screen.get_user_widget_for_letter("U")
    assert widget is not None
    initial_scroll_x = scroll_view.scroll_x

    screen._do_alphabet_scroll(widget)  # pylint: disable=protected-access
    await wait_frames(3)

    assert scroll_view.scroll_x == initial_scroll_x


@pytest.mark.asyncio
async def test_alphabet_strip_touch_scrolls_list(app_with_only_users):
    app = app_with_only_users
    db = app.screenManager.database
    for i, letter in enumerate(ascii_uppercase):
        db.addPatron(
            first_name=f"{letter}aronFirst",
            last_name=f"{letter}aronLast",
            employee_id=f"T{i:06d}",
        )

    assert app.screenManager.current == "splashScreen"
    app.screenManager.current_screen.onPressed()
    await wait_for_screen(app.screenManager, "loginScreen")
    screen, sv, grid, strip = await wait_for_login_layout(app)

    expected = expected_letter_scroll_x(screen, sv, grid, "M")

    slot_width = strip.width / strip.letter_count
    x = strip.x + (AlphabetStrip.LETTERS.index("M") + 0.5) * slot_width
    touch = FakeTouch(x, strip.center_y)
    assert strip.on_touch_down(touch) is True
    await wait_for(
        lambda: abs(sv.scroll_x - expected) < 0.02,
        timeout=3.0,
        message="letter touch did not scroll the user list",
    )
    assert strip.on_touch_up(touch) is True


@pytest.mark.asyncio
async def test_leaving_login_screen_cancels_pending_alphabet_scroll(
    app_with_only_users,
):
    app = app_with_only_users
    app.screenManager.current_screen.onPressed()
    await wait_for_screen(app.screenManager, "loginScreen")
    screen = app.screenManager.current_screen

    screen.on_alphabet_letter_selected("U")
    pending_event = screen._alphabet_scroll_event  # pylint: disable=protected-access
    assert pending_event is not None
    assert pending_event in Clock.get_events()

    screen.on_leave()
    assert pending_event not in Clock.get_events()
    assert screen._alphabet_scroll_event is None  # pylint: disable=protected-access


@pytest.mark.asyncio
async def test_new_alphabet_selection_cancels_previous_pending_scroll(
    app_with_only_users,
):
    app = app_with_only_users
    app.screenManager.current_screen.onPressed()
    await wait_for_screen(app.screenManager, "loginScreen")
    screen = app.screenManager.current_screen

    screen.on_alphabet_letter_selected("U")
    first_event = screen._alphabet_scroll_event  # pylint: disable=protected-access
    assert first_event is not None

    screen.on_alphabet_letter_selected("U")
    assert first_event not in Clock.get_events()
    second_event = screen._alphabet_scroll_event  # pylint: disable=protected-access
    assert second_event is not first_event
    assert second_event in Clock.get_events()


@pytest.mark.asyncio
async def test_login_reuses_user_tiles_between_visits(app_with_only_users):
    app = app_with_only_users
    app.screenManager.current_screen.onPressed()
    await wait_for_screen(app.screenManager, "loginScreen")
    screen = app.screenManager.current_screen
    grid = screen.ids["LoginScreenUserGridLayout"]
    first_tiles = list(grid.children)
    assert len(first_tiles) == 3

    screen.back_button_pressed()
    await wait_for_screen(app.screenManager, "splashScreen")
    assert grid.children == []

    app.screenManager.current_screen.onPressed()
    await wait_for_screen(app.screenManager, "loginScreen")
    assert len(grid.children) == len(first_tiles)
    assert all(new is old for new, old in zip(grid.children, first_tiles))


@pytest.mark.asyncio
async def test_login_rebuilds_user_tiles_when_patrons_change(app_with_only_users):
    app = app_with_only_users
    db = app.screenManager.database
    app.screenManager.current_screen.onPressed()
    await wait_for_screen(app.screenManager, "loginScreen")
    screen = app.screenManager.current_screen
    grid = screen.ids["LoginScreenUserGridLayout"]
    old_tiles = list(grid.children)

    db.addPatron(
        first_name="ZedFirstName", last_name="ZedLastName", employee_id="999999999"
    )
    first_patron = db.getAllPatrons()[0]
    db.updatePatronData(
        patronId=first_patron.patronId,
        newUserData=UserData(
            first_patron.patronId,
            "RenamedFirstName",
            first_patron.lastName,
            first_patron.employeeID,
            first_patron.totalCredits,
        ),
    )

    screen.back_button_pressed()
    await wait_for_screen(app.screenManager, "splashScreen")
    app.screenManager.current_screen.onPressed()
    await wait_for_screen(app.screenManager, "loginScreen")

    names = {tile.first_name for tile in grid.children}
    assert "ZedFirstName" in names
    assert "RenamedFirstName" in names
    assert len(grid.children) == len(old_tiles) + 1
    assert all(tile not in old_tiles for tile in grid.children)
    zed_widget = screen.get_user_widget_for_letter("Z")
    assert zed_widget is not None
    assert zed_widget.first_name == "ZedFirstName"


@pytest.mark.asyncio
async def test_login_reattaches_cached_tiles_after_external_clear(app_with_only_users):
    app = app_with_only_users
    app.screenManager.current_screen.onPressed()
    await wait_for_screen(app.screenManager, "loginScreen")
    screen = app.screenManager.current_screen
    grid = screen.ids["LoginScreenUserGridLayout"]
    cached_tiles = list(grid.children)

    # Mirrors the shared-app reset that clears the grid and letter map directly.
    grid.clear_widgets()
    screen._letter_widget_map.clear()  # pylint: disable=protected-access

    screen.AddUsersToLoginScreen()

    assert len(grid.children) == len(cached_tiles)
    assert all(tile in cached_tiles for tile in grid.children)
    assert screen.get_user_widget_for_letter("U") is not None
