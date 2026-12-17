"""Modal popup shown while a long-running action is in progress."""

from kivy.uix.modalview import ModalView


class ProgressPopup(ModalView):
    auto_dismiss = False

    def __init__(self, message: str, **kwargs):
        super().__init__(**kwargs)
        self.ids.progressLabel.text = message

    def set_message(self, message: str):
        self.ids.progressLabel.text = message
