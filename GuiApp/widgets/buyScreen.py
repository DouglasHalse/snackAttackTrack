from datetime import datetime
from enum import Enum

from app_types import SnackData, Credits
from logger import get_logger
from snackReorderer import SnackReorderer
from widgets.GridLayoutScreen import GridLayoutScreen
from widgets.popups.creditsAnimationPopup import CreditsAnimationPopup
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.insufficientFundsPopup import InsufficientFundsPopup
from widgets.settingsManager import SettingName


logger = get_logger(__name__)


class ItemLocation(Enum):
    INVENTORY = 0
    SHOPPINGCART = 1


class BuyScreen(GridLayoutScreen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.snackDict = {}
        self.snackStash = {}
        self._snack_data = {}
        self._purchase_in_progress = False
        self.ids.header.bind(on_back_button_pressed=self.on_back_button_pressed)
        self.insufficient_funds_popup = None
        self._empty_cart_popup = None

    def on_back_button_pressed(self, *args):
        self.manager.transitionToScreen("mainUserPage", transitionDirection="right")

    def stash_snacks_in_shopping_cart(self, *args):
        self.snackStash = {}
        for snack in self.getSnacksInShoppingCart():
            self.snackStash[snack.snackId] = snack.quantity

    def on_going_to_top_up_screen(self, *args):
        self.stash_snacks_in_shopping_cart()
        self.manager.top_up_requestee = "buyScreen"

    def pop_snack_stash(self):
        for snackId, quantity in self.snackStash.items():
            assert (
                snackId in self.snackDict
            ), "Snack ID from stash not found in snackDict"
            quantity_to_add_to_cart = min(
                quantity, self.snackDict[snackId][ItemLocation.INVENTORY]
            )
            self.snackDict[snackId][ItemLocation.INVENTORY] -= quantity_to_add_to_cart
            self.snackDict[snackId][
                ItemLocation.SHOPPINGCART
            ] += quantity_to_add_to_cart
            self.updateSnackInLists(snackId=snackId)
        self.snackStash = {}

    def on_pre_leave(self, *args):
        # Keep the stash while payment setup is open so the cart is restored on return
        if self.manager.current != "editSystemSettingsScreen":
            self.snackStash = {}
        if self.insufficient_funds_popup:
            self.insufficient_funds_popup.dismiss()
            self.insufficient_funds_popup = None
        return super().on_pre_leave(*args)

    def on_pre_enter(self, *args):
        self._purchase_in_progress = False
        self.initInventory()
        self.updateTotalPrice()
        return super().on_pre_enter(*args)

    def itemClickedInInventory(self, snackId: int):
        self.snackDict[snackId][ItemLocation.INVENTORY] -= 1
        self.snackDict[snackId][ItemLocation.SHOPPINGCART] += 1
        self.updateSnackInLists(snackId=snackId)
        self.updateTotalPrice()
        snack = self.manager.database.getSnack(snackId)
        logger.debug("Item added to cart: snack='%s' (ID=%s)", snack.snackName, snackId)

    def itemClickedInShoppingCart(self, snackId: int):
        self.snackDict[snackId][ItemLocation.SHOPPINGCART] -= 1
        self.snackDict[snackId][ItemLocation.INVENTORY] += 1
        self.updateSnackInLists(snackId=snackId)
        self.updateTotalPrice()
        snack = self.manager.database.getSnack(snackId)
        logger.debug(
            "Item removed from cart: snack='%s' (ID=%s)", snack.snackName, snackId
        )

    def updateSnackInLists(self, snackId: int):
        snackData = self._get_snack_data(snackId)

        if self.snackDict[snackId][ItemLocation.INVENTORY] == 0:
            self.ids.inventoryTable.removeEntry(entryIdentifier=snackId)
        elif self.ids.inventoryTable.hasEntry(entryIdentifier=snackId):
            self.ids.inventoryTable.updateEntry(
                entryIdentifier=snackId,
                newEntryContents=[
                    snackData.snackName,
                    str(self.snackDict[snackId][ItemLocation.INVENTORY]),
                    f"{snackData.pricePerItem:.2f}",
                ],
            )
        else:
            self.ids.inventoryTable.addEntry(
                entryContents=[
                    snackData.snackName,
                    str(self.snackDict[snackId][ItemLocation.INVENTORY]),
                    f"{snackData.pricePerItem:.2f}",
                ],
                entryIdentifier=snackId,
            )

        if self.snackDict[snackId][ItemLocation.SHOPPINGCART] == 0:
            self.ids.shoppingCartTable.removeEntry(entryIdentifier=snackId)
        elif self.ids.shoppingCartTable.hasEntry(entryIdentifier=snackId):
            self.ids.shoppingCartTable.updateEntry(
                entryIdentifier=snackId,
                newEntryContents=[
                    snackData.snackName,
                    str(self.snackDict[snackId][ItemLocation.SHOPPINGCART]),
                    f"{snackData.pricePerItem:.2f}",
                ],
            )
        else:
            self.ids.shoppingCartTable.addEntry(
                entryContents=[
                    snackData.snackName,
                    str(self.snackDict[snackId][ItemLocation.SHOPPINGCART]),
                    f"{snackData.pricePerItem:.2f}",
                ],
                entryIdentifier=snackId,
            )

    def initInventory(self):
        self.snackDict = {}
        snacks = self.manager.database.getAllSnacks()

        if self.manager.settingsManager.get_setting_value(
            settingName=SettingName.ORDER_INVENTORY_BY_MOST_PURCHASED
        ):
            mostPurchasedSnacks = self.manager.database.getMostPurchasedSnacksByPatron(
                patronId=self.manager.getCurrentPatron().patronId
            )

            SnackReorderer.reorder_snacks_based_on_guide_list(
                snacks_to_reorder=snacks, snack_guide_list=mostPurchasedSnacks
            )

        self._snack_data = {snack.snackId: snack for snack in snacks}
        entries = []
        for snack in snacks:
            self.snackDict[snack.snackId] = {
                ItemLocation.INVENTORY: snack.quantity,
                ItemLocation.SHOPPINGCART: 0,
            }
            entries.append(
                (
                    [
                        snack.snackName,
                        str(snack.quantity),
                        f"{snack.pricePerItem:.2f}",
                    ],
                    snack.snackId,
                )
            )

        inventoryTable = self.ids.inventoryTable
        self._set_table_entries(inventoryTable, entries)
        self._set_table_entries(self.ids.shoppingCartTable, [])

        if self.snackStash:
            self.pop_snack_stash()

    def _get_snack_data(self, snackId: int):
        snackData = self._snack_data.get(snackId)
        if snackData is None:
            snackData = self.manager.database.getSnack(snackId)
        return snackData

    def _set_table_entries(self, table, entries):
        table.ids["rw"].data = [
            {
                "clickableTable": table,
                "entryContents": contents,
                "columnProportions": table.columnProportions,
                "entryIdentifier": identifier,
                "selected": True,
            }
            for contents, identifier in entries
        ]
        table.ids["rw"].scroll_y = 1.0

    def updateTotalPrice(self):
        totalPrice = Credits("0.00")
        for snackId, locations in self.snackDict.items():
            snack = self._get_snack_data(snackId)
            totalPrice += snack.pricePerItem * locations[ItemLocation.SHOPPINGCART]
        self.ids["totalPriceLabel"].text = f"Total price: {totalPrice:.2f} credits"

    def isShoppingCartEmpty(self):
        for snackDictEntry in self.snackDict.items():
            snackInShoppingCart = snackDictEntry[1][ItemLocation.SHOPPINGCART]
            if snackInShoppingCart > 0:
                return False
        return True

    def getSnacksInShoppingCart(self) -> list[SnackData]:
        snacksInShoppingCart = []
        for snackDictEntry in self.snackDict.items():
            snackInShoppingCart = snackDictEntry[1][ItemLocation.SHOPPINGCART]
            if snackInShoppingCart > 0:
                snackId = snackDictEntry[0]
                snack = self.manager.database.getSnack(snackId)
                snackBought = SnackData(
                    snackId=snackId,
                    snackName=snack.snackName,
                    quantity=snackInShoppingCart,
                    imageID=snack.imageID,
                    pricePerItem=snack.pricePerItem,
                )
                snacksInShoppingCart.append(snackBought)
        return snacksInShoppingCart

    def getTotalPriceOfSnacks(self, snacks: list[SnackData]) -> Credits:
        totalPrice = Credits("0.00")
        for snack in snacks:
            totalPrice += snack.pricePerItem * snack.quantity
        return totalPrice

    def _clear_insufficient_funds_popup(self, *_args):
        self.insufficient_funds_popup = None

    def _clear_empty_cart_popup(self, *_args):
        self._empty_cart_popup = None

    def onBuy(self):
        # A duplicated touch fires on_release twice; ignore the second one.
        if self._purchase_in_progress:
            logger.debug("Ignoring repeated purchase activation")
            return

        if self.isShoppingCartEmpty():
            if self._empty_cart_popup is not None:
                return
            self._empty_cart_popup = ErrorMessagePopup(
                errorMessage="Shopping cart is empty"
            )
            self._empty_cart_popup.bind(on_dismiss=self._clear_empty_cart_popup)
            self._empty_cart_popup.open()
            return

        snacksInShoppingCart = self.getSnacksInShoppingCart()
        totalPrice = self.getTotalPriceOfSnacks(snacksInShoppingCart)

        currentPatron = self.manager.getCurrentPatron()

        if totalPrice > currentPatron.totalCredits:
            if self.insufficient_funds_popup is not None:
                return
            creditsNeeded = totalPrice - currentPatron.totalCredits
            logger.warning(
                "Insufficient funds for purchase: patronId=%s balance=%.2f needed=%.2f shortfall=%.2f",
                currentPatron.patronId,
                currentPatron.totalCredits,
                totalPrice,
                creditsNeeded,
            )
            self.insufficient_funds_popup = InsufficientFundsPopup(
                screen_manager=self.manager, credits_needed=creditsNeeded
            )
            self.insufficient_funds_popup.bind(
                on_top_up_pressed=self.on_going_to_top_up_screen,
                on_top_up_blocked=self.stash_snacks_in_shopping_cart,
                on_dismiss=self._clear_insufficient_funds_popup,
            )
            self.insufficient_funds_popup.open()
            return

        #
        # Purchase validation passed
        #

        self._purchase_in_progress = True
        creditsBeforePurchase = currentPatron.totalCredits
        creditsAfterPurchase = creditsBeforePurchase - totalPrice

        # Update snack database
        for snack in snacksInShoppingCart:
            if snack.quantity == self.manager.database.getSnack(snack.snackId).quantity:
                self.manager.database.removeSnack(snackId=snack.snackId)
            else:
                self.manager.database.subtractSnackQuantity(
                    snackId=snack.snackId, quantity=snack.quantity
                )

        # Update transaction database
        self.manager.database.addPurchaseTransaction(
            patronID=currentPatron.patronId,
            amountBeforeTransaction=creditsBeforePurchase,
            amountAfterTransaction=creditsAfterPurchase,
            transactionDate=datetime.now(),
            transactionItems=snacksInShoppingCart,
        )

        # Update patron credits
        self.manager.database.subtractPatronCredits(
            patronID=currentPatron.patronId, creditsToSubtract=totalPrice
        )

        # Update current patron with new data
        self.manager.refreshCurrentPatron()

        items_detail = ", ".join(
            f"{s.snackName}x{s.quantity}" for s in snacksInShoppingCart
        )
        logger.info(
            "Purchase completed: patronId=%s total=%.2f items=[%s]",
            currentPatron.patronId,
            totalPrice,
            items_detail,
        )

        CreditsAnimationPopup(
            title="Thank you for your purchase!",
            creditsBefore=creditsBeforePurchase,
            creditsAfter=creditsAfterPurchase,
        ).open()

        if self.manager.settingsManager.get_setting_value(
            settingName=SettingName.AUTO_LOGOUT_AFTER_PURCHASE
        ):
            self.manager.logout()
            self.manager.transitionToScreen("splashScreen", transitionDirection="right")
        else:
            self.manager.transitionToScreen("mainUserPage", transitionDirection="right")

    def onCancel(self):
        self.manager.transitionToScreen("mainUserPage", transitionDirection="right")
