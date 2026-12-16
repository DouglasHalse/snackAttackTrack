"""Tests for the top-up amount screen input widgets."""

import pytest

from tests.helpers import FakeTouch


@pytest.mark.asyncio
async def test_touching_credits_to_add_opens_input_popup(app_with_only_users):
    app = app_with_only_users
    app.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")
    app.screenManager.current_screen.ids.topUpOption.dispatch("on_release")
    screen = app.screenManager.current_screen
    credits_to_add = screen.ids.creditsToAdd

    touch = FakeTouch(credits_to_add.center_x, credits_to_add.center_y)
    assert credits_to_add.on_touch_down(touch) is True
    assert credits_to_add.focus is True
    assert screen.credit_input_popup is not None
    screen.credit_input_popup.dismiss(animation=False)
