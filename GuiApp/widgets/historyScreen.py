from app_types import TransactionType, transactionTypeToPresentableString
from widgets.GridLayoutScreen import GridLayoutScreen
from widgets.popups.editSummaryPopup import EditSummaryPopup
from widgets.popups.gambleSummaryPopup import GambleSummaryPopup
from widgets.popups.purchaseSummaryPopup import PurchaseSummaryPopup
from widgets.popups.topUpSummaryPopup import TopUpSummaryPopup


SUMMARY_POPUP_BY_TRANSACTION_TYPE = {
    TransactionType.PURCHASE: PurchaseSummaryPopup,
    TransactionType.EDIT: EditSummaryPopup,
    TransactionType.TOP_UP: TopUpSummaryPopup,
    TransactionType.GAMBLE: GambleSummaryPopup,
}


class HistoryScreen(GridLayoutScreen):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.ids.header.bind(on_back_button_pressed=self.on_back_button_pressed)

    def on_back_button_pressed(self, *args):
        self.manager.transitionToScreen("profileScreen", transitionDirection="right")

    def on_pre_enter(self, *args):
        currentPatron = self.manager.getCurrentPatron()
        transactions = self.manager.database.getTransactions(currentPatron.patronId)

        # Redorder transactions so that the most recent transactions are at the top
        transactions = sorted(
            transactions, key=lambda x: x.transactionDate, reverse=True
        )

        table = self.ids.historyTable
        table.ids["rw"].data = [
            {
                "clickableTable": table,
                "entryContents": [
                    transaction.transactionDate.strftime("%Y-%m-%d %H:%M:%S"),
                    f"{transaction.amountBeforeTransaction:.2f}",
                    f"{transaction.amountAfterTransaction:.2f}",
                    transactionTypeToPresentableString(transaction.transactionType),
                ],
                "columnProportions": table.columnProportions,
                "entryIdentifier": transaction.transactionId,
                "selected": True,
            }
            for transaction in transactions
        ]
        return super().on_pre_enter(*args)

    def on_leave(self, *args):
        self.ids.historyTable.clearEntries()

    def onHistoryEntryPressed(self, transactionId):
        transaction = self.manager.database.getTransaction(transactionId)
        SUMMARY_POPUP_BY_TRANSACTION_TYPE[transaction.transactionType](
            historyData=transaction
        ).open()
