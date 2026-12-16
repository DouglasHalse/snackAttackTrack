"""Tests for the top-up payment screen QR code."""

# pylint: disable=protected-access
import hashlib
import os
import tempfile

import pytest
from qrcode import make as makeQRCode
from qrcode.image.pil import PilImage

from app_types import Credits
from tests.helpers import wait_for_screen
from widgets.settingsManager import SettingName


async def _open_payment_screen(app, amount: str):
    app.screenManager.RFIDReader.triggerFakeRead(card_id="123456789")
    await wait_for_screen(app.screenManager, "mainUserPage")
    app.screenManager.current_screen.ids.topUpOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "topUpAmountScreen")
    amount_screen = app.screenManager.current_screen
    amount_screen.ids.creditsToAdd.text = amount
    amount_screen.ids.continueButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "topUpPaymentScreen")
    return app.screenManager.current_screen


def _expected_qr(screen, app, amount: Credits):
    patron = app.screenManager.getCurrentPatron()
    swishNumber = app.screenManager.settingsManager.get_setting_value(
        SettingName.PAYMENT_SWISH_NUMBER
    )
    url = screen._swish_url(amount, patron.firstName, swishNumber)
    qr_image = makeQRCode(url, mask_pattern=0).get_image().convert("RGBA")
    return url, qr_image.tobytes(), qr_image.size


def _texture_digest(texture):
    return hashlib.sha256(texture.pixels).hexdigest()


@pytest.mark.asyncio
async def test_qr_code_is_rendered_in_memory_with_current_payment_details(
    monkeypatch, app_with_only_users
):
    app = app_with_only_users
    temp_dir = tempfile.gettempdir()
    files_before = set(os.listdir(temp_dir))

    def fail_save(*args, **kwargs):
        raise AssertionError("QR code must not be saved to disk")

    monkeypatch.setattr(PilImage, "save", fail_save)

    screen = await _open_payment_screen(app, "10.00")
    image = screen.ids["qrCodeImage"]
    url, pixels, size = _expected_qr(screen, app, Credits("10.00"))

    assert image.source in (None, "")
    assert image.texture is not None
    assert tuple(image.texture.size) == size
    assert _texture_digest(image.texture) == hashlib.sha256(pixels).hexdigest()
    assert screen._qrCode.payload == url
    screen.verifyQrCode()
    new_files = set(os.listdir(temp_dir)) - files_before
    assert not [name for name in new_files if name.startswith("snackattack_qr_")]


@pytest.mark.asyncio
async def test_qr_code_updates_for_new_amount_and_rejects_stale_texture(
    app_with_only_users,
):
    app = app_with_only_users
    screen = await _open_payment_screen(app, "10.00")
    image = screen.ids["qrCodeImage"]
    first_texture = image.texture
    first_digest = _texture_digest(first_texture)

    screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "topUpAmountScreen")
    app.screenManager.current_screen.ids.creditsToAdd.text = "25.00"
    app.screenManager.current_screen.ids.continueButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "topUpPaymentScreen")

    assert image.texture is not first_texture
    assert _texture_digest(image.texture) != first_digest
    _, pixels, _ = _expected_qr(screen, app, Credits("25.00"))
    assert _texture_digest(image.texture) == hashlib.sha256(pixels).hexdigest()
    screen.verifyQrCode()

    image.texture = first_texture
    with pytest.raises(RuntimeError, match="freshly generated texture"):
        screen.verifyQrCode()


@pytest.mark.asyncio
async def test_qr_code_verification_passes_on_reenter_with_same_amount(
    app_with_only_users,
):
    app = app_with_only_users
    screen = await _open_payment_screen(app, "10.00")
    image = screen.ids["qrCodeImage"]
    first_texture = image.texture
    first_digest = _texture_digest(first_texture)

    screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "topUpAmountScreen")
    app.screenManager.current_screen.ids.creditsToAdd.text = "10.00"
    app.screenManager.current_screen.ids.continueButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "topUpPaymentScreen")

    assert image.texture is not first_texture
    assert _texture_digest(image.texture) == first_digest
    screen.verifyQrCode()


@pytest.mark.asyncio
async def test_verify_qr_code_rejects_payload_mismatch(app_with_only_users):
    app = app_with_only_users
    screen = await _open_payment_screen(app, "10.00")

    screen.amount_to_be_payed = Credits("25.00")
    with pytest.raises(RuntimeError, match="does not match current payment details"):
        screen.verifyQrCode()
