from kivy.uix.screenmanager import Screen
from widgets.actionGate import ActionGateMixin
from widgets.popups.linkCardConfirmationPopup import LinkCardConfirmationPopup
from widgets.popups.errorMessagePopup import showCardAlreadyUsedError


class LinkCardScreen(ActionGateMixin, Screen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.card_id_to_link = None
        self.link_card_popup = None

    def on_pre_enter(self, *args):
        super().on_pre_enter(*args)
        self.add_users_from_database()

    def on_leave(self, *args):
        self.ids.usersTable.clearEntries()
        return super().on_leave(*args)

    def add_users_from_database(self):
        patrons = self.manager.database.getAllPatrons()
        for patron in patrons:
            self.ids.usersTable.addEntry(
                entryContents=[
                    patron.firstName,
                    patron.lastName,
                    patron.employeeID if patron.employeeID != "" else "None",
                ],
                entryIdentifier=patron.patronId,
            )

    def set_card_to_link(self, cardId):
        self.card_id_to_link = cardId

    def cancel(self):
        self.manager.transitionToScreen("splashScreen", transitionDirection="right")

    def on_user_entry_pressed(self, identifier):
        if self.actions.is_blocked("link"):
            return
        selectedPatron = self.manager.database.getPatronData(patronID=identifier)

        def on_confirm(*args):
            linked_patron_id = self.manager.database.getPatronIdByCardId(
                cardId=self.card_id_to_link
            )
            if (
                linked_patron_id is not None
                and linked_patron_id != selectedPatron.patronId
            ):
                linked_patron = self.manager.database.getPatronData(
                    patronID=linked_patron_id
                )
                showCardAlreadyUsedError(
                    linked_patron.firstName, linked_patron.lastName
                )
                return

            selectedPatron.employeeID = self.card_id_to_link
            self.manager.database.updatePatronData(
                patronId=selectedPatron.patronId, newUserData=selectedPatron
            )
            self.manager.transitionToScreen("splashScreen", transitionDirection="right")

        change_type = (
            LinkCardConfirmationPopup.NEW_CARD
            if selectedPatron.employeeID == ""
            else LinkCardConfirmationPopup.EXISTING_CARD
        )

        if not self.actions.try_start("link"):
            return
        self.link_card_popup = LinkCardConfirmationPopup(
            patron_to_edit=selectedPatron,
            change_type=change_type,
        )
        self.link_card_popup.bind(
            on_confirm=on_confirm,
            on_dismiss=self._clear_link_card_popup,
        )
        self.link_card_popup.open()

    def _clear_link_card_popup(self, *_args):
        self.actions.finish("link")
        self.link_card_popup = None
