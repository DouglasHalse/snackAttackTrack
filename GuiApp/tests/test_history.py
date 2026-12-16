"""Tests for the transaction history screen and its summary popups."""

# pylint: disable=duplicate-code,protected-access
from datetime import datetime

import pytest
from kivy.core.window import Window
from kivy.uix.widget import Widget

from app_types import (
    Credits,
    HistoryData,
    SnackData,
    TransactionType,
    transactionTypeToPresentableString,
)
from tests.helpers import wait_for, wait_for_screen, wait_until_stable
from widgets.clickableTable import ClickableTableEntry
from widgets.historyScreen import SUMMARY_POPUP_BY_TRANSACTION_TYPE
from widgets.popups.editSummaryPopup import EditSummaryPopup
from widgets.popups.gambleSummaryPopup import GambleSummaryPopup
from widgets.popups.purchaseSummaryPopup import PurchaseSummaryPopup
from widgets.popups.topUpSummaryPopup import TopUpSummaryPopup
from widgets.settingsManager import SettingName


async def login(app, card_id="555555555"):
    app.screenManager.settingsManager.set_setting_value(
        SettingName.AUTO_LOGOUT_ON_IDLE_TIME, 600.0
    )
    app.screenManager.settingsManager.set_setting_value(
        SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_TIME, 600.0
    )
    assert app.screenManager.current == "splashScreen"
    app.screenManager.RFIDReader.triggerFakeRead(card_id=card_id)
    await wait_for_screen(app.screenManager, "mainUserPage")


async def open_history_screen(app):
    app.screenManager.current_screen.ids.profileOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "profileScreen")
    app.screenManager.current_screen.ids.historyOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "historyScreen")


def seed_transactions(app):
    """Insert one transaction of each type and return them keyed by type."""
    db = app.screenManager.database
    patron_id = db.getPatronIdByCardId("555555555")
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
    db.addEditTransaction(
        patron_id,
        Credits("5.00"),
        Credits("5.50"),
        datetime(2026, 1, 4, 12, 0, 0, 300000),
    )
    db.addGambleTransaction(
        patron_id,
        Credits("5.50"),
        Credits("1.50"),
        datetime(2026, 1, 5, 13, 45, 0, 400000),
        SnackData(2, "Snack2", 1, "", Credits("4.00")),
    )
    transactions = db.getTransactions(patron_id)
    return {transaction.transactionType: transaction for transaction in transactions}


def find_popup(popup_class):
    return next(
        (child for child in Window.children if isinstance(child, popup_class)), None
    )


async def press_history_entry(table, transaction, popup_class):
    table.onEntryPressed(transaction.transactionId)
    await wait_until_stable(
        lambda: find_popup(popup_class) is not None
        and getattr(find_popup(popup_class), "height", 0),
        frames=2,
    )
    popup = find_popup(popup_class)
    assert popup is not None
    return popup


@pytest.mark.asyncio
async def test_history_lists_transactions_newest_first(app):
    transactions = seed_transactions(app)
    await login(app)
    await open_history_screen(app)
    screen = app.screenManager.current_screen
    rows = screen.ids.historyTable.ids.rw.data

    expected_transactions = [
        transactions[TransactionType.GAMBLE],
        transactions[TransactionType.EDIT],
        transactions[TransactionType.PURCHASE],
        transactions[TransactionType.TOP_UP],
    ]
    assert [row["entryIdentifier"] for row in rows] == [
        transaction.transactionId for transaction in expected_transactions
    ]
    assert [row["entryContents"] for row in rows] == [
        [
            transaction.transactionDate.strftime("%Y-%m-%d %H:%M:%S"),
            f"{transaction.amountBeforeTransaction:.2f}",
            f"{transaction.amountAfterTransaction:.2f}",
            transactionTypeToPresentableString(transaction.transactionType),
        ]
        for transaction in expected_transactions
    ]
    assert [row["entryContents"][3] for row in rows] == [
        "Gamble",
        "Edit",
        "Purchase",
        "Top-up",
    ]

    screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "profileScreen")
    await wait_for(
        lambda: screen.ids.historyTable.ids.rw.data == [],
        message="history rows were not cleared on leave",
    )


@pytest.mark.asyncio
async def test_history_entry_opens_summary_popup_for_each_type(app):
    transactions = seed_transactions(app)
    await login(app)
    await open_history_screen(app)
    table = app.screenManager.current_screen.ids.historyTable

    purchase_popup = await press_history_entry(
        table, transactions[TransactionType.PURCHASE], PurchaseSummaryPopup
    )
    assert purchase_popup.ids.purchaseDateLabel.text == "2026-01-03 11:30:00"
    assert purchase_popup.ids.creditsBeforeLabel.text == "10.00"
    assert purchase_popup.ids.creditsAfterLabel.text == "5.00"
    assert purchase_popup.ids.numberOfItemsBoughtLabel.text == "2"
    assert purchase_popup.ids.totalPriceLabel.text == "5.00"
    assert [
        entry["entryContents"]
        for entry in purchase_popup.ids.itemsBoughtTable.ids.rw.data
    ] == [["Snack1", "2", "2.50"]]
    purchase_popup.dismiss(animation=False)

    edit_popup = await press_history_entry(
        table, transactions[TransactionType.EDIT], EditSummaryPopup
    )
    assert edit_popup.ids.editDateLabel.text == "2026-01-04 12:00:00"
    assert edit_popup.ids.creditsBeforeEditLabel.text == "5.00"
    assert edit_popup.ids.creditsAfterEditLabel.text == "5.50"
    edit_popup.dismiss(animation=False)

    top_up_popup = await press_history_entry(
        table, transactions[TransactionType.TOP_UP], TopUpSummaryPopup
    )
    assert top_up_popup.ids.topUpDateLabel.text == "2026-01-02 10:00:00"
    assert top_up_popup.ids.creditsBeforeTopUpLabel.text == "0.00"
    assert top_up_popup.ids.creditsAfterTopUpLabel.text == "10.00"
    top_up_popup.dismiss(animation=False)

    gamble_popup = await press_history_entry(
        table, transactions[TransactionType.GAMBLE], GambleSummaryPopup
    )
    assert gamble_popup.ids.gambleDateLabel.text == "2026-01-05 13:45:00"
    assert gamble_popup.ids.creditsBeforeLabel.text == "5.50"
    assert gamble_popup.ids.creditsAfterLabel.text == "1.50"
    assert gamble_popup.ids.costOfGambleLabel.text == "4.00"
    assert gamble_popup.ids.returnLabel.text == "4.00 (100.00%)"
    assert [
        entry["entryContents"] for entry in gamble_popup.ids.itemsWonTable.ids.rw.data
    ] == [["Snack2", "4.00"]]
    assert gamble_popup.ids.itemsWonTable.ids.rw.data[0]["entryIdentifier"] is None

    content = gamble_popup.ids.gambleSummaryPopupContent
    await wait_until_stable(lambda: (gamble_popup.height, content.height), frames=3)
    assert gamble_popup.height == content.height
    height_before = content.height
    content.add_widget(Widget(size_hint_y=None, height=40))
    await wait_until_stable(lambda: (gamble_popup.height, content.height), frames=3)
    assert content.height > height_before
    assert gamble_popup.height == content.height
    gamble_popup.dismiss(animation=False)


@pytest.mark.asyncio
async def test_purchase_summary_popup_row_tap_does_not_crash(app):
    history_data = HistoryData(
        transactionId=1,
        transactionType=TransactionType.PURCHASE,
        transactionDate=datetime(2026, 2, 1, 9, 0, 0, 500000),
        amountBeforeTransaction=Credits("10.00"),
        amountAfterTransaction=Credits("5.00"),
        transactionItems=[SnackData(1, "Snack1", 2, "", Credits("2.50"))],
    )
    popup = PurchaseSummaryPopup(historyData=history_data)
    popup.open()
    table = popup.ids.itemsBoughtTable
    await wait_for(
        lambda: bool(table.ids.rw.children and table.ids.rw.children[0].children),
        message="purchase summary rows did not render",
    )

    entry = table.ids.rw.children[0].children[0]
    assert isinstance(entry, ClickableTableEntry)
    entry.onPress()

    popup.dismiss(animation=False, force=True)


@pytest.mark.asyncio
async def test_gamble_summary_popup_row_tap_does_not_crash(app):
    history_data = HistoryData(
        transactionId=2,
        transactionType=TransactionType.GAMBLE,
        transactionDate=datetime(2026, 2, 1, 9, 0, 0, 500000),
        amountBeforeTransaction=Credits("5.00"),
        amountAfterTransaction=Credits("1.50"),
        transactionItems=[SnackData(1, "Snack1", 1, "", Credits("4.00"))],
    )
    popup = GambleSummaryPopup(historyData=history_data)
    popup.open()
    table = popup.ids.itemsWonTable
    await wait_for(
        lambda: bool(table.ids.rw.children and table.ids.rw.children[0].children),
        message="gamble summary rows did not render",
    )

    entry = table.ids.rw.children[0].children[0]
    assert isinstance(entry, ClickableTableEntry)
    entry.onPress()

    popup.dismiss(animation=False, force=True)


@pytest.mark.asyncio
async def test_history_row_tap_forwards_identifier_to_popup(app):
    transactions = seed_transactions(app)
    await login(app)
    await open_history_screen(app)
    table = app.screenManager.current_screen.ids.historyTable
    await wait_for(
        lambda: bool(table.ids.rw.children and table.ids.rw.children[0].children),
        message="history rows did not render",
    )
    gamble_id = transactions[TransactionType.GAMBLE].transactionId
    entry = next(
        entry
        for entry in table.ids.rw.children[0].children
        if entry.entryIdentifier == gamble_id
    )

    entry.onPress()
    await wait_until_stable(
        lambda: find_popup(GambleSummaryPopup) is not None
        and getattr(find_popup(GambleSummaryPopup), "height", 0),
        frames=2,
    )
    popup = find_popup(GambleSummaryPopup)
    assert popup is not None
    popup.dismiss(animation=False, force=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("transaction_type", list(TransactionType))
async def test_history_entry_opens_summary_popup_for_every_transaction_type(
    app, transaction_type
):
    """Every TransactionType member must map to its summary popup."""
    transactions = seed_transactions(app)
    await login(app)
    await open_history_screen(app)
    table = app.screenManager.current_screen.ids.historyTable
    popup_class = SUMMARY_POPUP_BY_TRANSACTION_TYPE[transaction_type]

    popup = await press_history_entry(
        table, transactions[transaction_type], popup_class
    )

    assert find_popup(popup_class) is popup
    for other_class in SUMMARY_POPUP_BY_TRANSACTION_TYPE.values():
        if other_class is not popup_class:
            assert find_popup(other_class) is None
    popup.dismiss(animation=False)


@pytest.mark.asyncio
async def test_gamble_summary_popup_with_zero_cost_and_no_items(app):
    history_data = HistoryData(
        transactionId=1,
        transactionType=TransactionType.GAMBLE,
        transactionDate=datetime(2026, 2, 1, 9, 0, 0, 500000),
        amountBeforeTransaction=Credits("5.00"),
        amountAfterTransaction=Credits("5.00"),
        transactionItems=[],
    )
    popup = GambleSummaryPopup(historyData=history_data)
    popup.open()

    assert popup.ids.gambleDateLabel.text == "2026-02-01 09:00:00"
    assert popup.ids.creditsBeforeLabel.text == "5.00"
    assert popup.ids.creditsAfterLabel.text == "5.00"
    assert popup.ids.costOfGambleLabel.text == "0.00"
    assert popup.ids.returnLabel.text == "0.00 (0.00%)"

    content = popup.ids.gambleSummaryPopupContent
    await wait_until_stable(lambda: (popup.height, content.height), frames=3)
    assert popup.ids.itemsWonTable.ids.rw.data == []
    assert popup.height == content.height
    popup.dismiss(animation=False)


@pytest.mark.parametrize(
    "transaction_type, expected",
    [
        (TransactionType.PURCHASE, "Purchase"),
        (TransactionType.TOP_UP, "Top-up"),
        (TransactionType.EDIT, "Edit"),
        (TransactionType.GAMBLE, "Gamble"),
        ("FUTURE_TYPE", "Unknown"),
    ],
)
def test_transaction_type_to_presentable_string(transaction_type, expected):
    assert transactionTypeToPresentableString(transaction_type) == expected
