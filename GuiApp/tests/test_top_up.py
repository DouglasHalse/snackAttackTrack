# pylint: disable=protected-access
import pytest

from app_types import Credits, TransactionType
from tests.helpers import assert_error_popup_message, wait_for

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

    await assert_error_popup_message("Credits must be a valid number")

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

    await assert_error_popup_message("Minimum amount is 1.00 credits")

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

    await assert_error_popup_message("Credits cannot be negative")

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

    await assert_error_popup_message("Credits must be a valid number")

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


@pytest.mark.asyncio
async def test_duplicate_top_up_confirm_credits_once(app_on_buy_screen):
    app = app_on_buy_screen
    sm = app.screenManager
    db = sm.database
    db.addSnack("LastSnack", 1, "TestImage1", Credits("25.00"))
    last_snack = next(s for s in db.getAllSnacks() if s.snackName == "LastSnack")

    screen = sm.current_screen
    screen.ids.cancelButton.dispatch("on_release")
    sm.current_screen.ids.buyOption.dispatch("on_release")
    screen = sm.current_screen
    screen.itemClickedInInventory(snackId=last_snack.snackId)
    screen.ids.buyButton.dispatch("on_release")
    screen.insufficient_funds_popup.ids.topUpButton.dispatch("on_release")
    assert sm.current == "topUpAmountScreen"
    assert sm.current_screen.ids.creditsToAdd.text == "14.00"
    sm.current_screen.ids.continueButton.dispatch("on_release")
    assert sm.current == "topUpPaymentScreen"

    payment_screen = sm.current_screen
    payment_screen.ids.confirmButton.dispatch("on_release")
    payment_screen.ids.confirmButton.dispatch("on_release")

    assert sm.current == "buyScreen"
    patron = sm.getCurrentPatron()
    assert db.getPatronData(patron.patronId).totalCredits == Credits("25.00")
    top_ups = [
        t
        for t in db.getTransactions(patron.patronId)
        if t.transactionType == TransactionType.TOP_UP
    ]
    assert len(top_ups) == 1
    assert top_ups[0].amountBeforeTransaction == Credits("11.00")
    assert top_ups[0].amountAfterTransaction == Credits("25.00")
