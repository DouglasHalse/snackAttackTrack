"""Portrait (480x800) layout checks for the four orientation presets."""

# pylint: disable=redefined-outer-name,protected-access,import-outside-toplevel
# pylint: disable=duplicate-code

import pytest
from kivy.core.window import Window

from device.network import (
    EthernetInterface,
    NetworkCapabilities,
    NetworkStatus,
    WifiNetwork,
    WifiProfile,
)
from device.system import TimeStatus
from tests.helpers import wait_for, wait_for_screen, wait_until_stable
from widgets.deviceSettingsSection import OrientationPickerPopup
from widgets.popups.devicePopups import (
    DateTimePopup,
    NetworkPopup,
    SystemInfoPopup,
    TimezonePickerPopup,
    WifiPasswordPopup,
)


def _assert_inside_window(widget, tolerance=2.0):
    left, bottom = widget.to_window(widget.x, widget.y)
    right = left + widget.width
    top = bottom + widget.height
    assert left >= -tolerance, f"{widget} left edge {left} is off-screen"
    assert bottom >= -tolerance, f"{widget} bottom edge {bottom} is off-screen"
    assert (
        right <= Window.width + tolerance
    ), f"{widget} right edge {right} exceeds window width {Window.width}"
    assert (
        top <= Window.height + tolerance
    ), f"{widget} top edge {top} exceeds window height {Window.height}"


async def _resize(size):
    Window.size = size
    await wait_for(
        lambda: Window.size == size, message=f"window did not resize to {size}"
    )
    await wait_until_stable(lambda: Window.size[0], frames=2)


async def _find_popup(popup_class):
    await wait_for(
        lambda: any(isinstance(child, popup_class) for child in Window.children),
        message=f"{popup_class.__name__} did not open",
    )
    return next(child for child in Window.children if isinstance(child, popup_class))


async def _login(app, card_id="555555555"):
    if app.screenManager.current != "splashScreen":
        app.screenManager.current = "splashScreen"
        await wait_until_stable(lambda: app.screenManager.current, frames=2)
    app.screenManager.RFIDReader.triggerFakeRead(card_id=card_id)
    await wait_for_screen(app.screenManager, "mainUserPage")


class _FakeTimeService:
    def __init__(self):
        self.ntp = True

    def status(self):
        return TimeStatus(
            timezone="Europe/Stockholm",
            ntp=self.ntp,
            synchronized=self.ntp,
            local_time="Thu 2026-12-17 12:58:59 CET",
        )

    def list_timezones(self):
        return ["Europe/Stockholm", "Europe/London"]

    def current_time(self):
        return "Thu 2026-12-17 12:58:59 CET"

    def set_ntp(self, enabled):
        self.ntp = enabled


class _FakeInfoService:
    def collect(self):
        return [
            ("App version", "1.0.0"),
            ("Device", "Raspberry Pi 3 Model B Plus Rev 1.3"),
            ("OS", "Debian GNU/Linux 12 (bookworm)"),
            ("IP address", "192.168.0.83"),
        ]


class _FakeNetworkService:
    def available(self):
        return True

    def capabilities(self):
        return NetworkCapabilities(wifi=True, ethernet=True)

    def status(self):
        return NetworkStatus(
            available=True,
            connected_ssid="HomeNet",
            signal=82,
            ipv4="192.168.0.83",
            wifi_enabled=True,
            ethernet_connected=True,
            ethernet=EthernetInterface(
                device="eth0",
                state="connected",
                connection="Wired connection 1",
                ipv4="192.168.0.20",
            ),
        )

    def scan(self, rescan=True, timeout=20):
        return [
            WifiNetwork("HomeNet", 82, "WPA2", in_use=True),
            WifiNetwork("Cafe Guest", 51, "WPA2"),
        ]

    def saved_profiles(self):
        return [WifiProfile(uuid="uuid-home", name="preconfigured", ssid="HomeNet")]


@pytest.mark.asyncio
async def test_portrait_main_admin_and_settings_fit(app):
    original_size = Window.size
    await _resize((480, 800))
    try:
        await _login(app)
        header = app.screenManager.current_screen.ids.header
        _assert_inside_window(header.ids.logoutButton)
        _assert_inside_window(header.ids.backButton)
        assert header.settings_button is not None
        _assert_inside_window(header.settings_button)

        header.settings_button.dispatch("on_release")
        await wait_for_screen(app.screenManager, "adminScreen")
        admin_screen = app.screenManager.current_screen
        for option in ("systemSettingsOption", "editSnacksOption", "editUsersOption"):
            assert option in admin_screen.ids
            _assert_inside_window(admin_screen.ids[option])

        admin_screen.ids.systemSettingsOption.dispatch("on_release")
        await wait_for_screen(app.screenManager, "editSystemSettingsScreen")
        screen = app.screenManager.current_screen
        device_rows = next(
            section
            for section in screen.walk()
            if section.__class__.__name__ == "SettingsSection"
            and section.ids.sectionNameLabel.text == "Device"
        )
        for row in device_rows.ids.sectionContent.children:
            _assert_inside_window(row)
        screen.ids.settingsScrollView.scroll_y = 0
        await wait_for(lambda: screen.ids.settingsScrollView.scroll_y <= 0.01)
        await wait_until_stable(lambda: Window.size[0], frames=2)
        power_section = next(
            section
            for section in screen.walk()
            if section.__class__.__name__ == "SettingsSection"
            and section.ids.sectionNameLabel.text == "Power"
        )
        for row in power_section.ids.sectionContent.children:
            _assert_inside_window(row)
    finally:
        await _resize(original_size)


@pytest.mark.asyncio
async def test_portrait_device_popups_fit(app):
    original_size = Window.size
    await _resize((480, 800))
    popup = None
    try:
        picker = OrientationPickerPopup(current=180)
        picker.open()
        popup = await _find_popup(OrientationPickerPopup)
        await wait_until_stable(lambda: popup.height, frames=2)
        _assert_inside_window(popup)
        picker.dismiss(animation=False)

        password = WifiPasswordPopup(
            ssid="DoggesWifiSlow", on_connect=lambda ssid, password: None
        )
        password.open()
        popup = await _find_popup(WifiPasswordPopup)
        await wait_until_stable(lambda: popup.height, frames=2)
        _assert_inside_window(popup)
        assert popup.ids.virtualKeyboard.height > 100
        _assert_inside_window(popup.ids.passwordInput, tolerance=10)
        password.dismiss(animation=False)

        time_popup = DateTimePopup(timeService=_FakeTimeService())
        time_popup.open()
        popup = await _find_popup(DateTimePopup)
        await wait_for(lambda: "Europe/Stockholm" in popup.ids.statusLabel.text)
        await wait_until_stable(lambda: popup.height, frames=2)
        _assert_inside_window(popup)
        _assert_inside_window(popup.ids.automaticModeButton)
        _assert_inside_window(popup.ids.manualModeButton)
        assert popup.ids.manualBox.height == 0
        time_popup.select_manual()
        await wait_for(lambda: popup.ids.manualTimeInput.disabled is False)
        await wait_until_stable(lambda: popup.height, frames=2)
        _assert_inside_window(popup)
        _assert_inside_window(popup.ids.manualTimeInput)
        time_popup.close()

        picker = TimezonePickerPopup(
            timezones=["Europe/Stockholm", "Europe/London", "America/New_York"],
            current="Europe/Stockholm",
            on_select=lambda _zone: None,
        )
        picker.open()
        popup = await _find_popup(TimezonePickerPopup)
        await wait_until_stable(lambda: popup.height, frames=2)
        _assert_inside_window(popup)
        assert popup.ids.zoneGrid.height > 0
        picker.dismiss(animation=False)

        info_popup = SystemInfoPopup(systemInfoService=_FakeInfoService())
        info_popup.open()
        popup = await _find_popup(SystemInfoPopup)
        await wait_until_stable(lambda: popup.height, frames=2)
        _assert_inside_window(popup)
        info_popup.close()
    finally:
        if popup is not None and popup in Window.children:
            popup.dismiss(animation=False, force=True)
        await _resize(original_size)


@pytest.mark.asyncio
async def test_portrait_network_popup_fits(app):
    original_size = Window.size
    await _resize((480, 800))
    network_popup = NetworkPopup(networkService=_FakeNetworkService())
    try:
        network_popup.open()
        popup = await _find_popup(NetworkPopup)
        await wait_for(lambda: popup.ids.ethernetStateLabel.text == "Connected · eth0")
        await wait_for(lambda: len(popup.ids.networkList.children) == 2)
        await wait_until_stable(lambda: popup.height, frames=2)
        _assert_inside_window(popup)
        for widget in (
            popup.ids.ethernetButton,
            popup.ids.wifiButton,
            popup.ids.ethernetStateLabel,
            popup.ids.ethernetDetailLabel,
            popup.ids.ethernetActionButton,
            popup.ids.closeButton,
        ):
            _assert_inside_window(widget)
        network_popup.select_type("wifi")
        await wait_until_stable(lambda: popup.height, frames=2)
        _assert_inside_window(popup.ids.statusLabel)
        _assert_inside_window(popup.ids.networkScroll)
        _assert_inside_window(popup.ids.rescanButton)
        assert popup.ids.networkScroll.height > 80
        network_popup.close()
    finally:
        if network_popup in Window.children:
            network_popup.dismiss(animation=False, force=True)
        await _resize(original_size)
