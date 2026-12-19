class OneShotPopupMixin:
    """Allow one button action per open() of a popup."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._handled = False

    def open(self, *largs, **kwargs):
        self._handled = False
        return super().open(*largs, **kwargs)

    def claim_once(self) -> bool:
        if self._handled:
            return False
        self._handled = True
        return True

    def on_selection(self, _value):
        pass

    def on_canceled(self):
        pass

    def cancel_button_pressed(self):
        if not self.claim_once():
            return
        self.dispatch("on_canceled")
        self.dismiss()
