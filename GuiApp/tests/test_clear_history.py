"""Tests for clearing the transaction and snack history."""

# pylint: disable=duplicate-code,redefined-outer-name
import logging
from datetime import datetime

import pytest
from kivy.core.window import Window

from app_types import Credits, LostSnackReason, SnackData, TransactionType
from database import DatabaseConnector
from tests.helpers import wait_for, wait_for_screen, wait_until_stable
from widgets.editSystemSettingsScreen import ButtonOptionRow
from widgets.popups.removeConfirmationPopup import RemoveConfirmationPopup
from widgets.settingsManager import SettingName
from widgets.uiElements.buttons import PressButton

CLEAR_HISTORY_QUESTION = (
    "Are you sure you want to clear all history? This action cannot be undone."
)


async def login(app, card_id="555555555"):
    """Keep the session alive long enough and log in through the RFID reader."""
    app.screenManager.settingsManager.set_setting_value(
        SettingName.AUTO_LOGOUT_ON_IDLE_TIME, 600.0
    )
    app.screenManager.settingsManager.set_setting_value(
        SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_TIME, 600.0
    )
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


def clear_history_row(screen):
    rows = [
        widget
        for widget in screen.walk()
        if isinstance(widget, ButtonOptionRow) and widget.optionName == "Clear history"
    ]
    assert len(rows) == 1
    return rows[0]


def find_remove_popup():
    return next(
        (
            child
            for child in Window.children
            if isinstance(child, RemoveConfirmationPopup)
        ),
        None,
    )


async def open_clear_history_popup(screen):
    clear_history_row(screen).ids.button.dispatch("on_release")
    await wait_until_stable(
        lambda: find_remove_popup() is not None and find_remove_popup().height,
        frames=2,
    )
    popup = find_remove_popup()
    assert popup is not None
    return popup


def press_button_with_text(popup, text):
    return next(
        widget
        for widget in popup.walk()
        if isinstance(widget, PressButton) and widget.text == text
    )


def seed_history(app):
    """Insert rows in every table the clear-history action wipes."""
    db = app.screenManager.database
    patron_id = db.getPatronIdByCardId("555555555")
    db.add_added_snack("Snack1", 5, Credits("5.00"))
    db.add_added_snack("Snack2", 3, Credits("6.00"))
    db.add_lost_snack("Snack1", LostSnackReason.STOLEN, 2, Credits("2.00"))
    db.addTopUpTransaction(
        patron_id,
        Credits("0.00"),
        Credits("10.00"),
        datetime(2026, 1, 2, 10, 0, 0, 100000),
    )
    db.addPurchaseTransaction(
        patron_id,
        Credits("10.00"),
        Credits("5.00"),
        datetime(2026, 1, 3, 11, 30, 0, 200000),
        [SnackData(1, "Snack1", 2, "", Credits("2.50"))],
    )
    transactions = db.getTransactions(patron_id)
    purchase = next(
        transaction
        for transaction in transactions
        if transaction.transactionType == TransactionType.PURCHASE
    )
    return {
        "db": db,
        "patron_id": patron_id,
        "transaction_ids": [transaction.transactionId for transaction in transactions],
        "purchase_transaction_id": purchase.transactionId,
    }


def assert_history_intact(db, seeded):
    transactions = db.getTransactions(seeded["patron_id"])
    assert {transaction.transactionId for transaction in transactions} == set(
        seeded["transaction_ids"]
    )
    assert len(db.getTransactionItems(seeded["purchase_transaction_id"])) == 1
    assert db.get_total_snacks_added() == 8
    assert db.get_value_of_added_snacks() == Credits("11.00")
    assert db.get_total_snacks_lost() == 2
    assert db.get_value_of_lost_snacks() == Credits("2.00")


def catalog_snapshot(db):
    return {
        "patrons": [
            (patron.patronId, patron.firstName, patron.lastName, patron.totalCredits)
            for patron in db.getAllPatrons()
        ],
        "snacks": [
            (snack.snackId, snack.snackName, snack.quantity, snack.pricePerItem)
            for snack in db.getAllSnacks()
        ],
    }


async def confirm_clear_history(screen):
    popup = await open_clear_history_popup(screen)
    popup.ids.remove_button.dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")


@pytest.mark.asyncio
async def test_clear_history_duplicate_taps_open_single_popup(app):
    screen = await open_system_settings_screen(app)
    row_button = clear_history_row(screen).ids.button

    row_button.dispatch("on_release")
    row_button.dispatch("on_release")
    await wait_until_stable(
        lambda: find_remove_popup() is not None and find_remove_popup().height,
        frames=2,
    )

    popups = [
        child for child in Window.children if isinstance(child, RemoveConfirmationPopup)
    ]
    assert len(popups) == 1

    press_button_with_text(popups[0], "Cancel").dispatch("on_release")
    await wait_for(lambda: popups[0].parent is None, message="popup was not dismissed")
    assert find_remove_popup() is None

    await open_clear_history_popup(screen)
    assert find_remove_popup() is not None
    press_button_with_text(find_remove_popup(), "Cancel").dispatch("on_release")
    await wait_for(
        lambda: find_remove_popup() is None, message="second popup was not dismissed"
    )


@pytest.mark.asyncio
async def test_cancel_clear_history_keeps_history(app):
    screen = await open_system_settings_screen(app)
    seeded = seed_history(app)
    db = seeded["db"]

    row = clear_history_row(screen)
    assert row.optionName == "Clear history"
    assert row.ids.optionName.text == "Clear history"
    assert row.ids.button.text == "Clear"

    popup = await open_clear_history_popup(screen)
    assert popup.ids.question_label.text == CLEAR_HISTORY_QUESTION
    assert popup.ids.remove_button.text == "Clear"
    assert_history_intact(db, seeded)

    press_button_with_text(popup, "Cancel").dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")

    assert find_remove_popup() is None
    assert app.screenManager.current == "editSystemSettingsScreen"
    assert_history_intact(db, seeded)


@pytest.mark.asyncio
async def test_confirm_clear_history_wipes_history_and_keeps_catalog(app, caplog):
    screen = await open_system_settings_screen(app)
    seeded = seed_history(app)
    db = seeded["db"]
    catalog_before = catalog_snapshot(db)

    popup = await open_clear_history_popup(screen)
    with caplog.at_level(logging.INFO, logger="widgets.editSystemSettingsScreen"):
        popup.ids.remove_button.dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")

    assert db.getTransactions(seeded["patron_id"]) == []
    for transaction_id in seeded["transaction_ids"]:
        assert db.getTransactionItems(transaction_id) == []
    assert db.get_total_snacks_added() == 0
    assert db.get_value_of_added_snacks() == Credits("0.00")
    assert db.get_total_snacks_lost() == 0
    assert db.get_value_of_lost_snacks() == Credits("0.00")
    assert "Clearing history..." in caplog.messages
    assert catalog_snapshot(db) == catalog_before


@pytest.mark.asyncio
async def test_confirm_clear_history_with_empty_history_is_safe(app):
    screen = await open_system_settings_screen(app)

    await confirm_clear_history(screen)
    await confirm_clear_history(screen)

    db = app.screenManager.database
    assert db.get_total_snacks_added() == 0
    assert db.get_value_of_added_snacks() == Credits("0.00")
    assert db.get_total_snacks_lost() == 0
    assert db.get_value_of_lost_snacks() == Credits("0.00")
    assert len(db.getAllPatrons()) == 3
    assert len(db.getAllSnacks()) == 3


@pytest.mark.asyncio
async def test_remove_confirmation_popup_cancel_and_remove_events(app):
    popup = RemoveConfirmationPopup(question_text="Remove this item?")
    events = []
    popup.bind(
        on_canceled=lambda *args: events.append("canceled"),
        on_removed=lambda *args: events.append("removed"),
    )
    assert popup.ids.question_label.text == "Remove this item?"
    assert popup.ids.remove_button.text == "Remove"

    popup.open()
    await wait_until_stable(lambda: popup.height, frames=2)
    press_button_with_text(popup, "Cancel").dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")
    assert events == ["canceled"]

    popup.open()
    await wait_until_stable(lambda: popup.height, frames=2)
    popup.ids.remove_button.dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")
    assert events == ["canceled", "removed"]


@pytest.mark.asyncio
async def test_store_statistics_reflect_added_snacks_before_and_after_clear(app):
    screen = await open_system_settings_screen(app)
    db = app.screenManager.database
    db.add_added_snack("Snack1", 5, Credits("5.00"))
    db.add_added_snack("Snack2", 3, Credits("6.00"))

    screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "adminScreen")
    app.screenManager.current_screen.ids.storeStatsOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "storeStatsScreen")
    store_screen = app.screenManager.current_screen
    assert store_screen.ids.added_stats.stat_value_1 == "8 snacks"
    assert store_screen.ids.added_stats.stat_value_2 == "11.00 credits"

    store_screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "adminScreen")
    app.screenManager.current_screen.ids.systemSettingsOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "editSystemSettingsScreen")
    screen = app.screenManager.current_screen
    await confirm_clear_history(screen)

    screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "adminScreen")
    app.screenManager.current_screen.ids.storeStatsOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "storeStatsScreen")
    store_screen = app.screenManager.current_screen
    assert store_screen.ids.added_stats.stat_value_1 == "0 snacks"
    assert store_screen.ids.added_stats.stat_value_2 == "0.00 credits"


@pytest.fixture
def database(tmp_path):
    db = DatabaseConnector(str(tmp_path / "clear_history.db"))
    yield db
    db.close()


def seed_database(db):
    db.addPatron("User1FirstName", "User1LastName", "987654321")
    db.addPatron("User2FirstName", "User2LastName", "123456789")
    patron_one = db.getPatronIdByCardId("987654321")
    patron_two = db.getPatronIdByCardId("123456789")
    db.addCredits(userId=patron_one, amount=Credits("10.00"))
    db.addSnack("Snack1", 42, "TestImage1", Credits("10.00"))
    db.add_added_snack("Snack1", 5, Credits("5.00"))
    db.add_added_snack("Snack2", 3, Credits("6.00"))
    db.add_lost_snack("Snack1", LostSnackReason.STOLEN, 2, Credits("2.00"))
    db.add_lost_snack("Snack2", LostSnackReason.DAMAGED, 1, Credits("1.00"))
    db.addTopUpTransaction(
        patron_one,
        Credits("0.00"),
        Credits("10.00"),
        datetime(2026, 1, 2, 10, 0, 0, 100000),
    )
    db.addPurchaseTransaction(
        patron_one,
        Credits("10.00"),
        Credits("5.00"),
        datetime(2026, 1, 3, 11, 30, 0, 200000),
        [SnackData(1, "Snack1", 2, "", Credits("2.50"))],
    )
    db.addTopUpTransaction(
        patron_two,
        Credits("0.00"),
        Credits("4.00"),
        datetime(2026, 1, 4, 12, 0, 0, 300000),
    )
    transaction_ids = {
        patron_one: [t.transactionId for t in db.getTransactions(patron_one)],
        patron_two: [t.transactionId for t in db.getTransactions(patron_two)],
    }
    return {
        "patron_one": patron_one,
        "patron_two": patron_two,
        "transaction_ids": transaction_ids,
    }


def test_clear_lost_snacks_removes_only_lost_snack_rows(database):
    seeded = seed_database(database)

    database.clear_lost_snacks()

    assert database.get_total_snacks_lost() == 0
    assert database.get_value_of_lost_snacks() == Credits("0.00")
    assert database.get_total_snacks_added() == 8
    assert database.get_value_of_added_snacks() == Credits("11.00")
    assert len(database.getTransactions(seeded["patron_one"])) == 2
    assert len(database.getTransactions(seeded["patron_two"])) == 1

    database.clear_lost_snacks()
    assert database.get_total_snacks_lost() == 0


def test_clear_added_snacks_removes_only_added_snack_rows(database):
    seeded = seed_database(database)

    database.clear_added_snacks()

    assert database.get_total_snacks_added() == 0
    assert database.get_value_of_added_snacks() == Credits("0.00")
    assert database.get_total_snacks_lost() == 3
    assert database.get_value_of_lost_snacks() == Credits("3.00")
    assert len(database.getTransactions(seeded["patron_one"])) == 2
    assert len(database.getTransactions(seeded["patron_two"])) == 1

    database.clear_added_snacks()
    assert database.get_total_snacks_added() == 0


def test_clear_transactions_removes_all_transactions_and_items(database):
    seeded = seed_database(database)
    all_transaction_ids = (
        seeded["transaction_ids"][seeded["patron_one"]]
        + seeded["transaction_ids"][seeded["patron_two"]]
    )
    database.cursor.execute("SELECT COUNT(*) FROM TransactionItems")
    assert database.cursor.fetchone()[0] == 1

    database.clear_transactions()

    assert database.getTransactions(seeded["patron_one"]) == []
    assert database.getTransactions(seeded["patron_two"]) == []
    for transaction_id in all_transaction_ids:
        assert database.getTransactionItems(transaction_id) == []
    database.cursor.execute("SELECT COUNT(*) FROM Transactions")
    assert database.cursor.fetchone()[0] == 0
    database.cursor.execute("SELECT COUNT(*) FROM TransactionItems")
    assert database.cursor.fetchone()[0] == 0
    assert database.get_total_snacks_added() == 8
    assert database.get_total_snacks_lost() == 3
    assert database.getPatronData(seeded["patron_one"]).totalCredits == Credits("10.00")
    assert len(database.getAllPatrons()) == 2


def test_clear_functions_on_empty_database_are_safe(database):
    for _ in range(2):
        database.clear_added_snacks()
        database.clear_lost_snacks()
        database.clear_transactions()

    assert database.get_total_snacks_added() == 0
    assert database.get_value_of_added_snacks() == Credits("0.00")
    assert database.get_total_snacks_lost() == 0
    assert database.get_value_of_lost_snacks() == Credits("0.00")
    database.cursor.execute("SELECT COUNT(*) FROM Transactions")
    assert database.cursor.fetchone()[0] == 0
    database.cursor.execute("SELECT COUNT(*) FROM TransactionItems")
    assert database.cursor.fetchone()[0] == 0


def test_get_total_snacks_added_sums_added_quantities(database):
    assert database.get_total_snacks_added() == 0

    database.add_added_snack("Snack1", 5, Credits("5.00"))
    database.add_added_snack("Snack2", 3, Credits("6.00"))
    total = database.get_total_snacks_added()
    assert total == 8
    assert isinstance(total, int)

    database.clear_added_snacks()
    assert database.get_total_snacks_added() == 0

    database.add_added_snack("Snack3", 7, Credits("7.00"))
    assert database.get_total_snacks_added() == 7
