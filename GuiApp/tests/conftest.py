# -- Kivy config MUST be set before any Kivy imports --
# Prevents the Clock from pausing when the window loses focus,
# which would cause screen transitions to never complete and tests to fail.
# pylint: disable=wrong-import-position,wrong-import-order,ungrouped-imports,import-outside-toplevel,protected-access
import asyncio
import contextlib
import copy
import logging
import os
import sys
import time

# Headless by default on Windows: Kivy has no mock window provider, so tests
# create a real SDL2/OpenGL window in the hidden state. The touch/pen input
# providers call GetActiveWindow(), which is NULL for a hidden window and
# crashes on teardown; a hidden window also reports dpi 0, so pin metrics.
if sys.platform == "win32":
    os.environ.setdefault("KIVY_DPI", "96")

from kivy.config import Config

Config.set("kivy", "pause_on_minimize", "0")
if sys.platform == "win32":
    Config.set("graphics", "window_state", "hidden")
    Config.set("input", "wm_touch", "")
    Config.set("input", "wm_pen", "")

import pytest
import pytest_asyncio

from app_types import Credits
from GuiApp.widgets.settingsManager import SettingName
from tests.SchemaBuilder import SchemaBuilder
from tests.helpers import wait_for

# Fixtures are counted as redefine-outer-name
# pylint: disable=redefined-outer-name

# Disable too-many-public-methods for test class
# pylint: disable=too-many-public-methods


import logger as app_logger

_TRANSITIONS_PATCHED = False

# Popup attributes that screens keep across navigations and must clear between
# tests now that the app instance is shared for the whole session.
_POPUP_ATTRS = {
    "splashScreen": ("create_or_link_card_popup",),
    "loginScreen": ("create_or_link_card_popup",),
    "topUpAmountScreen": ("credit_input_popup",),
    "buyScreen": ("insufficient_funds_popup",),
    "wheelOfSnacksScreen": ("winPopup", "insufficient_funds_popup"),
    "editUserScreen": ("remove_confirmation_popup",),
    "editSnackScreen": (
        "added_snack_popup",
        "remove_snack_confirmation_popup",
        "remove_snack_reason_popup",
    ),
    "linkCardScreen": ("link_card_popup",),
}


@pytest.fixture
def log_dir(tmp_path):
    """Set up a temporary log directory and patch logger constants."""
    log_path = tmp_path / "logs"
    log_path.mkdir()
    app_logger.LOG_DIR = str(log_path)
    app_logger.LOG_FILE = str(log_path / "snackattack.log")
    yield log_path
    app_logger.LOG_DIR = "logs"
    app_logger.LOG_FILE = "logs/snackattack.log"


@pytest.fixture
def configured_logger(log_dir):
    """Set up logging and clean up after."""
    root = logging.getLogger()
    root.handlers.clear()
    app_logger.setup_logging(logging.DEBUG)
    yield root
    root.handlers.clear()


def pytest_addoption(parser):
    """Add the --schema-version option for testing different migration paths."""
    parser.addoption(
        "--schema-version",
        default="v3",
        choices=["v1", "v2", "v3"],
        help="Schema version to start from: v1, v2, or v3 (default: v3)",
    )


def _cancel_clock_events():
    """Cancel pending Kivy clock callbacks and animations."""
    from kivy.animation import Animation
    from kivy.clock import Clock

    Animation.cancel_all(None)
    for event in list(Clock.get_events()):
        event.cancel()


def _close_open_popups():
    """Dismiss any ModalView still attached to the window."""
    from kivy.core.window import Window
    from kivy.uix.modalview import ModalView

    for child in list(Window.children):
        if isinstance(child, ModalView):
            child.dismiss(animation=False, force=True)
            if child.parent is not None:
                Window.remove_widget(child)


def _stop_rfid_reader(app):
    reader = getattr(app.screenManager, "RFIDReader", None)
    if reader is not None:
        reader.stop()


def _remove_if_exists(path, retries=3, delay=0.2):
    """Try to remove a file, retrying on PermissionError (Windows SQLite)."""
    for attempt in range(retries):
        try:
            if os.path.exists(path):
                os.remove(path)
            return
        except OSError:
            if attempt < retries - 1:
                time.sleep(delay)


def _patch_instant_transitions():
    """Let slide transitions finish on the next Clock tick instead of 0.4 s."""
    global _TRANSITIONS_PATCHED  # pylint: disable=global-statement
    if _TRANSITIONS_PATCHED:
        return
    from kivy.uix.screenmanager import SlideTransition

    original_init = SlideTransition.__init__

    def _init(self, *args, **kwargs):
        kwargs.setdefault("duration", 0)
        original_init(self, *args, **kwargs)

    SlideTransition.__init__ = _init
    _TRANSITIONS_PATCHED = True


def _reset_manager_state(sm):
    """Clear logged-in user, timers and touch-dedup state on the manager."""
    from device import touch as touch_module

    sm._currentPatron = None
    sm.logged_in_user = None
    sm.top_up_requestee = None
    sm.no_payment_method_popup = None
    sm._login_payment_prompt_pending = False
    sm._stop_debug_display()
    if sm.log_out_timer is not None:
        sm.log_out_timer.cancel()
        sm.log_out_timer = None
    sm._logout_deadline = 0
    if getattr(sm.transition, "is_active", False):
        sm.transition.stop()
    touch_module._touch_dedup_state["time"] = 0.0
    touch_module._touch_dedup_state["pos"] = (0.0, 0.0)
    touch_module._ignored_touch_uids.clear()


def _reset_screen_state(sm):
    """Clear screen state not rebuilt by on_pre_enter/on_leave hooks."""
    from widgets.clickableTable import ClickableTable

    screens = {screen.name: screen for screen in sm.screens}
    for screen in sm.screens:
        actions = getattr(screen, "actions", None)
        if actions is not None:
            actions.reset()
    for screen_name, attrs in _POPUP_ATTRS.items():
        for attr in attrs:
            setattr(screens[screen_name], attr, None)

    wheel_screen = screens["wheelOfSnacksScreen"]
    wheel_screen.isSpinning = False
    wheel_screen.selected_snacks_stash = []

    buy_screen = screens["buyScreen"]
    buy_screen.snackDict = {}
    buy_screen.snackStash = {}

    top_up_payment = screens["topUpPaymentScreen"]
    top_up_payment.userData = None
    top_up_payment.amount_to_be_payed = None

    screens["editUserScreen"].user_to_edit = None
    screens["editSnackScreen"].snack_to_edit = None
    screens["linkCardScreen"].card_id_to_link = None

    for screen in sm.screens:
        for widget in screen.walk():
            if isinstance(widget, ClickableTable):
                widget.clearEntries()
    login_screen = screens["loginScreen"]
    login_screen.ids["LoginScreenUserGridLayout"].clear_widgets()
    login_screen._letter_widget_map.clear()
    login_screen.scroll_did_occur = False
    login_screen._alphabet_scroll_event = None
    login_screen._screen_active = False
    screens["logScreen"].ids.logRecycleView.data = []
    screens["logScreen"]._exportLogsBusy = False
    screens["logScreen"]._exportProgressPopup = None


def _reset_settings_screen(sm):  # pylint: disable=too-many-locals
    """Sync settings rows back to the restored default settings."""
    from widgets.editSystemSettingsScreen import (
        BoolSettingRow,
        EnumSettingRow,
        FloatSettingRow,
        StringSettingRow,
    )

    disabled_when_off = {
        SettingName.AUTO_LOGOUT_ON_IDLE_TIME: SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE,
        SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_TIME: (
            SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_ENABLE
        ),
        SettingName.EXCITING_GAMBLING: SettingName.ENABLE_GAMBLING,
    }
    row_types = (BoolSettingRow, EnumSettingRow, FloatSettingRow, StringSettingRow)
    screen = sm.get_screen("editSystemSettingsScreen")
    settings = sm.settingsManager
    for row in screen.walk():
        if not isinstance(row, row_types):
            continue
        value = settings.get_setting_value(settingName=row.settingName)
        if isinstance(row, BoolSettingRow):
            row.setImage(value)
        elif isinstance(row, (FloatSettingRow, StringSettingRow)):
            text_input = row.ids.textInput
            new_text = (
                row.formatValue(value)
                if isinstance(row, FloatSettingRow)
                else str(value)
            )
            if text_input.text != new_text:
                text_input.unbind(text=row.on_text)
                text_input.text = new_text
                text_input.bind(text=row.on_text)
        else:
            spinner = row.ids.spinner
            spinner.unbind(text=row._on_spinner_text)
            row._update_display()
            spinner.bind(text=row._on_spinner_text)
        dependency = disabled_when_off.get(row.settingName)
        row.set_disabled(
            dependency is not None
            and not settings.get_setting_value(settingName=dependency)
        )
    screen._return_screen = "adminScreen"
    screen._scroll_to_payment_on_enter = False
    update_controller = getattr(screen, "_updateController", None)
    if update_controller is not None:
        update_controller.reset()


async def _return_to_splash(sm):
    if sm.current != "splashScreen":
        sm.current = "splashScreen"
        await wait_for(
            lambda: sm.current == "splashScreen"
            and not getattr(sm.transition, "is_active", False),
            message="reset did not reach splashScreen",
        )
    else:
        splash = sm.get_screen("splashScreen")
        splash.on_pre_enter()
        splash.on_enter()


def _rebuild_database(app, paths, schema_version):
    with contextlib.suppress(Exception):
        app.database.close()
    _remove_if_exists(paths["db"])
    if schema_version != "v3":
        SchemaBuilder.build(paths["db"], schema_version, seed=False)
    from database import DatabaseConnector

    app.database = DatabaseConnector(paths["db"])
    app.screenManager.database = app.database


async def _complete_pending_transition(sm):
    """Let an in-flight transition finish so the outgoing screen's on_leave runs.

    Transitions use duration 0, so this costs at most a Clock tick. Cancelling
    Clock events first would drop on_leave hooks that clear screen state (form
    fields, popups) and leak it into the next test.
    """
    transition = getattr(sm, "transition", None)
    if transition is None or not getattr(transition, "is_active", False):
        return
    await wait_for(
        lambda: not getattr(transition, "is_active", False),
        timeout=2.0,
        message="pending screen transition did not complete during reset",
    )


async def _reset_app(app, paths, schema_version):
    """Restore the shared app to a fresh, logged-out splash-screen state."""
    sm = app.screenManager

    await _complete_pending_transition(sm)
    _stop_rfid_reader(app)
    _cancel_clock_events()
    _close_open_popups()
    _reset_manager_state(sm)
    _reset_screen_state(sm)

    app.settingsManager.settings = copy.deepcopy(app._default_test_settings)
    _remove_if_exists(paths["settings"])
    _reset_settings_screen(sm)

    await _return_to_splash(sm)
    _rebuild_database(app, paths, schema_version)


@pytest.fixture(scope="session")
def schema_version(request):
    """Return the --schema-version option value (v1, v2, or v3)."""
    return request.config.getoption("--schema-version")


@pytest.fixture(scope="session")
def test_paths(tmp_path_factory):
    """Per-run database and settings paths so concurrent runs cannot collide."""
    base_dir = tmp_path_factory.mktemp("snackattack")
    return {
        "db": str(base_dir / "PytestDatabase.db"),
        "settings": str(base_dir / "PytestSettings.json"),
    }


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def kivy_app(test_paths, schema_version):
    """A single app instance whose Kivy event loop runs for the whole session."""
    _patch_instant_transitions()
    from device.updater import UpdateStatus
    from kivy.clock import Clock
    from kivy.core.window import Window
    from version import APP_VERSION
    from widgets import updateSettingsSection as update_section_module
    from GuiApp.main import snackAttackTrackApp
    from widgets.uiElements.WheelOfSnacksWidget import WheelOfSnacksWidget

    class _NoopUpdateService:
        """Avoid network calls from the settings screen in the GUI suite."""

        def __init__(self, *args, **kwargs):
            pass

        def check(self, force=False):
            return UpdateStatus(
                current_version=APP_VERSION,
                latest_version=APP_VERSION,
                update_available=False,
            )

        def install_update(self, *args, **kwargs):
            raise AssertionError("Unexpected update installation in tests")

    update_section_module.UpdateService = _NoopUpdateService

    # Spins only wait for the animation to finish; the 8 s duration is pure
    # presentation.
    WheelOfSnacksWidget.SPIN_DURATION = 0.01

    Window.size = (1280, 800)

    _remove_if_exists(test_paths["db"])
    _remove_if_exists(test_paths["settings"])
    if schema_version != "v3":
        SchemaBuilder.build(test_paths["db"], schema_version, seed=False)

    app = snackAttackTrackApp(
        settings_path=test_paths["settings"],
        database_path=test_paths["db"],
    )
    kivy_task = asyncio.create_task(app.async_run(), name="kivy_event_loop")
    await wait_for(
        lambda: getattr(app, "_app_window", None) is not None,
        message="Kivy app did not create its window",
    )
    await wait_for(lambda: Clock.frames >= 1, message="Kivy clock never ticked")
    app._default_test_settings = copy.deepcopy(app.settingsManager.settings)

    try:
        yield app
    finally:
        _stop_rfid_reader(app)
        _cancel_clock_events()
        _close_open_popups()
        kivy_task.cancel()
        with contextlib.suppress(asyncio.CancelledError, asyncio.TimeoutError):
            await asyncio.wait_for(kivy_task, timeout=5)
        with contextlib.suppress(Exception):
            app.database.close()
        _remove_if_exists(test_paths["db"])
        _remove_if_exists(test_paths["settings"])


@pytest_asyncio.fixture
async def app_with_nothing(kivy_app, test_paths, schema_version):
    await _reset_app(kivy_app, test_paths, schema_version)
    return kivy_app


@pytest_asyncio.fixture
async def app_with_only_users(app_with_nothing):
    app_with_nothing.screenManager.database.addPatron(
        first_name="User1FirstName", last_name="User1LastName", employee_id="987654321"
    )
    app_with_nothing.screenManager.database.addPatron(
        first_name="User2FirstName", last_name="User2LastName", employee_id="123456789"
    )
    app_with_nothing.screenManager.database.addPatron(
        first_name="User3FirstName", last_name="User3LastName", employee_id="555555555"
    )

    # Give user 3 20 credits so they can buy snacks in tests
    app_with_nothing.screenManager.database.addCredits(
        userId=app_with_nothing.screenManager.database.getPatronIdByCardId("555555555"),
        amount=Credits("11.00"),
    )

    # Set a default Swish number so top-up tests work
    app_with_nothing.screenManager.settingsManager.set_setting_value(
        settingName=SettingName.PAYMENT_SWISH_NUMBER, value="1234567890"
    )

    return app_with_nothing


@pytest_asyncio.fixture
async def app(app_with_only_users):
    app_with_only_users.screenManager.database.addSnack(
        "Snack1", 42, "TestImage1", Credits("10.00")
    )
    app_with_only_users.screenManager.database.addSnack(
        "Snack2", 5, "TestImage2", Credits("12.00")
    )
    app_with_only_users.screenManager.database.addSnack(
        "Snack3", 16, "TestImage3", Credits("15.00")
    )

    return app_with_only_users


@pytest_asyncio.fixture
async def app_on_add_snack_screen(app):
    from GuiApp.widgets.editSnacksScreen import EditSnacksScreen

    assert app.screenManager.current == "splashScreen"

    assert app.screenManager.database.getPatronIdByCardId("555555555") is not None

    app.screenManager.RFIDReader.triggerFakeRead(card_id="555555555")

    assert app.screenManager.current == "mainUserPage"

    app.screenManager.current_screen.ids.header.settings_button.dispatch("on_release")

    assert app.screenManager.current == "adminScreen"

    app.screenManager.current_screen.ids.editSnacksOption.dispatch("on_release")

    assert app.screenManager.current == "editSnacksScreen"

    app.screenManager.current_screen.onEntryPressed(
        identifier=EditSnacksScreen.ADD_SNACK_ENTRY_IDENTIFIER
    )

    assert app.screenManager.current == "addSnackScreen"

    return app


@pytest_asyncio.fixture
async def app_on_edit_snack_screen(app):

    assert app.screenManager.current == "splashScreen"

    assert app.screenManager.database.getPatronIdByCardId("555555555") is not None

    app.screenManager.RFIDReader.triggerFakeRead(card_id="555555555")

    assert app.screenManager.current == "mainUserPage"

    app.screenManager.current_screen.ids.header.settings_button.dispatch("on_release")

    assert app.screenManager.current == "adminScreen"

    app.screenManager.current_screen.ids.editSnacksOption.dispatch("on_release")

    assert app.screenManager.current == "editSnacksScreen"

    snacks = app.screenManager.database.getAllSnacks()
    assert len(snacks) > 0

    app.screenManager.current_screen.onEntryPressed(identifier=snacks[0].snackId)

    assert app.screenManager.current == "editSnackScreen"

    return app


@pytest_asyncio.fixture
async def app_on_buy_screen(app):

    assert app.screenManager.current == "splashScreen"

    assert app.screenManager.database.getPatronIdByCardId("555555555") is not None

    app.screenManager.RFIDReader.triggerFakeRead(card_id="555555555")

    assert app.screenManager.current == "mainUserPage"

    app.screenManager.current_screen.ids.buyOption.dispatch("on_release")

    assert app.screenManager.current == "buyScreen"

    inventory = app.screenManager.current_screen.ids.inventoryTable.ids.rw
    await wait_for(
        lambda: bool(inventory.children and inventory.children[0].children),
        message="buy screen inventory did not render",
    )

    return app


@pytest_asyncio.fixture
async def app_on_user_statistics_screen(app):

    assert app.screenManager.current == "splashScreen"

    assert app.screenManager.database.getPatronIdByCardId("555555555") is not None

    app.screenManager.RFIDReader.triggerFakeRead(card_id="555555555")

    assert app.screenManager.current == "mainUserPage"

    # Go to settings (admin screen)
    app.screenManager.current_screen.ids.header.settings_button.dispatch("on_release")

    assert app.screenManager.current == "adminScreen"

    # Go back to main user page
    app.screenManager.current_screen.ids.header.ids.backButton.dispatch("on_release")

    assert app.screenManager.current == "mainUserPage"

    # Go to profile screen
    app.screenManager.current_screen.ids.profileOption.dispatch("on_release")

    assert app.screenManager.current == "profileScreen"

    # Open user statistics
    app.screenManager.current_screen.ids.statisticsOption.dispatch("on_release")

    assert app.screenManager.current == "userStatisticsScreen"

    return app


@pytest_asyncio.fixture
async def app_on_store_statistics_screen(app):

    assert app.screenManager.current == "splashScreen"

    assert app.screenManager.database.getPatronIdByCardId("555555555") is not None

    app.screenManager.RFIDReader.triggerFakeRead(card_id="555555555")

    assert app.screenManager.current == "mainUserPage"

    # Go to admin screen
    app.screenManager.current_screen.ids.header.settings_button.dispatch("on_release")

    assert app.screenManager.current == "adminScreen"

    # Open store statistics
    app.screenManager.current_screen.ids.storeStatsOption.dispatch("on_release")

    assert app.screenManager.current == "storeStatsScreen"

    return app
