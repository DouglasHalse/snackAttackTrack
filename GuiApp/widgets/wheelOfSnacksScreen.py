from datetime import datetime
from decimal import Decimal

from app_types import Credits
from logger import get_logger
from widgets.GridLayoutScreen import GridLayoutScreen
from widgets.popups.insufficientFundsPopup import InsufficientFundsPopup
from widgets.popups.WinPopup import WinPopup
from widgets.settingsManager import SettingName


logger = get_logger(__name__)


class WheelOfSnacksScreen(GridLayoutScreen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.ids.header.bind(on_back_button_pressed=self.on_back_button_pressed)
        self.ids.wheel_widget.bind(on_spin_complete=self.on_spin_complete)
        self.winPopup = None
        self.insufficient_funds_popup = None
        self.isSpinning = False
        self.selected_snacks_stash = []
        self._snack_data = {}

    def on_back_button_pressed(self, *args):
        self.manager.transitionToScreen("mainUserPage", transitionDirection="right")

    def on_pre_enter(self, *args):
        super().on_pre_enter(*args)
        self.isSpinning = False
        all_snacks = self.manager.database.getAllSnacks()
        # Order snacks by pricePerItem
        all_snacks = sorted(all_snacks, key=lambda x: x.pricePerItem, reverse=True)
        self._snack_data = {snack.snackId: snack for snack in all_snacks}

        stash_ids = set(self.selected_snacks_stash)
        if stash_ids:
            selected_ids = {
                snack.snackId for snack in all_snacks if snack.snackId in stash_ids
            }
            self._set_win_table_rows(all_snacks, selected_ids)
            selected_snacks = [
                snack for snack in all_snacks if snack.snackId in selected_ids
            ]
            self.ids.wheel_widget.set_snacks(selected_snacks)
        else:
            self._set_win_table_rows(all_snacks, None)
            self.ids.wheel_widget.set_snacks(all_snacks)

        self.ids.wheel_widget.enable = True
        self.update_price_label()

        # Disable spin button if less than 2 snacks are available
        self.ids.spin_button.disabled = len(all_snacks) < 2

    def on_pre_leave(self, *args):
        # Keep the stash while payment setup is open so the selection is restored
        if self.manager.current != "editSystemSettingsScreen":
            self.selected_snacks_stash = []

    def on_leave(self, *args):
        self.ids.wheel_widget.enable = False
        if self.insufficient_funds_popup is not None:
            self.insufficient_funds_popup.dismiss()
            self.insufficient_funds_popup = None

    def enable_navigation_header_buttons(self, enable: bool):
        self.ids.header.ids.logoutButton.disabled = not enable
        self.ids.header.ids.backButton.disabled = not enable
        if not enable:
            self.manager.refreshCurrentPatron()

    def get_selected_snacks(self):
        selected_snack_ids = self.ids.win_table.getSelectedEntries()
        return [self._get_snack_data(snackId=snackId) for snackId in selected_snack_ids]

    def _get_snack_data(self, snackId):
        snack = self._snack_data.get(snackId)
        if snack is None:
            snack = self.manager.database.getSnack(snackId=snackId)
        return snack

    def _set_win_table_rows(self, snacks, selected_ids):
        table = self.ids.win_table
        if selected_ids is None:
            selected_ids = {snack.snackId for snack in snacks}
        selected_snacks = [snack for snack in snacks if snack.snackId in selected_ids]
        values = {}
        if selected_snacks:
            average_cost = self.caluclate_cost_to_spin(selected_snacks)
            values = {
                snack.snackId: self.get_value_gain_text(snack, average_cost)
                for snack in selected_snacks
            }
        table.ids["rw"].data = [
            {
                "clickableTable": table,
                "entryContents": [
                    snack.snackName,
                    values.get(snack.snackId, "N/A"),
                ],
                "columnProportions": table.columnProportions,
                "entryIdentifier": snack.snackId,
                "selected": snack.snackId in selected_ids,
            }
            for snack in snacks
        ]
        table.ids["rw"].scroll_y = 1.0

    def caluclate_cost_to_spin(self, selected_snacks):
        total = sum(s.pricePerItem for s in selected_snacks)
        return Credits(total / len(selected_snacks))

    def update_price_label(self):
        selected_snacks = self.get_selected_snacks()
        if len(selected_snacks) < 2:
            self.ids.cost_label.text = "Not enough snacks selected"
            return
        average_cost = self.caluclate_cost_to_spin(selected_snacks)

        self.ids.cost_label.text = f"One spin costs: {average_cost:.2f} credits"

    def update_wheel_snacks(self):
        selected_snacks = self.get_selected_snacks()
        self.ids.wheel_widget.set_snacks(selected_snacks)

    def get_value_gain_text(self, snack, average_cost):
        # Divide as Decimal so the ratio is not rounded to two decimals before
        # being shown as a percentage
        value_gain = Decimal(snack.pricePerItem) / Decimal(average_cost) * 100
        return f"{value_gain:.2f}%"

    def update_win_table_value_gains(self):
        table = self.ids.win_table
        selected_snacks_ids = table.getSelectedEntries()
        selected_snacks = [
            self._get_snack_data(snackId) for snackId in selected_snacks_ids
        ]
        average_cost = (
            self.caluclate_cost_to_spin(selected_snacks) if selected_snacks else None
        )
        rows = []
        for entry in table.ids["rw"].data:
            snack = self._get_snack_data(entry["entryIdentifier"])
            if average_cost is not None and entry.get("selected", False):
                value = self.get_value_gain_text(snack, average_cost)
            else:
                value = "N/A"
            rows.append({**entry, "entryContents": [snack.snackName, value]})
        table.ids["rw"].data = rows

    def set_win_table_snacks(self, snacks):
        self._set_win_table_rows(snacks, None)

    def item_clicked(self, snackId: int):
        # Prevent changing selection while spinning
        if self.isSpinning:
            return

        self.ids.win_table.toggleSelected(snackId)
        self.update_win_table_value_gains()
        self.update_price_label()
        self.update_wheel_snacks()

        # Disable spin button if less than 2 snacks are selected
        self.ids.spin_button.disabled = len(self.get_selected_snacks()) < 2

    def on_spin_complete(self, caller, snack, *args):
        self.winPopup = WinPopup(
            won_item=snack.snackName, size=(self.width / 1.5, self.height / 2)
        )
        logger.info(
            "Gamble result: patronId=%s won='%s'",
            self.manager.getCurrentPatron().patronId,
            snack.snackName,
        )
        self.winPopup.open()

        self.actions.finish("spin")
        self.isSpinning = False

        self.ids.spin_button.disabled = False
        self.enable_navigation_header_buttons(True)

        remaining_snacks = self.manager.database.getAllSnacks()
        remaining_snacks = sorted(
            remaining_snacks, key=lambda x: x.pricePerItem, reverse=True
        )

        # If there is only one snack left, go back to the main user page
        if len(remaining_snacks) == 1:
            self.manager.transitionToScreen("mainUserPage", transitionDirection="right")
            return

        # Get unselected snack ids to maintain their selection state after refreshing the win table
        unselected_snack_ids = set(self.ids.win_table.getUnselectedEntries())
        self._snack_data = {snack.snackId: snack for snack in remaining_snacks}
        selected_ids = {
            snack.snackId
            for snack in remaining_snacks
            if snack.snackId not in unselected_snack_ids
        }
        self._set_win_table_rows(remaining_snacks, selected_ids)

        # Disable spin button if less than 2 snacks are selected
        self.ids.spin_button.disabled = len(selected_ids) < 2

        self.update_price_label()
        selected_snacks = [
            snack for snack in remaining_snacks if snack.snackId in selected_ids
        ]
        self.ids.wheel_widget.set_snacks(selected_snacks)

    def stash_selected_snacks(self, *args):
        self.selected_snacks_stash = self.ids.win_table.getSelectedEntries()

    def on_going_to_top_up_screen(self, *args):
        self.manager.top_up_requestee = "wheelOfSnacksScreen"
        self.stash_selected_snacks()

    def _clear_insufficient_funds_popup(self, *_args):
        self.actions.finish("spin")
        self.insufficient_funds_popup = None

    def onSpinButtonPressed(self, *largs):
        selected_snacks = self.get_selected_snacks()
        if len(selected_snacks) < 2:
            return

        cost_to_spin = self.caluclate_cost_to_spin(selected_snacks)

        currentPatron = self.manager.getCurrentPatron()

        # A duplicated touch fires on_release twice; ignore the second one.
        if not self.actions.try_start("spin"):
            return

        if currentPatron.totalCredits < cost_to_spin:
            credits_needed = cost_to_spin - currentPatron.totalCredits
            logger.warning(
                "Insufficient funds for gamble: patronId=%s balance=%.2f needed=%.2f",
                currentPatron.patronId,
                currentPatron.totalCredits,
                cost_to_spin,
            )
            self.insufficient_funds_popup = InsufficientFundsPopup(
                screen_manager=self.manager, credits_needed=credits_needed
            )
            self.insufficient_funds_popup.bind(
                on_top_up_pressed=self.on_going_to_top_up_screen,
                on_top_up_blocked=self.stash_selected_snacks,
                on_dismiss=self._clear_insufficient_funds_popup,
            )
            self.insufficient_funds_popup.open()
            return

        #
        # Spin validation passed
        #

        logger.info(
            "Gamble started: patronId=%s cost=%.2f",
            currentPatron.patronId,
            cost_to_spin,
        )

        self.isSpinning = True

        exciting = self.manager.settingsManager.get_setting_value(
            settingName=SettingName.EXCITING_GAMBLING
        )

        self.ids.spin_button.disabled = True
        won_snack = self.ids.wheel_widget.spin(exciting)
        logger.info(
            "Gamble result predetermined: patronId=%s will_win='%s' (waiting for animation)",
            currentPatron.patronId,
            won_snack.snackName,
        )

        self.manager.database.subtractPatronCredits(
            patronID=currentPatron.patronId, creditsToSubtract=cost_to_spin
        )
        logger.info(
            "Gamble bet deducted: patronId=%s amount=%.2f",
            currentPatron.patronId,
            cost_to_spin,
        )

        if won_snack.quantity == 1:
            self.manager.database.removeSnack(snackId=won_snack.snackId)
        else:
            self.manager.database.subtractSnackQuantity(
                snackId=won_snack.snackId, quantity=1
            )

        won_snack.quantity = 1  # Assuming one snack is won per spin

        self.manager.database.addGambleTransaction(
            patronID=currentPatron.patronId,
            amountBeforeTransaction=currentPatron.totalCredits,
            amountAfterTransaction=currentPatron.totalCredits - cost_to_spin,
            transactionDate=datetime.now(),
            transactionItem=won_snack,
        )

        # Update current patron with new data
        self.manager.refreshCurrentPatron()

        self.enable_navigation_header_buttons(False)
