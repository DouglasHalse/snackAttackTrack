"""Tests for the system settings screen rows and payment setup navigation."""

# pylint: disable=duplicate-code,protected-access,redefined-outer-name
import json
import logging

import pytest
from kivy.core.window import Window

from app_types import LogLevel
from tests.helpers import wait_for, wait_for_screen, wait_until_stable
from widgets.editSystemSettingsScreen import (
    BoolSettingRow,
    EnumSettingRow,
    FloatSettingRow,
    SettingToggleButton,
    StringSettingRow,
)
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.settingsManager import PaymentMethodType, SettingName
from widgets.uiElements.textInputs import TextInputPopup


async def login(app, card_id="555555555"):
    assert app.screenManager.current == "splashScreen"
    app.screenManager.RFIDReader.triggerFakeRead(card_id=card_id)
    await wait_for_screen(app.screenManager, "mainUserPage")


async def open_system_settings_screen(app):
    await login(app)
    app.screenManager.current_screen.ids.header.settings_button.dispatch("on_release")
    await wait_for_screen(app.screenManager, "adminScreen")
    app.screenManager.current_screen.ids.systemSettingsOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "editSystemSettingsScreen")
    return app.screenManager.current_screen


def find_row(screen, row_class, setting_name):
    return next(
        row
        for row in screen.walk()
        if isinstance(row, row_class) and row.settingName == setting_name
    )


def find_popup(popup_class):
    return next(
        (child for child in Window.children if isinstance(child, popup_class)), None
    )


async def wait_for_popup(popup_class):
    await wait_until_stable(
        lambda: getattr(find_popup(popup_class), "height", 0),
        frames=2,
        message=f"{popup_class.__name__} did not open",
    )
    popup = find_popup(popup_class)
    assert popup is not None
    return popup


async def dismiss_popup(popup):
    popup.dismiss(animation=False)
    await wait_for(
        lambda: find_popup(type(popup)) is None,
        message=f"{type(popup).__name__} was not dismissed",
    )


def persisted_setting_value(settings_manager, setting_name):
    with open(settings_manager.file_path, encoding="utf-8") as settings_file:
        return json.load(settings_file)[setting_name.value]["value"]


def handler_levels():
    return [handler.level for handler in logging.getLogger().handlers]


def snapshot_log_levels():
    root = logging.getLogger()
    return root.level, [(handler, handler.level) for handler in root.handlers]


def restore_log_levels(snapshot):
    level, handler_levels_snapshot = snapshot
    root = logging.getLogger()
    root.setLevel(level)
    for handler, handler_level in handler_levels_snapshot:
        handler.setLevel(handler_level)


class _SettingsManagerStub:
    """In-memory SettingsManager stand-in that records writes."""

    def __init__(self, value):
        self.value = value
        self.saved_values = []

    def get_setting_value(self, settingName):
        return self.value

    def set_setting_value(self, settingName, value):
        self.value = value
        self.saved_values.append(value)


@pytest.mark.asyncio
async def test_bool_setting_row_toggles_persists_and_swaps_image(app):
    screen = await open_system_settings_screen(app)
    settings = app.screenManager.settingsManager
    row = find_row(screen, BoolSettingRow, SettingName.AUTO_LOGOUT_AFTER_PURCHASE)
    toggle_button = next(
        widget for widget in row.walk() if isinstance(widget, SettingToggleButton)
    )
    assert settings.get_setting_value(SettingName.AUTO_LOGOUT_AFTER_PURCHASE) is False
    assert row.ids.toggleButtonImage.source == "Images/toggle-off.png"

    toggle_button.dispatch("on_release")

    assert settings.get_setting_value(SettingName.AUTO_LOGOUT_AFTER_PURCHASE) is True
    assert row.ids.toggleButtonImage.source == "Images/toggle-on.png"
    assert (
        persisted_setting_value(settings, SettingName.AUTO_LOGOUT_AFTER_PURCHASE)
        is True
    )

    toggle_button.dispatch("on_release")

    assert settings.get_setting_value(SettingName.AUTO_LOGOUT_AFTER_PURCHASE) is False
    assert row.ids.toggleButtonImage.source == "Images/toggle-off.png"
    assert (
        persisted_setting_value(settings, SettingName.AUTO_LOGOUT_AFTER_PURCHASE)
        is False
    )


@pytest.mark.asyncio
async def test_float_setting_row_saves_valid_entry(app):
    screen = await open_system_settings_screen(app)
    settings = app.screenManager.settingsManager
    row = find_row(screen, FloatSettingRow, SettingName.AUTO_LOGOUT_ON_IDLE_TIME)
    assert row.ids.textInput.text == "120.0"

    row.ids.textInput.text = "45.5"

    assert settings.get_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_TIME) == 45.5
    assert (
        persisted_setting_value(settings, SettingName.AUTO_LOGOUT_ON_IDLE_TIME) == 45.5
    )

    row.ids.textInput.text = "120.0"
    assert settings.get_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_TIME) == 120.0


@pytest.mark.asyncio
async def test_float_setting_row_reverts_invalid_entry_and_shows_error(app):
    screen = await open_system_settings_screen(app)
    settings = app.screenManager.settingsManager
    row = find_row(screen, FloatSettingRow, SettingName.AUTO_LOGOUT_ON_IDLE_TIME)
    current_value = settings.get_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_TIME)

    row.ids.textInput.text = "not a number"
    popup = await wait_for_popup(ErrorMessagePopup)

    assert "could not convert string to float" in (
        popup.ids.errorMessagePopupLabel.text
    )
    assert row.ids.textInput.text == str(current_value)
    assert (
        settings.get_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_TIME)
        == current_value
    )
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_float_setting_row_focus_opens_text_input_popup(app):
    screen = await open_system_settings_screen(app)
    row = find_row(screen, FloatSettingRow, SettingName.AUTO_LOGOUT_ON_IDLE_TIME)

    row.ids.textInput.focus = True
    popup = await wait_for_popup(TextInputPopup)

    assert popup.originalTextInputWidget is row.ids.textInput
    assert popup.ids["textInput"].header_text == "Edit Auto logout on idle time"
    assert popup.ids["textInput"].hint_text == "Setting value"
    assert popup.input_filter == "float"

    await dismiss_popup(popup)
    assert row.ids.textInput.focus is False
    assert row.ids.textInput.text == "120.0"


@pytest.mark.asyncio
async def test_purchase_fee_row_displays_percentage(app):
    screen = await open_system_settings_screen(app)
    row = find_row(screen, FloatSettingRow, SettingName.PURCHASE_FEE)

    assert row.ids.textInput.text == "5.00%"


@pytest.mark.asyncio
async def test_purchase_fee_row_popup_edits_percentage(app):
    screen = await open_system_settings_screen(app)
    settings = app.screenManager.settingsManager
    row = find_row(screen, FloatSettingRow, SettingName.PURCHASE_FEE)

    row.ids.textInput.focus = True
    popup = await wait_for_popup(TextInputPopup)

    assert popup.input_filter == "percentage"
    assert popup.ids["textInput"].header_text == "Edit Purchase fee"
    assert popup.ids["textInput"].hint_text == "Setting value"
    vkb = popup.ids.virtualKeyboard
    assert vkb.layout == "keyboards/numericKeyboardLayout.json"

    for _ in range(3):
        vkb.dispatch("on_key_up", "backspace", *[])
    assert popup.ids["textInput"].getText() == "0.00%"

    for key in ("1", "2", "5", "0"):
        vkb.dispatch("on_key_up", key, *[])
    assert popup.ids["textInput"].getText() == "12.50%"

    await dismiss_popup(popup)
    assert row.ids.textInput.text == "12.50%"
    assert settings.get_setting_value(SettingName.PURCHASE_FEE) == 0.125
    assert persisted_setting_value(settings, SettingName.PURCHASE_FEE) == 0.125


@pytest.mark.asyncio
async def test_purchase_fee_row_inline_input_masks_digits(app):
    screen = await open_system_settings_screen(app)
    settings = app.screenManager.settingsManager
    row = find_row(screen, FloatSettingRow, SettingName.PURCHASE_FEE)
    text_input = row.ids.textInput

    text_input.text = "0.00%"
    for digit in "1250":
        text_input.insert_text(digit)

    assert text_input.text == "12.50%"
    assert settings.get_setting_value(SettingName.PURCHASE_FEE) == 0.125


@pytest.mark.asyncio
async def test_purchase_fee_row_selection_delete_stays_masked(app):
    screen = await open_system_settings_screen(app)
    settings = app.screenManager.settingsManager
    row = find_row(screen, FloatSettingRow, SettingName.PURCHASE_FEE)
    text_input = row.ids.textInput

    text_input.select_all()
    text_input.delete_selection()

    assert text_input.text == "0.00%"
    assert settings.get_setting_value(SettingName.PURCHASE_FEE) == 0.0
    assert not find_popup(ErrorMessagePopup)


@pytest.mark.asyncio
async def test_purchase_fee_row_stores_exact_fraction(app):
    screen = await open_system_settings_screen(app)
    settings = app.screenManager.settingsManager
    row = find_row(screen, FloatSettingRow, SettingName.PURCHASE_FEE)

    row.ids.textInput.text = "12.37%"

    assert row.ids.textInput.text == "12.37%"
    assert settings.get_setting_value(SettingName.PURCHASE_FEE) == 0.1237
    assert persisted_setting_value(settings, SettingName.PURCHASE_FEE) == 0.1237


@pytest.mark.asyncio
async def test_purchase_fee_row_reverts_out_of_range_percentage(app):
    screen = await open_system_settings_screen(app)
    settings = app.screenManager.settingsManager
    row = find_row(screen, FloatSettingRow, SettingName.PURCHASE_FEE)

    row.ids.textInput.text = "150.00%"
    popup = await wait_for_popup(ErrorMessagePopup)

    assert "must be between 0.0 and 1.0" in popup.ids.errorMessagePopupLabel.text
    assert row.ids.textInput.text == "5.00%"
    assert settings.get_setting_value(SettingName.PURCHASE_FEE) == 0.05
    assert persisted_setting_value(settings, SettingName.PURCHASE_FEE) == 0.05
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_string_setting_row_saves_valid_entry(app):
    screen = await open_system_settings_screen(app)
    settings = app.screenManager.settingsManager
    row = find_row(screen, StringSettingRow, SettingName.PAYMENT_SWISH_NUMBER)
    current_value = settings.get_setting_value(SettingName.PAYMENT_SWISH_NUMBER)

    row.ids.textInput.text = "0701234567"

    assert settings.get_setting_value(SettingName.PAYMENT_SWISH_NUMBER) == "0701234567"
    assert (
        persisted_setting_value(settings, SettingName.PAYMENT_SWISH_NUMBER)
        == "0701234567"
    )

    row.ids.textInput.text = current_value
    assert settings.get_setting_value(SettingName.PAYMENT_SWISH_NUMBER) == current_value


@pytest.mark.asyncio
async def test_string_setting_row_focus_opens_text_input_popup(app):
    screen = await open_system_settings_screen(app)
    row = find_row(screen, StringSettingRow, SettingName.PAYMENT_SWISH_NUMBER)

    row.ids.textInput.focus = True
    popup = await wait_for_popup(TextInputPopup)

    assert popup.originalTextInputWidget is row.ids.textInput
    assert popup.ids["textInput"].header_text == "Edit Payment Swish number"
    assert popup.ids["textInput"].hint_text == "Enter number"
    assert popup.input_filter == "int"

    await dismiss_popup(popup)
    assert row.ids.textInput.focus is False


@pytest.mark.asyncio
async def test_log_level_selection_updates_root_logger_and_persists(app):
    screen = await open_system_settings_screen(app)
    settings = app.screenManager.settingsManager
    row = find_row(screen, EnumSettingRow, SettingName.LOG_LEVEL)
    root = logging.getLogger()
    snapshot = snapshot_log_levels()
    original_value = settings.get_setting_value(SettingName.LOG_LEVEL)
    assert row.ids.spinner.values == [member.display_name() for member in LogLevel]
    assert row.ids.spinner.text == original_value

    try:
        row.ids.spinner.text = "DEBUG"

        assert settings.get_setting_value(SettingName.LOG_LEVEL) == "DEBUG"
        assert persisted_setting_value(settings, SettingName.LOG_LEVEL) == "DEBUG"
        assert root.level == logging.DEBUG
        assert handler_levels() == [logging.DEBUG] * len(root.handlers)

        row.ids.spinner.text = "WARNING"

        assert settings.get_setting_value(SettingName.LOG_LEVEL) == "WARNING"
        assert root.level == logging.WARNING
        assert handler_levels() == [logging.WARNING] * len(root.handlers)
    finally:
        row.ids.spinner.text = original_value
        settings.set_setting_value(SettingName.LOG_LEVEL, original_value)
        restore_log_levels(snapshot)


@pytest.mark.asyncio
async def test_log_level_change_falls_back_to_info_for_unknown_level(app):
    settings = app.screenManager.settingsManager
    snapshot = snapshot_log_levels()

    try:
        callback = settings.callbacks[SettingName.LOG_LEVEL.value][0]
        callback("NOT_A_LEVEL")

        assert logging.getLogger().level == logging.INFO
        assert handler_levels() == [logging.INFO] * len(logging.getLogger().handlers)
    finally:
        restore_log_levels(snapshot)


@pytest.mark.asyncio
async def test_enum_setting_row_ignores_unknown_spinner_text(app):
    screen = await open_system_settings_screen(app)
    settings = app.screenManager.settingsManager
    row = find_row(screen, EnumSettingRow, SettingName.LOG_LEVEL)
    root = logging.getLogger()
    snapshot = snapshot_log_levels()
    original_value = settings.get_setting_value(SettingName.LOG_LEVEL)

    try:
        row.ids.spinner.text = "TRACE"

        assert settings.get_setting_value(SettingName.LOG_LEVEL) == original_value
        assert root.level == snapshot[0]
        assert [(handler, handler.level) for handler in root.handlers] == snapshot[1]
    finally:
        row.ids.spinner.text = original_value
        restore_log_levels(snapshot)


@pytest.mark.asyncio
async def test_enum_setting_row_initial_display_falls_back_for_unknown_value(app):
    # The kv rule reads app.colors, so the row needs the running app.
    manager = _SettingsManagerStub("unknown_method")
    row = EnumSettingRow(
        settingName=SettingName.PAYMENT_METHOD,
        settingManager=manager,
        enum_type=PaymentMethodType,
    )

    assert row.ids.spinner.values == [
        member.display_name() for member in PaymentMethodType
    ]
    assert row.ids.spinner.text == "Swish"


@pytest.mark.asyncio
async def test_enum_setting_row_init_does_not_write_setting(app):
    # The kv rule reads app.colors, so the row needs the running app.
    manager = _SettingsManagerStub("swish")
    row = EnumSettingRow(
        settingName=SettingName.PAYMENT_METHOD,
        settingManager=manager,
        enum_type=PaymentMethodType,
    )

    assert row.ids.spinner.text == "Swish"
    assert not manager.saved_values


@pytest.mark.asyncio
async def test_open_for_payment_setup_scrolls_and_back_returns_to_return_screen(app):
    await login(app)
    screen = app.screenManager.get_screen("editSystemSettingsScreen")
    scroll_view = screen.ids.settingsScrollView
    scroll_view.scroll_y = 1.0

    screen.open_for_payment_setup(return_screen="mainUserPage")
    app.screenManager.transitionToScreen("editSystemSettingsScreen")
    await wait_for_screen(app.screenManager, "editSystemSettingsScreen")

    assert screen._scroll_to_payment_on_enter is False
    await wait_for(
        lambda: scroll_view.scroll_y < 1.0,
        message="settings screen did not scroll to the payment row",
    )

    # Leave while the scroll_to animation is still running.
    screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "mainUserPage")

    assert screen._return_screen == "adminScreen"
    assert screen._scroll_to_payment_on_enter is False
    assert scroll_view.scroll_y == 1.0
    await wait_until_stable(lambda: scroll_view.scroll_y, frames=2)
    assert scroll_view.scroll_y == 1.0

    # After the reset, the default path from the admin screen still returns there.
    app.screenManager.current_screen.ids.header.settings_button.dispatch("on_release")
    await wait_for_screen(app.screenManager, "adminScreen")
    app.screenManager.current_screen.ids.systemSettingsOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "editSystemSettingsScreen")
    screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "adminScreen")


@pytest.mark.asyncio
async def test_scroll_to_payment_detail_setting_without_row_keeps_scroll_position(app):
    screen = await open_system_settings_screen(app)
    scroll_view = screen.ids.settingsScrollView
    scroll_view.scroll_y = 1.0
    payment_detail_row = screen._payment_detail_row
    screen._payment_detail_row = None

    try:
        screen.scroll_to_payment_detail_setting()
        assert scroll_view.scroll_y == 1.0
    finally:
        screen._payment_detail_row = payment_detail_row
