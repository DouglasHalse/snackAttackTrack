"""Regression tests for network popup state, time modes and power cleanup."""

# pylint: disable=redefined-outer-name,protected-access
# pylint: disable=duplicate-code,too-many-instance-attributes

import threading

import pytest
from kivy.core.window import Window

from device.errors import DeviceError
from device.network import NetworkCapabilities, NetworkStatus, WifiNetwork, WifiProfile
from device.system import TimeStatus
from tests.helpers import wait_for
from widgets.popups.devicePopups import (
    DateTimePopup,
    NetworkPopup,
    PowerController,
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
    def __init__(self):
        self.connected = []
        self.forgotten = []
        self.scan_calls = 0
        self.available_result = True
        self.scan_gate = None
        self.connect_gate = None
        self.status_gate = None
        self.profiles = [WifiProfile(uuid="uuid-cafe", name="Cafe")]
        self.connected_ssid = "HomeNet"
        self.extra_networks = []

    def available(self):
        return self.available_result

    def capabilities(self):
        return NetworkCapabilities(wifi=True, ethernet=True)

    def status(self):
        if self.status_gate is not None:
            self.status_gate.wait(timeout=2)
        if self.connected_ssid is None:
            return NetworkStatus(
                available=True,
                signal=None,
                ipv4=None,
                wifi_enabled=True,
            )
        return NetworkStatus(
            available=True,
            connected_ssid=self.connected_ssid,
            signal=82,
            ipv4="192.168.0.83",
            wifi_enabled=True,
        )

    def scan(self, rescan=True, timeout=20):
        self.scan_calls += 1
        if self.scan_gate is not None:
            self.scan_gate.wait(timeout=2)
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


class _FakeTimeService:
    def __init__(self, fail_on=None):
        self.fail_on = fail_on
        self.ntp_calls = []
        self.ntp = True
        self.synchronized = True

    def status(self):
        return TimeStatus(
            timezone="Europe/Stockholm",
            ntp=self.ntp,
            synchronized=self.synchronized,
            local_time="Thu 2026-12-17 12:58:59 CET",
        )

    def current_time(self):
        return "Thu 2026-12-17 12:58:59 CET"

    def list_timezones(self):
        return ["Europe/Stockholm", "Europe/London"]

    def set_ntp(self, enabled):
        if self.fail_on == "ntp":
            raise DeviceError("NTP change denied")
        self.ntp_calls.append(enabled)
        self.ntp = enabled


class _FakePowerService:
    def __init__(self):
        self.calls = []

    def reboot(self):
        self.calls.append("reboot")

    def poweroff(self):
        self.calls.append("poweroff")


@pytest.mark.asyncio
async def test_network_popup_wifi_rows_share_geometry_and_spinner_inside_row(kivy_app):
    service = _FakeNetworkService()
    service.profiles = [
        WifiProfile("uuid-home", "preconfigured", "HomeNet"),
        WifiProfile("uuid-cafe", "Cafe"),
    ]
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: len(popup.ids.networkList.children) == 3)
    try:
        rows = popup.ids.networkList.children
        home_row = next(row for row in rows if row.network.ssid == "HomeNet")
        assert home_row.profile is not None
        assert home_row.profile.name == "preconfigured"
        await wait_for(lambda: home_row.ids.forgetButton.width == 100)
        assert home_row.ids.forgetButton.disabled is False
        assert home_row.ids.forgetButton.opacity == 1
        assert abs(home_row.ids.ssidButton.width - home_row.width) < 1
        assert home_row.ids.forgetButton.right <= home_row.right
        assert home_row.ids.forgetButton.x >= home_row.x
        for row in rows:
            assert row.width == home_row.width
            assert row.height == home_row.height == 80

        service.connect_gate = threading.Event()
        popup.select_network(WifiNetwork("Guest", 40, ""))
        await wait_for(lambda: popup._busy_ssid == "Guest")
        guest_row = next(
            row for row in popup.ids.networkList.children if row.network.ssid == "Guest"
        )
        assert guest_row.ids.connectSpinner.active is True
        assert guest_row.ids.spinnerBox.opacity == 1
        assert guest_row.x <= guest_row.ids.spinnerBox.x
        assert guest_row.ids.spinnerBox.right <= guest_row.right
        assert abs(guest_row.ids.ssidButton.width - guest_row.width) < 1
        service.connect_gate.set()
        await wait_for(lambda: popup._busy_ssid is None)
    finally:
        if service.connect_gate is not None:
            service.connect_gate.set()
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_wifi_connect_scrolls_connected_row_into_view(kivy_app):
    service = _FakeNetworkService()
    service.extra_networks = [
        WifiNetwork(f"Far{i}", 50 - i, "WPA2") for i in range(1, 9)
    ]
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: len(popup.ids.networkList.children) == 11)
    try:
        scroll = popup.ids.networkScroll
        scroll.scroll_y = 0.2
        await wait_for(lambda: scroll.scroll_y < 0.3)
        popup.select_network(WifiNetwork("Guest", 40, ""))
        await wait_for(lambda: popup._busy_ssid is None)
        await wait_for(
            lambda: popup.ids.statusLabel.text.startswith("Connected to Guest")
        )
        await wait_for(lambda: scroll.scroll_y >= 0.99)
        top_row = popup.ids.networkList.children[-1]
        assert top_row.network.ssid == "Guest"
        assert top_row.network.in_use is True
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_network_popup_wifi_forgetting_connected_network_clears_connected_state(
    kivy_app,
):
    service = _FakeNetworkService()
    service.profiles = [WifiProfile("uuid-home", "preconfigured", "HomeNet")]
    popup = NetworkPopup(
        networkService=service,
        popupFactory=_FakePopup,
        rescan=False,
    )
    popup.open()
    await wait_for(lambda: len(popup.ids.networkList.children) == 3)
    confirmation = None
    try:
        home_row = next(
            row
            for row in popup.ids.networkList.children
            if row.network.ssid == "HomeNet"
        )
        home_row.ids.forgetButton.dispatch("on_release")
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
        assert confirmation.ids.question_label.text == "Forget Wi-Fi network 'HomeNet'?"
        confirmation.remove_button_pressed()
        await wait_for(lambda: service.forgotten == ["uuid-home"])
        await wait_for(lambda: popup.ids.statusLabel.text == "Not connected to Wi-Fi.")
        home_row = next(
            row
            for row in popup.ids.networkList.children
            if row.network.ssid == "HomeNet"
        )
        assert home_row.network.in_use is False
        assert home_row.ids.forgetButton.width == 0
        assert "Connected" not in home_row.ids.ssidButton.text
    finally:
        if confirmation is not None and confirmation in Window.children:
            confirmation.dismiss(animation=False, force=True)
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_datetime_popup_mode_switch_failure_keeps_current_mode(kivy_app):
    service = _FakeTimeService(fail_on="ntp")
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
        assert len(popups) == 1
        assert popups[0].message == "NTP change denied"
        assert popup.ids.automaticModeButton.is_active is True
        assert popup.ids.manualModeButton.is_active is False
        assert popup.ids.manualBox.height == 0
        assert not service.ntp_calls
    finally:
        if popup in Window.children:
            popup.close()


@pytest.mark.asyncio
async def test_power_controller_aborts_when_before_poweroff_fails(kivy_app):
    service = _FakePowerService()
    popups = []
    progress = []

    def _raise():
        raise DeviceError("database busy")

    controller = PowerController(
        powerService=service,
        popupFactory=lambda *args, **kwargs: popups.append(_FakePopup(*args, **kwargs))
        or popups[-1],
        progressFactory=lambda **kwargs: progress.append(_FakeProgress(**kwargs))
        or progress[-1],
        beforePoweroff=_raise,
    )
    controller._do_shutdown()
    await wait_for(lambda: len(popups) == 1)
    assert popups[0].message == "database busy"
    assert progress and progress[0].dismissed is True
    assert not service.calls
