from kivy.uix.screenmanager import Screen
from logger import get_logger
from widgets.popups.errorMessagePopup import ErrorMessagePopup, showCardAlreadyUsedError


logger = get_logger(__name__)


class CreateUserScreen(Screen):
    def __init__(self, **kwargs):
        self.cardId = None
        self.update_event = None
        super().__init__(**kwargs)

    def registerUser(self):
        """Handle the registration logic."""
        firstName = self.ids.firstNameInput.getText()
        lastName = self.ids.lastNameInput.getText()
        cardId = self.ids.cardIdInput.getText()

        if firstName == "":
            ErrorMessagePopup(errorMessage="First name cannot be empty").open()
            return

        if lastName == "":
            ErrorMessagePopup(errorMessage="Last name cannot be empty").open()
            return

        existingPatronId = self.manager.database.getPatronIdByCardId(cardId)
        if existingPatronId and cardId != "":
            patronWithTheId = self.manager.database.getPatronData(existingPatronId)
            showCardAlreadyUsedError(
                patronWithTheId.firstName, patronWithTheId.lastName
            )
            self.ids.cardIdInput.setText("")
            return

        self.manager.database.addPatron(firstName, lastName, cardId)
        logger.info("User created: firstName='%s' lastName='%s'", firstName, lastName)

        self.manager.transitionToScreen("loginScreen", transitionDirection="right")

    def cancel(self):
        """Handle the cancel action."""
        self.manager.transitionToScreen("loginScreen", transitionDirection="right")

    def cardRead(self, cardId, *args):
        self.ids.cardIdInput.setText(str(cardId))

    def on_enter(self, *args):
        self.manager.RFIDReader.start(self.cardRead)
        return super().on_enter(*args)

    def on_pre_leave(self, *args):
        self.manager.RFIDReader.stop()
        return super().on_pre_leave(*args)

    def on_leave(self, *args):
        self.ids.firstNameInput.clearText()
        self.ids.lastNameInput.clearText()
        self.ids.cardIdInput.clearText()
        return super().on_leave(*args)
