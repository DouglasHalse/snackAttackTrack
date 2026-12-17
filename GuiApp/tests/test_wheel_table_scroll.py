"""Tests for snack-name scrolling in the Wheel of Snacks win table."""

import pytest

from app_types import SnackData
from tests.helpers import wait_for, wait_for_screen, wait_frames
from widgets.uiElements.labels import AutoScrollingLabel


@pytest.mark.asyncio
async def test_long_snack_name_scrolls_in_win_table(app):
    database = app.screenManager.database
    snack = max(database.getAllSnacks(), key=lambda item: item.pricePerItem)
    database.updateSnackData(
        snackId=snack.snackId,
        newSnackData=SnackData(
            snackId=snack.snackId,
            snackName="Extremely Long Snack Name That Cannot Fit In The Column",
            quantity=snack.quantity,
            imageID=snack.imageID,
            pricePerItem=snack.pricePerItem,
        ),
    )

    app.screenManager.RFIDReader.triggerFakeRead(card_id="555555555")
    await wait_for_screen(app.screenManager, "mainUserPage")
    app.screenManager.current_screen.ids.gambleOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "wheelOfSnacksScreen")

    table = app.screenManager.current_screen.ids.win_table
    await wait_frames(2)
    entries = [
        child
        for child in table.ids["rw"].layout_manager.children
        if getattr(child, "entryIdentifier", None) == snack.snackId
    ]
    assert entries
    name_label = next(
        child for child in entries[0].children if isinstance(child, AutoScrollingLabel)
    )
    await wait_for(
        lambda: name_label.widthOverhang > 0,
        message="long snack name did not overflow its column",
    )
    await wait_frames(2)
    assert name_label.ids.label.x != name_label.x
