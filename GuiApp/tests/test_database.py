"""Tests for DatabaseConnector transaction id and removal queries."""

# pylint: disable=redefined-outer-name
from datetime import datetime

import pytest

from app_types import Credits, SnackData
from database import DatabaseConnector


@pytest.fixture
def database(tmp_path):
    connector = DatabaseConnector(str(tmp_path / "test_database.db"))
    yield connector
    connector.close()


def test_database_connector_stores_database_path(tmp_path):
    database_path = str(tmp_path / "stored_path.db")
    connector = DatabaseConnector(database_path=database_path)
    try:
        assert connector.database_path == database_path
    finally:
        connector.close()


def _purchase(connector, patron_id, items):
    connector.addPurchaseTransaction(
        patron_id,
        Credits("10.00"),
        Credits("5.00"),
        datetime(2026, 1, 3, 11, 30, 0, 200000),
        items,
    )
    return connector.getTransactionIds(patron_id)[-1]


def test_get_transaction_ids_returns_patron_transaction_ids(database):
    database.addPatron("User", "One", "111111111")
    database.addPatron("User", "Two", "222222222")
    patron_one = database.getPatronIdByCardId("111111111")
    patron_two = database.getPatronIdByCardId("222222222")

    database.addTopUpTransaction(
        patron_one,
        Credits("0.00"),
        Credits("10.00"),
        datetime(2026, 1, 2, 10, 0, 0, 100000),
    )
    database.addTopUpTransaction(
        patron_one,
        Credits("10.00"),
        Credits("20.00"),
        datetime(2026, 1, 2, 10, 5, 0, 100000),
    )
    database.addTopUpTransaction(
        patron_two,
        Credits("0.00"),
        Credits("5.00"),
        datetime(2026, 1, 2, 10, 10, 0, 100000),
    )

    patron_one_ids = database.getTransactionIds(patron_one)
    patron_two_ids = database.getTransactionIds(patron_two)
    assert len(patron_one_ids) == 2
    assert len(patron_two_ids) == 1
    assert set(patron_one_ids).isdisjoint(patron_two_ids)


def test_remove_transaction_items_deletes_rows(database):
    database.addPatron("User", "One", "111111111")
    patron_id = database.getPatronIdByCardId("111111111")
    first_id = _purchase(
        database, patron_id, [SnackData(1, "Snack1", 2, "", Credits("2.50"))]
    )
    second_id = _purchase(
        database, patron_id, [SnackData(2, "Snack2", 1, "", Credits("3.00"))]
    )

    assert len(database.getTransactionItems(first_id)) == 1

    database.removeTransactionItems(first_id)

    assert database.getTransactionItems(first_id) == []
    assert len(database.getTransactionItems(second_id)) == 1


def test_remove_patron_removes_transaction_items(database):
    database.addPatron("User", "One", "111111111")
    database.addPatron("User", "Two", "222222222")
    patron_one = database.getPatronIdByCardId("111111111")
    patron_two = database.getPatronIdByCardId("222222222")

    database.addTopUpTransaction(
        patron_one,
        Credits("0.00"),
        Credits("10.00"),
        datetime(2026, 1, 2, 10, 0, 0, 100000),
    )
    first_purchase = _purchase(
        database,
        patron_one,
        [
            SnackData(1, "Snack1", 2, "", Credits("2.50")),
            SnackData(2, "Snack2", 1, "", Credits("1.00")),
        ],
    )
    other_purchase = _purchase(
        database, patron_two, [SnackData(3, "Snack3", 1, "", Credits("4.00"))]
    )

    removed_ids = database.getTransactionIds(patron_one)
    assert len(removed_ids) == 2
    assert first_purchase in removed_ids
    assert len(database.getTransactionItems(first_purchase)) == 2

    database.removePatron(patron_one)

    assert database.getPatronData(patron_one) is None
    assert database.getTransactionIds(patron_one) == []
    for transaction_id in removed_ids:
        database.cursor.execute(
            "SELECT COUNT(*) FROM TransactionItems WHERE TransactionID = ?",
            (transaction_id,),
        )
        assert database.cursor.fetchone()[0] == 0
    assert database.getTransactionIds(patron_two) == [other_purchase]
    assert len(database.getTransactionItems(other_purchase)) == 1
