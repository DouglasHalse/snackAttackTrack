import decimal
import math

from logger import get_logger
from widgets.GridLayoutScreen import GridLayoutScreen
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.settingsManager import SettingName
from widgets.uiElements.textInputs import formatPercentage, parsePercentage
from app_types import Credits


logger = get_logger(__name__)


class AddSnackScreen(GridLayoutScreen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._confirm_in_progress = False
        self.ids.snackNameInput.setInputChangedCallback(self.updateText)
        self.ids.snackQuantityInput.setInputChangedCallback(self.updateText)
        self.ids.snackPriceInput.setInputChangedCallback(self.updateText)
        self.ids.snackFeeInput.setInputChangedCallback(self.updateText)
        self.ids.header.bind(on_back_button_pressed=self.on_back_button_pressed)

    def on_back_button_pressed(self, *args):
        self.manager.transitionToScreen("editSnacksScreen", transitionDirection="right")

    def on_pre_enter(self, *args):
        self._confirm_in_progress = False
        purchaseFee = self.manager.settingsManager.get_setting_value(
            settingName=SettingName.PURCHASE_FEE
        )
        self.ids.snackFeeInput.setText(formatPercentage(purchaseFee))
        self.ids.purchaseFeeLabel.text = (
            f"including fee of {formatPercentage(purchaseFee)}"
        )

    def on_leave(self, *args):
        self.ids.snackNameInput.setText("")
        self.ids.snackQuantityInput.setText("")
        self.ids.snackPriceInput.setText("")
        self.ids.numberOfItemsLabel.text = "? of ?"
        self.ids.pricePerItemLabel.text = "0.00 credits per item"
        return super().on_leave(*args)

    def updateText(self, instance, text):
        snackName = self.ids.snackNameInput.getText()
        if snackName == "":
            snackName = "?"

        purchaseFeeText = self.ids.snackFeeInput.getText()
        try:
            purchaseFee = parsePercentage(purchaseFeeText)
        except ValueError:
            purchaseFee = 0.0
        if not math.isfinite(purchaseFee):
            purchaseFee = 0.0

        self.ids.purchaseFeeLabel.text = (
            f"including fee of {formatPercentage(purchaseFee)}"
        )

        quantityText = self.ids.snackQuantityInput.getText()
        try:
            quantity = int(quantityText)
        except ValueError:
            quantity = 0

        if quantity <= 0:
            self.ids.numberOfItemsLabel.text = "? of ?"
            self.ids.pricePerItemLabel.text = "0.00 credits per item"
            return

        self.ids.numberOfItemsLabel.text = f"{quantity} of {snackName}"

        try:
            totalPrice = Credits(self.ids.snackPriceInput.getText())
        except decimal.InvalidOperation:
            self.ids.pricePerItemLabel.text = "0.00 credits per item"
            return

        totalPrice *= 1 + purchaseFee

        pricePerItem = totalPrice / quantity

        self.ids.pricePerItemLabel.text = f"{pricePerItem:.2f} credits per item"

    def onConfirm(self, *largs):  # pylint: disable=too-many-return-statements
        if self._confirm_in_progress:
            logger.debug("Ignoring repeated confirm activation")
            return

        snackName = self.ids.snackNameInput.getText()
        if snackName == "":
            ErrorMessagePopup(errorMessage="Snack name cannot be empty").open()
            return

        try:
            quantity = int(self.ids.snackQuantityInput.getText())
        except ValueError:
            ErrorMessagePopup(errorMessage="Quantity must be a valid number").open()
            return
        if quantity <= 0:
            ErrorMessagePopup(errorMessage="Quantity must be greater than 0").open()
            return

        try:
            totalPrice = Credits(self.ids.snackPriceInput.getText())
        except decimal.InvalidOperation:
            ErrorMessagePopup(errorMessage="Price must be a valid number").open()
            return
        if totalPrice < Credits("0.00"):
            ErrorMessagePopup(errorMessage="Price cannot be negative").open()
            return
        if totalPrice == Credits("0.00"):
            ErrorMessagePopup(errorMessage="Price cannot be 0").open()
            return

        try:
            purchaseFee = parsePercentage(self.ids.snackFeeInput.getText())
        except ValueError:
            purchaseFee = None
        if purchaseFee is None or not math.isfinite(purchaseFee):
            ErrorMessagePopup(errorMessage="Fee must be a valid number").open()
            return
        if purchaseFee < 0:
            ErrorMessagePopup(errorMessage="Fee cannot be negative").open()
            return

        priceWithFee = totalPrice * (1 + purchaseFee)

        pricePerItem = priceWithFee / quantity
        self._confirm_in_progress = True

        self.manager.database.addSnack(
            itemName=snackName,
            quantity=quantity,
            imageID="None",
            pricePerItem=pricePerItem,
        )
        self.manager.database.add_added_snack(
            snack_name=snackName,
            quantity=quantity,
            value=totalPrice,
        )
        logger.info(
            "Snack added: name='%s' qty=%d price=%.2f total_paid=%.2f",
            snackName,
            quantity,
            pricePerItem,
            totalPrice,
        )
        self.manager.transitionToScreen("editSnacksScreen", transitionDirection="right")

    def onCancel(self, *largs):
        self.manager.transitionToScreen("editSnacksScreen", transitionDirection="right")
