# pylint: disable=protected-access
import pytest
from kivy.core.window import Window

from app_types import Credits
from tests.helpers import find_popup, wait_for, wait_for_screen
from widgets.popups.errorMessagePopup import ErrorMessagePopup

from GuiApp.widgets.settingsManager import SettingName


@pytest.mark.asyncio
async def test_return_from_top_up_with_back_button(app_with_only_users):

    assert app_with_only_users.screenManager.current == "splashScreen"

    assert (
        app_with_only_users.screenManager.database.getPatronIdByCardId("123456789")
        is not None
    )

    app_with_only_users.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app_with_only_users.screenManager.current == "mainUserPage"

    app_with_only_users.screenManager.current_screen.ids.topUpOption.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpAmountScreen"

    app_with_only_users.screenManager.current_screen.ids.header.ids.backButton.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "mainUserPage"


@pytest.mark.asyncio
async def test_return_from_top_up_with_cancel_button(app_with_only_users):

    assert app_with_only_users.screenManager.current == "splashScreen"

    assert (
        app_with_only_users.screenManager.database.getPatronIdByCardId("123456789")
        is not None
    )

    app_with_only_users.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app_with_only_users.screenManager.current == "mainUserPage"

    app_with_only_users.screenManager.current_screen.ids.topUpOption.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpAmountScreen"

    app_with_only_users.screenManager.current_screen.ids.cancelButton.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "mainUserPage"


@pytest.mark.asyncio
async def test_no_amount_selected(app_with_only_users):

    assert app_with_only_users.screenManager.current == "splashScreen"

    assert (
        app_with_only_users.screenManager.database.getPatronIdByCardId("123456789")
        is not None
    )

    app_with_only_users.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app_with_only_users.screenManager.current == "mainUserPage"

    app_with_only_users.screenManager.current_screen.ids.topUpOption.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpAmountScreen"

    app_with_only_users.screenManager.current_screen.ids.continueButton.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpAmountScreen"


@pytest.mark.asyncio
async def test_less_than_one_amount_selected(app_with_only_users):

    assert app_with_only_users.screenManager.current == "splashScreen"

    assert (
        app_with_only_users.screenManager.database.getPatronIdByCardId("123456789")
        is not None
    )

    app_with_only_users.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app_with_only_users.screenManager.current == "mainUserPage"

    app_with_only_users.screenManager.current_screen.ids.topUpOption.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpAmountScreen"

    screen = app_with_only_users.screenManager.current_screen
    screen.ids.creditsToAdd.focus = True

    popup = screen.credit_input_popup

    assert popup is not None

    await wait_for(
        lambda: bool(popup.ids.textInput.ids.input._lines),
        message="virtual keyboard input was not initialised",
    )

    for key in ("0", ".", "9", "9"):
        popup.ids.virtualKeyboard.dispatch("on_key_up", key, *[])

    assert popup.ids.textInput.getText() == "0.99"

    popup.ids.virtualKeyboard.dispatch("on_key_up", "enter", *[])

    assert screen.ids.creditsToAdd.text == "0.99"

    assert screen.ids.creditsAfterwards.text == "0.99"

    screen.ids.continueButton.dispatch("on_release")

    # Does not proceed to payment screen
    assert app_with_only_users.screenManager.current == "topUpAmountScreen"


@pytest.mark.asyncio
async def test_negative_amount_selected(app_with_only_users):

    assert app_with_only_users.screenManager.current == "splashScreen"

    assert (
        app_with_only_users.screenManager.database.getPatronIdByCardId("123456789")
        is not None
    )

    app_with_only_users.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app_with_only_users.screenManager.current == "mainUserPage"

    app_with_only_users.screenManager.current_screen.ids.topUpOption.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpAmountScreen"

    app_with_only_users.screenManager.current_screen.ids.creditsToAdd.text = "-10.00"

    app_with_only_users.screenManager.current_screen.ids.continueButton.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpAmountScreen"


@pytest.mark.asyncio
async def test_nan_amount_selected(app_with_only_users):
    app = app_with_only_users

    app.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")
    assert app.screenManager.current == "mainUserPage"

    app.screenManager.current_screen.ids.topUpOption.dispatch("on_release")
    assert app.screenManager.current == "topUpAmountScreen"

    patron_id = app.screenManager.database.getPatronIdByCardId("123456789")
    original_credits = app.screenManager.database.getPatronData(patron_id).totalCredits

    screen = app.screenManager.current_screen
    screen.ids.creditsToAdd.text = "NaN"

    assert screen.ids.creditsAfterwards.text == f"{original_credits:.2f}"

    screen.ids.continueButton.dispatch("on_release")

    await wait_for(
        lambda: find_popup(ErrorMessagePopup) is not None,
        message="error popup did not open",
    )
    popup = find_popup(ErrorMessagePopup)
    assert popup.ids.errorMessagePopupLabel.text == "Credits must be a number"
    popup.dismiss(animation=False)

    assert app.screenManager.current == "topUpAmountScreen"
    assert (
        app.screenManager.database.getPatronData(patron_id).totalCredits
        == original_credits
    )


@pytest.mark.asyncio
async def test_return_from_payment_with_back_button(app_with_only_users):

    assert app_with_only_users.screenManager.current == "splashScreen"

    assert (
        app_with_only_users.screenManager.database.getPatronIdByCardId("123456789")
        is not None
    )

    app_with_only_users.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app_with_only_users.screenManager.current == "mainUserPage"

    app_with_only_users.screenManager.current_screen.ids.topUpOption.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpAmountScreen"

    app_with_only_users.screenManager.current_screen.ids.creditsToAdd.text = "10.00"

    app_with_only_users.screenManager.current_screen.ids.continueButton.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpPaymentScreen"

    app_with_only_users.screenManager.current_screen.ids.header.ids.backButton.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpAmountScreen"


@pytest.mark.asyncio
async def test_return_from_payment_with_cancel_button(app_with_only_users):

    assert app_with_only_users.screenManager.current == "splashScreen"

    assert (
        app_with_only_users.screenManager.database.getPatronIdByCardId("123456789")
        is not None
    )

    app_with_only_users.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app_with_only_users.screenManager.current == "mainUserPage"

    app_with_only_users.screenManager.current_screen.ids.topUpOption.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpAmountScreen"

    app_with_only_users.screenManager.current_screen.ids.creditsToAdd.text = "10.00"

    app_with_only_users.screenManager.current_screen.ids.continueButton.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpPaymentScreen"

    app_with_only_users.screenManager.current_screen.ids.cancelButton.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "mainUserPage"


@pytest.mark.asyncio
async def test_add_hundred_credits(app_with_only_users):

    assert app_with_only_users.screenManager.current == "splashScreen"

    assert (
        app_with_only_users.screenManager.database.getPatronIdByCardId("123456789")
        is not None
    )

    patron_id = app_with_only_users.screenManager.database.getPatronIdByCardId(
        "123456789"
    )

    patron_data = app_with_only_users.screenManager.database.getPatronData(patron_id)

    initial_credits = patron_data.totalCredits

    app_with_only_users.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app_with_only_users.screenManager.current == "mainUserPage"

    app_with_only_users.screenManager.current_screen.ids.topUpOption.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpAmountScreen"

    app_with_only_users.screenManager.current_screen.ids.creditsToAdd.text = "100.00"

    app_with_only_users.screenManager.current_screen.ids.continueButton.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpPaymentScreen"

    app_with_only_users.screenManager.current_screen.ids.confirmButton.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "mainUserPage"

    patron_data = app_with_only_users.screenManager.database.getPatronData(patron_id)

    assert patron_data.totalCredits == initial_credits + 100.0


@pytest.mark.asyncio
async def test_auto_logout_while_entering_amount(app_with_only_users):

    app_with_only_users.screenManager.settingsManager.set_setting_value(
        settingName=SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, value=True
    )

    app_with_only_users.screenManager.settingsManager.set_setting_value(
        settingName=SettingName.AUTO_LOGOUT_ON_IDLE_TIME, value=20
    )

    assert app_with_only_users.screenManager.current == "splashScreen"

    assert (
        app_with_only_users.screenManager.database.getPatronIdByCardId("123456789")
        is not None
    )

    app_with_only_users.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app_with_only_users.screenManager.current == "mainUserPage"

    app_with_only_users.screenManager.current_screen.ids.topUpOption.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpAmountScreen"

    app_with_only_users.screenManager.current_screen.ids.creditsToAdd.focus = True

    timer = app_with_only_users.screenManager.log_out_timer
    assert timer is not None
    timer.callback(0)

    assert app_with_only_users.screenManager.current == "splashScreen"

    assert (
        app_with_only_users.screenManager.get_screen(
            "topUpAmountScreen"
        ).credit_input_popup
        is None
    )


@pytest.mark.asyncio
async def test_return_from_top_up_amount_with_back_button_with_buy_screen_as_referee(
    app,
):

    assert app.screenManager.current == "splashScreen"

    assert app.screenManager.database.getPatronIdByCardId("123456789") is not None

    app.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app.screenManager.current == "mainUserPage"

    app.screenManager.current_screen.ids.buyOption.dispatch("on_release")

    assert app.screenManager.current == "buyScreen"

    snacks = app.screenManager.database.getAllSnacks()

    assert len(snacks) == 3

    snack = snacks[2]

    app.screenManager.current_screen.ids.inventoryTable.onEntryPressed(snack.snackId)

    app.screenManager.current_screen.ids.buyButton.dispatch("on_release")

    app.screenManager.current_screen.insufficient_funds_popup.ids.topUpButton.dispatch(
        "on_release"
    )

    assert app.screenManager.current == "topUpAmountScreen"

    app.screenManager.current_screen.ids.header.ids.backButton.dispatch("on_release")

    assert app.screenManager.current == "buyScreen"


@pytest.mark.asyncio
async def test_return_from_top_up_amount_with_cancel_button_with_buy_screen_as_referee(
    app,
):

    assert app.screenManager.current == "splashScreen"

    assert app.screenManager.database.getPatronIdByCardId("123456789") is not None

    app.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app.screenManager.current == "mainUserPage"

    app.screenManager.current_screen.ids.buyOption.dispatch("on_release")

    assert app.screenManager.current == "buyScreen"

    snacks = app.screenManager.database.getAllSnacks()

    assert len(snacks) == 3

    snack = snacks[2]

    app.screenManager.current_screen.ids.inventoryTable.onEntryPressed(snack.snackId)

    app.screenManager.current_screen.ids.buyButton.dispatch("on_release")

    app.screenManager.current_screen.insufficient_funds_popup.ids.topUpButton.dispatch(
        "on_release"
    )

    assert app.screenManager.current == "topUpAmountScreen"

    app.screenManager.current_screen.ids.cancelButton.dispatch("on_release")

    assert app.screenManager.current == "buyScreen"


@pytest.mark.asyncio
async def test_top_up_with_buy_screen_as_referee(
    app,
):

    assert app.screenManager.current == "splashScreen"

    assert app.screenManager.database.getPatronIdByCardId("123456789") is not None

    app.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    user_id = app.screenManager.database.getPatronIdByCardId("123456789")

    patron_data = app.screenManager.database.getPatronData(user_id)

    initial_credits = patron_data.totalCredits

    assert app.screenManager.current == "mainUserPage"

    app.screenManager.current_screen.ids.buyOption.dispatch("on_release")

    assert app.screenManager.current == "buyScreen"

    snacks = app.screenManager.database.getAllSnacks()

    assert len(snacks) == 3

    snack1 = snacks[0]
    snack2 = snacks[1]

    # We will buy two of snack1 and all of snack2, so calculate missing credits based on that
    missing_credits = Credits("0.00")
    missing_credits += snack1.pricePerItem * 2
    missing_credits += snack2.pricePerItem * snack2.quantity
    missing_credits -= patron_data.totalCredits

    # Add two of the first snack to the shopping cart
    assert snack1.quantity >= 2
    for _ in range(2):
        app.screenManager.current_screen.ids.inventoryTable.onEntryPressed(
            snack1.snackId
        )

    # Add all of snack2
    for _ in range(snack2.quantity):
        app.screenManager.current_screen.ids.inventoryTable.onEntryPressed(
            snack2.snackId
        )

    app.screenManager.current_screen.ids.buyButton.dispatch("on_release")

    app.screenManager.current_screen.insufficient_funds_popup.ids.topUpButton.dispatch(
        "on_release"
    )

    assert app.screenManager.current == "topUpAmountScreen"

    assert app.screenManager.current_screen.ids.creditsToAdd.text == str(
        f"{missing_credits:.2f}"
    )

    app.screenManager.current_screen.ids.continueButton.dispatch("on_release")

    assert app.screenManager.current == "topUpPaymentScreen"

    app.screenManager.current_screen.ids.confirmButton.dispatch("on_release")

    assert app.screenManager.current == "buyScreen"

    patron_data = app.screenManager.database.getPatronData(user_id)

    assert patron_data.totalCredits == initial_credits + missing_credits

    entries_in_shopping_cart_table = (
        app.screenManager.current_screen.ids.shoppingCartTable.ids.rw.data
    )

    # Originally added snacks should still be in shopping cart
    assert len(entries_in_shopping_cart_table) == 2
    assert entries_in_shopping_cart_table[0]["entryIdentifier"] == snack1.snackId
    assert entries_in_shopping_cart_table[0]["entryContents"][0] == snack1.snackName
    assert int(entries_in_shopping_cart_table[0]["entryContents"][1]) == 2

    assert entries_in_shopping_cart_table[1]["entryIdentifier"] == snack2.snackId
    assert entries_in_shopping_cart_table[1]["entryContents"][0] == snack2.snackName
    assert int(entries_in_shopping_cart_table[1]["entryContents"][1]) == snack2.quantity

    entries_in_inventory_table = (
        app.screenManager.current_screen.ids.inventoryTable.ids.rw.data
    )

    # Inventory should be updated correctly and remember reduced quantity
    assert app.screenManager.current_screen.ids.inventoryTable.hasEntry(snack1.snackId)
    assert not app.screenManager.current_screen.ids.inventoryTable.hasEntry(
        snack2.snackId
    )

    for entry in entries_in_inventory_table:
        if entry["entryIdentifier"] == snack1.snackId:
            assert int(entry["entryContents"][1]) == snack1.quantity - 2


@pytest.mark.asyncio
async def test_return_from_top_up_amount_with_back_button_with_wheel_of_snacks_screen_as_referee(
    app,
):

    assert app.screenManager.current == "splashScreen"

    assert app.screenManager.database.getPatronIdByCardId("123456789") is not None

    app.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app.screenManager.current == "mainUserPage"

    app.screenManager.current_screen.ids.gambleOption.dispatch("on_release")

    assert app.screenManager.current == "wheelOfSnacksScreen"

    app.screenManager.current_screen.ids.spin_button.dispatch("on_release")

    app.screenManager.current_screen.insufficient_funds_popup.ids.topUpButton.dispatch(
        "on_release"
    )

    assert app.screenManager.current == "topUpAmountScreen"

    app.screenManager.current_screen.ids.header.ids.backButton.dispatch("on_release")

    assert app.screenManager.current == "wheelOfSnacksScreen"


@pytest.mark.asyncio
async def test_return_from_top_up_amount_with_cancel_button_with_wheel_of_snacks_screen_as_referee(
    app,
):

    assert app.screenManager.current == "splashScreen"

    assert app.screenManager.database.getPatronIdByCardId("123456789") is not None

    app.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app.screenManager.current == "mainUserPage"

    app.screenManager.current_screen.ids.gambleOption.dispatch("on_release")

    assert app.screenManager.current == "wheelOfSnacksScreen"

    app.screenManager.current_screen.ids.spin_button.dispatch("on_release")

    app.screenManager.current_screen.insufficient_funds_popup.ids.topUpButton.dispatch(
        "on_release"
    )

    assert app.screenManager.current == "topUpAmountScreen"

    app.screenManager.current_screen.ids.cancelButton.dispatch("on_release")

    assert app.screenManager.current == "wheelOfSnacksScreen"


@pytest.mark.asyncio
async def test_top_up_with_wheel_of_snacks_screen_as_referee(
    app,
):

    assert app.screenManager.current == "splashScreen"

    assert app.screenManager.database.getPatronIdByCardId("123456789") is not None

    app.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")

    assert app.screenManager.current == "mainUserPage"

    app.screenManager.current_screen.ids.gambleOption.dispatch("on_release")

    assert app.screenManager.current == "wheelOfSnacksScreen"

    snacks_in_inventory = app.screenManager.database.getAllSnacks()
    total_cost_of_snacks = sum(s.pricePerItem for s in snacks_in_inventory)
    cost_to_gamble = total_cost_of_snacks / len(snacks_in_inventory)

    current_patron = app.screenManager.getCurrentPatron()
    missing_credits = cost_to_gamble - current_patron.totalCredits
    assert missing_credits > 0  # Ensure some credits are missing

    app.screenManager.current_screen.ids.spin_button.dispatch("on_release")

    app.screenManager.current_screen.insufficient_funds_popup.ids.topUpButton.dispatch(
        "on_release"
    )

    assert app.screenManager.current == "topUpAmountScreen"

    assert app.screenManager.current_screen.ids.creditsToAdd.text == str(
        f"{missing_credits:.2f}"
    )

    app.screenManager.current_screen.ids.continueButton.dispatch("on_release")

    assert app.screenManager.current == "topUpPaymentScreen"

    app.screenManager.current_screen.ids.confirmButton.dispatch("on_release")

    assert app.screenManager.current == "wheelOfSnacksScreen"

    current_patron = app.screenManager.getCurrentPatron()
    assert current_patron.totalCredits >= cost_to_gamble


@pytest.mark.asyncio
async def test_virtual_keyboard_does_not_double_characters(app_with_only_users):
    """Verify that pressing a single key produces exactly one character
    (regression test: on_key_up was double-bound, causing "5"→"55")."""

    # Navigate to top-up amount screen
    app_with_only_users.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")
    assert app_with_only_users.screenManager.current == "mainUserPage"

    app_with_only_users.screenManager.current_screen.ids.topUpOption.dispatch(
        "on_release"
    )

    assert app_with_only_users.screenManager.current == "topUpAmountScreen"

    # Focus the creditsToAdd field → opens the virtual keyboard popup
    screen = app_with_only_users.screenManager.current_screen
    screen.ids.creditsToAdd.focus = True
    popup = screen.credit_input_popup
    assert popup is not None

    await wait_for(
        lambda: bool(popup.ids.textInput.ids.input._lines),
        message="virtual keyboard input was not initialised",
    )

    vkb = popup.ids.virtualKeyboard

    # Press "5" once — should insert exactly one "5"
    vkb.dispatch("on_key_up", "5", *[])
    assert (
        popup.ids.textInput.getText() == "5"
    ), f"Expected '5' after one press, got '{popup.ids.textInput.getText()}'"

    # Press "0" once — should append, giving "50"
    vkb.dispatch("on_key_up", "0", *[])
    assert (
        popup.ids.textInput.getText() == "50"
    ), f"Expected '50' after two presses, got '{popup.ids.textInput.getText()}'"

    # Press "." then "0" "0" — should give "50.00"
    vkb.dispatch("on_key_up", ".", *[])
    vkb.dispatch("on_key_up", "0", *[])
    vkb.dispatch("on_key_up", "0", *[])
    assert (
        popup.ids.textInput.getText() == "50.00"
    ), f"Expected '50.00', got '{popup.ids.textInput.getText()}'"

    # Dismiss the popup and verify the amount is transferred correctly
    vkb.dispatch("on_key_up", "enter", *[])
    assert screen.ids.creditsToAdd.text == "50.00"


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
    assert popup.ids.cancelButton.text == "Close"
    popup.ids.cancelButton.dispatch("on_release")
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
    popup.ids.cancelButton.dispatch("on_release")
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

    payment_popup.ids.cancelButton.dispatch("on_release")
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
