from typing import Callable, Optional

from app_types import presentableFullName
from kivy.uix.modalview import ModalView
from logger import get_logger


logger = get_logger(__name__)


class ErrorMessagePopup(ModalView):
    def __init__(
        self,
        errorMessage: str,
        button_text: str = "Close",
        on_close: Optional[Callable[[], None]] = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.ids.errorMessagePopupLabel.text = errorMessage
        self.ids.closeButton.text = button_text
        self._on_close = on_close
        logger.warning("Error popup shown: %s", errorMessage)

    def close_button_pressed(self):
        self.dismiss()
        if self._on_close is not None:
            self._on_close()


def showCardAlreadyUsedError(first_name: str, last_name: str) -> None:
    """Open the duplicate-card error popup naming the patron who owns the card."""
    owner_name = presentableFullName(first_name, last_name)
    ErrorMessagePopup(errorMessage=f"Card ID is already used by {owner_name}").open()
