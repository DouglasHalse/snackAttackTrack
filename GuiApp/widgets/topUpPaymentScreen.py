import hashlib
from datetime import datetime
from types import SimpleNamespace

from app_types import UserData, Credits
from kivy.graphics.texture import Texture
from logger import get_logger
from qrcode import make as makeQRCode
from widgets.GridLayoutScreen import GridLayoutScreen
from widgets.popups.creditsAnimationPopup import CreditsAnimationPopup
from widgets.settingsManager import SettingName


logger = get_logger(__name__)


class TopUpPaymentScreen(GridLayoutScreen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.userData: UserData = None
        self.amount_to_be_payed: Credits = None
        self._qrCode = None
        self._top_up_in_progress = False
        self.ids.header.bind(on_back_button_pressed=self.on_back)

    def on_back(self, _):
        self.manager.transitionToScreen(
            "topUpAmountScreen", transitionDirection="right"
        )

    def setAmountToBePayed(self, amount: Credits):
        assert isinstance(amount, Credits)
        self.amount_to_be_payed = amount

    def on_pre_enter(self, *args):
        self._top_up_in_progress = False
        self.userData = self.manager.getCurrentPatron()
        swishNumber = self.manager.settingsManager.get_setting_value(
            settingName=SettingName.PAYMENT_SWISH_NUMBER
        )
        self.updateQrCode(
            amount=self.amount_to_be_payed,
            name=self.userData.firstName,
            swishNumber=swishNumber,
        )
        self.verifyQrCode()
        return super().on_pre_enter(*args)

    def onConfirm(self, *largs):
        if self._top_up_in_progress:
            logger.debug("Ignoring repeated top-up confirmation")
            return

        credits_before = self.userData.totalCredits
        credits_after = credits_before + self.amount_to_be_payed
        self._top_up_in_progress = True

        self.manager.database.addTopUpTransaction(
            patronID=self.userData.patronId,
            amountBeforeTransaction=credits_before,
            amountAfterTransaction=credits_after,
            transactionDate=datetime.now(),
        )
        self.manager.database.addCredits(
            self.userData.patronId, self.amount_to_be_payed
        )

        logger.info(
            "Top-up succeeded: patronId=%s amount=%.2f new_balance=%.2f",
            self.userData.patronId,
            self.amount_to_be_payed,
            credits_after,
        )

        # Update current patron with new data
        self.manager.refreshCurrentPatron()

        CreditsAnimationPopup(
            title="Thank you for your top-up!",
            creditsBefore=credits_before,
            creditsAfter=credits_after,
        ).open()

        self.manager.transition_back_from_top_up()

    def onCancel(self, *largs):
        self.manager.transition_back_from_top_up()

    def updateQrCode(self, amount: float, name: str, swishNumber: str) -> None:
        payload = self._swish_url(amount, name, swishNumber)
        qrCode = makeQRCode(payload, mask_pattern=0)
        qrImage = qrCode.get_image().convert("RGBA")
        pixels = qrImage.tobytes()

        texture = Texture.create(size=qrImage.size, colorfmt="rgba")
        texture.blit_buffer(pixels, colorfmt="rgba", bufferfmt="ubyte")
        texture.flip_vertical()

        previousQrCode = self._qrCode
        self.ids["qrCodeImage"].texture = texture
        self._qrCode = SimpleNamespace(
            payload=payload,
            texture=texture,
            pixelDigest=hashlib.sha256(pixels).hexdigest(),
            size=qrImage.size,
            previousPayload=getattr(previousQrCode, "payload", None),
            previousPixelDigest=getattr(previousQrCode, "pixelDigest", None),
        )

    def verifyQrCode(self) -> None:
        swishNumber = self.manager.settingsManager.get_setting_value(
            settingName=SettingName.PAYMENT_SWISH_NUMBER
        )
        expectedPayload = self._swish_url(
            self.amount_to_be_payed,
            self.userData.firstName,
            swishNumber,
        )
        qrCode = self._qrCode
        if qrCode is None or qrCode.payload != expectedPayload:
            raise RuntimeError(
                "Displayed QR code does not match current payment details"
            )
        image = self.ids["qrCodeImage"]
        if image.source not in (None, ""):
            raise RuntimeError("QR code image is loaded from a file source")
        texture = image.texture
        if texture is None or texture is not qrCode.texture:
            raise RuntimeError(
                "QR code image is not showing the freshly generated texture"
            )
        if tuple(texture.size) != tuple(qrCode.size):
            raise RuntimeError("QR code texture has unexpected dimensions")
        if (
            qrCode.previousPayload is not None
            and qrCode.previousPayload != expectedPayload
            and qrCode.pixelDigest == qrCode.previousPixelDigest
        ):
            raise RuntimeError(
                "QR code texture content still matches the previous payment"
            )

    def _swish_url(self, amount: float, name: str, swishNumber: str) -> str:
        return (
            f"https://app.swish.nu/1/p/sw/?sw={swishNumber}&amt={amount:.2f}"
            f"&cur=SEK&msg=Snack%20Attack%20Top-up%20for%20{name}&src=qr"
        )
