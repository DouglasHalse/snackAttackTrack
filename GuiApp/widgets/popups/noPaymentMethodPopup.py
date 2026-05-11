from kivy.uix.modalview import ModalView


class NoPaymentMethodPopup(ModalView):
    __events__ = ("on_cancel_pressed", "on_set_up_payment_pressed")

    def __init__(self, screen_manager, **kwargs):
        super().__init__(**kwargs)
        self.screen_manager = screen_manager

    def on_cancel_pressed(self):
        pass

    def on_set_up_payment_pressed(self):
        pass

    def on_cancel(self):
        self.dismiss()
        self.dispatch("on_cancel_pressed")

    def on_set_up_payment(self):
        return_screen = self.screen_manager.current
        self.dismiss()
        settings_screen = self.screen_manager.get_screen("editSystemSettingsScreen")
        settings_screen.open_for_payment_setup(return_screen=return_screen)
        self.screen_manager.transitionToScreen("editSystemSettingsScreen")
        self.dispatch("on_set_up_payment_pressed")
