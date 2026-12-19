"""Tests for the unconfigured payment method popup and payment setup round trips."""

# pylint: disable=redefined-outer-name,protected-access
import pytest
from kivy.core.window import Window

from tests.helpers import wait_for, wait_for_screen

from GuiApp.widgets.settingsManager import SettingName


def _no_payment_method_popups():
    return [
        child
        for child in Window.children
        if type(child).__name__ == "NoPaymentMethodPopup"
    ]


def _disable_payment_method(app):
    app.screenManager.settingsManager.set_setting_value(
        settingName=SettingName.PAYMENT_SWISH_NUMBER, value=""
    )


async def _login_without_payment_method(app):
    _disable_payment_method(app)
    app.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")
    await wait_for(
        lambda: app.screenManager.current == "mainUserPage"
        and app.screenManager.no_payment_method_popup is not None,
        message="no payment method popup did not open on login",
    )
    popup = app.screenManager.no_payment_method_popup
    await wait_for(
        lambda: popup in _no_payment_method_popups(),
        message="no payment method popup was not attached to the window",
    )
    return popup


@pytest.mark.asyncio
async def test_no_payment_method_popup_shows_on_login(app_with_only_users):
    popup = await _login_without_payment_method(app_with_only_users)
    assert app_with_only_users.screenManager.current == "mainUserPage"

    popup.dismiss(animation=False)
    await wait_for(
        lambda: app_with_only_users.screenManager.no_payment_method_popup is None
    )
    assert not _no_payment_method_popups()


@pytest.mark.asyncio
async def test_no_payment_method_popup_hidden_when_configured(app_with_only_users):
    app_with_only_users.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app_with_only_users.screenManager.current == "mainUserPage"
    assert app_with_only_users.screenManager.no_payment_method_popup is None
    assert not _no_payment_method_popups()


@pytest.mark.asyncio
async def test_no_payment_method_popup_close_dismisses(app_with_only_users):
    popup = await _login_without_payment_method(app_with_only_users)
    assert popup.ids.closeButton.text == "Close"

    popup.ids.closeButton.dispatch("on_release")
    await wait_for(
        lambda: app_with_only_users.screenManager.no_payment_method_popup is None,
        message="popup was not dismissed by Close",
    )
    await wait_for(
        lambda: not _no_payment_method_popups(),
        message="popup was not removed from the window after Close",
    )


@pytest.mark.asyncio
async def test_no_payment_method_prompt_not_repeated_on_return_to_main_screen(
    app_with_only_users,
):
    popup = await _login_without_payment_method(app_with_only_users)
    popup.dismiss(animation=False)
    await wait_for(
        lambda: app_with_only_users.screenManager.no_payment_method_popup is None
    )

    screen_manager = app_with_only_users.screenManager
    screen_manager.current_screen.ids.header.settings_button.dispatch("on_release")
    assert screen_manager.current == "adminScreen"

    screen_manager.current_screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for(
        lambda: screen_manager.current == "mainUserPage"
        and not getattr(screen_manager.transition, "is_active", False),
        message="did not return to main user screen",
    )

    assert screen_manager.no_payment_method_popup is None


@pytest.mark.asyncio
async def test_no_payment_method_popup_blocks_top_up(app_with_only_users):
    popup = await _login_without_payment_method(app_with_only_users)
    popup.ids.closeButton.dispatch("on_release")
    await wait_for(lambda: not _no_payment_method_popups())

    screen_manager = app_with_only_users.screenManager
    screen_manager.current_screen.ids.topUpOption.dispatch("on_release")

    assert screen_manager.current == "mainUserPage"
    popup = screen_manager.no_payment_method_popup
    assert popup is not None
    await wait_for(
        lambda: popup in _no_payment_method_popups(),
        message="popup was not shown again on top-up attempt",
    )
    popup.dismiss(animation=False)
    await wait_for(lambda: screen_manager.no_payment_method_popup is None)


@pytest.mark.asyncio
async def test_no_payment_method_popup_blocks_insufficient_funds_top_up(app):
    popup = await _login_without_payment_method(app)
    popup.dismiss(animation=False)
    await wait_for(lambda: app.screenManager.no_payment_method_popup is None)
    await wait_for(lambda: not _no_payment_method_popups())

    app.screenManager.current_screen.ids.gambleOption.dispatch("on_release")
    assert app.screenManager.current == "wheelOfSnacksScreen"

    app.screenManager.current_screen.ids.spin_button.dispatch("on_release")
    await wait_for(
        lambda: app.screenManager.current_screen.insufficient_funds_popup is not None,
        message="insufficient funds popup did not open",
    )
    insufficient_popup = app.screenManager.current_screen.insufficient_funds_popup
    insufficient_popup.ids.topUpButton.dispatch("on_release")

    assert app.screenManager.current == "wheelOfSnacksScreen"
    assert app.screenManager.top_up_requestee is None
    popup = app.screenManager.no_payment_method_popup
    assert popup is not None
    await wait_for(
        lambda: popup in _no_payment_method_popups(),
        message="payment popup was not shown over the wheel screen",
    )
    popup.dismiss(animation=False)
    await wait_for(lambda: app.screenManager.no_payment_method_popup is None)


@pytest.mark.asyncio
async def test_no_payment_method_popup_set_up_payment_opens_settings(
    app_with_only_users,
):
    popup = await _login_without_payment_method(app_with_only_users)
    popup.ids.setPaymentMethodButton.dispatch("on_release")

    screen_manager = app_with_only_users.screenManager
    await wait_for(
        lambda: screen_manager.current == "editSystemSettingsScreen"
        and not getattr(screen_manager.transition, "is_active", False)
        and not _no_payment_method_popups(),
        message="settings screen did not open",
    )
    assert screen_manager.no_payment_method_popup is None

    settings_screen = screen_manager.get_screen("editSystemSettingsScreen")
    await wait_for(
        lambda: settings_screen.ids.settingsScrollView.scroll_y < 1.0,
        message="settings screen did not scroll to the payment row",
    )
    swish_input = settings_screen._payment_detail_row.ids.textInput
    assert swish_input.hint_text == "Enter number"
    assert swish_input.input_filter == "int"

    settings_screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for(
        lambda: screen_manager.current == "mainUserPage"
        and not getattr(screen_manager.transition, "is_active", False),
        message="back button did not return to the main screen",
    )


async def _open_payment_setup_from_payment_popup(app, payment_popup):
    await wait_for(
        lambda: payment_popup in _no_payment_method_popups(),
        message="payment popup was not attached to the window",
    )
    payment_popup.ids.setPaymentMethodButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "editSystemSettingsScreen")


async def _return_from_settings(app, screen_name):
    settings_screen = app.screenManager.get_screen("editSystemSettingsScreen")
    settings_screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, screen_name)


@pytest.mark.asyncio
async def test_buy_cart_survives_payment_setup_round_trip(app_on_buy_screen):
    app = app_on_buy_screen
    screen_manager = app.screenManager
    _disable_payment_method(app)
    buy_screen = screen_manager.current_screen
    snacks = {
        snack.snackName: snack for snack in screen_manager.database.getAllSnacks()
    }
    snack = snacks["Snack3"]
    assert snack.pricePerItem > screen_manager.getCurrentPatron().totalCredits

    buy_screen.itemClickedInInventory(snackId=snack.snackId)
    assert buy_screen.ids.shoppingCartTable.hasEntry(snack.snackId)

    buy_screen.ids.buyButton.dispatch("on_release")
    insufficient_popup = buy_screen.insufficient_funds_popup
    assert insufficient_popup is not None
    insufficient_popup.ids.topUpButton.dispatch("on_release")

    assert screen_manager.current == "buyScreen"
    assert screen_manager.top_up_requestee is None
    payment_popup = screen_manager.no_payment_method_popup
    assert payment_popup is not None
    await _open_payment_setup_from_payment_popup(app, payment_popup)
    await _return_from_settings(app, "buyScreen")

    cart_rows = [
        entry["entryContents"]
        for entry in buy_screen.ids.shoppingCartTable.ids["rw"].data
    ]
    assert cart_rows == [[snack.snackName, "1", f"{snack.pricePerItem:.2f}"]]
    inventory_rows = [
        entry["entryContents"] for entry in buy_screen.ids.inventoryTable.ids["rw"].data
    ]
    assert [snack.snackName, str(snack.quantity - 1), f"{snack.pricePerItem:.2f}"] in (
        inventory_rows
    )
    assert buy_screen.ids.totalPriceLabel.text == "Total price: 15.00 credits"


@pytest.mark.asyncio
async def test_buy_cart_stash_cleared_when_leaving_after_blocked_top_up(
    app_on_buy_screen,
):
    app = app_on_buy_screen
    screen_manager = app.screenManager
    _disable_payment_method(app)
    buy_screen = screen_manager.current_screen
    snacks = {
        snack.snackName: snack for snack in screen_manager.database.getAllSnacks()
    }
    snack = snacks["Snack3"]

    buy_screen.itemClickedInInventory(snackId=snack.snackId)
    buy_screen.ids.buyButton.dispatch("on_release")
    buy_screen.insufficient_funds_popup.ids.topUpButton.dispatch("on_release")
    payment_popup = screen_manager.no_payment_method_popup
    await wait_for(
        lambda: payment_popup in _no_payment_method_popups(),
        message="payment popup was not attached to the window",
    )

    payment_popup.ids.closeButton.dispatch("on_release")
    await wait_for(lambda: screen_manager.no_payment_method_popup is None)
    await wait_for(lambda: not _no_payment_method_popups())
    assert buy_screen.ids.shoppingCartTable.hasEntry(snack.snackId)

    buy_screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(screen_manager, "mainUserPage")
    screen_manager.current_screen.ids.buyOption.dispatch("on_release")
    await wait_for_screen(screen_manager, "buyScreen")

    assert buy_screen.snackStash == {}
    assert not buy_screen.ids.shoppingCartTable.hasEntry(snack.snackId)


@pytest.mark.asyncio
async def test_no_payment_method_popup_dismissed_on_auto_logout(app_with_only_users):
    await _login_without_payment_method(app_with_only_users)

    app_with_only_users.screenManager.auto_logout()
    await wait_for(
        lambda: app_with_only_users.screenManager.current == "splashScreen"
        and not getattr(
            app_with_only_users.screenManager.transition, "is_active", False
        ),
        message="auto logout did not reach splash screen",
    )

    assert app_with_only_users.screenManager.no_payment_method_popup is None
    assert not _no_payment_method_popups()

    app_with_only_users.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")
    await wait_for(
        lambda: app_with_only_users.screenManager.current == "mainUserPage"
        and app_with_only_users.screenManager.no_payment_method_popup is not None,
        message="popup did not reopen on login after auto logout",
    )
    popup = app_with_only_users.screenManager.no_payment_method_popup
    popup.dismiss(animation=False)
    await wait_for(
        lambda: app_with_only_users.screenManager.no_payment_method_popup is None
    )
