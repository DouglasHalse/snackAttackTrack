import logging
import os
import threading

import logger as app_logger
from app_restart import restart_app
from app_types import LogLevel
from backup import (
    BackupError,
    BackupInfo,
    apply_restore,
    create_backup,
    list_backups,
    stage_restore,
    validate_backup,
)
from kivy.animation import Animation
from kivy.clock import Clock, mainthread
from kivy.uix.gridlayout import GridLayout
from kivy.uix.spinner import SpinnerOption
from logger import get_logger
from usb_manager import USBError, USBManager
from widgets.GridLayoutScreen import GridLayoutScreen
from widgets.deviceSettingsSection import (
    create_device_settings_section,
    create_power_settings_section,
)
from widgets.updateSettingsSection import create_update_settings_section
from widgets.popups.backupSelectionPopup import BackupSelectionPopup
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.progressPopup import ProgressPopup
from widgets.popups.removeConfirmationPopup import RemoveConfirmationPopup
from widgets.settingsManager import (
    PaymentMethodType,
    SettingName,
    SettingsManager,
    get_presentable_setting_name,
)
from widgets.uiElements.buttons import ClickableBoxLayout
from widgets.uiElements.textInputs import (
    TextInputPopup,
    enablePercentageInput,
    formatPercentage,
    parsePercentage,
)


class SettingToggleButton(ClickableBoxLayout):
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
        self,
        settingName: SettingName,
        settingManager: SettingsManager,
        percentage: bool = False,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.settingManager: SettingsManager = settingManager
        self.settingName: SettingName = settingName
        self.percentage = percentage
        self.ids["settingName"].text = get_presentable_setting_name(self.settingName)
        settingValue = self.settingManager.get_setting_value(
            settingName=self.settingName
        )
        if self.percentage:
            enablePercentageInput(self.ids["textInput"])
        self.ids["textInput"].text = self.formatValue(settingValue)
        self.ids["textInput"].bind(focus=self.on_focus)
        self.ids["textInput"].bind(text=self.on_text)

    def formatValue(self, value) -> str:
        if self.percentage:
            return formatPercentage(value)
        return str(value)

    def parseValue(self, text: str) -> float:
        if self.percentage:
            return parsePercentage(text)
        return float(text)

    def validateInput(self):
        try:
            newValue = self.parseValue(self.ids["textInput"].text)
            self.settingManager.set_setting_value(
                settingName=self.settingName, value=newValue
            )
        except (TypeError, ValueError) as e:
            settingValue = self.settingManager.get_setting_value(
                settingName=self.settingName
            )
            self.ids["textInput"].text = self.formatValue(settingValue)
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
                inputFilter="percentage" if self.percentage else "float",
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
        newValue = self.ids["textInput"].text
        self.settingManager.set_setting_value(
            settingName=self.settingName, value=newValue
        )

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
        self._update_display()
        self.ids.spinner.bind(text=self._on_spinner_text)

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


class EditSystemSettingsScreen(
    GridLayoutScreen
):  # pylint: disable=too-many-instance-attributes
    # pylint: disable=too-many-locals,too-many-statements
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._payment_detail_row = None
        self._return_screen = "adminScreen"
        self._scroll_to_payment_on_enter = False
        self._backupRow = None
        self._restoreRow = None
        self._backupRestoreBusy = False
        self._progressPopup = None
        self._updateController = None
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
        result = super().on_enter(*args)
        if self._updateController is not None:
            self._updateController.check_for_updates()
        return result

    def scroll_to_payment_detail_setting(self):
        """Scroll the settings view to the payment detail row (e.g. Swish number)."""
        if self._payment_detail_row:
            self.ids.settingsScrollView.scroll_to(self._payment_detail_row)

    def on_leave(self, *args):
        # Stop any running scroll_to animation before resetting scroll view
        Animation.stop_all(self.ids.settingsScrollView, "scroll_x", "scroll_y")
        self.ids.settingsScrollView.effect_y.reset(0)
        self.ids.settingsScrollView.scroll_y = 1.0
        self._return_screen = "adminScreen"
        self._scroll_to_payment_on_enter = False
        return super().on_leave(*args)

    def init_settings(self):
        # Software update settings
        updateSection = create_update_settings_section(
            settings_manager=self.manager.settingsManager,
            restartCallback=self._restart_for_update,
        )
        self._updateController = updateSection.updateController

        # Device hardware settings
        deviceSection = create_device_settings_section(
            settings_manager=self.manager.settingsManager
        )
        powerSection = create_power_settings_section(
            settings_manager=self.manager.settingsManager,
            beforePoweroff=self._prepare_for_power_action,
        )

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
            percentage=True,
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

        # Backup & restore settings
        backupSection = SettingsSection(sectionName="Backup & restore")
        self._backupRow = ButtonOptionRow(
            optionName="Back up data",
            buttonText="Back up",
            settingManager=self.manager.settingsManager,
        )
        self._backupRow.bind(on_option_button_released=lambda x: self.backupData())
        self._restoreRow = ButtonOptionRow(
            optionName="Restore data",
            buttonText="Restore",
            settingManager=self.manager.settingsManager,
        )
        self._restoreRow.bind(on_option_button_released=lambda x: self.restoreData())
        backupSection.ids["sectionContent"].add_widget(self._backupRow)
        backupSection.ids["sectionContent"].add_widget(self._restoreRow)

        # Add sections to the layout
        self.ids["settingsLayout"].add_widget(updateSection)
        self.ids["settingsLayout"].add_widget(deviceSection)
        self.ids["settingsLayout"].add_widget(navigationSection)
        self.ids["settingsLayout"].add_widget(financialSection)
        self.ids["settingsLayout"].add_widget(buyScreenSection)
        self.ids["settingsLayout"].add_widget(gamblingSection)
        self.ids["settingsLayout"].add_widget(historySection)
        self.ids["settingsLayout"].add_widget(loggingSection)
        self.ids["settingsLayout"].add_widget(debugSection)
        self.ids["settingsLayout"].add_widget(backupSection)
        self.ids["settingsLayout"].add_widget(powerSection)

    def _prepare_for_power_action(self):
        """Close the database cleanly before a reboot or shutdown."""
        try:
            self.manager.database.close()
        except Exception:  # pylint: disable=broad-exception-caught
            logger.exception("Failed to close database before power action")

    def _restart_for_update(self):
        """Close the database and relaunch the freshly installed app files."""
        self._prepare_for_power_action()
        restart_app()

    # pylint: enable=too-many-locals

    def _setBackupRestoreBusy(self, busy: bool):
        self._backupRestoreBusy = busy
        self._backupRow.ids.button.disabled = busy
        self._restoreRow.ids.button.disabled = busy

    def _showProgress(self, message: str):
        if self._progressPopup is None:
            self._progressPopup = ProgressPopup(message=message)
            self._progressPopup.open()
        else:
            self._progressPopup.set_message(message)

    def _hideProgress(self):
        if self._progressPopup is not None:
            self._progressPopup.dismiss(animation=False)
            self._progressPopup = None

    @mainthread
    def _onBackupRestoreFailed(self, message: str):
        self._hideProgress()
        self._setBackupRestoreBusy(False)
        ErrorMessagePopup(message).open()

    @mainthread
    def _onBackupFinished(self, info: BackupInfo, unmounted: bool, drive: str):
        self._hideProgress()
        self._setBackupRestoreBusy(False)
        removable = (
            "The USB stick was unmounted. You can remove it now."
            if unmounted
            else "Close this message, then remove the USB stick."
        )
        relative_path = os.path.relpath(info.archive_path, drive).replace(os.sep, "/")
        ErrorMessagePopup(
            "Backup saved to the USB stick:\n"
            f"{relative_path}\n\n"
            f"{info.counts.get('Patrons', 0)} users, "
            f"{info.counts.get('Snacks', 0)} snacks, "
            f"{info.counts.get('Transactions', 0)} transactions\n\n"
            f"{removable}"
        ).open()

    @staticmethod
    def _releaseDrive(target_drive: str):
        threading.Thread(
            target=USBManager.unmount_drive,
            args=(target_drive,),
            daemon=True,
        ).start()

    @staticmethod
    def _checkBackupOnStick(drive: str, archive_path: str):
        expected_name = os.path.basename(archive_path)
        archived = next(
            (
                backup
                for backup in list_backups(drive)
                if os.path.basename(backup.archive_path) == expected_name
            ),
            None,
        )
        if archived is None:
            raise BackupError("The backup was not found on the USB stick after saving.")
        try:
            validate_backup(archived.archive_path)
        except BackupError as error:
            raise BackupError(
                "The backup could not be verified on the USB stick."
            ) from error

    def _runBackupWorker(self):
        mounted_drive = None
        try:
            mounted_drive = USBManager.detect_drives()[0]
            info = create_backup(
                destination_drive=mounted_drive,
                database_path=self.manager.database.database_path,
                settings_path=self.manager.settingsManager.file_path,
                log_dir=app_logger.LOG_DIR,
            )
            if not USBManager.unmount_drive(mounted_drive):
                raise BackupError("Could not finish writing to the USB stick.")
            mounted_drive = None
            mounted_drive = USBManager.detect_drives()[0]
            self._checkBackupOnStick(mounted_drive, info.archive_path)
            unmounted = USBManager.unmount_drive(mounted_drive)
        except (USBError, BackupError, OSError) as error:
            if mounted_drive:
                USBManager.unmount_drive(mounted_drive)
            self._onBackupRestoreFailed(str(error))
            return
        self._onBackupFinished(info, unmounted, mounted_drive)

    def backupData(self, *_args):
        """Export store data to the inserted USB stick."""
        if self._backupRestoreBusy:
            return
        self._setBackupRestoreBusy(True)
        self._showProgress("Backing up data to the USB stick...\nPlease wait.")
        threading.Thread(target=self._runBackupWorker, daemon=True).start()

    @mainthread
    def _onBackupsListed(self, target_drive: str, backups):
        self._hideProgress()
        self._setBackupRestoreBusy(False)
        popup = BackupSelectionPopup(backups=backups)
        popup.bind(
            on_selected=lambda _popup, backup: self._confirmRestore(
                target_drive, backup
            ),
            on_canceled=lambda _popup: self._releaseDrive(target_drive),
        )
        popup.open()

    def _runListBackupsWorker(self):
        mounted_drive = None
        try:
            mounted_drive = USBManager.detect_drives()[0]
            backups = list_backups(mounted_drive)
            if not backups:
                raise BackupError("No backups were found on the USB stick.")
        except (USBError, BackupError, OSError) as error:
            if mounted_drive:
                USBManager.unmount_drive(mounted_drive)
            self._onBackupRestoreFailed(str(error))
            return
        self._onBackupsListed(mounted_drive, backups)

    def restoreData(self, *_args):
        """Pick a backup from the USB stick and restore it."""
        if self._backupRestoreBusy:
            return
        self._setBackupRestoreBusy(True)
        self._showProgress("Looking for backups on the USB stick...\nPlease wait.")
        threading.Thread(target=self._runListBackupsWorker, daemon=True).start()

    def _confirmRestore(self, target_drive: str, backup: BackupInfo):
        popup = RemoveConfirmationPopup(
            question_text=(
                f"Restore the backup from {backup.display_time}?\n"
                "All current store data will be replaced."
            ),
            custom_remove_button_text="Restore",
        )
        popup.bind(
            on_removed=lambda *_args: self._startRestore(target_drive, backup),
            on_canceled=lambda *_args: self._releaseDrive(target_drive),
        )
        popup.open()

    @mainthread
    def _applyStagedRestore(self, target_drive: str, staged):
        try:
            apply_restore(
                staged,
                database_path=self.manager.database.database_path,
                settings_path=self.manager.settingsManager.file_path,
                close_database=self.manager.database.close,
            )
        except (BackupError, OSError) as error:
            self._releaseDrive(target_drive)
            self._onBackupRestoreFailed(str(error))
            return
        self._hideProgress()
        USBManager.unmount_drive(target_drive)
        self._setBackupRestoreBusy(False)
        popup = ErrorMessagePopup(
            "Restore complete.\n\n"
            "The store data has been restored.\n"
            "Tap Restart to reload the application.",
            button_text="Restart",
            on_close=self._restartForRestore,
        )
        popup.auto_dismiss = False
        popup.open()

    def _restartForRestore(self):
        self._showProgress("Restarting application...\nPlease wait.")
        Clock.schedule_once(lambda _dt: restart_app(), 1.0)

    def _stageRestoreWorker(self, target_drive: str, backup: BackupInfo):
        try:
            staged = stage_restore(
                archive_path=backup.archive_path,
                database_path=self.manager.database.database_path,
                settings_path=self.manager.settingsManager.file_path,
            )
        except (BackupError, OSError) as error:
            USBManager.unmount_drive(target_drive)
            self._onBackupRestoreFailed(str(error))
            return
        self._applyStagedRestore(target_drive, staged)

    def _startRestore(self, target_drive: str, backup: BackupInfo):
        self._setBackupRestoreBusy(True)
        self._showProgress("Restoring backup...\nPlease wait.")
        threading.Thread(
            target=self._stageRestoreWorker,
            args=(target_drive, backup),
            daemon=True,
        ).start()

    def clear_history(self):
        if not self.actions.try_start("clear-history"):
            return

        def on_removed_callback(*args):
            self.manager.database.clear_added_snacks()
            self.manager.database.clear_transactions()
            self.manager.database.clear_lost_snacks()
            logger.info("Clearing history...")

        popup = RemoveConfirmationPopup(
            question_text="Are you sure you want to clear all history? This action cannot be undone.",
            custom_remove_button_text="Clear",
        )
        popup.bind(
            on_removed=on_removed_callback,
            on_dismiss=lambda *_args: self.actions.finish("clear-history"),
        )
        popup.open()
