"""Touch-driven tests for the Network popup's Ethernet / Wi-Fi selector."""

# pylint: disable=redefined-outer-name,protected-access,duplicate-code

import time

import pytest
from kivy.core.window import Window

from device.network import (
    EthernetInterface,
    NetworkCapabilities,
    NetworkStatus,
    WifiNetwork,
    WifiProfile,
)
from tests.helpers import FakeTouch, wait_for, wait_until_stable
from widgets.popups.devicePopups import NetworkPopup


class _FakeNetworkService:
    def __init__(self):
        self.connected_ssid = "HomeNet"
        self.ethernet = EthernetInterface(device="eth0", state="unplugged")
        self.ethernet_connected = []
        self.ethernet_disconnected = []
        self.scan_calls = 0

    def available(self):
        return True

    def capabilities(self):
        return NetworkCapabilities(wifi=True, ethernet=True)

    def status(self):
        return NetworkStatus(
            available=True,
            connected_ssid=self.connected_ssid,
            signal=82,
            ipv4="192.168.0.83",
            wifi_enabled=True,
            ethernet_connected=self.ethernet.connected,
            ethernet=self.ethernet,
        )

    def scan(self, rescan=True, timeout=20):
        self.scan_calls += 1
        return [
            WifiNetwork("HomeNet", 82, "WPA2", in_use=True),
            WifiNetwork("Cafe Guest", 51, "WPA2"),
        ]

    def saved_profiles(self):
        return [WifiProfile(uuid="u1", name="preconfigured", ssid="HomeNet")]

    def connect_ethernet(self, device=None, timeout=45):
        self.ethernet_connected.append(device or "eth0")

    def disconnect_ethernet(self, device=None):
        self.ethernet_disconnected.append(device or "eth0")


class _TapTouch(FakeTouch):
    """FakeTouch with the grab API ButtonBehavior calls during a tap."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.grab_current = None
        self.time_start = time.time()
        self.time_update = self.time_start
        self.time_end = self.time_start
        self.opos = self.pos
        self.grab_state = False

    def grab(self, widget):
        self.grab_current = widget
        self.ud[self.uid] = widget

    def ungrab(self, widget=None):
        self.grab_current = None


def _tap(popup, widget):
    x, y = widget.to_window(widget.center_x, widget.center_y)
    touch = _TapTouch(x, y)
    popup.dispatch("on_touch_down", touch)
    popup.dispatch("on_touch_up", touch)


async def _open_popup(service):
    popup = NetworkPopup(networkService=service, rescan=False)
    popup.open()
    await wait_for(lambda: len(popup.ids.networkList.children) == 2)
    await wait_until_stable(lambda: popup.height, frames=3)
    return popup


def _visible_panels(popup):
    return [box for box in (popup.ids.ethernetBox, popup.ids.wifiBox) if box.children]


@pytest.mark.asyncio
async def test_ethernet_tab_tap_switches_from_wifi_view(kivy_app):
    service = _FakeNetworkService()
    popup = await _open_popup(service)
    try:
        assert popup._selected_type == "wifi"
        _tap(popup, popup.ids.ethernetButton)
        assert popup._selected_type == "ethernet"
        assert popup.ids.ethernetActionButton.get_root_window() is not None
        assert popup.ids.rescanButton.get_root_window() is None
        assert [box == popup.ids.ethernetBox for box in _visible_panels(popup)] == [
            True
        ]
    finally:
        if popup in Window.children:
            popup.dismiss(animation=False, force=True)


@pytest.mark.asyncio
async def test_wifi_tab_tap_switches_from_ethernet_view(kivy_app):
    service = _FakeNetworkService()
    popup = await _open_popup(service)
    try:
        popup.select_type("ethernet")
        await wait_until_stable(lambda: popup.height, frames=3)
        _tap(popup, popup.ids.wifiButton)
        assert popup._selected_type == "wifi"
        assert popup.ids.networkScroll.get_root_window() is not None
        assert popup.ids.ethernetActionButton.get_root_window() is None
        assert [box == popup.ids.wifiBox for box in _visible_panels(popup)] == [True]
    finally:
        if popup in Window.children:
            popup.dismiss(animation=False, force=True)


@pytest.mark.asyncio
async def test_hidden_panel_parks_its_widgets(kivy_app):
    service = _FakeNetworkService()
    popup = await _open_popup(service)
    try:
        assert not popup.ids.ethernetBox.children
        assert popup.ids.ethernetActionButton.get_root_window() is None
        assert popup.ids.ethernetStateLabel.get_root_window() is None

        popup.select_type("ethernet")
        await wait_until_stable(lambda: popup.height, frames=3)
        assert not popup.ids.wifiBox.children
        assert popup.ids.rescanButton.get_root_window() is None
        assert popup.ids.networkScroll.get_root_window() is None
        assert popup.ids.ethernetActionButton.get_root_window() is not None
    finally:
        if popup in Window.children:
            popup.dismiss(animation=False, force=True)


@pytest.mark.asyncio
async def test_switching_tabs_by_tap_keeps_one_panel_populated(kivy_app):
    service = _FakeNetworkService()
    popup = await _open_popup(service)
    try:
        for expected in ("ethernet", "wifi", "ethernet", "wifi"):
            tab = (
                popup.ids.ethernetButton
                if expected == "ethernet"
                else popup.ids.wifiButton
            )
            _tap(popup, tab)
            await wait_until_stable(lambda: popup.height, frames=2)
            assert popup._selected_type == expected
            visible = _visible_panels(popup)
            assert len(visible) == 1
            assert visible[0] == (
                popup.ids.ethernetBox if expected == "ethernet" else popup.ids.wifiBox
            )
        assert not service.ethernet_connected
        assert not service.ethernet_disconnected
    finally:
        if popup in Window.children:
            popup.dismiss(animation=False, force=True)
