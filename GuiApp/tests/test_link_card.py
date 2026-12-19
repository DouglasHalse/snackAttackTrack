# pylint: disable=redefined-outer-name,protected-access
"""Tests for the link-card flow and its confirmation popup."""

import pytest
from kivy.core.window import Window

from app_types import Credits, UserData, presentableFullName
from tests.helpers import wait_for, wait_for_screen
from widgets.popups.createUserOrLinkCardPopup import CreateUserOrLinkCardPopup
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.linkCardConfirmationPopup import LinkCardConfirmationPopup


def find_popup(popup_class):
    return next(
        (child for child in Window.children if isinstance(child, popup_class)), None
    )


def make_patron(employee_id=""):
    return UserData(1, "First", "Last", employee_id, Credits("0.00"))


def users_table_rows(screen):
    return {
        entry["entryIdentifier"]: entry["entryContents"]
        for entry in screen.ids.usersTable.ids["rw"].data
    }


async def open_create_or_link_popup(app, card_id="7777777"):
    app.screenManager.RFIDReader.triggerFakeRead(card_id=card_id)
    popup = app.screenManager.current_screen.create_or_link_card_popup
    assert isinstance(popup, CreateUserOrLinkCardPopup)
    return popup


async def goto_link_card_screen(app, card_id="7777777"):
    popup = await open_create_or_link_popup(app, card_id)
    popup.ids.linkCardButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "linkCardScreen")
    return app.screenManager.current_screen


@pytest.mark.asyncio
async def test_unknown_card_opens_create_or_link_popup(app_with_only_users):
    app = app_with_only_users

    popup = await open_create_or_link_popup(app, card_id="7777777")

    assert popup.readCard == "7777777"
    assert app.screenManager.current == "splashScreen"


@pytest.mark.asyncio
async def test_link_card_pressed_sets_card_and_navigates(app_with_only_users):
    app = app_with_only_users

    popup = await open_create_or_link_popup(app, card_id="7777777")
    popup.ids.linkCardButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "linkCardScreen")

    screen = app.screenManager.current_screen
    assert screen.card_id_to_link == "7777777"
    await wait_for(
        lambda: find_popup(CreateUserOrLinkCardPopup) is None,
        message="create-or-link popup did not dismiss",
    )
    assert app.screenManager.RFIDReader.last_read_id is None


@pytest.mark.asyncio
async def test_link_card_screen_populates_users_table(app_with_only_users):
    app = app_with_only_users
    db = app.screenManager.database
    db.addPatron(first_name="NoCardFirst", last_name="NoCardLast", employee_id="")

    screen = await goto_link_card_screen(app)
    patrons = db.getAllPatrons()
    await wait_for(
        lambda: len(screen.ids.usersTable.getEntries()) == len(patrons),
        message="users table was not populated",
    )

    rows = users_table_rows(screen)
    for patron in patrons:
        expected_card = patron.employeeID if patron.employeeID != "" else "None"
        assert rows[patron.patronId] == [
            patron.firstName,
            patron.lastName,
            expected_card,
        ]
    assert rows[db.getPatronIdByCardId("987654321")] == [
        "User1FirstName",
        "User1LastName",
        "987654321",
    ]


@pytest.mark.asyncio
async def test_link_card_screen_on_leave_clears_entries(app_with_only_users):
    app = app_with_only_users
    screen = await goto_link_card_screen(app)
    await wait_for(lambda: bool(screen.ids.usersTable.getEntries()))

    screen.cancel()
    await wait_for_screen(app.screenManager, "splashScreen")

    assert screen.ids.usersTable.getEntries() == []
    assert app.screenManager.current == "splashScreen"


@pytest.mark.asyncio
async def test_link_card_screen_cancel_button_returns_to_splash(app_with_only_users):
    app = app_with_only_users
    screen = await goto_link_card_screen(app)

    cancel_button = next(
        child
        for child in screen.walk()
        if getattr(child, "text", None) == "Cancel" and hasattr(child, "on_release")
    )
    cancel_button.dispatch("on_release")
    await wait_for_screen(app.screenManager, "splashScreen")

    assert app.screenManager.current == "splashScreen"


@pytest.mark.asyncio
async def test_confirm_new_card_links_card_and_returns_to_splash(app_with_only_users):
    app = app_with_only_users
    db = app.screenManager.database
    db.addPatron(first_name="NoCardFirst", last_name="NoCardLast", employee_id="")
    patron_id = next(
        patron.patronId
        for patron in db.getAllPatrons()
        if patron.firstName == "NoCardFirst"
    )

    screen = await goto_link_card_screen(app, card_id="8888888")
    screen.on_user_entry_pressed(patron_id)
    popup = find_popup(LinkCardConfirmationPopup)
    assert popup is not None
    assert popup.ids.title.text == "Link card to NoCardFirst NoCardLast?"
    assert popup.ids.question.text == "Are you sure you want to link this card?"

    popup.on_confirm_button_release()
    await wait_for_screen(app.screenManager, "splashScreen")

    assert db.getPatronData(patron_id).employeeID == "8888888"
    await wait_for(
        lambda: find_popup(LinkCardConfirmationPopup) is None,
        message="confirmation popup did not dismiss",
    )


@pytest.mark.asyncio
async def test_confirm_existing_card_replaces_linked_card(app_with_only_users):
    app = app_with_only_users
    db = app.screenManager.database
    patron_id = db.getPatronIdByCardId("987654321")

    screen = await goto_link_card_screen(app, card_id="8888888")
    screen.on_user_entry_pressed(patron_id)
    popup = find_popup(LinkCardConfirmationPopup)
    assert popup is not None
    assert (
        popup.ids.title.text == "Change linked card for User1FirstName User1LastName?"
    )
    assert popup.ids.question.text == "Are you sure you want to change the linked card?"

    popup.on_confirm_button_release()
    await wait_for_screen(app.screenManager, "splashScreen")

    assert db.getPatronData(patron_id).employeeID == "8888888"
    assert db.getPatronIdByCardId("987654321") is None
    assert db.getPatronIdByCardId("8888888") == patron_id


@pytest.mark.asyncio
async def test_confirm_duplicate_card_shows_error_and_does_not_overwrite(
    app_with_only_users,
):
    app = app_with_only_users
    db = app.screenManager.database
    user1_id = db.getPatronIdByCardId("987654321")
    user2_id = db.getPatronIdByCardId("123456789")

    screen = await goto_link_card_screen(app, card_id="7777777")
    screen.set_card_to_link("123456789")
    screen.on_user_entry_pressed(user1_id)
    popup = find_popup(LinkCardConfirmationPopup)
    assert popup is not None

    popup.on_confirm_button_release()
    await wait_for(
        lambda: find_popup(ErrorMessagePopup) is not None,
        message="duplicate card error popup did not open",
    )

    error_popup = find_popup(ErrorMessagePopup)
    linked_patron = db.getPatronData(user2_id)
    assert (
        error_popup.ids.errorMessagePopupLabel.text
        == f"Card ID is already used by {presentableFullName(linked_patron.firstName, linked_patron.lastName)}"
    )
    assert db.getPatronData(user1_id).employeeID == "987654321"
    assert db.getPatronData(user2_id).employeeID == "123456789"
    assert app.screenManager.current == "linkCardScreen"
    error_popup.dismiss()


@pytest.mark.asyncio
async def test_confirm_card_already_owned_by_selected_patron_succeeds(
    app_with_only_users,
):
    app = app_with_only_users
    db = app.screenManager.database
    patron_id = db.getPatronIdByCardId("987654321")

    screen = await goto_link_card_screen(app, card_id="7777777")
    screen.set_card_to_link("987654321")
    screen.on_user_entry_pressed(patron_id)
    popup = find_popup(LinkCardConfirmationPopup)
    assert popup is not None

    popup.on_confirm_button_release()
    await wait_for_screen(app.screenManager, "splashScreen")

    assert find_popup(ErrorMessagePopup) is None
    assert db.getPatronData(patron_id).employeeID == "987654321"
    assert db.getPatronIdByCardId("987654321") == patron_id


@pytest.mark.asyncio
async def test_link_card_confirmation_popup_dispatches_confirm_once(
    app_with_only_users,
):
    app = app_with_only_users
    db = app.screenManager.database
    patron_id = db.getPatronIdByCardId("987654321")

    screen = await goto_link_card_screen(app, card_id="8888888")
    screen.on_user_entry_pressed(patron_id)
    popup = find_popup(LinkCardConfirmationPopup)
    confirmations = []
    popup.bind(on_confirm=lambda *args: confirmations.append(True))

    popup.on_confirm_button_release()
    popup.on_confirm_button_release()

    assert confirmations == [True]
    await wait_for_screen(app.screenManager, "splashScreen")
    assert db.getPatronData(patron_id).employeeID == "8888888"


@pytest.mark.asyncio
async def test_duplicate_user_entry_opens_single_link_card_popup(app_with_only_users):
    app = app_with_only_users
    patron_id = app.screenManager.database.getPatronIdByCardId("987654321")
    screen = await goto_link_card_screen(app, card_id="8888888")

    screen.on_user_entry_pressed(patron_id)
    screen.on_user_entry_pressed(patron_id)

    popups = [
        child
        for child in Window.children
        if isinstance(child, LinkCardConfirmationPopup)
    ]
    assert popups == [screen.link_card_popup]

    popups[0].on_cancel_button_release()
    await wait_for(lambda: popups[0].parent is None, message="popup did not close")
    assert screen.link_card_popup is None

    screen.on_user_entry_pressed(patron_id)
    assert screen.link_card_popup is not None
    screen.link_card_popup.on_cancel_button_release()
    await wait_for(
        lambda: screen.link_card_popup is None, message="second popup did not close"
    )


@pytest.mark.asyncio
async def test_confirmation_popup_new_card_text(app_with_nothing):
    popup = LinkCardConfirmationPopup(
        patron_to_edit=make_patron(),
        change_type=LinkCardConfirmationPopup.NEW_CARD,
    )

    assert popup.ids.title.text == "Link card to First Last?"
    assert popup.ids.question.text == "Are you sure you want to link this card?"


@pytest.mark.asyncio
async def test_confirmation_popup_existing_card_text(app_with_nothing):
    popup = LinkCardConfirmationPopup(
        patron_to_edit=make_patron("123456789"),
        change_type=LinkCardConfirmationPopup.EXISTING_CARD,
    )

    assert popup.ids.title.text == "Change linked card for First Last?"
    assert popup.ids.question.text == "Are you sure you want to change the linked card?"


@pytest.mark.asyncio
async def test_confirmation_popup_rejects_non_patron(app_with_nothing):
    with pytest.raises(
        AssertionError, match="patron_to_edit must be an instance of UserData"
    ):
        LinkCardConfirmationPopup(
            patron_to_edit="not a patron",
            change_type=LinkCardConfirmationPopup.NEW_CARD,
        )


@pytest.mark.asyncio
async def test_confirmation_popup_rejects_invalid_change_type(app_with_nothing):
    with pytest.raises(ValueError, match="Invalid change type"):
        LinkCardConfirmationPopup(patron_to_edit=make_patron(), change_type=99)


@pytest.mark.asyncio
async def test_confirmation_popup_confirm_button_dispatches_and_dismisses(
    app_with_nothing,
):
    popup = LinkCardConfirmationPopup(
        patron_to_edit=make_patron(),
        change_type=LinkCardConfirmationPopup.NEW_CARD,
    )
    confirmations = []
    popup.bind(on_confirm=lambda *_: confirmations.append(True))

    popup.open()
    popup.on_confirm_button_release()

    assert confirmations == [True]
    await wait_for(
        lambda: find_popup(LinkCardConfirmationPopup) is None,
        message="confirmation popup did not dismiss",
    )


@pytest.mark.asyncio
async def test_confirmation_popup_reopen_resets_one_shot_state(app_with_nothing):
    popup = LinkCardConfirmationPopup(patron_to_edit=make_patron(), change_type=0)
    confirmations = []
    popup.bind(on_confirm=lambda *_: confirmations.append(True))

    popup.open()
    popup.on_confirm_button_release()
    await wait_for(
        lambda: find_popup(LinkCardConfirmationPopup) is None,
        message="confirmation popup did not dismiss",
    )

    popup.open()
    popup.on_confirm_button_release()
    await wait_for(
        lambda: find_popup(LinkCardConfirmationPopup) is None,
        message="confirmation popup did not dismiss after reopening",
    )

    assert confirmations == [True, True]


@pytest.mark.asyncio
async def test_confirmation_popup_cancel_button_dismisses_without_confirming(
    app_with_nothing,
):
    popup = LinkCardConfirmationPopup(
        patron_to_edit=make_patron(),
        change_type=LinkCardConfirmationPopup.NEW_CARD,
    )
    confirmations = []
    popup.bind(on_confirm=lambda *_: confirmations.append(True))

    popup.open()
    popup.on_cancel_button_release()

    assert not confirmations
    await wait_for(
        lambda: find_popup(LinkCardConfirmationPopup) is None,
        message="confirmation popup did not dismiss",
    )
