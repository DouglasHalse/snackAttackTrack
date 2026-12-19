from datetime import datetime
from decimal import InvalidOperation

from app_types import UserData, Credits
from kivy.properties import ObjectProperty
from logger import get_logger
from widgets.GridLayoutScreen import GridLayoutScreen
from widgets.popups.errorMessagePopup import ErrorMessagePopup, showCardAlreadyUsedError
from widgets.popups.removeConfirmationPopup import RemoveConfirmationPopup


logger = get_logger(__name__)


class EditUserScreen(GridLayoutScreen):
    user_to_edit = ObjectProperty(None, allownone=True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.ids.header.bind(on_back_button_pressed=self.on_back_button_pressed)
        self.remove_confirmation_popup = None

    def on_back_button_pressed(self, *args):
        self.manager.transitionToScreen("editUsersScreen", transitionDirection="right")

    def on_enter(self, *args):
        self.manager.RFIDReader.start(self.cardRead)
        return super().on_enter(*args)

    def on_pre_leave(self, *args):
        self.manager.RFIDReader.stop()
        return super().on_pre_leave(*args)

    def on_leave(self, *args):
        self.user_to_edit = None
        super().on_leave(*args)

    def on_user_to_edit(self, _, value):
        if value:
            self.ids.firstNameInput.setText(value.firstName)
            self.ids.lastNameInput.setText(value.lastName)
            self.ids.creditsInput.setText(f"{value.totalCredits:.2f}")
            self.ids.cardIdInput.setText(value.employeeID)
            if value.employeeID:
                self.ids.cardIdInput.header_text = "Login card (tap card to change)"
            else:
                self.ids.cardIdInput.header_text = "Login card (tap card to set)"
        else:
            self.ids.firstNameInput.setText("FIRSTNAME")
            self.ids.lastNameInput.setText("LASTNAME")
            self.ids.creditsInput.setText("AMOUNT")
            self.ids.cardIdInput.setText("CARD ID")
            self.ids.cardIdInput.header_text = "Login card"

    def cardRead(self, cardId, *args):
        self.ids.cardIdInput.setText(str(cardId))

    def onConfirm(self):  # pylint: disable=too-many-return-statements
        if (
            self.actions.is_blocked("confirm")
            or self.manager.current != "editUserScreen"
        ):
            return

        newFirstName = self.ids.firstNameInput.getText()
        newLastName = self.ids.lastNameInput.getText()
        newcardId = self.ids.cardIdInput.getText()
        newCredits = self.ids.creditsInput.getText()

        if newFirstName == "":
            ErrorMessagePopup(errorMessage="First name cannot be empty").open()
            return

        if newLastName == "":
            ErrorMessagePopup(errorMessage="Last name cannot be empty").open()
            return

        try:
            newCredits = Credits(newCredits)
        except (ValueError, InvalidOperation):
            ErrorMessagePopup(errorMessage="Credits must be a valid number").open()
            return

        if newCredits < 0:
            ErrorMessagePopup(errorMessage="Credits cannot be negative").open()
            return

        existingPatronId = self.manager.database.getPatronIdByCardId(newcardId)
        if (
            existingPatronId
            and existingPatronId != self.user_to_edit.patronId
            and newcardId != ""
        ):
            patron_with_id = self.manager.database.getPatronData(existingPatronId)
            showCardAlreadyUsedError(patron_with_id.firstName, patron_with_id.lastName)
            self.ids.cardIdInput.setText("")
            return

        newUserData = UserData(
            patronId=self.user_to_edit.patronId,
            firstName=newFirstName,
            lastName=newLastName,
            employeeID=newcardId,
            totalCredits=newCredits,
        )

        if not self.actions.try_start("confirm"):
            return
        if self.user_to_edit.totalCredits != newCredits:
            self.manager.database.addEditTransaction(
                patronID=self.user_to_edit.patronId,
                amountBeforeTransaction=self.user_to_edit.totalCredits,
                amountAfterTransaction=newCredits,
                transactionDate=datetime.now(),
            )

        self.manager.database.updatePatronData(
            patronId=self.user_to_edit.patronId, newUserData=newUserData
        )

        logger.info(
            "User edited: patronId=%s firstName='%s' lastName='%s' cardId='%s' credits=%.2f",
            self.user_to_edit.patronId,
            newFirstName,
            newLastName,
            newcardId,
            newCredits,
        )

        # Update current patron with new data
        self.manager.refreshCurrentPatron()

        self.manager.transitionToScreen("editUsersScreen", transitionDirection="right")

    def onCancel(self):
        self.manager.transitionToScreen("editUsersScreen", transitionDirection="right")

    def onRemove(self):
        if self.actions.is_blocked("remove"):
            return

        def on_removed_callback(*args):
            removed_id = self.user_to_edit.patronId
            removed_name = self.user_to_edit.firstName
            self.manager.database.removePatron(removed_id)
            logger.warning(
                "User removed: patronId=%s firstName='%s'", removed_id, removed_name
            )
            self.manager.transitionToScreen(
                "editUsersScreen", transitionDirection="right"
            )

        if not self.actions.try_start("remove"):
            return
        self.remove_confirmation_popup = RemoveConfirmationPopup(
            question_text=f"Are you sure you want to remove {self.user_to_edit.firstName}?"
        )
        self.remove_confirmation_popup.bind(
            on_removed=on_removed_callback,
            on_dismiss=self._clear_remove_confirmation_popup,
        )
        self.remove_confirmation_popup.open()

    def _clear_remove_confirmation_popup(self, *_args):
        self.actions.finish("remove")
        self.remove_confirmation_popup = None
