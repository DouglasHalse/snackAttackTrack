"""Tests for network, time, system info popups and power controls."""

# pylint: disable=redefined-outer-name,protected-access
# pylint: disable=too-many-lines

import threading
from dataclasses import replace

import pytest
from kivy.core.window import Window

from device.errors import DeviceError
from device.network import (
    EthernetInterface,
    NetworkCapabilities,
    NetworkStatus,
    WifiNetwork,
    WifiProfile,
)
from device.system import TimeStatus
from tests.helpers import wait_for
from widgets.popups.devicePopups import (
    DateTimePopup,
    NetworkPopup,
    PowerController,
    SystemInfoPopup,
    TimezonePickerPopup,
    WifiPasswordPopup,
    WifiNetworkRow,
    _extract_datetime,
)
from widgets.popups.removeConfirmationPopup import RemoveConfirmationPopup


class _FakePopup:
    def __init__(self, message=None, button_text="Close", on_close=None, **kwargs):
        self.message = message
        self.button_text = button_text
        self.on_close = on_close
        self.opened = False

    def open(self):
        self.opened = True


class _FakeProgress:
    def __init__(self, message="", **kwargs):
        self.message = message
        self.dismissed = False
        self.opened = False

    def open(self):
        self.opened = True

    def set_message(self, message):
        self.message = message

    def dismiss(self, animation=False):
        self.dismissed = True


class _FakeNetworkService:
    # pylint: disable=too-many-instance-attributes
    def __init__(self, connect_error=None):
        self.connect_error = connect_error
        self.connected = []
        self.forgotten = []
        self.scan_calls = 0
        self.available_result = True
        self.capabilities_result = NetworkCapabilities(wifi=True, ethernet=True)
        self.scan_gate = None
        self.connect_gate = None
        self.status_gate = None
        self.ethernet_gate = None
        self.scan_error = None
        self.ethernet_error = None
        self.ethernet_connected = []
        self.ethernet_disconnected = []
        self.profiles = [WifiProfile(uuid="uuid-cafe", name="Cafe")]
        self.connected_ssid = "HomeNet"
        self.extra_networks = []
        self.ethernet = EthernetInterface(device="eth0", state="unplugged")

    def available(self):
        return self.available_result

    def capabilities(self):
        return self.capabilities_result

    def status(self):
        if self.status_gate is not None:
            self.status_gate.wait(timeout=2)
        ethernet = self.ethernet
        ethernet_up = bool(ethernet is not None and ethernet.connected)
        if self.connected_ssid is None:
            return NetworkStatus(
                available=True,
                signal=None,
                ipv4=ethernet.ipv4 if ethernet_up else None,
                wifi_enabled=True,
                ethernet_connected=ethernet_up,
                ethernet=ethernet,
            )
        return NetworkStatus(
            available=True,
            connected_ssid=self.connected_ssid,
            signal=82,
            ipv4="192.168.0.83",
            wifi_enabled=True,
            ethernet_connected=ethernet_up,
            ethernet=ethernet,
        )

    def scan(self, rescan=True, timeout=20):
        self.scan_calls += 1
        if self.scan_gate is not None:
            self.scan_gate.wait(timeout=2)
        if self.scan_error is not None:
            raise self.scan_error
        return [
            WifiNetwork(
                "HomeNet",
                82,
                "WPA2",
                in_use=self.connected_ssid == "HomeNet",
                known=False,
            ),
            WifiNetwork("Cafe", 65, "WPA2", known=True),
            WifiNetwork("Guest", 40, "", known=False),
        ] + list(self.extra_networks)

    def saved_profiles(self):
        return list(self.profiles)

    def connect(self, ssid, password=None, hidden=False, timeout=60):
        if self.connect_gate is not None:
            self.connect_gate.wait(timeout=2)
        if self.connect_error is not None:
            raise self.connect_error
        self.connected.append((ssid, password))

    def forget(self, uuid):
        self.forgotten.append(uuid)
        removed = next((p for p in self.profiles if p.uuid == uuid), None)
        self.profiles = [p for p in self.profiles if p.uuid != uuid]
        if removed is not None and self.connected_ssid in (
            removed.name,
            removed.ssid,
        ):
            self.connected_ssid = None

    def connect_ethernet(self, device=None, timeout=45):
        if self.ethernet_gate is not None:
            self.ethernet_gate.wait(timeout=2)
        if self.ethernet_error is not None:
            raise self.ethernet_error
        target = device or (self.ethernet.device if self.ethernet else "eth0")
        self.ethernet_connected.append(target)
        if self.ethernet is not None and self.ethernet.device == target:
            self.ethernet = replace(
                self.ethernet,
                state="connected",
                connection=self.ethernet.connection or "Wired connection 1",
                ipv4=self.ethernet.ipv4 or "10.0.0.5",
            )

    def disconnect_ethernet(self, device=None):
        if self.ethernet_gate is not None:
            self.ethernet_gate.wait(timeout=2)
        if self.ethernet_error is not None:
            raise self.ethernet_error
        target = device or (self.ethernet.device if self.ethernet else "eth0")
        self.ethernet_disconnected.append(target)
        if self.ethernet is not None and self.ethernet.device == target:
            self.ethernet = replace(self.ethernet, state="disconnected", ipv4=None)


def _connected_ethernet():
    return EthernetInterface(
        device="eth0",
        state="connected",
        connection="Wired connection 1",
        ipv4="10.0.0.5",
    )


class _FakeTimeService:
    def __init__(self, fail_on=None):
        self.fail_on = fail_on
        self.ntp_calls = []
        self.timezone_calls = []
        self.time_calls = []
        self.ntp = True
        self.synchronized = True
        self.current_time_text = "Thu 2026-12-17 12:58:59 CET"

    def status(self):
        return TimeStatus(
            timezone="Europe/Stockholm",
            ntp=self.ntp,
            synchronized=self.synchronized,
            local_time=self.current_time_text,
        )

    def current_time(self):
        return self.current_time_text

    def list_timezones(self):
        return [
            "Europe/Stockholm",
            "Europe/London",
            "America/New_York",
            "Africa/Cairo",
            "US/Eastern",
        ]

    def set_ntp(self, enabled):
        if self.fail_on == "ntp":
            raise DeviceError("NTP change denied")
        self.ntp_calls.append(enabled)
        self.ntp = enabled

    def set_timezone(self, zone):
        if self.fail_on == "timezone":
            raise DeviceError("Timezone change denied")
        self.timezone_calls.append(zone)

    def set_time(self, date_time):
        if self.fail_on == "time":
            raise DeviceError("Time change denied")
        self.time_calls.append(date_time)


class _FakePowerService:
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def reboot(self):
        if self.error is not None:
            raise self.error
        self.calls.append("reboot")

    def poweroff(self):
        if self.error is not None:
            raise self.error
        self.calls.append("poweroff")


class _FakeInfoService:
    def collect(self):
        return [("App version", "1.0.0"), ("Device", "Test Pi")]


@pytest.mark.asyncio
async def test_network_popup_wifi_shows_status_and_networks(kivy_app):
    service = _FakeNetworkService()
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(
        lambda: len(popup.ids.networkList.children) == 3,
        message="wifi list was not populated",
    )
    try:
        assert "Connected to HomeNet" in popup.ids.statusLabel.text
        assert "192.168.0.83" in popup.ids.statusLabel.text
        assert popup.ids.loadingSpinner.active is False
        rows = popup.ids.networkList.children
        assert any(isinstance(row, WifiNetworkRow) for row in rows)
        home_row = next(row for row in rows if row.network.ssid == "HomeNet")
        assert home_row.ids.ssidButton.disabled is True
        cafe_row = next(row for row in rows if row.network.ssid == "Cafe")
        assert cafe_row.ids.forgetButton.disabled is False
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_wifi_loading_clears_previous_list_on_rescan(kivy_app):
    service = _FakeNetworkService()
    service.scan_gate = threading.Event()
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    try:
        await wait_for(lambda: service.scan_calls == 1)
        assert popup.ids.loadingSpinner.active is True
        assert popup.ids.loadingBox.height == 64
        assert not popup.ids.networkList.children
        assert popup.ids.rescanButton.disabled is True

        service.scan_gate.set()
        await wait_for(lambda: len(popup.ids.networkList.children) == 3)
        await wait_for(lambda: popup.ids.loadingSpinner.active is False)
        assert popup.ids.loadingBox.height == 0

        service.scan_gate = threading.Event()
        popup.refresh()
        assert not popup.ids.networkList.children
        assert popup.ids.loadingSpinner.active is True
        assert popup.ids.rescanButton.disabled is True

        service.scan_gate.set()
        await wait_for(lambda: len(popup.ids.networkList.children) == 3)
        await wait_for(lambda: popup.ids.loadingSpinner.active is False)
    finally:
        if service.scan_gate is not None:
            service.scan_gate.set()
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_wifi_connects_open_network(kivy_app):
    service = _FakeNetworkService()
    service.connect_gate = threading.Event()
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: len(popup.ids.networkList.children) == 3)
    try:
        popup.select_network(WifiNetwork("Guest", 40, ""))
        await wait_for(lambda: popup._busy_ssid == "Guest")
        guest_row = next(
            row for row in popup.ids.networkList.children if row.network.ssid == "Guest"
        )
        assert guest_row.ids.connectSpinner.active is True
        assert "Connecting..." in guest_row.ids.ssidButton.text
        assert "Connecting to Guest..." in popup.ids.statusLabel.text
        assert popup.ids.rescanButton.disabled is True

        service.connect_gate.set()
        await wait_for(lambda: service.connected == [("Guest", None)])
        await wait_for(lambda: popup._busy_ssid is None)
        await wait_for(
            lambda: popup.ids.statusLabel.text.startswith("Connected to Guest")
        )
        rows = popup.ids.networkList.children
        guest_row = next(row for row in rows if row.network.ssid == "Guest")
        assert guest_row.network.in_use is True
        assert guest_row.ids.ssidButton.disabled is True
        assert guest_row.ids.connectSpinner.active is False
        home_row = next(row for row in rows if row.network.ssid == "HomeNet")
        assert home_row.network.in_use is False
        assert popup._status.connected_ssid == "Guest"
    finally:
        if service.connect_gate is not None:
            service.connect_gate.set()
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_wifi_updates_connected_row_immediately(kivy_app):
    service = _FakeNetworkService()
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: len(popup.ids.networkList.children) == 3)
    service.status_gate = threading.Event()
    try:
        popup.select_network(WifiNetwork("Guest", 40, ""))
        await wait_for(lambda: service.connected == [("Guest", None)])
        await wait_for(
            lambda: popup.ids.statusLabel.text.startswith("Connected to Guest")
        )
        assert service.status_gate.is_set() is False
        guest_row = next(
            row for row in popup.ids.networkList.children if row.network.ssid == "Guest"
        )
        assert guest_row.network.in_use is True
        assert guest_row.ids.ssidButton.disabled is True
        assert guest_row.ids.connectSpinner.active is False
    finally:
        if service.status_gate is not None:
            service.status_gate.set()
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_wifi_secured_network_opens_password_prompt(kivy_app):
    service = _FakeNetworkService()
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: len(popup.ids.networkList.children) == 3)
    password_popup = None
    try:
        popup.select_network(WifiNetwork("Cafe", 65, "WPA2"))
        await wait_for(
            lambda: any(
                isinstance(child, WifiPasswordPopup) for child in Window.children
            ),
            message="password popup did not open",
        )
        password_popup = next(
            child for child in Window.children if isinstance(child, WifiPasswordPopup)
        )
        assert password_popup.ids.ssidLabel.text == "Connect to Cafe"
        password_popup.ids.passwordInput.text = "secret123"
        password_popup.connect()
        await wait_for(lambda: service.connected == [("Cafe", "secret123")])
        await wait_for(lambda: password_popup not in Window.children)
    finally:
        if password_popup is not None and password_popup in Window.children:
            password_popup.dismiss(animation=False, force=True)
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_wifi_shows_connect_error(kivy_app):
    service = _FakeNetworkService(connect_error=DeviceError("Wrong Wi-Fi password."))
    popups = []
    popup = NetworkPopup(
        networkService=service,
        popupFactory=lambda *args, **kwargs: popups.append(_FakePopup(*args, **kwargs))
        or popups[-1],
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: len(popup.ids.networkList.children) == 3)
    try:
        popup.select_network(WifiNetwork("Guest", 40, ""))
        await wait_for(lambda: len(popups) == 1)
        assert popups[0].message == "Wrong Wi-Fi password."
        assert popups[0].opened
        await wait_for(lambda: popup._busy_ssid is None)
        guest_row = next(
            row for row in popup.ids.networkList.children if row.network.ssid == "Guest"
        )
        assert guest_row.ids.connectSpinner.active is False
        assert "Connecting..." not in guest_row.ids.ssidButton.text
        assert popup.ids.rescanButton.disabled is False
        assert popup.ids.statusLabel.text.startswith("Connected to HomeNet")
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_wifi_forgets_profile(kivy_app):
    service = _FakeNetworkService()
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: len(popup.ids.networkList.children) == 3)
    confirmation = None
    try:
        cafe_row = next(
            row for row in popup.ids.networkList.children if row.network.ssid == "Cafe"
        )
        cafe_row.ids.forgetButton.dispatch("on_release")
        await wait_for(
            lambda: any(
                isinstance(child, RemoveConfirmationPopup) for child in Window.children
            )
        )
        confirmation = next(
            child
            for child in Window.children
            if isinstance(child, RemoveConfirmationPopup)
        )
        assert confirmation.ids.remove_button.text == "Forget"
        confirmation.remove_button_pressed()
        await wait_for(lambda: service.forgotten == ["uuid-cafe"])
        await wait_for(lambda: confirmation not in Window.children)
        await wait_for(
            lambda: next(
                (
                    row
                    for row in popup.ids.networkList.children
                    if row.network.ssid == "Cafe"
                ),
                None,
            )
            is not None
        )
        cafe_row = next(
            row for row in popup.ids.networkList.children if row.network.ssid == "Cafe"
        )
        await wait_for(lambda: cafe_row.ids.forgetButton.disabled is True)
        assert cafe_row.ids.forgetButton.width == 0
    finally:
        if confirmation is not None and confirmation in Window.children:
            confirmation.dismiss(animation=False, force=True)
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_wifi_unavailable_message(kivy_app):
    service = _FakeNetworkService()
    service.available_result = False
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
    )
    popup.open()
    try:
        await wait_for(
            lambda: "not available" in popup.ids.statusLabel.text,
            message="unavailable message was not shown",
        )
        assert popup.ids.rescanButton.disabled is True
        assert popup.ids.loadingSpinner.active is False
        assert popup.ids.loadingBox.height == 0
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_exposes_ethernet_and_wifi_options(kivy_app):
    service = _FakeNetworkService()
    service.ethernet = _connected_ethernet()
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: len(popup.ids.networkList.children) == 3)
    try:
        assert popup.ids.ethernetButton.disabled is False
        assert popup.ids.wifiButton.disabled is False
        assert popup.ids.summaryLabel.text == "Connected via Ethernet and Wi-Fi"
        assert popup._selected_type == "ethernet"
        assert popup.ids.ethernetButton.is_active is True
        assert popup.ids.wifiButton.is_active is False
        assert popup.ids.ethernetBox.opacity == 1
        assert popup.ids.wifiBox.opacity == 0
        assert popup.ids.ethernetStateLabel.text == "Connected · eth0"
        assert popup.ids.ethernetDetailLabel.text == (
            "Connection: Wired connection 1\nIPv4 address: 10.0.0.5"
        )
        assert popup.ids.ethernetActionButton.text == "Disconnect"
        assert popup.ids.ethernetActionButton.disabled is False

        popup.select_type("wifi")

        assert popup._selected_type == "wifi"
        assert popup.ids.wifiButton.is_active is True
        assert popup.ids.ethernetButton.is_active is False
        assert popup.ids.ethernetBox.opacity == 0
        assert popup.ids.wifiBox.opacity == 1
        assert popup.ids.statusLabel.text.startswith("Connected to HomeNet")
        assert len(popup.ids.networkList.children) == 3
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_defaults_to_wifi_when_ethernet_unplugged(kivy_app):
    service = _FakeNetworkService()
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: len(popup.ids.networkList.children) == 3)
    try:
        assert popup._selected_type == "wifi"
        assert popup.ids.summaryLabel.text == "Connected via Wi-Fi"
        assert popup.ids.statusLabel.text.startswith("Connected to HomeNet")

        popup.select_type("ethernet")

        assert popup._selected_type == "ethernet"
        assert popup.ids.ethernetStateLabel.text == "Unplugged · eth0"
        assert popup.ids.ethernetDetailLabel.text == (
            "Connection: None\nIPv4 address: None"
        )
        assert popup.ids.ethernetActionButton.text == "Connect"
        assert popup.ids.ethernetActionButton.disabled is False
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_wifi_tab_reports_wifi_while_ethernet_connected(kivy_app):
    service = _FakeNetworkService()
    service.ethernet = _connected_ethernet()
    service.connected_ssid = None
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: popup.ids.ethernetStateLabel.text == "Connected · eth0")
    try:
        assert popup.ids.summaryLabel.text == "Connected via Ethernet"
        assert popup._selected_type == "ethernet"

        popup.select_type("wifi")

        assert popup.ids.statusLabel.text == "Not connected to Wi-Fi."
        assert len(popup.ids.networkList.children) == 3
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_connects_and_disconnects_ethernet(kivy_app):
    service = _FakeNetworkService()
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: len(popup.ids.networkList.children) == 3)
    try:
        popup.select_type("ethernet")
        service.ethernet_gate = threading.Event()
        popup.ids.ethernetActionButton.dispatch("on_release")
        assert popup._busy_ethernet is True
        popup.ids.ethernetActionButton.dispatch("on_release")
        assert popup.ids.ethernetSpinner.active is True
        assert popup.ids.ethernetBusyBox.height == 40
        assert popup.ids.ethernetBusyBox.opacity == 1
        assert popup.ids.ethernetBusyLabel.text == "Connecting Ethernet..."
        assert popup.ids.ethernetActionButton.disabled is True
        assert popup.ids.rescanButton.disabled is True
        assert not service.ethernet_connected

        service.ethernet_gate.set()
        await wait_for(lambda: service.ethernet_connected == ["eth0"])
        await wait_for(lambda: popup._busy_ethernet is False)
        await wait_for(
            lambda: "IPv4 address: 10.0.0.5" in popup.ids.ethernetDetailLabel.text
        )
        assert popup.ids.ethernetStateLabel.text == "Connected · eth0"
        assert popup.ids.ethernetActionButton.text == "Disconnect"
        assert popup.ids.ethernetActionButton.disabled is False
        assert popup.ids.ethernetSpinner.active is False
        assert popup.ids.ethernetBusyBox.height == 0
        assert popup.ids.summaryLabel.text == "Connected via Ethernet and Wi-Fi"
        popup.select_type("wifi")
        assert popup.ids.rescanButton.disabled is False
        popup.select_type("ethernet")

        service.ethernet_gate = threading.Event()
        popup.ids.ethernetActionButton.dispatch("on_release")
        assert popup._busy_ethernet is True
        assert popup.ids.ethernetBusyLabel.text == "Disconnecting Ethernet..."
        service.ethernet_gate.set()
        await wait_for(lambda: service.ethernet_disconnected == ["eth0"])
        await wait_for(lambda: popup._busy_ethernet is False)
        await wait_for(
            lambda: popup.ids.ethernetStateLabel.text == "Disconnected · eth0"
        )
        assert popup.ids.ethernetActionButton.text == "Connect"
        assert popup.ids.ethernetDetailLabel.text == (
            "Connection: Wired connection 1\nIPv4 address: None"
        )
        assert popup.ids.summaryLabel.text == "Connected via Wi-Fi"
    finally:
        if service.ethernet_gate is not None:
            service.ethernet_gate.set()
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_ethernet_action_failure_shows_error_popup(kivy_app):
    service = _FakeNetworkService()
    service.ethernet_error = DeviceError("Could not connect to Ethernet: No carrier")
    popups = []
    popup = NetworkPopup(
        networkService=service,
        popupFactory=lambda *args, **kwargs: popups.append(_FakePopup(*args, **kwargs))
        or popups[-1],
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: len(popup.ids.networkList.children) == 3)
    try:
        popup.select_type("ethernet")
        popup.ids.ethernetActionButton.dispatch("on_release")
        await wait_for(lambda: len(popups) == 1)
        assert popups[0].message == "Could not connect to Ethernet: No carrier"
        assert popups[0].opened
        await wait_for(lambda: popup._busy_ethernet is False)
        assert popup.ids.ethernetSpinner.active is False
        assert popup.ids.ethernetBusyBox.height == 0
        assert popup.ids.ethernetActionButton.disabled is False
        assert popup.ids.ethernetActionButton.text == "Connect"
        assert popup.ids.ethernetStateLabel.text == "Unplugged · eth0"
        popup.select_type("wifi")
        assert popup.ids.rescanButton.disabled is False
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_wired_only_device_keeps_ethernet_option(kivy_app):
    service = _FakeNetworkService()
    service.capabilities_result = NetworkCapabilities(wifi=False, ethernet=True)
    service.connected_ssid = None
    service.ethernet = _connected_ethernet()
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: popup.ids.ethernetStateLabel.text == "Connected · eth0")
    try:
        assert popup.ids.ethernetButton.disabled is False
        assert popup.ids.wifiButton.disabled is True
        assert popup._selected_type == "ethernet"
        assert popup.ids.summaryLabel.text == "Connected via Ethernet"
        assert popup.ids.statusLabel.text == "Wi-Fi is not available on this device."
        assert service.scan_calls == 0

        popup.select_type("wifi")

        assert popup._selected_type == "ethernet"
        assert popup.ids.ethernetBox.opacity == 1
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_wifi_only_device_disables_ethernet_option(kivy_app):
    service = _FakeNetworkService()
    service.capabilities_result = NetworkCapabilities(wifi=True, ethernet=False)
    service.ethernet = None
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: len(popup.ids.networkList.children) == 3)
    try:
        assert popup.ids.ethernetButton.disabled is True
        assert popup.ids.wifiButton.disabled is False
        assert popup._selected_type == "wifi"
        popup.select_type("ethernet")
        assert popup._selected_type == "wifi"
        assert popup.ids.ethernetBox.opacity == 0
        assert popup.ids.wifiBox.opacity == 1
        assert (
            popup.ids.ethernetStateLabel.text
            == "Ethernet is not available on this device."
        )
        assert popup.ids.ethernetActionButton.disabled is True
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_wifi_scan_failure_keeps_ethernet_details(kivy_app):
    service = _FakeNetworkService()
    service.ethernet = _connected_ethernet()
    service.connected_ssid = None
    service.scan_error = DeviceError(
        "Could not scan for Wi-Fi networks: NetworkManager is not running."
    )
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(
        lambda: popup.ids.statusLabel.text
        == "Could not scan for Wi-Fi networks: NetworkManager is not running."
    )
    try:
        assert popup._selected_type == "ethernet"
        assert popup.ids.ethernetStateLabel.text == "Connected · eth0"
        assert popup.ids.ethernetActionButton.disabled is False
        assert popup.ids.summaryLabel.text == "Connected via Ethernet"
        assert popup.ids.loadingSpinner.active is False
        assert popup.ids.loadingBox.height == 0
        assert not popup.ids.networkList.children
        popup.select_type("wifi")
        assert popup.ids.rescanButton.disabled is False
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_without_network_hardware_reports_unavailable(kivy_app):
    service = _FakeNetworkService()
    service.capabilities_result = NetworkCapabilities()
    service.ethernet = None
    service.connected_ssid = None
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: popup.ids.summaryLabel.text == "No network hardware found.")
    try:
        assert popup.ids.ethernetButton.disabled is True
        assert popup.ids.wifiButton.disabled is True
        assert service.scan_calls == 0
        assert popup.ids.statusLabel.text == "Wi-Fi is not available on this device."
        assert (
            popup.ids.ethernetStateLabel.text
            == "Ethernet is not available on this device."
        )
        assert popup.ids.ethernetActionButton.disabled is True
        assert popup.ids.loadingSpinner.active is False
    finally:
        if popup in Window.children:
            popup.close()


def test_wifi_password_popup_validates_and_cancels(kivy_app):
    connected = []
    canceled = []
    popup = WifiPasswordPopup(
        ssid="HomeNet",
        on_connect=lambda ssid, password: connected.append((ssid, password)),
        on_cancel=lambda: canceled.append(True),
    )
    try:
        popup.ids.passwordInput.text = ""
        popup.connect()
        assert popup.ids.messageLabel.text == "Enter the Wi-Fi password."
        assert not connected
        popup.ids.passwordInput.text = "hunter2"
        popup.connect()
        assert connected == [("HomeNet", "hunter2")]
        popup.cancel()
        assert canceled == [True]
    finally:
        if popup in Window.children:
            popup.dismiss(animation=False, force=True)


@pytest.mark.asyncio
async def test_datetime_popup_loads_and_changes_settings(kivy_app):
    service = _FakeTimeService()
    popups = []
    popup = DateTimePopup(
        timeService=service,
        popupFactory=lambda *args, **kwargs: popups.append(_FakePopup(*args, **kwargs))
        or popups[-1],
    )
    popup.open()
    await wait_for(lambda: "Europe/Stockholm" in popup.ids.statusLabel.text)
    try:
        assert popup.ids.automaticModeButton.is_active is True
        assert popup.ids.manualModeButton.is_active is False
        assert popup.ids.automaticBox.height == 28
        assert popup.ids.automaticBox.opacity == 1
        assert popup.ids.manualBox.height == 0
        assert popup.ids.manualBox.opacity == 0
        assert popup.ids.manualTimeInput.disabled is True
        assert popup.ids.manualTimeButton.disabled is True
        assert popup.ids.statusLabel.text == "Timezone: Europe/Stockholm"
        assert popup.ids.syncLabel.text == "Time synchronized with the internet"
        assert popup.ids.syncSpinner.active is False
        assert popup.ids.timezoneButton.text == "Change timezone"
        assert popup.ids.timeLabel.text == "Thu 2026-12-17 12:58:59 CET"
        assert popup.ids.manualTimeInput.text == "2026-12-17 12:58:59"

        popup.ids.manualTimeInput.text = "2026-12-17 13:00:00"
        popup.set_manual_time()
        assert not service.time_calls

        popup.select_manual()
        await wait_for(lambda: service.ntp_calls == [False])
        await wait_for(lambda: popup.ids.manualModeButton.is_active is True)
        assert popup.ids.manualModeButton.is_active is True
        assert popup.ids.automaticModeButton.is_active is False
        assert popup.ids.manualBox.height == 42
        assert popup.ids.manualBox.opacity == 1
        assert popup.ids.automaticBox.height == 0
        assert popup.ids.manualTimeInput.disabled is False
        assert popup.ids.manualTimeButton.disabled is False
        assert popup.ids.syncSpinner.active is False

        popup.set_timezone("Europe/London")
        assert service.timezone_calls == ["Europe/London"]

        popup.ids.manualTimeInput.text = "2026-12-17 13:00:00"
        popup.set_manual_time()
        assert service.time_calls == ["2026-12-17 13:00:00"]
        await wait_for(lambda: popup.ids.automaticModeButton.disabled is False)

        popup.select_automatic()
        await wait_for(lambda: service.ntp_calls == [False, True])
        await wait_for(lambda: popup.ids.automaticModeButton.is_active is True)
        assert popup.ids.manualBox.height == 0
        assert popup.ids.manualTimeInput.disabled is True
        assert not popups
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_datetime_popup_shows_synchronizing_then_synced(kivy_app):
    service = _FakeTimeService()
    service.synchronized = False
    popup = DateTimePopup(timeService=service)
    popup._SYNC_POLL_SECONDS = 0.1
    popup.open()
    await wait_for(lambda: "Europe/Stockholm" in popup.ids.statusLabel.text)
    try:
        assert popup.ids.syncLabel.text == "Synchronizing time with the internet..."
        assert popup.ids.syncSpinner.active is True
        assert popup.ids.syncSpinnerBox.width == 26

        service.synchronized = True
        service.current_time_text = "Thu 2026-12-17 13:00:10 CET"
        await wait_for(
            lambda: popup.ids.syncLabel.text == "Time synchronized with the internet",
            message="sync status did not update to synchronized",
        )
        assert popup.ids.syncSpinner.active is False
        assert popup.ids.syncSpinnerBox.width == 0
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_datetime_popup_shows_internet_time_off(kivy_app):
    service = _FakeTimeService()
    service.ntp = False
    service.synchronized = False
    popup = DateTimePopup(timeService=service)
    popup.open()
    await wait_for(lambda: "Europe/Stockholm" in popup.ids.statusLabel.text)
    try:
        assert popup.ids.manualModeButton.is_active is True
        assert popup.ids.automaticModeButton.is_active is False
        assert popup.ids.automaticBox.height == 0
        assert popup.ids.automaticBox.opacity == 0
        assert popup.ids.manualBox.height == 42
        assert popup.ids.manualBox.opacity == 1
        assert popup.ids.manualTimeInput.disabled is False
        assert popup.ids.manualTimeButton.disabled is False
        assert popup.ids.syncLabel.text == "Manual time selected"
        assert popup.ids.syncSpinner.active is False
        assert popup.ids.syncSpinnerBox.width == 0

        popup.select_automatic()
        await wait_for(lambda: service.ntp_calls == [True])
        await wait_for(lambda: popup.ids.automaticModeButton.is_active is True)
        assert popup.ids.manualBox.height == 0
        assert popup.ids.manualTimeInput.disabled is True
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_datetime_popup_clock_updates_while_open(kivy_app):
    service = _FakeTimeService()
    popup = DateTimePopup(timeService=service)
    popup.open()
    await wait_for(lambda: "Europe/Stockholm" in popup.ids.statusLabel.text)
    try:
        assert popup.ids.timeLabel.text == "Thu 2026-12-17 12:58:59 CET"
        service.current_time_text = "Thu 2026-12-17 13:00:05 CET"
        await wait_for(
            lambda: popup.ids.timeLabel.text == "Thu 2026-12-17 13:00:05 CET",
            message="time label did not refresh from the system clock",
        )
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_datetime_popup_opens_searchable_timezone_picker(kivy_app):
    service = _FakeTimeService()
    popup = DateTimePopup(timeService=service)
    popup.open()
    await wait_for(lambda: "Europe/Stockholm" in popup.ids.statusLabel.text)
    picker = None
    try:
        popup.choose_timezone()
        await wait_for(
            lambda: any(
                isinstance(child, TimezonePickerPopup) for child in Window.children
            )
        )
        picker = next(
            child for child in Window.children if isinstance(child, TimezonePickerPopup)
        )
        assert picker.ids.searchButton.text == "Search city or region"
        assert picker._region == "Common"
        picker.set_query("new york")
        zone_texts = [button.text for button in picker.ids.zoneGrid.children]
        assert zone_texts == ["America/New York"]
        picker.select_zone("America/New_York")
        await wait_for(lambda: service.timezone_calls == ["America/New_York"])
        await wait_for(lambda: picker not in Window.children)
    finally:
        if picker is not None and picker in Window.children:
            picker.dismiss(animation=False, force=True)
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_datetime_popup_manual_time_field_opens_keyboard(kivy_app):
    service = _FakeTimeService()
    service.ntp = False
    popup = DateTimePopup(timeService=service)
    popup.open()
    await wait_for(lambda: "Europe/Stockholm" in popup.ids.statusLabel.text)
    try:
        popup.edit_manual_time()
        await wait_for(
            lambda: any(
                child.__class__.__name__ == "DeviceTextInputPopup"
                for child in Window.children
            ),
            message="manual time keyboard did not open",
        )
        keyboard_popup = next(
            child
            for child in Window.children
            if child.__class__.__name__ == "DeviceTextInputPopup"
        )
        keyboard_popup.ids.textInput.text = "2026-12-17 13:30:00"
        keyboard_popup.submit()
        await wait_for(lambda: keyboard_popup not in Window.children)
        await wait_for(lambda: popup.ids.manualTimeInput.text == "2026-12-17 13:30:00")
    finally:
        if popup in Window.children:
            popup.close()


def test_timezone_picker_groups_and_filters(kivy_app):
    selected = []
    zones = [
        "Europe/Stockholm",
        "Europe/London",
        "America/New_York",
        "Africa/Cairo",
        "US/Eastern",
        "Pacific/Auckland",
        "Etc/GMT",
    ]
    popup = TimezonePickerPopup(
        timezones=zones,
        current="Europe/Stockholm",
        on_select=selected.append,
    )
    try:
        common = [button.text for button in popup.ids.zoneGrid.children]
        assert "Europe/Stockholm" in common
        assert "Europe/London" in common
        assert len(common) < len(zones)

        popup.select_region("Europe")
        assert {b.text for b in popup.ids.zoneGrid.children} == {
            "Europe/Stockholm",
            "Europe/London",
        }

        popup.select_region("America")
        assert {b.text for b in popup.ids.zoneGrid.children} == {
            "America/New York",
            "US/Eastern",
        }

        popup.set_query("lond")
        assert [b.text for b in popup.ids.zoneGrid.children] == ["Europe/London"]
        assert popup.ids.searchButton.text == "Search: lond"
        assert popup.ids.clearSearchButton.disabled is False

        popup.set_query("no-such-place")
        assert [b.text for b in popup.ids.zoneGrid.children] == [
            "No matching timezones"
        ]

        popup.clear_search()
        assert popup.ids.searchButton.text == "Search city or region"
        assert popup._region == "Common"
        popup.select_zone("Europe/Stockholm")
        assert selected == ["Europe/Stockholm"]
    finally:
        if popup in Window.children:
            popup.dismiss(animation=False, force=True)


def test_timezone_picker_search_uses_keyboard_popup(kivy_app):
    created = []
    popup = TimezonePickerPopup(
        timezones=["Europe/Stockholm", "America/New_York"],
        current="Europe/Stockholm",
        on_select=lambda _zone: None,
        searchPopupFactory=lambda **kwargs: created.append(kwargs) or _FakePopup(),
    )
    try:
        popup.open_search()
        assert created[0]["title"] == "Search city or region"
        assert created[0]["hint_text"] == "City or region"
        assert created[0]["submit_text"] == "Search"
        created[0]["on_submit"]("new york")
        assert popup.ids.searchButton.text == "Search: new york"
        assert [b.text for b in popup.ids.zoneGrid.children] == ["America/New York"]
    finally:
        if popup in Window.children:
            popup.dismiss(animation=False, force=True)


@pytest.mark.asyncio
async def test_timezone_picker_search_keyboard_roundtrip(kivy_app):
    popup = TimezonePickerPopup(
        timezones=["Europe/Stockholm", "Europe/London", "America/New_York"],
        current="Europe/Stockholm",
        on_select=lambda _zone: None,
    )
    popup.open()
    search_popup = None
    try:
        popup.open_search()
        await wait_for(
            lambda: any(
                child.__class__.__name__ == "DeviceTextInputPopup"
                for child in Window.children
            ),
            message="timezone search keyboard did not open",
        )
        search_popup = next(
            child
            for child in Window.children
            if child.__class__.__name__ == "DeviceTextInputPopup"
        )
        assert search_popup.ids.submitButton.text == "Search"
        search_popup.ids.textInput.text = "london"
        search_popup.submit()
        await wait_for(lambda: search_popup not in Window.children)
        await wait_for(lambda: popup.ids.searchButton.text == "Search: london")
        assert [b.text for b in popup.ids.zoneGrid.children] == ["Europe/London"]
    finally:
        if search_popup is not None and search_popup in Window.children:
            search_popup.dismiss(animation=False, force=True)
        if popup in Window.children:
            popup.dismiss(animation=False, force=True)


@pytest.mark.asyncio
async def test_datetime_popup_shows_errors(kivy_app):
    service = _FakeTimeService(fail_on="time")
    popups = []
    popup = DateTimePopup(
        timeService=service,
        popupFactory=lambda *args, **kwargs: popups.append(_FakePopup(*args, **kwargs))
        or popups[-1],
    )
    popup.open()
    await wait_for(lambda: "Europe/Stockholm" in popup.ids.statusLabel.text)
    try:
        popup.select_manual()
        await wait_for(lambda: popup.ids.manualTimeInput.disabled is False)
        popup.ids.manualTimeInput.text = "bad time"
        popup.set_manual_time()
        assert len(popups) == 1
        assert "Time change denied" in popups[0].message
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_datetime_popup_unavailable_does_not_crash(kivy_app):
    class _UnavailableTimeService:
        def status(self):
            raise DeviceError("Time settings are not available on this device")

        def list_timezones(self):
            raise AssertionError("should not be called when status fails")

    popup = DateTimePopup(timeService=_UnavailableTimeService())
    popup.open()
    await wait_for(lambda: "not available" in popup.ids.statusLabel.text)
    try:
        assert popup.ids.automaticModeButton.disabled is True
        assert popup.ids.manualModeButton.disabled is True
        assert popup.ids.timezoneButton.disabled is True
        assert popup.ids.manualTimeInput.disabled is True
        assert popup.ids.manualTimeButton.disabled is True
        assert popup.ids.syncLabel.text == "Internet time unavailable"
        assert popup.ids.syncSpinner.active is False
    finally:
        if popup in Window.children:
            popup.close()


def test_extract_datetime_parses_timedatectl_output():
    assert _extract_datetime("Thu 2026-12-17 12:58:59 CET") == "2026-12-17 12:58:59"
    assert _extract_datetime("") == ""
    assert _extract_datetime("no timestamp") == ""


def test_system_info_popup_lists_items(kivy_app):
    popup = SystemInfoPopup(systemInfoService=_FakeInfoService())
    try:
        assert len(popup.ids.infoList.children) == 4
        texts = {child.text for child in popup.ids.infoList.children}
        assert "App version" in texts
        assert "1.0.0" in texts
        assert "Test Pi" in texts
    finally:
        popup.dismiss(animation=False, force=True)


@pytest.mark.asyncio
async def test_power_controller_confirms_and_reboots(kivy_app):
    service = _FakePowerService()
    progress = []
    popups = []
    before = []
    before_threads = []
    main_thread = threading.current_thread()
    controller = PowerController(
        powerService=service,
        popupFactory=lambda *args, **kwargs: popups.append(_FakePopup(*args, **kwargs))
        or popups[-1],
        progressFactory=lambda **kwargs: progress.append(_FakeProgress(**kwargs))
        or progress[-1],
        beforePoweroff=lambda: (
            before.append(True),
            before_threads.append(threading.current_thread()),
        ),
    )
    confirmation = None
    controller.reboot()
    await wait_for(
        lambda: any(
            isinstance(child, RemoveConfirmationPopup) for child in Window.children
        )
    )
    try:
        confirmation = next(
            child
            for child in Window.children
            if isinstance(child, RemoveConfirmationPopup)
        )
        assert confirmation.ids.remove_button.text == "Reboot"
        confirmation.remove_button_pressed()
        await wait_for(lambda: service.calls == ["reboot"])
        assert before == [True]
        assert before_threads == [main_thread]
        assert progress and progress[0].message.startswith("Rebooting device")
        await wait_for(lambda: confirmation not in Window.children)
    finally:
        if confirmation is not None and confirmation in Window.children:
            confirmation.dismiss(animation=False, force=True)
        if controller._progress is not None:
            controller._progress.dismissed = True


@pytest.mark.asyncio
async def test_power_controller_reports_failure(kivy_app):
    service = _FakePowerService(error=DeviceError("permission denied"))
    popups = []
    progress = []
    controller = PowerController(
        powerService=service,
        popupFactory=lambda *args, **kwargs: popups.append(_FakePopup(*args, **kwargs))
        or popups[-1],
        progressFactory=lambda **kwargs: progress.append(_FakeProgress(**kwargs))
        or progress[-1],
    )
    controller._do_shutdown()
    await wait_for(lambda: len(popups) == 1)
    assert popups[0].message == "permission denied"
    assert progress[0].dismissed


@pytest.mark.asyncio
async def test_power_controller_restart_schedules_callback(kivy_app):
    restarted = []
    progress = []
    controller = PowerController(
        restartCallback=lambda: restarted.append(True),
        progressFactory=lambda **kwargs: progress.append(_FakeProgress(**kwargs))
        or progress[-1],
        delay_seconds=0,
    )
    controller._do_restart_application()
    await wait_for(lambda: restarted == [True])
    assert progress and progress[0].message.startswith("Restarting application")
