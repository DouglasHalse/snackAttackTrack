import pytest

from tests.helpers import wait_for_screen


async def login(app):
    app.screenManager.RFIDReader.triggerFakeRead(card_id="555555555")
    await wait_for_screen(app.screenManager, "mainUserPage")


@pytest.mark.asyncio
async def test_profile_back_button_returns_to_main_user_page(app):
    """Test that the back button on the profile screen returns to mainUserPage."""

    await login(app)

    app.screenManager.current_screen.ids.profileOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "profileScreen")

    app.screenManager.current_screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "mainUserPage")
