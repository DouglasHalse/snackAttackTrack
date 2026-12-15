import os
import tempfile
from datetime import datetime

from app_types import UserData, Credits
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
        self.ids.header.bind(on_back_button_pressed=self.on_back)

    def on_back(self, _):
        self.manager.transitionToScreen(
            "topUpAmountScreen", transitionDirection="right"
        )

    def setAmountToBePayed(self, amount: Credits):
        assert isinstance(amount, Credits)
        self.amount_to_be_payed = amount

    def on_pre_enter(self, *args):
        self.userData = self.manager.getCurrentPatron()
        swishNumber = self.manager.settingsManager.get_setting_value(
            settingName=SettingName.PAYMENT_SWISH_NUMBER
        )
        qr_path = self.createQrCode(
            amount=self.amount_to_be_payed,
            name=self.userData.firstName,
            swishNumber=swishNumber,
        )
        self.ids["qrCodeImage"].source = qr_path
        self.ids["qrCodeImage"].reload()
        return super().on_pre_enter(*args)

    def onConfirm(self, *largs):
        credits_before = self.userData.totalCredits
        credits_after = credits_before + self.amount_to_be_payed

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

    def createQrCode(self, amount: float, name: str, swishNumber: str) -> str:
        qrCode = makeQRCode(
            f"https://app.swish.nu/1/p/sw/?sw={swishNumber}&amt={amount:.2f}&cur=SEK&msg=Snack%20Attack%20Top-up%20for%20{name}&src=qr"
        )
        qr_path = os.path.join(
            tempfile.gettempdir(), f"snackattack_qr_{os.getpid()}.png"
        )
        qrCode.save(qr_path)
        return qr_path
