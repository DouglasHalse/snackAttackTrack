"""Device hardware settings (screen orientation, touch test, brightness)."""

from typing import Callable, Optional, Tuple

from app_restart import restart_app
from device.display import DisplayService, clamp_brightness_percent
from device.errors import DeviceError
from device_settings import DeviceSettings
from kivy.clock import Clock
from kivy.properties import NumericProperty, StringProperty
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.modalview import ModalView
from kivy.uix.slider import Slider
from kivy.uix.widget import Widget
from widgets.popups.devicePopups import (
    DateTimePopup,
    PowerController,
    SystemInfoPopup,
    WifiPopup,
)
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.progressPopup import ProgressPopup


class BrightnessSlider(Slider):
    """Slider that reports the value once the user lifts their finger."""

    __events__ = ("on_value_committed",)

    def on_touch_up(self, touch):
        handled = super().on_touch_up(touch)
        if self.collide_point(*touch.pos) or self._owns_touch(touch):
            self.dispatch("on_value_committed", int(self.value))
        return handled

    def _owns_touch(self, touch) -> bool:
        return touch.grab_current is self

    def on_value_committed(self, value):
        pass


class BrightnessRow(GridLayout):
    """Brightness slider row with live percentage and persisted value."""

    def __init__(
        self,
        deviceSettings: DeviceSettings,
        displayService: Optional[DisplayService] = None,
        popupFactory: Callable = ErrorMessagePopup,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.deviceSettings = deviceSettings
        self.displayService = displayService or DisplayService()
        self._popupFactory = popupFactory
        current = clamp_brightness_percent(deviceSettings.get("brightness_percent"))
        self.ids.brightnessSlider.value = current
        self.ids.brightnessValue.text = f"{current}%"
        self.ids.brightnessSlider.bind(value=self._on_slider_value)
        self.ids.brightnessSlider.bind(on_value_committed=self._on_value_committed)

    def _on_slider_value(self, _slider, value):
        self.ids.brightnessValue.text = f"{int(round(value))}%"

    def _on_value_committed(self, _slider, value):
        self.commit_brightness(value)

    def commit_brightness(self, value):
        """Apply a brightness percentage to the screen and persist it."""
        percent = clamp_brightness_percent(value)
        self.ids.brightnessSlider.value = percent
        self.ids.brightnessValue.text = f"{percent}%"
        try:
            applied = self.displayService.set_brightness_percent(percent)
        except (DeviceError, OSError) as error:
            self._popupFactory(str(error)).open()
            stored = clamp_brightness_percent(
                self.deviceSettings.get("brightness_percent")
            )
            self.ids.brightnessSlider.value = stored
            self.ids.brightnessValue.text = f"{stored}%"
            return None
        self.deviceSettings.set("brightness_percent", applied)
        self.deviceSettings.save()
        return applied


class OrientationOptionButton(Button):
    pass


class OrientationActionButton(Button):
    pass


class OrientationPickerPopup(ModalView):
    """Choose one of the four display orientation presets."""

    def __init__(
        self,
        current: int = 180,
        on_select: Optional[Callable[[int], None]] = None,
        on_touch_test: Optional[Callable[[], None]] = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._on_select = on_select
        self._on_touch_test = on_touch_test
        self.ids.currentLabel.text = f"Current orientation: {current}°"

    def select(self, angle: int):
        self.dismiss()
        if self._on_select is not None:
            self._on_select(angle)

    def test_touch(self):
        self.dismiss()
        if self._on_touch_test is not None:
            self._on_touch_test()

    def cancel(self):
        self.dismiss()


class TouchTestArea(Widget):
    """Full-screen tap target test for verifying touch alignment."""

    __events__ = ("on_finished",)
    target_x = NumericProperty(0)
    target_y = NumericProperty(0)
    radius = NumericProperty(0)
    progress_text = StringProperty("")

    TOLERANCE_FACTOR = 1.6

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._targets: Tuple[Tuple[float, float], ...] = ()
        self._index = 0

    def start(self):
        width = max(self.width, 240)
        height = max(self.height, 240)
        margin = min(90.0, max(50.0, min(width, height) * 0.18))
        self._targets = (
            (margin, height - margin),
            (width - margin, height - margin),
            (width - margin, margin),
            (margin, margin),
        )
        self._index = 0
        self._show_target()

    def _show_target(self):
        x, y = self._targets[self._index]
        self.target_x = x
        self.target_y = y
        self.radius = 44
        self.progress_text = f"Tap the circle ({self._index + 1}/4)"

    def handle_tap(self, x: float, y: float):
        if not self._targets or self._index >= len(self._targets):
            return
        tolerance = self.radius * self.TOLERANCE_FACTOR
        dx = x - self.target_x
        dy = y - self.target_y
        if dx * dx + dy * dy <= tolerance * tolerance:
            self._index += 1
            if self._index >= len(self._targets):
                self.radius = 0
                self.dispatch("on_finished", True, "Touch alignment passed.")
            else:
                self._show_target()
        else:
            self.radius = 0
            self.dispatch(
                "on_finished", False, "Touch test failed: the tap missed the target."
            )

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            self.handle_tap(touch.x, touch.y)
            return True
        return super().on_touch_down(touch)

    def on_finished(self, passed, message):
        pass


class TouchTestPopup(ModalView):
    """Full-screen touch alignment test launched from orientation settings."""

    def __init__(
        self, on_result: Optional[Callable[[bool, str], None]] = None, **kwargs
    ):
        super().__init__(**kwargs)
        self._on_result = on_result
        self.ids.testArea.bind(on_finished=self._finished)
        Clock.schedule_once(lambda _dt: self._start(), 0)

    def _start(self):
        self.ids.testArea.start()

    def _finished(self, _area, passed: bool, message: str):
        self.dismiss()
        if self._on_result is not None:
            self._on_result(passed, message)

    def cancel(self):
        self.dismiss()


def select_orientation(
    angle: int,
    deviceSettings: DeviceSettings,
    button,
    popupFactory: Callable = ErrorMessagePopup,
    restartCallback: Callable = restart_app,
):
    """Persist the display rotation and offer an immediate restart."""
    saved = deviceSettings.set("display_rotation", angle)
    deviceSettings.save()
    button.text = f"{saved}°"
    popupFactory(
        "Orientation changed. Restart the app to apply it.",
        button_text="Restart",
        on_close=restartCallback,
    ).open()
    return saved


def create_power_settings_section(  # pylint: disable=too-many-locals
    settings_manager,
    powerService=None,
    restartCallback: Callable = restart_app,
    popupFactory: Callable = ErrorMessagePopup,
    progressFactory: Callable = ProgressPopup,
    beforePoweroff: Optional[Callable[[], None]] = None,
):
    """Build the Power section with restart, reboot and shutdown rows."""
    from widgets.editSystemSettingsScreen import (  # pylint: disable=import-outside-toplevel
        ButtonOptionRow,
        SettingsSection,
    )

    controller = PowerController(
        powerService=powerService,
        restartCallback=restartCallback,
        popupFactory=popupFactory,
        progressFactory=progressFactory,
        beforePoweroff=beforePoweroff,
    )
    section = SettingsSection(sectionName="Power")
    rows = {}
    for key, label, button_text, action in (
        ("restart", "Restart application", "Restart", controller.restart_application),
        ("reboot", "Reboot device", "Reboot", controller.reboot),
        ("shutdown", "Shut down device", "Shut down", controller.shutdown),
    ):
        row = ButtonOptionRow(
            optionName=label,
            buttonText=button_text,
            settingManager=settings_manager,
        )
        row.bind(on_option_button_released=lambda _row, callback=action: callback())
        rows[key] = row
        section.ids["sectionContent"].add_widget(row)
    section.powerRows = rows
    section.powerController = controller
    return section


def create_device_settings_section(  # pylint: disable=too-many-locals
    settings_manager,
    deviceSettings: Optional[DeviceSettings] = None,
    displayService: Optional[DisplayService] = None,
    networkService=None,
    timeService=None,
    systemInfoService=None,
    popupFactory: Callable = ErrorMessagePopup,
    restartCallback: Callable = restart_app,
):
    """Build the Device section for the system settings screen."""
    # Imported lazily: editSystemSettingsScreen imports this module.
    from widgets.editSystemSettingsScreen import (  # pylint: disable=import-outside-toplevel
        ButtonOptionRow,
        SettingsSection,
    )

    settings = deviceSettings or DeviceSettings()
    display = displayService or DisplayService()
    section = SettingsSection(sectionName="Device")

    orientationRow = ButtonOptionRow(
        optionName="Screen orientation",
        buttonText=f"{settings.get('display_rotation')}°",
        settingManager=settings_manager,
    )

    def _open_touch_test():
        def _handle_result(passed, message):
            popupFactory(message).open()

        popup = TouchTestPopup(on_result=_handle_result)
        popup.open()

    def _open_picker(_row=None):
        popup = OrientationPickerPopup(
            current=settings.get("display_rotation"),
            on_select=lambda angle: select_orientation(
                angle,
                settings,
                orientationRow.ids.button,
                popupFactory=popupFactory,
                restartCallback=restartCallback,
            ),
            on_touch_test=_open_touch_test,
        )
        popup.open()

    orientationRow.bind(on_option_button_released=_open_picker)
    section.ids["sectionContent"].add_widget(orientationRow)

    brightnessRow = BrightnessRow(
        deviceSettings=settings,
        displayService=display,
        popupFactory=popupFactory,
    )
    section.ids["sectionContent"].add_widget(brightnessRow)

    wifiRow = ButtonOptionRow(
        optionName="Wi-Fi",
        buttonText="Configure",
        settingManager=settings_manager,
    )
    wifiRow.bind(
        on_option_button_released=lambda _row: WifiPopup(
            networkService=networkService, popupFactory=popupFactory
        ).open()
    )
    section.ids["sectionContent"].add_widget(wifiRow)

    dateTimeRow = ButtonOptionRow(
        optionName="Date & time",
        buttonText="Change",
        settingManager=settings_manager,
    )
    dateTimeRow.bind(
        on_option_button_released=lambda _row: DateTimePopup(
            timeService=timeService, popupFactory=popupFactory
        ).open()
    )
    section.ids["sectionContent"].add_widget(dateTimeRow)

    systemInfoRow = ButtonOptionRow(
        optionName="System info",
        buttonText="View",
        settingManager=settings_manager,
    )
    systemInfoRow.bind(
        on_option_button_released=lambda _row: SystemInfoPopup(
            systemInfoService=systemInfoService
        ).open()
    )
    section.ids["sectionContent"].add_widget(systemInfoRow)

    section.deviceRows = {
        "orientation": orientationRow,
        "brightness": brightnessRow,
        "wifi": wifiRow,
        "date_time": dateTimeRow,
        "system_info": systemInfoRow,
    }
    return section
