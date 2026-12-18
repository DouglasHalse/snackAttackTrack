import pytest

from app_types import Credits
from tests.helpers import find_popup, wait_for
from widgets.popups.errorMessagePopup import ErrorMessagePopup


@pytest.mark.asyncio
async def test_return_from_add_snack_with_back_button(app_on_add_snack_screen):
    assert app_on_add_snack_screen.screenManager.current == "addSnackScreen"

    app_on_add_snack_screen.screenManager.current_screen.ids.header.ids.backButton.dispatch(
        "on_release"
    )

    assert app_on_add_snack_screen.screenManager.current == "editSnacksScreen"


@pytest.mark.asyncio
async def test_return_from_add_snack_with_cancel_button(app_on_add_snack_screen):
    assert app_on_add_snack_screen.screenManager.current == "addSnackScreen"

    app_on_add_snack_screen.screenManager.current_screen.ids.cancelButton.dispatch(
        "on_release"
    )
    assert app_on_add_snack_screen.screenManager.current == "editSnacksScreen"


@pytest.mark.asyncio
async def test_add_snack(app_on_add_snack_screen):

    snack_ids_before_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    app_on_add_snack_screen.screenManager.current_screen.ids.snackNameInput.setText(
        "Chips"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackQuantityInput.setText(
        "10"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackPriceInput.setText(
        "15.00"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackFeeInput.setText(
        "5.00%"
    )

    app_on_add_snack_screen.screenManager.current_screen.ids.confirmButton.dispatch(
        "on_release"
    )

    assert app_on_add_snack_screen.screenManager.current == "editSnacksScreen"

    snack_ids_after_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    new_snacks = [
        snack_id
        for snack_id in snack_ids_after_adding
        if snack_id not in snack_ids_before_adding
    ]

    assert len(new_snacks) == 1
    added_snack_id = new_snacks[0]
    added_snack = app_on_add_snack_screen.screenManager.database.getSnack(
        added_snack_id
    )
    assert added_snack.snackName == "Chips"
    assert added_snack.quantity == 10
    assert added_snack.pricePerItem == Credits("15.00") * 1.05 / 10
    assert added_snack.imageID == "None"


@pytest.mark.asyncio
async def test_try_add_empty_name(app_on_add_snack_screen):

    snack_ids_before_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    app_on_add_snack_screen.screenManager.current_screen.ids.snackNameInput.setText("")
    app_on_add_snack_screen.screenManager.current_screen.ids.snackQuantityInput.setText(
        "10"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackPriceInput.setText(
        "15.00"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackFeeInput.setText(
        "5.00%"
    )

    app_on_add_snack_screen.screenManager.current_screen.ids.confirmButton.dispatch(
        "on_release"
    )

    assert app_on_add_snack_screen.screenManager.current == "addSnackScreen"

    snack_ids_after_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    assert snack_ids_before_adding == snack_ids_after_adding


@pytest.mark.asyncio
async def test_try_add_zero_price(app_on_add_snack_screen):

    snack_ids_before_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    app_on_add_snack_screen.screenManager.current_screen.ids.snackNameInput.setText(
        "Chips"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackQuantityInput.setText(
        "10"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackPriceInput.setText(
        "0.00"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackFeeInput.setText(
        "5.00%"
    )

    app_on_add_snack_screen.screenManager.current_screen.ids.confirmButton.dispatch(
        "on_release"
    )

    assert app_on_add_snack_screen.screenManager.current == "addSnackScreen"

    snack_ids_after_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    assert snack_ids_before_adding == snack_ids_after_adding


@pytest.mark.asyncio
async def test_try_add_negative_price(app_on_add_snack_screen):

    snack_ids_before_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    app_on_add_snack_screen.screenManager.current_screen.ids.snackNameInput.setText(
        "Chips"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackQuantityInput.setText(
        "10"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackPriceInput.setText(
        "-10.00"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackFeeInput.setText(
        "5.00%"
    )

    app_on_add_snack_screen.screenManager.current_screen.ids.confirmButton.dispatch(
        "on_release"
    )

    assert app_on_add_snack_screen.screenManager.current == "addSnackScreen"

    snack_ids_after_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    assert snack_ids_before_adding == snack_ids_after_adding


@pytest.mark.asyncio
async def test_try_add_negative_fee(app_on_add_snack_screen):

    snack_ids_before_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    app_on_add_snack_screen.screenManager.current_screen.ids.snackNameInput.setText(
        "Chips"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackQuantityInput.setText(
        "10"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackPriceInput.setText(
        "10.00"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackFeeInput.setText(
        "-5.00%"
    )

    app_on_add_snack_screen.screenManager.current_screen.ids.confirmButton.dispatch(
        "on_release"
    )

    assert app_on_add_snack_screen.screenManager.current == "addSnackScreen"

    snack_ids_after_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    assert snack_ids_before_adding == snack_ids_after_adding


@pytest.mark.asyncio
async def test_try_add_zero_quantity(app_on_add_snack_screen):

    snack_ids_before_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    app_on_add_snack_screen.screenManager.current_screen.ids.snackNameInput.setText(
        "Chips"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackQuantityInput.setText(
        "0"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackPriceInput.setText(
        "15.00"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackFeeInput.setText(
        "5.00%"
    )

    app_on_add_snack_screen.screenManager.current_screen.ids.confirmButton.dispatch(
        "on_release"
    )

    assert app_on_add_snack_screen.screenManager.current == "addSnackScreen"

    snack_ids_after_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    assert snack_ids_before_adding == snack_ids_after_adding


@pytest.mark.asyncio
async def test_update_text_non_numeric_fee_defaults_to_zero(
    app_on_add_snack_screen,
):
    screen = app_on_add_snack_screen.screenManager.current_screen

    screen.ids.snackNameInput.setText("Chips")
    screen.ids.snackQuantityInput.setText("10")
    screen.ids.snackPriceInput.setText("15.00")
    screen.ids.snackFeeInput.setText("not a number")

    assert screen.ids.purchaseFeeLabel.text == "including fee of 0.00%"
    assert screen.ids.numberOfItemsLabel.text == "10 of Chips"
    assert screen.ids.pricePerItemLabel.text == "1.50 credits per item"


@pytest.mark.asyncio
async def test_try_add_non_integer_quantity(app_on_add_snack_screen):
    screen = app_on_add_snack_screen.screenManager.current_screen
    snack_ids_before_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    screen.ids.snackNameInput.setText("Chips")
    screen.ids.snackQuantityInput.setText("ten")
    screen.ids.snackPriceInput.setText("15.00")
    screen.ids.snackFeeInput.setText("5.00%")
    screen.ids.confirmButton.dispatch("on_release")

    await wait_for(
        lambda: find_popup(ErrorMessagePopup) is not None,
        message="error popup did not open",
    )
    popup = find_popup(ErrorMessagePopup)
    assert popup.ids.errorMessagePopupLabel.text == "Quantity must be a number"
    popup.dismiss(animation=False)

    assert app_on_add_snack_screen.screenManager.current == "addSnackScreen"
    snack_ids_after_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]
    assert snack_ids_before_adding == snack_ids_after_adding


@pytest.mark.asyncio
async def test_try_add_non_numeric_price(app_on_add_snack_screen):
    screen = app_on_add_snack_screen.screenManager.current_screen
    snack_ids_before_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    screen.ids.snackNameInput.setText("Chips")
    screen.ids.snackQuantityInput.setText("10")
    screen.ids.snackPriceInput.setText("abc")
    screen.ids.snackFeeInput.setText("5.00%")
    screen.ids.confirmButton.dispatch("on_release")

    await wait_for(
        lambda: find_popup(ErrorMessagePopup) is not None,
        message="error popup did not open",
    )
    popup = find_popup(ErrorMessagePopup)
    assert popup.ids.errorMessagePopupLabel.text == "Price must be a valid number"
    popup.dismiss(animation=False)

    assert app_on_add_snack_screen.screenManager.current == "addSnackScreen"
    snack_ids_after_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]
    assert snack_ids_before_adding == snack_ids_after_adding


@pytest.mark.asyncio
async def test_try_add_nan_price_rejected(app_on_add_snack_screen):
    screen = app_on_add_snack_screen.screenManager.current_screen
    snack_ids_before_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    screen.ids.snackNameInput.setText("Chips")
    screen.ids.snackQuantityInput.setText("10")
    screen.ids.snackPriceInput.setText("NaN")
    screen.ids.snackFeeInput.setText("5.00%")
    screen.ids.confirmButton.dispatch("on_release")

    await wait_for(
        lambda: find_popup(ErrorMessagePopup) is not None,
        message="error popup did not open",
    )
    popup = find_popup(ErrorMessagePopup)
    assert popup.ids.errorMessagePopupLabel.text == "Price must be a valid number"
    popup.dismiss(animation=False)

    assert app_on_add_snack_screen.screenManager.current == "addSnackScreen"
    snack_ids_after_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]
    assert snack_ids_before_adding == snack_ids_after_adding


@pytest.mark.asyncio
@pytest.mark.parametrize("fee_text", ["nan", "inf"])
async def test_try_add_non_finite_fee_rejected(app_on_add_snack_screen, fee_text):
    screen = app_on_add_snack_screen.screenManager.current_screen
    snack_ids_before_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    screen.ids.snackNameInput.setText("Chips")
    screen.ids.snackQuantityInput.setText("10")
    screen.ids.snackPriceInput.setText("15.00")
    screen.ids.snackFeeInput.setText(f"{fee_text}%")
    screen.ids.confirmButton.dispatch("on_release")

    await wait_for(
        lambda: find_popup(ErrorMessagePopup) is not None,
        message="error popup did not open",
    )
    popup = find_popup(ErrorMessagePopup)
    assert popup.ids.errorMessagePopupLabel.text == "Fee must be a number"
    popup.dismiss(animation=False)

    assert app_on_add_snack_screen.screenManager.current == "addSnackScreen"
    snack_ids_after_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]
    assert snack_ids_before_adding == snack_ids_after_adding


@pytest.mark.asyncio
async def test_update_text_nan_price_resets_price_preview(app_on_add_snack_screen):
    screen = app_on_add_snack_screen.screenManager.current_screen

    screen.ids.snackNameInput.setText("Chips")
    screen.ids.snackFeeInput.setText("0.00%")
    screen.ids.snackQuantityInput.setText("10")
    screen.ids.snackPriceInput.setText("NaN")

    assert screen.ids.numberOfItemsLabel.text == "10 of Chips"
    assert screen.ids.pricePerItemLabel.text == "0.00 credits per item"


@pytest.mark.asyncio
@pytest.mark.parametrize("fee_text", ["nan", "inf"])
async def test_update_text_non_finite_fee_defaults_to_zero(
    app_on_add_snack_screen, fee_text
):
    screen = app_on_add_snack_screen.screenManager.current_screen

    screen.ids.snackNameInput.setText("Chips")
    screen.ids.snackQuantityInput.setText("10")
    screen.ids.snackPriceInput.setText("15.00")
    screen.ids.snackFeeInput.setText(f"{fee_text}%")

    assert screen.ids.purchaseFeeLabel.text == "including fee of 0.00%"
    assert screen.ids.pricePerItemLabel.text == "1.50 credits per item"


@pytest.mark.asyncio
async def test_try_add_non_numeric_fee_shows_error(app_on_add_snack_screen):
    screen = app_on_add_snack_screen.screenManager.current_screen
    snack_ids_before_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    screen.ids.snackNameInput.setText("Chips")
    screen.ids.snackQuantityInput.setText("10")
    screen.ids.snackPriceInput.setText("15.00")
    screen.ids.snackFeeInput.setText("abc")
    screen.ids.confirmButton.dispatch("on_release")

    await wait_for(
        lambda: find_popup(ErrorMessagePopup) is not None,
        message="error popup did not open",
    )
    popup = find_popup(ErrorMessagePopup)
    assert popup.ids.errorMessagePopupLabel.text == "Fee must be a number"
    popup.dismiss(animation=False)

    assert app_on_add_snack_screen.screenManager.current == "addSnackScreen"
    snack_ids_after_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]
    assert snack_ids_before_adding == snack_ids_after_adding


@pytest.mark.asyncio
async def test_update_text_negative_quantity_resets_preview(app_on_add_snack_screen):
    screen = app_on_add_snack_screen.screenManager.current_screen

    screen.ids.snackNameInput.setText("Chips")
    screen.ids.snackFeeInput.setText("0.00%")
    screen.ids.snackQuantityInput.setText("10")
    screen.ids.snackPriceInput.setText("15.00")
    assert screen.ids.numberOfItemsLabel.text == "10 of Chips"
    assert screen.ids.pricePerItemLabel.text == "1.50 credits per item"

    screen.ids.snackQuantityInput.setText("-10")

    assert screen.ids.numberOfItemsLabel.text == "? of ?"
    assert screen.ids.pricePerItemLabel.text == "0.00 credits per item"


@pytest.mark.asyncio
async def test_update_text_invalid_quantity_resets_preview(app_on_add_snack_screen):
    screen = app_on_add_snack_screen.screenManager.current_screen

    screen.ids.snackNameInput.setText("Chips")
    screen.ids.snackFeeInput.setText("0.00%")
    screen.ids.snackQuantityInput.setText("10")
    screen.ids.snackPriceInput.setText("15.00")
    assert screen.ids.numberOfItemsLabel.text == "10 of Chips"
    assert screen.ids.pricePerItemLabel.text == "1.50 credits per item"

    screen.ids.snackQuantityInput.setText("ten")

    assert screen.ids.numberOfItemsLabel.text == "? of ?"
    assert screen.ids.pricePerItemLabel.text == "0.00 credits per item"


@pytest.mark.asyncio
async def test_update_text_invalid_price_resets_price_preview(app_on_add_snack_screen):
    screen = app_on_add_snack_screen.screenManager.current_screen

    screen.ids.snackNameInput.setText("Chips")
    screen.ids.snackFeeInput.setText("0.00%")
    screen.ids.snackQuantityInput.setText("10")
    screen.ids.snackPriceInput.setText("15.00")
    assert screen.ids.numberOfItemsLabel.text == "10 of Chips"
    assert screen.ids.pricePerItemLabel.text == "1.50 credits per item"

    screen.ids.snackPriceInput.setText("abc")

    assert screen.ids.numberOfItemsLabel.text == "10 of Chips"
    assert screen.ids.pricePerItemLabel.text == "0.00 credits per item"


@pytest.mark.asyncio
async def test_try_add_negative_quantity(app_on_add_snack_screen):

    snack_ids_before_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    app_on_add_snack_screen.screenManager.current_screen.ids.snackNameInput.setText(
        "Chips"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackQuantityInput.setText(
        "-10"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackPriceInput.setText(
        "15.00"
    )
    app_on_add_snack_screen.screenManager.current_screen.ids.snackFeeInput.setText(
        "5.00%"
    )

    app_on_add_snack_screen.screenManager.current_screen.ids.confirmButton.dispatch(
        "on_release"
    )

    assert app_on_add_snack_screen.screenManager.current == "addSnackScreen"

    snack_ids_after_adding = [
        snack.snackId
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
    ]

    assert snack_ids_before_adding == snack_ids_after_adding


@pytest.mark.asyncio
async def test_fee_input_uses_percentage_widget(app_on_add_snack_screen):
    screen = app_on_add_snack_screen.screenManager.current_screen
    fee_input = screen.ids.snackFeeInput

    assert fee_input.getText() == "5.00%"
    assert screen.ids.purchaseFeeLabel.text == "including fee of 5.00%"

    fee_input.clearText()
    for digit in "1237":
        fee_input.insertText(digit)

    assert fee_input.getText() == "12.37%"
    assert screen.ids.purchaseFeeLabel.text == "including fee of 12.37%"

    screen.ids.snackNameInput.setText("Chips")
    screen.ids.snackQuantityInput.setText("10")
    screen.ids.snackPriceInput.setText("15.00")
    assert screen.ids.pricePerItemLabel.text == "1.69 credits per item"


@pytest.mark.asyncio
async def test_add_snack_with_typed_percentage_fee(app_on_add_snack_screen):
    screen = app_on_add_snack_screen.screenManager.current_screen
    fee_input = screen.ids.snackFeeInput
    fee_input.clearText()
    for digit in "1250":
        fee_input.insertText(digit)
    assert fee_input.getText() == "12.50%"

    screen.ids.snackNameInput.setText("Chips")
    screen.ids.snackQuantityInput.setText("10")
    screen.ids.snackPriceInput.setText("15.00")
    screen.ids.confirmButton.dispatch("on_release")

    assert app_on_add_snack_screen.screenManager.current == "editSnacksScreen"
    added_snack = next(
        snack
        for snack in app_on_add_snack_screen.screenManager.database.getAllSnacks()
        if snack.snackName == "Chips"
    )
    assert added_snack.pricePerItem == Credits("1.69")
