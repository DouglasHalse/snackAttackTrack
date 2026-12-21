import argparse
import gc
import logging
import os

from logger import get_logger, setup_logging
from app_types import LogLevel
from database import DatabaseConnector
from device.display import (
    create_display_service,
    register_software_brightness_callback,
    touch_provider_config,
)
from device.errors import DeviceError
from device.panel import PanelProfile, resolve_display_size
from device.touch import set_touch_calibration
from device_settings import DeviceSettings
from version import APP_VERSION

# -- Kivy config MUST be set before any other Kivy imports --
# pylint: disable=wrong-import-position,wrong-import-order,ungrouped-imports
from kivy.config import Config

_DEVICE_SETTINGS = DeviceSettings()
_PANEL_PROFILE = _DEVICE_SETTINGS.panelProfile

# Kivy's default 2x MSAA costs the Pi GPU a full-screen resolve on every flip
# (6.3 -> 1.4 ms/frame, +26% frames rendered); Kivy's shapes antialias their
# own edges, so turn it off.
Config.set("graphics", "multisamples", 0)
Config.set("input", "mouse", "mouse")
# Disable the generic %(name)s probe — on Raspberry Pi this creates
# probesysfs,provider=hidinput in config.ini which duplicates the
# specific touch provider configured below, generating two touch events per tap.
Config.set("input", "%(name)s", "")
for _LEGACY_TOUCH_KEY in (
    "mtdev_%(name)s",
    "hid_%(name)s",
    "touch",
    "touch_%(name)s",
):
    if Config.has_option("input", _LEGACY_TOUCH_KEY):
        Config.remove_option("input", _LEGACY_TOUCH_KEY)
_TOUCH_CONFIG = touch_provider_config(
    provider=_PANEL_PROFILE.touch_provider,
    rotation=_DEVICE_SETTINGS.get("touch_rotation"),
    invert_x=_DEVICE_SETTINGS.get("touch_invert_x"),
    invert_y=_DEVICE_SETTINGS.get("touch_invert_y"),
    device=_PANEL_PROFILE.touch_device,
)
if _TOUCH_CONFIG:
    _TOUCH_KEY = "touch" if _PANEL_PROFILE.touch_device else "touch_%(name)s"
    Config.set("input", _TOUCH_KEY, _TOUCH_CONFIG)

from kivy.app import App
from kivy.base import ExceptionHandler, ExceptionManager
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.modules import inspector
from kivy.resources import resource_add_path

# Disable all the unused-import violations due to .kv files
# pylint: disable=unused-import
import widgets.clickableTable
import widgets.logLine
import widgets.uiElements.buttons
import widgets.uiElements.labels
import widgets.uiElements.layouts
import widgets.uiElements.navigationHeader
import widgets.uiElements.ParticleEmitter
import widgets.uiElements.scrollviews
import widgets.uiElements.shadowTexture
import widgets.uiElements.StatsWidgets
import widgets.uiElements.textInputs
import widgets.uiElements.WheelOfSnacksWidget
import widgets.uiElements.alphabetStrip  # noqa: F401; registers .kv
from widgets.addSnackScreen import AddSnackScreen
from widgets.adminScreen import AdminScreen
from widgets.brightnessOverlay import BrightnessOverlay
from widgets.buyScreen import BuyScreen
from widgets.createUserScreen import CreateUserScreen
from widgets.customScreenManager import CustomScreenManager
from widgets.editSnackScreen import EditSnackScreen
from widgets.editSnacksScreen import EditSnacksScreen
from widgets.editSystemSettingsScreen import EditSystemSettingsScreen
from widgets.editUserScreen import EditUserScreen
from widgets.editUsersScreen import EditUsersScreen
from widgets.historyScreen import HistoryScreen
from widgets.linkCardScreen import LinkCardScreen
from widgets.loginScreen import LoginScreen
from widgets.mainUserScreen import MainUserScreen
from widgets.ProfileScreen import ProfileScreen
from widgets.settingsManager import PaymentMethodType, SettingName, SettingsManager
from widgets.splashScreen import SplashScreenWidget
from widgets.logScreen import LogScreen
from widgets.StoreStatisticsScreen import StoreStatisticsScreen
from widgets.topUpAmountScreen import TopUpAmountScreen
from widgets.topUpPaymentScreen import TopUpPaymentScreen
from widgets.UserStatisticsScreen import UserStatisticsScreen
from widgets.wheelOfSnacksScreen import WheelOfSnacksScreen

# pylint: enable=unused-import


_GUI_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(_GUI_DIR)
DEFAULT_SETTINGS_PATH = os.path.join(PROJECT_ROOT, "settings.json")
DEFAULT_DATABASE_PATH = os.path.join(PROJECT_ROOT, "database.db")

resource_add_path(_GUI_DIR)


class AppExceptionHandler(ExceptionHandler):
    """Forward Kivy event-loop exceptions to the app."""

    def __init__(self, app):
        super().__init__()
        self.app = app

    def handle_exception(self, exception):
        self.app.on_exception(exception)
        return ExceptionManager.PASS


class snackAttackTrackApp(App):  # pylint: disable=too-many-instance-attributes
    logger = get_logger(__name__)

    def __init__(
        self,
        use_inspector=True,
        settings_path=DEFAULT_SETTINGS_PATH,
        database_path=DEFAULT_DATABASE_PATH,
    ):
        self.title = "Snack Attack Track"
        self.settingsManager: SettingsManager = self.create_settings_manager(
            settings_path
        )
        self.database: DatabaseConnector = DatabaseConnector(
            database_path=database_path
        )
        self.screenManager: CustomScreenManager = CustomScreenManager(
            settingsManager=self.settingsManager, database=self.database
        )

        self.use_inspector = use_inspector
        self.panelProfile = _PANEL_PROFILE
        self.compact_size = resolve_display_size(self.panelProfile)
        self._brightness_overlay = None
        Window.bind(on_key_down=self._on_keyboard_down)
        self.colors = {
            "background": (165 / 255, 231 / 255, 234 / 255, 1),
            "secondary_background": (8 / 255, 127 / 255, 140 / 255, 1),
            "button": (252 / 255, 172 / 255, 196 / 255, 1),
            "green_button": (92 / 255, 179 / 255, 56 / 255, 1),
            "yellow_button": (236 / 255, 232 / 255, 82 / 255, 1),
            "orange_button": (255 / 255, 193 / 255, 69 / 255, 1),
            "red_button": (251 / 255, 65 / 255, 65 / 255, 1),
        }
        super().__init__()

    def _on_keyboard_down(self, _, keycode, _1, _2, _3):
        # F12
        if keycode == 293:
            Window.screenshot(name=self.screenManager.current + ".png")
            return True
        # F11
        if keycode == 292:
            self.screenManager.RFIDReader.triggerFakeRead()
            return True
        # F10
        if keycode == 291:
            if Window.size == (1280, 800):
                Window.size = self.compact_size
            else:
                Window.size = (1280, 800)
            return True
        return False

    def create_settings_manager(self, settings_path: str) -> SettingsManager:
        sm = SettingsManager(settings_path)

        sm.add_float_setting(SettingName.SPILL_FACTOR, 1.05, 1.0, 10.0)
        sm.add_float_setting(SettingName.PURCHASE_FEE, 0.05, 0.0, 1.0)
        sm.add_bool_setting(SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, True)
        sm.add_float_setting(SettingName.AUTO_LOGOUT_ON_IDLE_TIME, 120.0, 20.0, 600.0)
        sm.add_bool_setting(SettingName.AUTO_LOGOUT_AFTER_PURCHASE, False)
        sm.add_enum_setting(
            SettingName.PAYMENT_METHOD, PaymentMethodType.SWISH, PaymentMethodType
        )
        sm.add_string_setting(SettingName.PAYMENT_SWISH_NUMBER, "")
        sm.add_bool_setting(SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_ENABLE, True)
        sm.add_float_setting(
            SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_TIME, 10.0, 5.0, 600.0
        )
        sm.add_bool_setting(SettingName.ORDER_INVENTORY_BY_MOST_PURCHASED, True)
        sm.add_bool_setting(SettingName.ENABLE_GAMBLING, True)
        sm.add_bool_setting(SettingName.EXCITING_GAMBLING, True)
        sm.add_enum_setting(SettingName.LOG_LEVEL, LogLevel.INFO, LogLevel)
        sm.add_bool_setting(SettingName.DEBUG_AUTO_LOGOUT_TIMER, False)

        return sm

    def build(self):
        Builder.load_file("kv/main.kv")
        self.screenManager.add_widget(SplashScreenWidget(name="splashScreen"))
        self.screenManager.add_widget(LoginScreen(name="loginScreen"))
        self.screenManager.add_widget(MainUserScreen(name="mainUserPage"))
        self.screenManager.add_widget(CreateUserScreen(name="createUserScreen"))
        self.screenManager.add_widget(AdminScreen(name="adminScreen"))
        self.screenManager.add_widget(EditSnacksScreen(name="editSnacksScreen"))
        self.screenManager.add_widget(EditUsersScreen(name="editUsersScreen"))
        self.screenManager.add_widget(AddSnackScreen(name="addSnackScreen"))
        self.screenManager.add_widget(TopUpAmountScreen(name="topUpAmountScreen"))
        self.screenManager.add_widget(TopUpPaymentScreen(name="topUpPaymentScreen"))
        self.screenManager.add_widget(BuyScreen(name="buyScreen"))
        self.screenManager.add_widget(EditUserScreen(name="editUserScreen"))
        self.screenManager.add_widget(HistoryScreen(name="historyScreen"))
        self.screenManager.add_widget(EditSnackScreen(name="editSnackScreen"))
        self.screenManager.add_widget(
            EditSystemSettingsScreen(name="editSystemSettingsScreen")
        )
        self.screenManager.add_widget(LinkCardScreen(name="linkCardScreen"))
        self.screenManager.add_widget(WheelOfSnacksScreen(name="wheelOfSnacksScreen"))
        self.screenManager.add_widget(ProfileScreen(name="profileScreen"))
        self.screenManager.add_widget(UserStatisticsScreen(name="userStatisticsScreen"))
        self.screenManager.add_widget(StoreStatisticsScreen(name="storeStatsScreen"))
        self.screenManager.add_widget(LogScreen(name="logScreen"))

        if self.use_inspector:
            inspector.create_inspector(Window, self.screenManager)
        self._configure_brightness_backend()
        # Freeze the long-lived startup object graph so periodic cyclic-GC
        # scans stay short when screens allocate widgets later.
        gc.freeze()
        # The default 700/10/10 thresholds let the young generations churn into
        # a full collection mid-build or mid-animation (211-328 ms pauses on
        # the Pi); 3000/10/10 keeps the largest collection around 40-50 ms.
        gc.set_threshold(3000, 10, 10)
        return self.screenManager

    def _configure_brightness_backend(self):
        display = create_display_service(self.panelProfile)
        if display.backend_name() == "software":
            self._brightness_overlay = BrightnessOverlay()
            Window.add_widget(self._brightness_overlay)
            register_software_brightness_callback(
                self._brightness_overlay.set_brightness_percent
            )
        if display.available():
            try:
                display.set_brightness_percent(
                    DeviceSettings().get("brightness_percent")
                )
            except (DeviceError, OSError) as error:
                self.logger.warning("Could not apply saved brightness: %s", error)

    def on_start(self):
        from kivy.clock import Clock  # pylint: disable=import-outside-toplevel
        from device.update_state import (  # pylint: disable=import-outside-toplevel
            has_pending_update,
        )

        if has_pending_update(PROJECT_ROOT):
            Clock.schedule_once(self._mark_update_healthy, 5.0)
        return super().on_start()

    def _mark_update_healthy(self, _dt):
        try:
            from device.update_state import (  # pylint: disable=import-outside-toplevel
                mark_update_healthy,
            )

            mark_update_healthy(PROJECT_ROOT, APP_VERSION)
        except Exception:  # pylint: disable=broad-exception-caught
            self.logger.exception("Could not confirm the update startup health")

    def on_stop(self):
        self.logger.info("Application shutting down, closing database connection")
        self.screenManager.database.close()
        return super().on_stop()

    def on_exception(self, error):
        """
        Kivy callback for unhandled exceptions in the event loop.
        Logs the full traceback to the main log, then stops the app.
        """
        self.logger.critical(
            "Unhandled exception in Kivy event loop: %s", error, exc_info=True
        )
        self.stop()
        return True


def _resolve_log_level(value, default=logging.INFO):
    """Resolve a logging level from an int or level name."""
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        level = logging.getLevelName(value.upper())
        if isinstance(level, int):
            return level
    return default


def main():  # pylint: disable=too-many-locals
    # Parse log level from env first, fallback to INFO
    log_level_str = os.environ.get("SNACKATTACK_LOG_LEVEL", "INFO")
    log_level = _resolve_log_level(log_level_str)
    setup_logging(log_level=log_level)
    logger = get_logger(__name__)
    logger.info("Snack Attack Track starting up")

    parser = argparse.ArgumentParser(description="Snack Attack Track Application")
    parser.add_argument(
        "--no-inspector", action="store_true", help="Run the app without the inspector"
    )
    parser.add_argument(
        "--rotate-screen",
        type=int,
        choices=(0, 90, 180, 270),
        default=None,
        help="Override the display rotation stored in device_settings.json",
    )
    parser.add_argument("--hide-cursor", action="store_true", help="Hide the cursor")

    args = parser.parse_args()
    logger.info("Command-line args: %s", vars(args))

    device_settings = DeviceSettings()
    panel_profile = getattr(device_settings, "panelProfile", None)
    if not isinstance(panel_profile, PanelProfile):
        panel_profile = _PANEL_PROFILE
    display_size = resolve_display_size(panel_profile)
    display_rotation = (
        args.rotate_screen
        if args.rotate_screen is not None
        else device_settings.get("display_rotation")
    )
    calibration = device_settings.get("touch_calibration")
    set_touch_calibration(calibration if isinstance(calibration, dict) else None)
    logger.info("Display size: %sx%s", display_size[0], display_size[1])
    logger.info("Display rotation: %s", display_rotation)

    Window.size = display_size
    Window.rotation = display_rotation
    Window.show_cursor = not args.hide_cursor

    if args.no_inspector:
        app = snackAttackTrackApp(use_inspector=False)
    else:
        app = snackAttackTrackApp(use_inspector=True)

    # Apply log level from settings (overrides env var default)
    setting_log_level = app.settingsManager.get_setting_value(
        settingName=SettingName.LOG_LEVEL
    )
    log_level_value = _resolve_log_level(setting_log_level, default=log_level)
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level_value)
    for handler in root_logger.handlers:
        handler.setLevel(log_level_value)

    logger.info("Kivy app starting main loop (log_level=%s)", setting_log_level)
    exception_handler = AppExceptionHandler(app)
    ExceptionManager.add_handler(exception_handler)
    try:
        app.run()
    finally:
        ExceptionManager.remove_handler(exception_handler)
    logger.info("Snack Attack Track shut down")


if __name__ == "__main__":
    main()
