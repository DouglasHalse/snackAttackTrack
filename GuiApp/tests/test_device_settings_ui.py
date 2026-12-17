"""Tests for the Device section widgets in System Settings."""

# pylint: disable=redefined-outer-name,protected-access

from types import SimpleNamespace

import pytest
from kivy.core.window import Window

from device.errors import DeviceError
from device_settings import DeviceSettings
from tests.helpers import wait_for
from widgets.deviceSettingsSection import (
    BrightnessRow,
    OrientationPickerPopup,
    TouchTestArea,
    TouchTestPopup,
    create_device_settings_section,
    create_power_settings_section,
    select_orientation,
)
from widgets.popups.devicePopups import WifiPopup


class _FakeDisplayService:
    def __init__(self, error=None):
        self.error = error
        self.percentages = []

    def set_brightness_percent(self, percent):
        if self.error is not None:
            raise self.error
        self.percentages.append(int(percent))
        return int(percent)


class _FakePopup:
    def __init__(self, message, button_text="Close", on_close=None, **kwargs):
        self.message = message
        self.button_text = button_text
        self.on_close = on_close
        self.kwargs = kwargs
        self.opened = False

    def open(self):
        self.opened = True


def test_brightness_row_applies_and_persists(tmp_path, kivy_app):
    settings = DeviceSettings(str(tmp_path / "device_settings.json"))
    display = _FakeDisplayService()
    row = BrightnessRow(deviceSettings=settings, displayService=display)
    row.ids.brightnessSlider.value = 50
    row.commit_brightness(50)

    assert display.percentages == [50]
    assert settings.get("brightness_percent") == 50
    assert (
        DeviceSettings(str(tmp_path / "device_settings.json")).get("brightness_percent")
        == 50
    )
    assert row.ids.brightnessValue.text == "50%"


def test_brightness_slider_event_dispatch_commits_value(tmp_path, kivy_app):
    settings = DeviceSettings(str(tmp_path / "device_settings.json"))
    display = _FakeDisplayService()
    row = BrightnessRow(deviceSettings=settings, displayService=display)
    slider = row.ids.brightnessSlider
    slider.value = 35

    slider.dispatch("on_value_committed", int(slider.value))

    assert display.percentages == [35]
    assert settings.get("brightness_percent") == 35
    assert row.ids.brightnessValue.text == "35%"


def test_brightness_row_clamps_and_reports_errors(tmp_path, kivy_app):
    settings = DeviceSettings(str(tmp_path / "device_settings.json"))
    settings.set("brightness_percent", 40)
    display = _FakeDisplayService(error=DeviceError("no backlight"))
    popups = []
    row = BrightnessRow(
        deviceSettings=settings,
        displayService=display,
        popupFactory=lambda *args, **kwargs: popups.append(_FakePopup(*args, **kwargs))
        or popups[-1],
    )
    row.commit_brightness(0)

    assert len(popups) == 1
    assert popups[0].opened
    assert popups[0].message == "no backlight"
    assert settings.get("brightness_percent") == 40
    assert row.ids.brightnessSlider.value == 40
    assert row.ids.brightnessValue.text == "40%"


def test_select_orientation_saves_and_offers_restart(tmp_path):
    settings = DeviceSettings(str(tmp_path / "device_settings.json"))
    button = SimpleNamespace(text="180°")
    popups = []
    restarted = []

    result = select_orientation(
        270,
        settings,
        button,
        popupFactory=lambda *args, **kwargs: popups.append(_FakePopup(*args, **kwargs))
        or popups[-1],
        restartCallback=lambda: restarted.append(True),
    )

    assert result == 270
    assert button.text == "270°"
    assert settings.get("display_rotation") == 270
    assert (
        DeviceSettings(str(tmp_path / "device_settings.json")).get("display_rotation")
        == 270
    )
    assert len(popups) == 1
    assert popups[0].opened
    assert popups[0].button_text == "Restart"
    popups[0].on_close()
    assert restarted == [True]


def test_touch_test_area_accepts_all_four_corners(kivy_app):
    area = TouchTestArea(size=(800, 480))
    results = []
    area.bind(
        on_finished=lambda _area, passed, message: results.append((passed, message))
    )
    area.start()

    assert len(area._targets) == 4
    for target_x, target_y in area._targets:
        area.handle_tap(target_x, target_y)

    assert results == [(True, "Touch alignment passed.")]


def test_touch_test_area_rejects_missed_tap(kivy_app):
    area = TouchTestArea(size=(800, 480))
    results = []
    area.bind(
        on_finished=lambda _area, passed, message: results.append((passed, message))
    )
    area.start()

    area.handle_tap(400, 240)

    assert results == [(False, "Touch test failed: the tap missed the target.")]


@pytest.mark.asyncio
async def test_touch_test_popup_completes_and_reports(kivy_app):
    results = []
    popup = TouchTestPopup(
        on_result=lambda passed, message: results.append((passed, message))
    )
    popup.open()
    await wait_for(lambda: len(popup.ids.testArea._targets) == 4)
    try:
        area = popup.ids.testArea
        for target_x, target_y in area._targets:
            area.handle_tap(target_x, target_y)
        await wait_for(lambda: len(results) == 1)
        assert results[0][0] is True
        await wait_for(
            lambda: popup not in Window.children,
            message="touch test popup did not dismiss",
        )
    finally:
        if popup in Window.children:
            popup.dismiss(animation=False, force=True)


@pytest.mark.asyncio
async def test_orientation_picker_dispatches_selection(kivy_app):
    selected = []
    tested = []
    popup = OrientationPickerPopup(
        current=90,
        on_select=selected.append,
        on_touch_test=lambda: tested.append(True),
    )
    popup.open()
    await wait_for(lambda: popup in Window.children, message="picker did not open")
    try:
        assert popup.ids.currentLabel.text == "Current orientation: 90°"
        popup.select(270)
        assert selected == [270]
        popup2 = OrientationPickerPopup(on_touch_test=lambda: tested.append(True))
        popup2.open()
        await wait_for(lambda: popup2 in Window.children)
        popup2.test_touch()
        assert tested == [True]
        if popup2 in Window.children:
            popup2.dismiss(animation=False, force=True)
    finally:
        if popup in Window.children:
            popup.dismiss(animation=False, force=True)


def test_device_section_includes_brightness_and_orientation(tmp_path, kivy_app):
    settings = DeviceSettings(str(tmp_path / "device_settings.json"))
    display = _FakeDisplayService()
    section = create_device_settings_section(
        kivy_app.screenManager.settingsManager,
        deviceSettings=settings,
        displayService=display,
        popupFactory=_FakePopup,
    )
    assert section.ids.sectionNameLabel.text == "Device"
    assert isinstance(section.deviceRows["brightness"], BrightnessRow)
    orientation_row = section.deviceRows["orientation"]
    assert orientation_row.optionName == "Screen orientation"
    assert orientation_row.ids.button.text == "180°"
    assert section.deviceRows["wifi"].optionName == "Wi-Fi"
    assert section.deviceRows["date_time"].optionName == "Date & time"
    assert section.deviceRows["system_info"].optionName == "System info"


@pytest.mark.asyncio
async def test_orientation_row_opens_picker(tmp_path, kivy_app):
    settings = DeviceSettings(str(tmp_path / "device_settings.json"))
    section = create_device_settings_section(
        kivy_app.screenManager.settingsManager,
        deviceSettings=settings,
        displayService=_FakeDisplayService(),
        popupFactory=_FakePopup,
    )
    picker = None
    try:
        section.deviceRows["orientation"].dispatch("on_option_button_released")
        await wait_for(
            lambda: any(
                isinstance(child, OrientationPickerPopup) for child in Window.children
            ),
            message="orientation picker did not open",
        )
        picker = next(
            child
            for child in Window.children
            if isinstance(child, OrientationPickerPopup)
        )
        assert picker.ids.currentLabel.text == "Current orientation: 180°"
    finally:
        if picker is not None and picker in Window.children:
            picker.dismiss(animation=False, force=True)


def test_power_section_builds_all_rows(tmp_path, kivy_app):
    class _FakePowerService:
        def reboot(self):
            pass

        def poweroff(self):
            pass

    section = create_power_settings_section(
        kivy_app.screenManager.settingsManager,
        powerService=_FakePowerService(),
        popupFactory=_FakePopup,
    )
    assert section.ids.sectionNameLabel.text == "Power"
    assert section.powerRows["restart"].optionName == "Restart application"
    assert section.powerRows["reboot"].optionName == "Reboot device"
    assert section.powerRows["shutdown"].optionName == "Shut down device"
    assert section.powerRows["reboot"].ids.button.text == "Reboot"


@pytest.mark.asyncio
async def test_wifi_row_opens_popup(tmp_path, kivy_app):
    class _UnavailableNetworkService:
        def available(self):
            return False

    section = create_device_settings_section(
        kivy_app.screenManager.settingsManager,
        deviceSettings=DeviceSettings(str(tmp_path / "device_settings.json")),
        displayService=_FakeDisplayService(),
        networkService=_UnavailableNetworkService(),
        popupFactory=_FakePopup,
    )
    popup = None
    try:
        section.deviceRows["wifi"].dispatch("on_option_button_released")
        await wait_for(
            lambda: any(isinstance(child, WifiPopup) for child in Window.children),
            message="wifi popup did not open",
        )
        popup = next(child for child in Window.children if isinstance(child, WifiPopup))
        await wait_for(
            lambda: "not available" in popup.ids.statusLabel.text,
            message="wifi unavailable status was not shown",
        )
    finally:
        if popup is not None and popup in Window.children:
            popup.close()
