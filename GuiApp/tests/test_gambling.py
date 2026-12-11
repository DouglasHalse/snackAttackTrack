"""Tests for the Wheel of Snacks screen."""

import asyncio

import pytest

from app_types import Credits
from widgets.settingsManager import SettingName


def win_table_values(app):
    """Map snack id -> value column text of the current win table."""
    table = app.screenManager.current_screen.ids.win_table
    return {
        entry["entryIdentifier"]: entry["entryContents"][1]
        for entry in table.ids["rw"].data
    }


def win_table_selected(app):
    """List the snack ids currently selected in the win table."""
    table = app.screenManager.current_screen.ids.win_table
    return [
        entry["entryIdentifier"] for entry in table.ids["rw"].data if entry["selected"]
    ]


async def goto_wheel_screen(app):
    app.screenManager.settingsManager.set_setting_value(
        SettingName.AUTO_LOGOUT_ON_IDLE_TIME, 600.0
    )
    app.screenManager.settingsManager.set_setting_value(
        SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_TIME, 600.0
    )

    assert app.screenManager.current == "splashScreen"
    app.screenManager.RFIDReader.triggerFakeRead(card_id="555555555")
    await asyncio.sleep(0.5)
    assert app.screenManager.current == "mainUserPage"

    app.screenManager.current_screen.ids.gambleOption.dispatch("on_release")
    await asyncio.sleep(0.5)
    assert app.screenManager.current == "wheelOfSnacksScreen"


async def wait_for_spin_to_finish(app, timeout=15.0):
    screen = app.screenManager.current_screen
    waited = 0.0
    while screen.isSpinning and waited < timeout:
        await asyncio.sleep(0.1)
        waited += 0.1
    assert not screen.isSpinning


def snack_ids_with_prefix(app, prefix):
    return [
        snack.snackId
        for snack in app.screenManager.database.getAllSnacks()
        if snack.snackName.startswith(prefix)
    ]


@pytest.mark.asyncio
async def test_value_percentages_keep_payback_ratio_after_spin(app_with_only_users):
    """Selected snacks must keep showing their payback ratio after a spin.

    Regression test: the win table was rebuilt after a spin with percentages
    relative to every snack in the store instead of the selected snacks, so an
    equal priced selection that showed 100% before the spin showed the store
    relative value afterwards.
    """
    app = app_with_only_users
    db = app.screenManager.database
    db.addCredits(userId=db.getPatronIdByCardId("555555555"), amount=Credits("100.00"))

    for i in range(3):
        db.addSnack(f"Cheap{i}", 10, f"imgCheap{i}", Credits("1.00"))
    for i in range(5):
        db.addSnack(f"Same{i}", 5, f"imgSame{i}", Credits("5.00"))

    await goto_wheel_screen(app)
    screen = app.screenManager.current_screen

    same_ids = snack_ids_with_prefix(app, "Same")
    cheap_ids = snack_ids_with_prefix(app, "Cheap")

    for snack_id in cheap_ids:
        screen.item_clicked(snack_id)
    await asyncio.sleep(0.2)

    values = win_table_values(app)
    assert screen.ids.cost_label.text == "One spin costs: 5.00 Credits"
    assert win_table_selected(app) == same_ids
    for snack_id in same_ids:
        assert values[snack_id] == "100.00%"
    for snack_id in cheap_ids:
        assert values[snack_id] == "N/A"

    screen.ids.spin_button.dispatch("on_release")
    await wait_for_spin_to_finish(app)
    await asyncio.sleep(0.2)

    values = win_table_values(app)
    assert screen.ids.cost_label.text == "One spin costs: 5.00 Credits"
    assert win_table_selected(app) == same_ids
    for snack_id in same_ids:
        assert values[snack_id] == "100.00%"
    for snack_id in cheap_ids:
        assert values[snack_id] == "N/A"


@pytest.mark.asyncio
async def test_value_percentages_track_spin_cost_after_spin(app_with_only_users):
    """Value percentages must be relative to the price of one spin.

    A snack worth the spin cost is 100%, a snack worth half of it is 50%, and
    unselected snacks have no value to gain.
    """
    app = app_with_only_users
    db = app.screenManager.database
    db.addCredits(userId=db.getPatronIdByCardId("555555555"), amount=Credits("100.00"))

    db.addSnack("Premium", 5, "imgPremium", Credits("10.00"))
    db.addSnack("Standard", 5, "imgStandard", Credits("5.00"))
    db.addSnack("Budget", 10, "imgBudget", Credits("1.00"))

    await goto_wheel_screen(app)
    screen = app.screenManager.current_screen

    premium_id = snack_ids_with_prefix(app, "Premium")[0]
    standard_id = snack_ids_with_prefix(app, "Standard")[0]
    budget_id = snack_ids_with_prefix(app, "Budget")[0]

    screen.item_clicked(budget_id)
    await asyncio.sleep(0.2)

    values = win_table_values(app)
    assert screen.ids.cost_label.text == "One spin costs: 7.50 Credits"
    assert values[premium_id] == "133.33%"
    assert values[standard_id] == "66.67%"
    assert values[budget_id] == "N/A"

    screen.ids.spin_button.dispatch("on_release")
    await wait_for_spin_to_finish(app)
    await asyncio.sleep(0.2)

    values = win_table_values(app)
    assert screen.ids.cost_label.text == "One spin costs: 7.50 Credits"
    assert win_table_selected(app) == [premium_id, standard_id]
    assert values[premium_id] == "133.33%"
    assert values[standard_id] == "66.67%"
    assert values[budget_id] == "N/A"
