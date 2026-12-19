from app_types import LostSnackReason
from kivy.uix.modalview import ModalView

from widgets.popups.oneShotPopup import OneShotPopupMixin


class RemovalReasonPopup(OneShotPopupMixin, ModalView):
    __events__ = ("on_selection", "on_canceled")

    def _select(self, reason: LostSnackReason):
        if not self.claim_once():
            return
        self.dispatch("on_selection", reason)
        self.dismiss()

    def stolen_button_pressed(self):
        self._select(LostSnackReason.STOLEN)

    def expired_button_pressed(self):
        self._select(LostSnackReason.EXPIRED)

    def damaged_button_pressed(self):
        self._select(LostSnackReason.DAMAGED)
