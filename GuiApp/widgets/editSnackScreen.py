from decimal import InvalidOperation
from kivy.properties import ObjectProperty

from app_types import LostSnackReason, SnackData, Credits
from logger import get_logger
from widgets.GridLayoutScreen import GridLayoutScreen
from widgets.popups.addedSnackPricePopup import AddedSnackPricePopup
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.removalReasonPopup import RemovalReasonPopup
from widgets.popups.removeConfirmationPopup import RemoveConfirmationPopup


logger = get_logger(__name__)


class EditSnackScreen(GridLayoutScreen):
    snack_to_edit = ObjectProperty(None, allownone=True)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.ids.header.bind(on_back_button_pressed=self.on_back_button_pressed)
        self.added_snack_popup = None
        self.remove_snack_confirmation_popup = None
        self.remove_snack_reason_popup = None

    def on_back_button_pressed(self, *args):
        self.manager.transitionToScreen("editSnacksScreen", transitionDirection="right")

    def on_leave(self, *args):
        self.snack_to_edit = None
        if self.added_snack_popup:
            self.added_snack_popup.dismiss()
            self.added_snack_popup = None
        if self.remove_snack_confirmation_popup:
            self.remove_snack_confirmation_popup.dismiss()
            self.remove_snack_confirmation_popup = None
        if self.remove_snack_reason_popup:
            self.remove_snack_reason_popup.dismiss()
            self.remove_snack_reason_popup = None

        super().on_leave(*args)

    def on_snack_to_edit(self, _, value):
        self.actions.finish("confirm")
        if value:
            self.ids.snackNameInput.setText(value.snackName)
            self.ids.snackQuantityInput.setText(str(value.quantity))
            self.ids.snackPriceInput.setText(f"{value.pricePerItem:.2f}")
        else:
            self.ids.snackNameInput.setText("SNACKNAME")
            self.ids.snackQuantityInput.setText("QUANTITY")
            self.ids.snackPriceInput.setText("PRICE")

    def _clear_confirm_popup(self, *_args):
        self.actions.finish("confirm")
        self.added_snack_popup = None
        self.remove_snack_reason_popup = None

    def _clear_remove_confirmation_popup(self, *_args):
        self.actions.finish("remove")
        self.remove_snack_confirmation_popup = None

    def onConfirm(self):  # pylint: disable=too-many-return-statements
        if (
            self.actions.is_blocked("confirm")
            or self.manager.current != "editSnackScreen"
        ):
            return

        newSnackName = self.ids["snackNameInput"].getText()
        if newSnackName == "":
            ErrorMessagePopup(errorMessage="Snack name cannot be empty").open()
            return

        try:
            newSnackQuantity = int(self.ids["snackQuantityInput"].getText())
        except ValueError:
            ErrorMessagePopup(errorMessage="Quantity must be a valid number").open()
            return
        if newSnackQuantity <= 0:
            ErrorMessagePopup(errorMessage="Quantity must be greater than 0").open()
            return

        try:
            newSnackPrice = Credits(self.ids["snackPriceInput"].getText())
        except InvalidOperation:
            ErrorMessagePopup(errorMessage="Price must be a valid number").open()
            return
        if newSnackPrice < 0:
            ErrorMessagePopup(errorMessage="Price cannot be negative").open()
            return
        if newSnackPrice == Credits("0.00"):
            ErrorMessagePopup(errorMessage="Price cannot be 0").open()
            return

        if not self.actions.try_start("confirm"):
            return
        if newSnackQuantity < self.snack_to_edit.quantity:
            self.remove_snack_reason_popup = RemovalReasonPopup()

            def on_reason_selected(_, reason: LostSnackReason):
                quantity_removed = self.snack_to_edit.quantity - newSnackQuantity
                value_lost = self.snack_to_edit.pricePerItem * quantity_removed
                self.manager.database.add_lost_snack(
                    snack_name=newSnackName,
                    quantity=quantity_removed,
                    reason=reason,
                    total_value=value_lost,
                )
                logger.info(
                    "Snack quantity decreased: name='%s' old=%d new=%d removed=%d reason=%s value_lost=%.2f",
                    self.snack_to_edit.snackName,
                    self.snack_to_edit.quantity,
                    newSnackQuantity,
                    quantity_removed,
                    reason.display_name(),
                    value_lost,
                )
                self.finishEditingSnack(newSnackName, newSnackQuantity, newSnackPrice)

            self.remove_snack_reason_popup.bind(
                on_selection=on_reason_selected,
                on_dismiss=self._clear_confirm_popup,
            )
            self.remove_snack_reason_popup.open()
        elif newSnackQuantity > self.snack_to_edit.quantity:
            self.added_snack_popup = AddedSnackPricePopup()

            def on_price_confirmed(_, total_added_value: Credits):
                quantity_added = newSnackQuantity - self.snack_to_edit.quantity
                self.manager.database.add_added_snack(
                    snack_name=newSnackName,
                    quantity=quantity_added,
                    value=total_added_value,
                )
                logger.info(
                    "Snack restocked via added-snack prompt: name='%s' old=%d new=%d added=%d total_paid=%.2f",
                    self.snack_to_edit.snackName,
                    self.snack_to_edit.quantity,
                    newSnackQuantity,
                    quantity_added,
                    total_added_value,
                )
                self.finishEditingSnack(newSnackName, newSnackQuantity, newSnackPrice)

            self.added_snack_popup.bind(
                on_selection=on_price_confirmed,
                on_dismiss=self._clear_confirm_popup,
            )
            self.added_snack_popup.open()
        else:
            logger.info(
                "Snack edited (no qty change): name='%s' price -> %.2f",
                self.snack_to_edit.snackName,
                newSnackPrice,
            )
            self.finishEditingSnack(newSnackName, newSnackQuantity, newSnackPrice)

    def finishEditingSnack(
        self, newSnackName: str, newSnackQuantity: int, newSnackPrice: float
    ):
        old_price = self.snack_to_edit.pricePerItem
        old_qty = self.snack_to_edit.quantity

        if old_price != newSnackPrice:
            logger.info(
                "Snack '%s' (ID=%s) price changed: %.2f -> %.2f",
                newSnackName,
                self.snack_to_edit.snackId,
                old_price,
                newSnackPrice,
            )
        if old_qty != newSnackQuantity:
            logger.info(
                "Snack '%s' (ID=%s) quantity changed: %d -> %d",
                newSnackName,
                self.snack_to_edit.snackId,
                old_qty,
                newSnackQuantity,
            )

        newSnackData = SnackData(
            snackId=self.snack_to_edit.snackId,
            snackName=newSnackName,
            quantity=newSnackQuantity,
            imageID="None",
            pricePerItem=newSnackPrice,
        )
        self.manager.database.updateSnackData(
            snackId=self.snack_to_edit.snackId, newSnackData=newSnackData
        )
        self.manager.transitionToScreen("editSnacksScreen", transitionDirection="right")

    def onCancel(self):
        self.manager.transitionToScreen("editSnacksScreen", transitionDirection="right")

    def onRemove(self):
        if self.actions.is_blocked("remove"):
            return

        def on_removed_callback(*args):
            self.remove_snack_reason_popup = RemovalReasonPopup()

            def on_reason_selected(_, reason: LostSnackReason):
                snack_name = self.snack_to_edit.snackName
                snack_id = self.snack_to_edit.snackId
                quantity_removed = self.snack_to_edit.quantity
                value_lost = self.snack_to_edit.pricePerItem * quantity_removed
                self.manager.database.add_lost_snack(
                    snack_name=snack_name,
                    quantity=quantity_removed,
                    reason=reason,
                    total_value=value_lost,
                )
                logger.warning(
                    "Snack removed: snackId=%s name='%s' qty=%d value=%.2f reason=%s",
                    snack_id,
                    snack_name,
                    quantity_removed,
                    value_lost,
                    reason.display_name(),
                )
                self.manager.database.removeSnack(self.snack_to_edit.snackId)
                self.manager.transitionToScreen(
                    "editSnacksScreen", transitionDirection="right"
                )

            self.remove_snack_reason_popup.bind(on_selection=on_reason_selected)
            self.remove_snack_reason_popup.open()

        if not self.actions.try_start("remove"):
            return
        self.remove_snack_confirmation_popup = RemoveConfirmationPopup(
            question_text=f"Are you sure you want to remove {self.snack_to_edit.snackName}?",
        )
        self.remove_snack_confirmation_popup.bind(
            on_removed=on_removed_callback,
            on_dismiss=self._clear_remove_confirmation_popup,
        )
        self.remove_snack_confirmation_popup.open()
