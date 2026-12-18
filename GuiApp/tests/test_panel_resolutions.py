"""Layout checks at non-800x480 panel resolutions."""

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
from tests.helpers import wait_for, wait_for_screen, wait_until_stable
from widgets.popups.devicePopups import NetworkPopup


def _assert_inside_window(widget, tolerance=2.0):
    left, bottom = widget.to_window(widget.x, widget.y)
    right = left + widget.width
    top = bottom + widget.height
    assert left >= -tolerance, f"{widget} left {left}"
    assert bottom >= -tolerance, f"{widget} bottom {bottom}"
    assert right <= Window.width + tolerance, f"{widget} right {right} > {Window.width}"
    assert top <= Window.height + tolerance, f"{widget} top {top} > {Window.height}"


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(1024, 600), (480, 320), (1280, 720)])
async def test_main_admin_and_settings_fit_panel_resolutions(app, size):
    original = Window.size
    Window.size = size
    await wait_for(lambda: Window.size == size)
    await wait_until_stable(lambda: Window.size[0], frames=2)
    try:
        if app.screenManager.current != "splashScreen":
            app.screenManager.current = "splashScreen"
            await wait_until_stable(lambda: app.screenManager.current, frames=2)
        app.screenManager.RFIDReader.triggerFakeRead(card_id="555555555")
        await wait_for_screen(app.screenManager, "mainUserPage")
        header = app.screenManager.current_screen.ids.header
        _assert_inside_window(header.ids.logoutButton)
        _assert_inside_window(header.settings_button)
        header.settings_button.dispatch("on_release")
        await wait_for_screen(app.screenManager, "adminScreen")
        admin_screen = app.screenManager.current_screen
        for option in ("systemSettingsOption", "editSnacksOption", "editUsersOption"):
            _assert_inside_window(admin_screen.ids[option])
        admin_screen.ids.systemSettingsOption.dispatch("on_release")
        await wait_for_screen(app.screenManager, "editSystemSettingsScreen")
    finally:
        Window.size = original
        await wait_for(lambda: Window.size == original)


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
            WifiNetwork("Guest", 44, ""),
        ]

    def saved_profiles(self):
        return [WifiProfile(uuid="uuid-home", name="preconfigured", ssid="HomeNet")]


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(800, 480), (1280, 800)])
async def test_network_popup_fits_panel_resolutions(app, size):
    original = Window.size
    Window.size = size
    await wait_for(lambda: Window.size == size)
    await wait_until_stable(lambda: Window.size[0], frames=2)
    popup = NetworkPopup(networkService=_FakeNetworkService())
    try:
        popup.open()
        await wait_for(lambda: popup.ids.ethernetStateLabel.text == "Connected · eth0")
        await wait_for(lambda: len(popup.ids.networkList.children) == 3)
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
        popup.select_type("wifi")
        await wait_until_stable(lambda: popup.height, frames=2)
        _assert_inside_window(popup.ids.statusLabel)
        _assert_inside_window(popup.ids.networkScroll)
        _assert_inside_window(popup.ids.rescanButton)
        assert popup.ids.networkScroll.height >= 160
    finally:
        if popup in Window.children:
            popup.dismiss(animation=False, force=True)
        Window.size = original
        await wait_for(lambda: Window.size == original)
