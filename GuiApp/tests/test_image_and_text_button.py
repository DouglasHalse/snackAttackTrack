"""Tests for ImageAndTextButton label auto-fit."""

import pytest
from kivy.core.text import Label as CoreLabel
from kivy.core.window import Window

from tests.helpers import wait_frames, wait_for_screen
from widgets.uiElements.buttons import fit_label_font_size

LONG_LABEL = "Wheel of Snacks"
WIDTHS = [226.66666666666666, 301.3333333333333, 386.6666666666667, 600.0]


def bold_text_width(text, font_size):
    label = CoreLabel(text=text, font_size=font_size, bold=True)
    label.refresh()
    return label.texture.size[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("width", WIDTHS)
async def test_fit_label_font_size_shrinks_long_text_to_fit(kivy_app, width):
    font_size = fit_label_font_size(LONG_LABEL, width)

    assert font_size < width / 8
    assert bold_text_width(LONG_LABEL, font_size) <= width * 0.87
    await wait_frames(1)


@pytest.mark.asyncio
async def test_fit_label_font_size_keeps_base_size_for_short_text(kivy_app):
    assert fit_label_font_size("Buy", 226.66666666666666) == 226.66666666666666 / 8
    assert fit_label_font_size("", 226.66666666666666) == 226.66666666666666 / 8
    assert fit_label_font_size(LONG_LABEL, 0) == 0
    await wait_frames(1)


@pytest.mark.asyncio
async def test_main_menu_labels_fit_at_multiple_resolutions(app):
    app.screenManager.RFIDReader.triggerFakeRead(card_id="555555555")
    await wait_for_screen(app.screenManager, "mainUserPage")
    try:
        for width, height in ((800, 480), (1024, 768), (1280, 800)):
            Window.size = (width, height)
            await wait_frames(8)

            screen = app.screenManager.current_screen
            gamble_label = screen.ids.gambleOption.ids.text
            assert gamble_label.texture_size[0] <= gamble_label.width * 0.87
            assert gamble_label.font_size < gamble_label.width / 8

            buy_label = screen.ids.buyOption.ids.text
            assert buy_label.font_size == pytest.approx(buy_label.width / 8)
    finally:
        Window.size = (1280, 800)
        await wait_frames(4)
