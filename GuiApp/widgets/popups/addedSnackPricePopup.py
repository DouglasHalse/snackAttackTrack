from decimal import InvalidOperation
from kivy.uix.modalview import ModalView

from app_types import Credits
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.oneShotPopup import OneShotPopupMixin


class AddedSnackPricePopup(OneShotPopupMixin, ModalView):
    __events__ = ("on_selection", "on_canceled")

    def confirm_button_pressed(self):
        if self._handled:
            return

        try:
            price = Credits(self.ids.priceInput.getText())
        except InvalidOperation:
            price = None

        if price is None or not price.is_finite():
            ErrorMessagePopup(errorMessage="Price must be a valid number").open()
            return

        if price < 0:
            ErrorMessagePopup(errorMessage="Price cannot be negative").open()
            return

        if price == Credits("0.00"):
            ErrorMessagePopup(errorMessage="Price cannot be 0").open()
            return

        if not self.claim_once():
            return
        self.dispatch("on_selection", price)
        self.dismiss()
