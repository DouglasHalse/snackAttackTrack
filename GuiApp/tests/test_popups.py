"""Tests for the added-snack price, removal-reason and credits-animation popups."""

# pylint: disable=redefined-outer-name
import pytest
from kivy.clock import Clock
from kivy.core.window import Window

from app_types import Credits, LostSnackReason
from tests.helpers import wait_for, wait_until_stable
from widgets.popups import creditsAnimationPopup as credits_animation_module
from widgets.popups.addedSnackPricePopup import AddedSnackPricePopup
from widgets.popups.creditsAnimationPopup import CreditsAnimationPopup
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.removalReasonPopup import RemovalReasonPopup
from widgets.popups.removeConfirmationPopup import RemoveConfirmationPopup


def find_popup(popup_class):
    return next(
        (child for child in Window.children if isinstance(child, popup_class)), None
    )


async def open_popup(popup):
    popup.open()
    await wait_until_stable(lambda: popup.parent is not None and popup.height, frames=2)
    return popup


def close_popup(popup):
    popup.dismiss(animation=False, force=True)


@pytest.mark.asyncio
async def test_added_snack_price_popup_cancel_dispatches_canceled_and_dismisses(
    app_with_nothing,
):
    popup = await open_popup(AddedSnackPricePopup())
    canceled = []
    popup.bind(on_canceled=lambda *args: canceled.append(True))

    popup.ids.cancelButton.dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")

    assert canceled == [True]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("price_text", "expected_message"),
    [
        ("abc", "Price must be a valid number"),
        ("NaN", "Price must be a valid number"),
        ("-1.00", "Price cannot be negative"),
        ("0", "Price cannot be 0"),
    ],
)
async def test_added_snack_price_popup_rejects_invalid_price(
    app_with_nothing, price_text, expected_message
):
    popup = await open_popup(AddedSnackPricePopup())
    selections = []
    popup.bind(on_selection=lambda *args: selections.append(args))
    popup.ids.priceInput.setText(price_text)

    popup.ids.confirmButton.dispatch("on_release")
    await wait_for(
        lambda: find_popup(ErrorMessagePopup) is not None,
        message="error popup did not open",
    )
    error_popup = find_popup(ErrorMessagePopup)

    assert error_popup.ids.errorMessagePopupLabel.text == expected_message
    assert popup.parent is not None
    assert not selections

    close_popup(error_popup)
    close_popup(popup)


@pytest.mark.asyncio
async def test_added_snack_price_popup_valid_price_dispatches_selection(
    app_with_nothing,
):
    popup = await open_popup(AddedSnackPricePopup())
    selected_prices = []
    popup.bind(on_selection=lambda _instance, price: selected_prices.append(price))
    popup.ids.priceInput.setText("12.50")

    popup.ids.confirmButton.dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")

    assert selected_prices == [Credits("12.50")]
    assert find_popup(ErrorMessagePopup) is None


@pytest.mark.asyncio
async def test_removal_reason_popup_expired_dispatches_selection(app_with_nothing):
    popup = await open_popup(RemovalReasonPopup())
    reasons = []
    popup.bind(on_selection=lambda _instance, reason: reasons.append(reason))

    popup.ids.expiredButton.dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")

    assert reasons == [LostSnackReason.EXPIRED]


@pytest.mark.asyncio
async def test_removal_reason_popup_cancel_dispatches_canceled_and_dismisses(
    app_with_nothing,
):
    popup = await open_popup(RemovalReasonPopup())
    canceled = []
    popup.bind(on_canceled=lambda *args: canceled.append(True))

    popup.ids.cancelButton.dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")

    assert canceled == [True]


@pytest.mark.asyncio
async def test_removal_reason_popup_dispatches_selection_once(app_with_nothing):
    popup = await open_popup(RemovalReasonPopup())
    reasons = []
    popup.bind(on_selection=lambda _instance, reason: reasons.append(reason))

    popup.ids.damagedButton.dispatch("on_release")
    popup.ids.damagedButton.dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")

    assert reasons == [LostSnackReason.DAMAGED]

    canceled = []
    popup.bind(on_canceled=lambda *args: canceled.append(True))
    await open_popup(popup)
    popup.ids.cancelButton.dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")

    assert canceled == [True]


@pytest.mark.asyncio
async def test_added_snack_price_popup_dispatches_selection_once(app_with_nothing):
    popup = await open_popup(AddedSnackPricePopup())
    selected_prices = []
    popup.bind(on_selection=lambda _instance, price: selected_prices.append(price))
    popup.ids.priceInput.setText("12.50")

    popup.ids.confirmButton.dispatch("on_release")
    popup.ids.confirmButton.dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")

    assert selected_prices == [Credits("12.50")]


@pytest.mark.asyncio
async def test_added_snack_price_popup_allows_retry_after_invalid_price(
    app_with_nothing,
):
    popup = await open_popup(AddedSnackPricePopup())
    selected_prices = []
    popup.bind(on_selection=lambda _instance, price: selected_prices.append(price))
    popup.ids.priceInput.setText("-1")

    popup.ids.confirmButton.dispatch("on_release")
    await wait_for(
        lambda: find_popup(ErrorMessagePopup) is not None,
        message="error popup did not open",
    )
    error_popup = find_popup(ErrorMessagePopup)
    close_popup(error_popup)

    popup.ids.priceInput.setText("3.00")
    popup.ids.confirmButton.dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")

    assert selected_prices == [Credits("3.00")]


@pytest.mark.asyncio
async def test_remove_confirmation_popup_dispatches_handlers_once(app_with_nothing):
    removed = []
    canceled = []
    popup = await open_popup(RemoveConfirmationPopup(question_text="Remove?"))
    popup.bind(
        on_removed=lambda *args: removed.append(True),
        on_canceled=lambda *args: canceled.append(True),
    )

    popup.remove_button_pressed()
    popup.remove_button_pressed()

    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")
    assert removed == [True]
    assert not canceled

    canceled = []
    removed = []
    popup = await open_popup(RemoveConfirmationPopup(question_text="Cancel?"))
    popup.bind(
        on_removed=lambda *args: removed.append(True),
        on_canceled=lambda *args: canceled.append(True),
    )

    popup.cancel_button_pressed()
    popup.cancel_button_pressed()

    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")
    assert canceled == [True]
    assert not removed


@pytest.mark.asyncio
async def test_credits_animation_popup_shows_initial_credits(app_with_nothing):
    popup = CreditsAnimationPopup(
        title="Thank you!",
        creditsBefore=Credits("10.00"),
        creditsAfter=Credits("20.00"),
    )

    assert popup.ids.titleLabel.text == "Thank you!"
    assert popup.ids.creditsLabel.text == "Your credits: \n10.00"

    Clock.unschedule(popup.updateCredits)


@pytest.mark.asyncio
async def test_credits_animation_popup_waits_before_starting(
    app_with_nothing, monkeypatch
):
    now = [1000.0]
    monkeypatch.setattr(credits_animation_module, "monotonic", lambda: now[0])
    popup = await open_popup(
        CreditsAnimationPopup(
            title="Wait",
            creditsBefore=Credits("10.00"),
            creditsAfter=Credits("20.00"),
        )
    )

    popup.updateCredits(0)

    assert popup.ids.creditsLabel.text == "Your credits: \n10.00"
    assert popup.parent is not None
    Clock.unschedule(popup.updateCredits)
    close_popup(popup)


@pytest.mark.asyncio
async def test_credits_animation_popup_interpolates_credits(
    app_with_nothing, monkeypatch
):
    now = [1000.0]
    monkeypatch.setattr(credits_animation_module, "monotonic", lambda: now[0])
    popup = await open_popup(
        CreditsAnimationPopup(
            title="Interpolate",
            creditsBefore=Credits("10.00"),
            creditsAfter=Credits("20.00"),
        )
    )

    now[0] += 2.0  # 1.0 s elapsed: halfway through the 2.0 s animation
    popup.updateCredits(0)

    assert popup.ids.creditsLabel.text == "Your credits: \n15.00"
    assert popup.parent is not None
    Clock.unschedule(popup.updateCredits)
    close_popup(popup)


@pytest.mark.asyncio
async def test_credits_animation_popup_finishes_and_dismisses(
    app_with_nothing, monkeypatch
):
    now = [1000.0]
    monkeypatch.setattr(credits_animation_module, "monotonic", lambda: now[0])
    popup = CreditsAnimationPopup(
        title="Finish",
        creditsBefore=Credits("10.00"),
        creditsAfter=Credits("20.00"),
    )
    popup.postAnimationTime = 0.05
    await open_popup(popup)
    popup.updateCredits(0)
    assert popup.ids.creditsLabel.text == "Your credits: \n10.00"

    now[0] += 4.0  # 3.0 s elapsed: past the 2.0 s animation
    popup.updateCredits(0)

    assert popup.ids.creditsLabel.text == "Your credits: \n20.00"
    # Rewind the clock to mid-animation: a still-scheduled interval would
    # overwrite the final value before the dismiss fires.
    now[0] -= 3.0
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")
    assert popup.ids.creditsLabel.text == "Your credits: \n20.00"
