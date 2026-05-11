import logging

from app_types import LogLevel
from kivy.clock import Clock
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.spinner import SpinnerOption
from logger import get_logger
from widgets.GridLayoutScreen import GridLayoutScreen
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.removeConfirmationPopup import RemoveConfirmationPopup
from widgets.settingsManager import (
    PaymentMethodType,
    SettingName,
    SettingsManager,
    get_presentable_setting_name,
)
from widgets.uiElements.textInputs import TextInputPopup


class BoxLayoutButton(ButtonBehavior, BoxLayout):
    pass


class BoolSettingRow(GridLayout):
    def __init__(
        self, settingName: SettingName, settingManager: SettingsManager, **kwargs
    ):
        super().__init__(**kwargs)
        self.settingManager: SettingsManager = settingManager
        self.settingName: SettingName = settingName
        self.ids["settingName"].text = get_presentable_setting_name(self.settingName)
        currentValue = self.settingManager.get_setting_value(
            settingName=self.settingName
        )
        self.setImage(currentValue)

    def onSettingChanged(self, *largs):
        currentValue = self.settingManager.get_setting_value(
            settingName=self.settingName
        )
        newValue = not currentValue
        self.setImage(newValue)
        self.settingManager.set_setting_value(
            settingName=self.settingName, value=newValue
        )

    def setImage(self, isOn: bool):
        if isOn:
            self.ids["toggleButtonImage"].source = "Images/toggle-on.png"
        else:
            self.ids["toggleButtonImage"].source = "Images/toggle-off.png"


class ButtonOptionRow(GridLayout):
    __events__ = ("on_option_button_released",)

    def __init__(
        self,
        optionName: str,
        buttonText: str,
        settingManager: SettingsManager,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.settingManager: SettingsManager = settingManager
        self.ids.optionName.text = optionName
        self.ids.button.text = buttonText

        self.optionName = optionName

    def on_option_button_released(self, *largs):
        pass

    def on_release(self, *largs):
        self.dispatch("on_option_button_released")


class FloatSettingRow(GridLayout):
    def __init__(
        self, settingName: SettingName, settingManager: SettingsManager, **kwargs
    ):
        super().__init__(**kwargs)
        self.settingManager: SettingsManager = settingManager
        self.settingName: SettingName = settingName
        self.ids["settingName"].text = get_presentable_setting_name(self.settingName)
        settingValue = self.settingManager.get_setting_value(
            settingName=self.settingName
        )
        self.ids["textInput"].text = str(settingValue)
        self.ids["textInput"].bind(focus=self.on_focus)
        self.ids["textInput"].bind(text=self.on_text)

    def validateInput(self):
        try:
            newValue = float(self.ids["textInput"].text)
            self.settingManager.set_setting_value(
                settingName=self.settingName, value=newValue
            )
        except (TypeError, ValueError) as e:
            settingValue = self.settingManager.get_setting_value(
                settingName=self.settingName
            )
            self.ids["textInput"].text = str(settingValue)
            ErrorMessagePopup(str(e)).open()

    # Validate entry on enter
    def on_text(self, instance, *largs):
        self.validateInput()

    # Open popup on focus
    def on_focus(self, instance, value):
        if value:
            TextInputPopup(
                originalTextInputWidget=self.ids["textInput"],
                headerText="Edit " + get_presentable_setting_name(self.settingName),
                hintText="Setting value",
                inputFilter="float",
            ).open()


class StringSettingRow(GridLayout):
    def __init__(
        self, settingName: SettingName, settingManager: SettingsManager, **kwargs
    ):
        super().__init__(**kwargs)
        self.settingManager: SettingsManager = settingManager
        self.settingName: SettingName = settingName
        self.ids["settingName"].text = get_presentable_setting_name(self.settingName)
        settingValue = self.settingManager.get_setting_value(
            settingName=self.settingName
        )
        self.ids["textInput"].text = str(settingValue)
        self.ids["textInput"].bind(focus=self.on_focus)
        self.ids["textInput"].bind(text=self.on_text)

    def validateInput(self):
        try:
            newValue = str(self.ids["textInput"].text)
            self.settingManager.set_setting_value(
                settingName=self.settingName, value=newValue
            )
        except (TypeError, ValueError) as e:
            settingValue = self.settingManager.get_setting_value(
                settingName=self.settingName
            )
            self.ids["textInput"].text = str(settingValue)
            ErrorMessagePopup(str(e)).open()

    # Validate entry on enter
    def on_text(self, instance, *largs):
        self.validateInput()

    # Open popup on focus
    def on_focus(self, instance, value):
        if value:
            TextInputPopup(
                originalTextInputWidget=self.ids["textInput"],
                headerText="Edit " + get_presentable_setting_name(self.settingName),
                hintText=self.hint_text,
                inputFilter=self.input_filter,
            ).open()


class EnumSettingOption(SpinnerOption):
    """Custom option class for the Enum Setting Spinner dropdown items."""


class EnumSettingRow(GridLayout):
    """A setting row with a dropdown (Spinner) to pick from enum options.

    The spinner is populated with the display names of all enum members.
    Selecting an item saves the corresponding enum value to the setting.
    """

    def __init__(
        self,
        settingName: SettingName,
        settingManager: SettingsManager,
        enum_type: type,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.settingManager: SettingsManager = settingManager
        self.settingName: SettingName = settingName
        self.enum_type = enum_type
        self.ids["settingName"].text = get_presentable_setting_name(self.settingName)

        # Populate the spinner with display names of all enum options
        self.ids.spinner.values = [m.display_name() for m in list(self.enum_type)]
        self.ids.spinner.bind(text=self._on_spinner_text)

        self._update_display()

    def _update_display(self):
        current_value = self.settingManager.get_setting_value(
            settingName=self.settingName
        )
        member = self.enum_type(current_value)
        self.ids.spinner.text = member.display_name()

    def _on_spinner_text(self, spinner, text):
        """Called when the spinner selection changes."""
        for member in list(self.enum_type):
            if member.display_name() == text:
                self.settingManager.set_setting_value(
                    settingName=self.settingName, value=member.value
                )
                break


class SettingsSection(GridLayout):
    def __init__(self, sectionName: str, **kwargs):
        super().__init__(**kwargs)
        self.ids["sectionNameLabel"].text = sectionName


logger = get_logger(__name__)


class EditSystemSettingsScreen(GridLayoutScreen):
    # pylint: disable=too-many-locals,too-many-statements
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._payment_detail_row = None
        self._return_screen = "adminScreen"
        self._scroll_to_payment_on_enter = False
        Clock.schedule_once(lambda dt: self.init_settings())
        self.ids.header.bind(on_back_button_pressed=self.on_back_button_pressed)

    def on_back_button_pressed(self, *args):
        self.manager.transitionToScreen(
            self._return_screen, transitionDirection="right"
        )

    def open_for_payment_setup(self, return_screen: str):
        """Scroll to the payment detail row on entry and return to return_screen."""
        self._return_screen = return_screen
        self._scroll_to_payment_on_enter = True

    def on_enter(self, *args):
        if self._scroll_to_payment_on_enter:
            self._scroll_to_payment_on_enter = False
            self.scroll_to_payment_detail_setting()
        return super().on_enter(*args)

    def scroll_to_payment_detail_setting(self):
        """Scroll the settings view to the payment detail row (e.g. Swish number)."""
        if self._payment_detail_row:
            self.ids.settingsScrollView.scroll_to(self._payment_detail_row)

    def on_leave(self, *args):
        # Reset scroll view after leave
        self.ids.settingsScrollView.effect_y.reset(0)
        self.ids.settingsScrollView.scroll_y = 1.0
        self._return_screen = "adminScreen"
        self._scroll_to_payment_on_enter = False
        return super().on_leave(*args)

    def init_settings(self):
        # Navigation settings
        navigationSection = SettingsSection(sectionName="Navigation")
        autoLogoutOnPurchase = BoolSettingRow(
            settingName=SettingName.AUTO_LOGOUT_AFTER_PURCHASE,
            settingManager=self.manager.settingsManager,
        )
        autoLogoutTimeoutEnable = BoolSettingRow(
            settingName=SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE,
            settingManager=self.manager.settingsManager,
        )
        autoLogoutTimeoutTime = FloatSettingRow(
            settingName=SettingName.AUTO_LOGOUT_ON_IDLE_TIME,
            settingManager=self.manager.settingsManager,
        )

        # Disable AUTO_LOGOUT_TIMEOUT if AUTO_LOGOUT_ENABLE is False
        autoLogoutTimeoutTime.set_disabled(
            not self.manager.settingsManager.get_setting_value(
                settingName=SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE
            )
        )

        # Disable AUTO_LOGOUT_TIMEOUT if AUTO_LOGOUT_ENABLE is changed to False
        self.manager.settingsManager.register_on_setting_change_callback(
            SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE,
            lambda value: autoLogoutTimeoutTime.set_disabled(not value),
        )

        goToSplashScreenOnIdleEnable = BoolSettingRow(
            settingName=SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_ENABLE,
            settingManager=self.manager.settingsManager,
        )

        goToSplashScreenOnIdleTime = FloatSettingRow(
            settingName=SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_TIME,
            settingManager=self.manager.settingsManager,
        )

        # Disable GO_TO_SPLASH_SCREEN_ON_IDLE_TIME if GO_TO_SPLASH_SCREEN_ON_IDLE_ENABLE is False
        goToSplashScreenOnIdleTime.set_disabled(
            not self.manager.settingsManager.get_setting_value(
                settingName=SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_ENABLE
            )
        )

        # Disable GO_TO_SPLASH_SCREEN_ON_IDLE_TIME if GO_TO_SPLASH_SCREEN_ON_IDLE_ENABLE is changed to False
        self.manager.settingsManager.register_on_setting_change_callback(
            SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_ENABLE,
            lambda value: goToSplashScreenOnIdleTime.set_disabled(not value),
        )

        navigationSection.ids["sectionContent"].add_widget(autoLogoutOnPurchase)
        navigationSection.ids["sectionContent"].add_widget(autoLogoutTimeoutEnable)
        navigationSection.ids["sectionContent"].add_widget(autoLogoutTimeoutTime)
        navigationSection.ids["sectionContent"].add_widget(goToSplashScreenOnIdleEnable)
        navigationSection.ids["sectionContent"].add_widget(goToSplashScreenOnIdleTime)

        # Finalcial settings
        financialSection = SettingsSection(sectionName="Financial")
        purchaseFee = FloatSettingRow(
            settingName=SettingName.PURCHASE_FEE,
            settingManager=self.manager.settingsManager,
        )
        paymentMethodRow = EnumSettingRow(
            settingName=SettingName.PAYMENT_METHOD,
            settingManager=self.manager.settingsManager,
            enum_type=PaymentMethodType,
        )
        paymentSwishNumberRow = StringSettingRow(
            settingName=SettingName.PAYMENT_SWISH_NUMBER,
            settingManager=self.manager.settingsManager,
        )
        self._payment_detail_row = paymentSwishNumberRow

        financialSection.ids["sectionContent"].add_widget(purchaseFee)
        financialSection.ids["sectionContent"].add_widget(paymentMethodRow)
        financialSection.ids["sectionContent"].add_widget(paymentSwishNumberRow)

        buyScreenSection = SettingsSection(sectionName="Buy screen")

        orderInventoryByMostPurchased = BoolSettingRow(
            settingName=SettingName.ORDER_INVENTORY_BY_MOST_PURCHASED,
            settingManager=self.manager.settingsManager,
        )

        buyScreenSection.ids["sectionContent"].add_widget(orderInventoryByMostPurchased)

        # Gambling settings
        gamblingSection = SettingsSection(sectionName="Gambling")

        enableGambling = BoolSettingRow(
            settingName=SettingName.ENABLE_GAMBLING,
            settingManager=self.manager.settingsManager,
        )

        excitingGambling = BoolSettingRow(
            settingName=SettingName.EXCITING_GAMBLING,
            settingManager=self.manager.settingsManager,
        )

        excitingGambling.set_disabled(
            not self.manager.settingsManager.get_setting_value(
                settingName=SettingName.ENABLE_GAMBLING
            )
        )

        self.manager.settingsManager.register_on_setting_change_callback(
            SettingName.ENABLE_GAMBLING,
            lambda value: excitingGambling.set_disabled(not value),
        )

        gamblingSection.ids["sectionContent"].add_widget(enableGambling)
        gamblingSection.ids["sectionContent"].add_widget(excitingGambling)

        # History settings
        historySection = SettingsSection(sectionName="History")

        clearHistoryOption = ButtonOptionRow(
            optionName="Clear history",
            buttonText="Clear",
            settingManager=self.manager.settingsManager,
        )
        clearHistoryOption.bind(
            on_option_button_released=lambda x: self.clear_history()
        )

        historySection.ids["sectionContent"].add_widget(clearHistoryOption)

        # Logging settings
        loggingSection = SettingsSection(sectionName="Logging")
        logLevelRow = EnumSettingRow(
            settingName=SettingName.LOG_LEVEL,
            settingManager=self.manager.settingsManager,
            enum_type=LogLevel,
        )
        loggingSection.ids["sectionContent"].add_widget(logLevelRow)

        # When the log level setting changes, update the active logger
        def _update_log_level(value):
            level = logging.getLevelName(value)
            if not isinstance(level, int):
                level = logging.INFO
            root = logging.getLogger()
            root.setLevel(level)
            for handler in root.handlers:
                handler.setLevel(level)

        self.manager.settingsManager.register_on_setting_change_callback(
            SettingName.LOG_LEVEL,
            _update_log_level,
        )

        # Debug settings
        debugSection = SettingsSection(sectionName="Debug")
        debugAutoLogoutTimer = BoolSettingRow(
            settingName=SettingName.DEBUG_AUTO_LOGOUT_TIMER,
            settingManager=self.manager.settingsManager,
        )
        debugSection.ids["sectionContent"].add_widget(debugAutoLogoutTimer)

        # Add sections to the layout
        self.ids["settingsLayout"].add_widget(navigationSection)
        self.ids["settingsLayout"].add_widget(financialSection)
        self.ids["settingsLayout"].add_widget(buyScreenSection)
        self.ids["settingsLayout"].add_widget(gamblingSection)
        self.ids["settingsLayout"].add_widget(historySection)
        self.ids["settingsLayout"].add_widget(loggingSection)
        self.ids["settingsLayout"].add_widget(debugSection)

    # pylint: enable=too-many-locals

    def clear_history(self):
        def on_removed_callback(*args):
            self.manager.database.clear_added_snacks()
            self.manager.database.clear_transactions()
            self.manager.database.clear_lost_snacks()
            logger.info("Clearing history...")

        popup = RemoveConfirmationPopup(
            question_text="Are you sure you want to clear all history? This action cannot be undone.",
            custom_remove_button_text="Clear",
        )
        popup.bind(on_removed=on_removed_callback)
        popup.open()
