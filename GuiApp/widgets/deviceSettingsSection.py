"""Device hardware settings (screen orientation, touch test, brightness)."""

import math
from typing import Callable, Dict, List, Optional, Tuple

from app_restart import restart_app
from device.display import (
    DisplayService,
    clamp_brightness_percent,
    create_display_service,
)
from device.errors import DeviceError
from device.network import NetworkService
from device.panel import PanelProfile, normalize_touch_calibration
from device.system import PowerService, TimeService
from device.touch import set_touch_calibration
from device_settings import DeviceSettings
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.properties import NumericProperty, StringProperty
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.modalview import ModalView
from kivy.uix.slider import Slider
from kivy.uix.widget import Widget
from widgets.popups.devicePopups import (
    DateTimePopup,
    NetworkPopup,
    PowerController,
    SystemInfoPopup,
)
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.progressPopup import ProgressPopup


def _service_available(service) -> bool:
    """True unless a service reports that the hardware/OS capability is missing."""
    checker = getattr(service, "available", None)
    if not callable(checker):
        return True
    try:
        return bool(checker())
    except (DeviceError, OSError):
        return False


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
        touchAvailable: bool = True,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._on_select = on_select
        self._on_touch_test = on_touch_test
        self.ids.currentLabel.text = f"Current orientation: {current}°"
        if not touchAvailable:
            self.ids.testTouchButton.disabled = True
            self.ids.testTouchButton.opacity = 0.4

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


def _solve_3x3(matrix: List[List[float]], vector: List[float]) -> Optional[List[float]]:
    """Solve a 3x3 linear system with partial-pivot Gaussian elimination."""
    augmented = [list(matrix[row]) + [vector[row]] for row in range(3)]
    for column in range(3):
        pivot = max(
            range(column, 3), key=lambda row, col=column: abs(augmented[row][col])
        )
        if abs(augmented[pivot][column]) < 1e-9:
            return None
        if pivot != column:
            augmented[column], augmented[pivot] = augmented[pivot], augmented[column]
        divisor = augmented[column][column]
        augmented[column] = [value / divisor for value in augmented[column]]
        for row in range(3):
            if row == column:
                continue
            factor = augmented[row][column]
            augmented[row] = [
                augmented[row][index] - factor * augmented[column][index]
                for index in range(4)
            ]
    return [augmented[row][3] for row in range(3)]


def compute_touch_calibration(  # pylint: disable=too-many-locals
    pairs: List[Tuple[Tuple[float, float], Tuple[float, float]]],
    rotation: int = 0,
) -> Optional[Dict]:
    """Fit a normalized affine transform mapping observed taps to targets."""
    if len(pairs) < 3:
        return None
    normal = [[0.0, 0.0, 0.0] for _ in range(3)]
    rhs_x = [0.0, 0.0, 0.0]
    rhs_y = [0.0, 0.0, 0.0]
    for (observed_x, observed_y), (target_x, target_y) in pairs:
        basis = (observed_x, observed_y, 1.0)
        for row in range(3):
            for column in range(3):
                normal[row][column] += basis[row] * basis[column]
            rhs_x[row] += basis[row] * target_x
            rhs_y[row] += basis[row] * target_y
    coeff_x = _solve_3x3(normal, rhs_x)
    coeff_y = _solve_3x3(normal, rhs_y)
    if coeff_x is None or coeff_y is None:
        return None
    calibration = {
        "rotation": rotation,
        "a": coeff_x[0],
        "b": coeff_x[1],
        "c": coeff_x[2],
        "d": coeff_y[0],
        "e": coeff_y[1],
        "f": coeff_y[2],
    }
    max_error = 0.0
    for (observed_x, observed_y), (target_x, target_y) in pairs:
        predicted_x = coeff_x[0] * observed_x + coeff_x[1] * observed_y + coeff_x[2]
        predicted_y = coeff_y[0] * observed_x + coeff_y[1] * observed_y + coeff_y[2]
        error = math.hypot(predicted_x - target_x, predicted_y - target_y)
        max_error = max(max_error, error)
    if max_error > 0.15:
        return None
    normalized = normalize_touch_calibration(calibration)
    if normalized is None:
        return None
    return normalized


class TouchCalibrationArea(Widget):  # pylint: disable=too-many-instance-attributes
    """Records four corner taps and computes an affine touch calibration."""

    __events__ = ("on_finished",)
    target_x = NumericProperty(0)
    target_y = NumericProperty(0)
    radius = NumericProperty(0)
    progress_text = StringProperty("")

    def __init__(self, rotation: int = 0, **kwargs):
        super().__init__(**kwargs)
        self.rotation = rotation
        self._targets: Tuple[Tuple[float, float], ...] = ()
        self._pairs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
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
        self._pairs = []
        self._index = 0
        self._show_target()

    def _show_target(self):
        x, y = self._targets[self._index]
        self.target_x = x
        self.target_y = y
        self.radius = 44
        self.progress_text = f"Tap the target ({self._index + 1}/4)"

    def handle_tap(self, x: float, y: float):
        if not self._targets or self._index >= len(self._targets):
            return
        width = max(self.width, 1)
        height = max(self.height, 1)
        target_x, target_y = self._targets[self._index]
        self._pairs.append(
            (
                (x / width, y / height),
                (target_x / width, target_y / height),
            )
        )
        self._index += 1
        if self._index < len(self._targets):
            self._show_target()
            return
        self.radius = 0
        calibration = compute_touch_calibration(self._pairs, self.rotation)
        if calibration is None:
            self.dispatch(
                "on_finished",
                False,
                "Touch calibration failed. Try again, tapping each circle accurately.",
                None,
            )
        else:
            self.dispatch("on_finished", True, "Touch calibration saved.", calibration)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            local_x = touch.x - self.x
            local_y = touch.y - self.y
            self.handle_tap(local_x, local_y)
            return True
        return super().on_touch_down(touch)

    def on_finished(self, passed, message, calibration):
        pass


class TouchCalibrationPopup(ModalView):
    """Full-screen four-corner calibration wizard for resistive touchscreens."""

    def __init__(
        self,
        deviceSettings: DeviceSettings,
        rotation: Optional[int] = None,
        on_result: Optional[Callable[[bool, str], None]] = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.deviceSettings = deviceSettings
        self._on_result = on_result
        self._rotation = (
            int(rotation)
            if rotation is not None
            else int(getattr(Window, "rotation", 0) or 0)
        )
        Clock.schedule_once(lambda _dt: self._start(), 0)

    def _start(self):
        area = self.ids.calibrationArea
        area.rotation = self._rotation
        area.start()
        area.bind(on_finished=self._finished)

    def _finished(self, _area, passed: bool, message: str, calibration):
        if passed and calibration is not None:
            try:
                saved = self.deviceSettings.set("touch_calibration", calibration)
                self.deviceSettings.save()
                set_touch_calibration(saved)
            except (OSError, ValueError) as error:
                passed = False
                message = f"Could not save touch calibration: {error}"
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

    power_service = powerService or PowerService()
    controller = PowerController(
        powerService=power_service,
        restartCallback=restartCallback,
        popupFactory=popupFactory,
        progressFactory=progressFactory,
        beforePoweroff=beforePoweroff,
    )
    section = SettingsSection(sectionName="Power")
    rows = {}
    actions = [
        ("restart", "Restart application", "Restart", controller.restart_application)
    ]
    if _service_available(power_service):
        actions.extend(
            [
                ("reboot", "Reboot device", "Reboot", controller.reboot),
                ("shutdown", "Shut down device", "Shut down", controller.shutdown),
            ]
        )
    for key, label, button_text, action in actions:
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
    panelProfile: Optional[PanelProfile] = None,
):
    """Build the Device section for the system settings screen."""
    # Imported lazily: editSystemSettingsScreen imports this module.
    from widgets.editSystemSettingsScreen import (  # pylint: disable=import-outside-toplevel
        ButtonOptionRow,
        SettingsSection,
    )

    settings = deviceSettings or DeviceSettings()
    profile = panelProfile or settings.panelProfile
    display = displayService or create_display_service(profile)
    network = networkService or NetworkService()
    time_service = timeService or TimeService()
    section = SettingsSection(sectionName="Device")
    rows = {}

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

    def _start_calibration():
        def _handle_calibration(passed, message):
            popupFactory(message).open()

        popup = TouchCalibrationPopup(
            deviceSettings=settings,
            rotation=settings.get("display_rotation"),
            on_result=_handle_calibration,
        )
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
            touchAvailable=profile.has_touch,
        )
        popup.open()

    orientationRow.bind(on_option_button_released=_open_picker)
    section.ids["sectionContent"].add_widget(orientationRow)
    rows["orientation"] = orientationRow

    if profile.has_touch and (
        profile.touch_type == "resistive"
        or settings.get("touch_calibration") is not None
    ):
        calibrationRow = ButtonOptionRow(
            optionName="Touch calibration",
            buttonText="Calibrate",
            settingManager=settings_manager,
        )
        calibrationRow.bind(on_option_button_released=lambda _row: _start_calibration())
        section.ids["sectionContent"].add_widget(calibrationRow)
        rows["touch_calibration"] = calibrationRow

    brightnessRow = None
    if _service_available(display):
        brightnessRow = BrightnessRow(
            deviceSettings=settings,
            displayService=display,
            popupFactory=popupFactory,
        )
        section.ids["sectionContent"].add_widget(brightnessRow)
        rows["brightness"] = brightnessRow

    if _service_available(network):
        networkRow = ButtonOptionRow(
            optionName="Network",
            buttonText="Configure",
            settingManager=settings_manager,
        )
        networkRow.bind(
            on_option_button_released=lambda _row: NetworkPopup(
                networkService=network, popupFactory=popupFactory
            ).open()
        )
        section.ids["sectionContent"].add_widget(networkRow)
        rows["network"] = networkRow

    if _service_available(time_service):
        dateTimeRow = ButtonOptionRow(
            optionName="Date & time",
            buttonText="Change",
            settingManager=settings_manager,
        )
        dateTimeRow.bind(
            on_option_button_released=lambda _row: DateTimePopup(
                timeService=time_service, popupFactory=popupFactory
            ).open()
        )
        section.ids["sectionContent"].add_widget(dateTimeRow)
        rows["date_time"] = dateTimeRow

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
    rows["system_info"] = systemInfoRow

    section.deviceRows = rows
    return section
