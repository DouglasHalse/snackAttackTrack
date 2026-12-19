"""Popups for device settings: network, date/time, system info and power rows."""

# pylint: disable=too-many-lines

import logging
import re
import threading
from dataclasses import replace
from typing import Callable, Dict, List, Optional

from device.errors import DeviceError
from device.network import (
    NetworkCapabilities,
    NetworkService,
    NetworkStatus,
    WifiNetwork,
    WifiProfile,
)
from device.system import PowerService, SystemInfoService, TimeService, TimeStatus
from kivy.clock import Clock, mainthread
from kivy.graphics import Color, Line
from kivy.properties import (
    BooleanProperty,
    ListProperty,
    NumericProperty,
    ObjectProperty,
)
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.modalview import ModalView
from kivy.uix.widget import Widget
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.progressPopup import ProgressPopup
from widgets.popups.removeConfirmationPopup import RemoveConfirmationPopup


class DevicePopupActionButton(Button):
    pass


class DevicePopupButton(Button):
    pass


class TimeModeButton(Button):
    is_active = BooleanProperty(False)


class WifiEntryButton(Button):
    pass


class WifiForgetButton(Button):
    pass


class LoadingSpinner(Widget):
    """Small rotating arc used for inline Wi-Fi loading and connecting states."""

    active = BooleanProperty(False)
    angle = NumericProperty(0)
    spinner_color = ListProperty([0, 0, 0, 1])

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._event = None
        with self.canvas:
            self._color = Color(*self.spinner_color)
            self._arc = Line(width=3)
        self.bind(
            pos=self._redraw,
            size=self._redraw,
            angle=self._redraw,
            spinner_color=self._redraw_color,
            active=self._on_active,
        )
        self._redraw()

    def _redraw_color(self, *_args):
        self._color.rgba = self.spinner_color

    def _on_active(self, _instance, active):
        if active and self._event is None:
            self._event = Clock.schedule_interval(self._tick, 0.08)
        elif not active and self._event is not None:
            Clock.unschedule(self._event)
            self._event = None
            self.angle = 0

    def _tick(self, _dt):
        self.angle = (self.angle + 30) % 360

    def _redraw(self, *_args):
        if not hasattr(self, "_arc"):
            return
        radius = max(2.0, min(self.width, self.height) / 2.0 - 2.0)
        self._arc.circle = (
            self.center_x,
            self.center_y,
            radius,
            self.angle,
            self.angle + 270,
        )
        self._arc.width = max(2.0, min(self.width, self.height) * 0.12)


def _security_label(network: WifiNetwork) -> str:
    return network.security if network.security else "Open"


def _network_details(network: WifiNetwork) -> str:
    flags = []
    if network.in_use:
        flags.append("Connected")
    if network.known:
        flags.append("Saved")
    suffix = f" · {' · '.join(flags)}" if flags else ""
    return f"{network.ssid}\n{network.signal}% · {_security_label(network)}{suffix}"


class WifiNetworkRow(FloatLayout):
    """One Wi-Fi network entry with an overlaid Forget button and busy spinner."""

    def __init__(
        self,
        network: WifiNetwork,
        profile: Optional[WifiProfile] = None,
        on_select: Optional[Callable[[WifiNetwork], None]] = None,
        on_forget: Optional[Callable[[WifiProfile], None]] = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.network = network
        self.profile = profile
        self._on_select = on_select
        self._on_forget = on_forget
        self._busy_text = ""
        self.ids.ssidButton.bind(on_release=lambda *_args: self._select())
        self.ids.forgetButton.bind(on_release=lambda *_args: self._forget())
        self._update_content()

    def _select(self):
        if self._busy_text or self.network.in_use:
            return
        if self._on_select is not None:
            self._on_select(self.network)

    def _forget(self):
        if self._busy_text or self.profile is None:
            return
        if self._on_forget is not None:
            self._on_forget(self.profile)

    def set_busy(self, text: str):
        """Show an inline spinner and busy label inside this row."""
        self._busy_text = text or ""
        busy = bool(self._busy_text)
        self.ids.spinnerBox.opacity = 1 if busy else 0
        self.ids.spinnerBox.disabled = not busy
        self.ids.connectSpinner.active = busy
        self._update_content()

    def _update_content(self):
        details = _network_details(self.network)
        busy = bool(self._busy_text)
        if busy:
            details = f"{details} · {self._busy_text}"
        self.ids.ssidButton.text = details
        self.ids.ssidButton.disabled = self.network.in_use or busy
        show_forget = (
            self.profile is not None and self._on_forget is not None and not busy
        )
        self.ids.forgetButton.disabled = not show_forget
        if show_forget:
            self.ids.forgetButton.width = 100
            self.ids.forgetButton.opacity = 1
        else:
            self.ids.forgetButton.width = 0
            self.ids.forgetButton.opacity = 0


class NetworkTypeButton(Button):
    is_active = BooleanProperty(False)


class NetworkPopup(ModalView):
    # pylint: disable=too-many-instance-attributes
    """Manage the Ethernet and Wi-Fi network options through NetworkManager."""

    def __init__(
        self,
        networkService: Optional[NetworkService] = None,
        popupFactory: Callable = ErrorMessagePopup,
        rescan: bool = True,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.networkService = networkService or NetworkService()
        self._popupFactory = popupFactory
        self._rescan = rescan
        self._loading = False
        self._capabilities = NetworkCapabilities()
        self._networks: List[WifiNetwork] = []
        self._profiles: List[WifiProfile] = []
        self._status: Optional[NetworkStatus] = None
        self._selected_type = "wifi"
        self._type_chosen = False
        self._busy_ssid: Optional[str] = None
        self._busy_uuid: Optional[str] = None
        self._busy_ethernet = False
        self._wifi_error: Optional[str] = None
        self._parked_children: Dict[str, List[Widget]] = {"ethernet": [], "wifi": []}
        self._set_loading(True, "Looking for Wi-Fi networks...")
        self.ids.statusLabel.text = "Checking network..."
        self._update_type_buttons()
        self._apply_selected_type()
        Clock.schedule_once(lambda _dt: self.refresh(), 0)

    def refresh(self):
        """Reload status, Ethernet details and nearby Wi-Fi networks."""
        if self._busy_ssid or self._busy_uuid or self._busy_ethernet:
            return
        self._clear_network_list()
        self._networks = []
        if not self.networkService.available():
            self._capabilities = NetworkCapabilities()
            self._set_loading(False)
            self._update_type_buttons()
            self._apply_selected_type()
            self.ids.summaryLabel.text = "Networking is not available."
            self.ids.statusLabel.text = (
                "NetworkManager is not available on this device."
            )
            self.ids.ethernetStateLabel.text = (
                "NetworkManager is not available on this device."
            )
            self.ids.ethernetDetailLabel.text = ""
            self.ids.rescanButton.disabled = True
            return
        self._set_loading(True, "Looking for Wi-Fi networks...")
        self.ids.summaryLabel.text = "Checking network..."
        self.ids.statusLabel.text = "Checking network..."
        threading.Thread(target=self._load_worker, daemon=True).start()

    def _load_worker(self):
        try:
            capabilities = self.networkService.capabilities()
            status = self.networkService.status()
        except (DeviceError, OSError) as error:
            self._on_load_failed(str(error))
            return
        networks: List[WifiNetwork] = []
        profiles: List[WifiProfile] = []
        wifi_error = None
        if capabilities.wifi:
            try:
                networks = self.networkService.scan(rescan=self._rescan)
                profiles = self.networkService.saved_profiles()
            except (DeviceError, OSError) as error:
                wifi_error = str(error)
        self._on_loaded(capabilities, status, networks, profiles, wifi_error)

    @mainthread
    def _on_load_failed(self, message: str):
        self._set_loading(False)
        self.ids.summaryLabel.text = message
        self.ids.statusLabel.text = message
        self.ids.ethernetStateLabel.text = message
        self.ids.ethernetDetailLabel.text = ""

    @mainthread
    def _on_loaded(  # pylint: disable=too-many-arguments
        self,
        capabilities: NetworkCapabilities,
        status: NetworkStatus,
        networks: List[WifiNetwork],
        profiles: List[WifiProfile],
        wifi_error: Optional[str],
    ):
        self._capabilities = capabilities
        self._status = status
        self._networks = networks
        self._profiles = profiles
        self._wifi_error = wifi_error
        known = self._known_ssids(profiles)
        for network in self._networks:
            network.known = network.in_use or network.ssid in known
        self._apply_status_to_networks(status, reorder=True)
        if not self._type_chosen:
            self._selected_type = self._default_network_type(capabilities, status)
        self._set_loading(False)
        self._update_type_buttons()
        self._apply_selected_type()
        self._render_networks()
        self._render_ethernet()
        self._render_statuses()

    @staticmethod
    def _default_network_type(
        capabilities: NetworkCapabilities, status: NetworkStatus
    ) -> str:
        ethernet_active = bool(
            status.ethernet is not None and status.ethernet.connected
        )
        if capabilities.ethernet and ethernet_active:
            return "ethernet"
        if capabilities.wifi:
            return "wifi"
        if capabilities.ethernet:
            return "ethernet"
        return "wifi"

    def select_type(self, network_type: str):
        """Switch the popup between the Ethernet and Wi-Fi sections."""
        if network_type not in ("ethernet", "wifi"):
            return
        if not self._type_available(network_type):
            return
        self._type_chosen = True
        self._selected_type = network_type
        self._apply_selected_type()

    def _type_available(self, network_type: str) -> bool:
        if network_type == "ethernet":
            return self._capabilities.ethernet
        return self._capabilities.wifi

    def _update_type_buttons(self):
        self.ids.ethernetButton.disabled = not self._capabilities.ethernet
        self.ids.wifiButton.disabled = not self._capabilities.wifi

    def _apply_selected_type(self):
        for network_type, box in (
            ("ethernet", self.ids.ethernetBox),
            ("wifi", self.ids.wifiBox),
        ):
            visible = network_type == self._selected_type
            box.opacity = 1 if visible else 0
            box.size_hint_y = 1 if visible else 0
            parked = self._parked_children[network_type]
            if visible:
                if not box.children and parked:
                    for child in reversed(parked):
                        box.add_widget(child)
                    self._parked_children[network_type] = []
            elif box.children:
                # A collapsed BoxLayout still lays out its fixed-height
                # children above itself, and disabled widgets swallow touches
                # they collide with, so the hidden panel is emptied.
                self._parked_children[network_type] = list(box.children)
                box.clear_widgets()
                box.height = 0
        self.ids.ethernetButton.is_active = self._selected_type == "ethernet"
        self.ids.wifiButton.is_active = self._selected_type == "wifi"

    @staticmethod
    def _known_ssids(profiles: List[WifiProfile]) -> set:
        known = set()
        for profile in profiles:
            if profile.name:
                known.add(profile.name)
            if profile.ssid:
                known.add(profile.ssid)
        return known

    def _apply_status_to_networks(
        self, status: Optional[NetworkStatus], reorder: bool = False
    ):
        connected = status.connected_ssid if status is not None else None
        if connected is None:
            for network in self._networks:
                network.in_use = False
        elif any(network.ssid == connected for network in self._networks):
            for network in self._networks:
                network.in_use = network.ssid == connected
                if network.in_use:
                    network.known = True
        if reorder and connected:
            target = next(
                (network for network in self._networks if network.ssid == connected),
                None,
            )
            if (
                target is not None
                and self._networks
                and self._networks[0] is not target
            ):
                self._networks.remove(target)
                self._networks.insert(0, target)

    def _render_networks(self):
        self._clear_network_list()
        profile_map = {}
        for profile in self._profiles:
            if profile.ssid:
                profile_map[profile.ssid] = profile
            if profile.name:
                profile_map.setdefault(profile.name, profile)
        for network in self._networks:
            row = WifiNetworkRow(
                network=network,
                profile=profile_map.get(network.ssid),
                on_select=self.select_network,
                on_forget=self.confirm_forget,
            )
            if self._busy_ssid == network.ssid:
                row.set_busy("Connecting...")
            elif (
                self._busy_uuid is not None
                and row.profile is not None
                and row.profile.uuid == self._busy_uuid
            ):
                row.set_busy("Forgetting...")
            self.ids.networkList.add_widget(row)

    def _render_ethernet(self):
        if self._status is None:
            self._update_ethernet_action_enabled()
            return
        ethernet = self._status.ethernet
        if not self._capabilities.ethernet:
            self.ids.ethernetStateLabel.text = (
                "Ethernet is not available on this device."
            )
            self.ids.ethernetDetailLabel.text = ""
            self._update_ethernet_action_enabled()
            return
        if ethernet is None:
            self.ids.ethernetStateLabel.text = "No Ethernet interface found."
            self.ids.ethernetDetailLabel.text = ""
            self._update_ethernet_action_enabled()
            return
        self.ids.ethernetStateLabel.text = f"{ethernet.state_label} · {ethernet.device}"
        self.ids.ethernetDetailLabel.text = "\n".join(
            [
                f"Connection: {ethernet.connection or 'None'}",
                f"IPv4 address: {ethernet.ipv4 or 'None'}",
            ]
        )
        if not self._busy_ethernet:
            self.ids.ethernetActionButton.text = (
                "Disconnect" if ethernet.connected else "Connect"
            )
        self._update_ethernet_action_enabled()

    def _render_statuses(self):
        self.ids.summaryLabel.text = self._summary_text(self._status)
        text = self._wifi_status_text()
        if (
            self._capabilities.wifi
            and self._wifi_error is None
            and self._status is not None
            and not self._networks
        ):
            text = f"{text} No networks found."
        self.ids.statusLabel.text = text

    def _summary_text(self, status: Optional[NetworkStatus]) -> str:
        if status is None:
            return "Checking network..."
        ethernet = status.ethernet
        ethernet_up = bool(ethernet is not None and ethernet.connected)
        wifi_up = bool(status.connected_ssid)
        if ethernet_up and wifi_up:
            return "Connected via Ethernet and Wi-Fi"
        if ethernet_up:
            return "Connected via Ethernet"
        if wifi_up:
            return "Connected via Wi-Fi"
        if not self._capabilities.any:
            return "No network hardware found."
        return "Not connected"

    def _wifi_status_text(self) -> str:
        if not self._capabilities.wifi:
            return "Wi-Fi is not available on this device."
        if self._wifi_error:
            return self._wifi_error
        status = self._status
        if status is not None and status.connected_ssid:
            signal = f" · {status.signal}%" if status.signal is not None else ""
            address = f" · {status.ipv4}" if status.ipv4 else ""
            return f"Connected to {status.connected_ssid}{signal}{address}"
        return "Not connected to Wi-Fi."

    def _scroll_to_top(self, *_args):
        self.ids.networkScroll.scroll_y = 1.0

    def _set_loading(self, loading: bool, message: Optional[str] = None):
        self._loading = loading
        self.ids.loadingBox.height = 64 if loading else 0
        self.ids.loadingBox.opacity = 1 if loading else 0
        self.ids.loadingBox.disabled = not loading
        self.ids.loadingSpinner.active = loading
        if message is not None:
            self.ids.loadingLabel.text = message
        self._update_rescan_enabled()
        self._update_ethernet_action_enabled()

    def _update_rescan_enabled(self):
        self.ids.rescanButton.disabled = (
            self._loading
            or bool(self._busy_ssid)
            or bool(self._busy_uuid)
            or self._busy_ethernet
        )

    def _update_ethernet_action_enabled(self):
        ethernet = self._status.ethernet if self._status is not None else None
        enabled = (
            self._capabilities.ethernet
            and ethernet is not None
            and not self._busy_ethernet
            and not self._loading
        )
        self.ids.ethernetActionButton.disabled = not enabled

    def _set_ethernet_busy(self, busy: bool, text: Optional[str] = None):
        self._busy_ethernet = busy
        self.ids.ethernetBusyBox.height = 40 if busy else 0
        self.ids.ethernetBusyBox.opacity = 1 if busy else 0
        self.ids.ethernetBusyBox.disabled = not busy
        self.ids.ethernetSpinner.active = busy
        if text is not None:
            self.ids.ethernetBusyLabel.text = text
        self._update_ethernet_action_enabled()

    def toggle_ethernet(self):
        """Connect or disconnect the primary wired interface."""
        if self._loading or self._busy_ethernet or self._busy_ssid or self._busy_uuid:
            return
        ethernet = self._status.ethernet if self._status is not None else None
        if not self._capabilities.ethernet or ethernet is None:
            return
        action = "disconnect" if ethernet.connected else "connect"
        self._start_ethernet_action(action, ethernet.device)

    def _start_ethernet_action(self, action: str, device: str):
        label = (
            "Disconnecting Ethernet..."
            if action == "disconnect"
            else "Connecting Ethernet..."
        )
        self._set_ethernet_busy(True, label)
        self._update_rescan_enabled()
        threading.Thread(
            target=self._ethernet_worker, args=(action, device), daemon=True
        ).start()

    def _ethernet_worker(self, action: str, device: str):
        try:
            if action == "disconnect":
                self.networkService.disconnect_ethernet(device)
            else:
                self.networkService.connect_ethernet(device)
        except (DeviceError, OSError) as error:
            self._on_ethernet_failed(str(error))
            return
        self._on_ethernet_action_done(action, device)

    @mainthread
    def _on_ethernet_failed(self, message: str):
        self._set_ethernet_busy(False)
        self._update_rescan_enabled()
        self._render_ethernet()
        self._popupFactory(message).open()

    @mainthread
    def _on_ethernet_action_done(self, action: str, device: str):
        self._set_ethernet_busy(False)
        status = self._status
        if (
            status is not None
            and status.ethernet is not None
            and status.ethernet.device == device
        ):
            if action == "disconnect":
                ethernet = replace(status.ethernet, state="disconnected", ipv4=None)
                self._status = replace(
                    status, ethernet=ethernet, ethernet_connected=False
                )
            else:
                ethernet = replace(status.ethernet, state="connected")
                self._status = replace(
                    status, ethernet=ethernet, ethernet_connected=True
                )
        self._render_ethernet()
        self._render_statuses()
        self._update_rescan_enabled()
        self._refresh_status_silently()

    def _mark_ssid_busy(self, ssid: str, text: str):
        for row in self.ids.networkList.children:
            if isinstance(row, WifiNetworkRow) and row.network.ssid == ssid:
                row.set_busy(text)

    def _mark_profile_busy(self, uuid: str, text: str):
        for row in self.ids.networkList.children:
            if (
                isinstance(row, WifiNetworkRow)
                and row.profile is not None
                and row.profile.uuid == uuid
            ):
                row.set_busy(text)

    def _clear_network_list(self):
        for child in list(self.ids.networkList.children):
            self.ids.networkList.remove_widget(child)

    def select_network(self, network: WifiNetwork):
        if (
            network.in_use
            or self._busy_ssid
            or self._busy_uuid
            or self._busy_ethernet
            or self._loading
        ):
            return
        if network.security:
            popup = WifiPasswordPopup(
                ssid=network.ssid,
                on_connect=lambda ssid, password: self.connect_network(
                    network, password
                ),
            )
            popup.open()
        else:
            self.connect_network(network, None)

    def connect_network(self, network: WifiNetwork, password: Optional[str]):
        if self._busy_ssid or self._busy_uuid or self._busy_ethernet:
            return
        self._busy_ssid = network.ssid
        self._mark_ssid_busy(network.ssid, "Connecting...")
        self.ids.statusLabel.text = f"Connecting to {network.ssid}..."
        self._update_rescan_enabled()
        threading.Thread(
            target=self._connect_worker,
            args=(network, password),
            daemon=True,
        ).start()

    def _connect_worker(self, network: WifiNetwork, password: Optional[str]):
        try:
            self.networkService.connect(network.ssid, password=password)
        except (DeviceError, OSError) as error:
            self._on_connect_failed(network.ssid, str(error))
            return
        self._on_connected(network.ssid)

    @mainthread
    def _on_connect_failed(self, ssid: str, message: str):
        self._busy_ssid = None
        self._mark_ssid_busy(ssid, "")
        self._update_rescan_enabled()
        self.ids.statusLabel.text = self._wifi_status_text()
        self._popupFactory(message).open()

    @mainthread
    def _on_connected(self, ssid: str):
        self._busy_ssid = None
        target = next((net for net in self._networks if net.ssid == ssid), None)
        base = (
            self._status if self._status is not None else NetworkStatus(available=True)
        )
        if target is not None:
            target.known = True
            signal = target.signal
        else:
            signal = None
        self._status = replace(
            base, available=True, connected_ssid=ssid, signal=signal, ipv4=None
        )
        self._apply_status_to_networks(self._status, reorder=True)
        self._render_networks()
        self._render_statuses()
        self._update_rescan_enabled()
        Clock.schedule_once(self._scroll_to_top, 0)
        self._refresh_status_silently(expected_ssid=ssid)

    def confirm_forget(self, profile: WifiProfile):
        if self._busy_ssid or self._busy_uuid or self._busy_ethernet:
            return
        popup = RemoveConfirmationPopup(
            question_text=f"Forget Wi-Fi network '{profile.display_name}'?",
            custom_remove_button_text="Forget",
        )
        popup.bind(on_removed=lambda *_args: self.forget_profile(profile))
        popup.open()

    def forget_profile(self, profile: WifiProfile):
        if self._busy_ssid or self._busy_uuid or self._busy_ethernet:
            return
        self._busy_uuid = profile.uuid
        self._mark_profile_busy(profile.uuid, "Forgetting...")
        self.ids.statusLabel.text = f"Forgetting {profile.display_name}..."
        self._update_rescan_enabled()
        threading.Thread(
            target=self._forget_worker, args=(profile,), daemon=True
        ).start()

    def _forget_worker(self, profile: WifiProfile):
        try:
            self.networkService.forget(profile.uuid)
        except (DeviceError, OSError) as error:
            self._on_forget_failed(profile.uuid, str(error))
            return
        self._on_forgotten(profile)

    @mainthread
    def _on_forget_failed(self, uuid: str, message: str):
        self._busy_uuid = None
        self._mark_profile_busy(uuid, "")
        self._update_rescan_enabled()
        self.ids.statusLabel.text = self._wifi_status_text()
        self._popupFactory(message).open()

    @mainthread
    def _on_forgotten(self, profile: WifiProfile):
        self._busy_uuid = None
        self._profiles = [
            saved for saved in self._profiles if saved.uuid != profile.uuid
        ]
        names = {name for name in (profile.name, profile.ssid) if name}
        was_connected = bool(
            self._status is not None and self._status.connected_ssid in names
        )
        for network in self._networks:
            if network.ssid in names:
                network.known = False
                network.in_use = False
        if was_connected and self._status is not None:
            self._status = replace(
                self._status, connected_ssid=None, signal=None, ipv4=None
            )
        self._render_networks()
        self.ids.statusLabel.text = f"Forgot {profile.display_name}."
        self._update_rescan_enabled()
        self._refresh_status_silently()

    def _refresh_status_silently(self, expected_ssid: Optional[str] = None):
        threading.Thread(
            target=self._status_worker,
            args=(expected_ssid,),
            daemon=True,
        ).start()

    def _status_worker(self, expected_ssid: Optional[str]):
        try:
            status = self.networkService.status()
            profiles = self.networkService.saved_profiles()
        except (DeviceError, OSError):
            return
        self._on_status_refreshed(status, profiles, expected_ssid)

    @mainthread
    def _on_status_refreshed(
        self,
        status: NetworkStatus,
        profiles: List[WifiProfile],
        expected_ssid: Optional[str],
    ):
        if self._loading or self._busy_ssid or self._busy_uuid or self._busy_ethernet:
            return
        if expected_ssid and status.connected_ssid != expected_ssid:
            return
        self._status = status
        self._profiles = profiles
        known = self._known_ssids(profiles)
        for network in self._networks:
            network.known = network.in_use or network.ssid in known
        self._apply_status_to_networks(status, reorder=True)
        self._render_networks()
        self._render_ethernet()
        self._render_statuses()

    def close(self):
        self.dismiss()


class WifiPasswordPopup(ModalView):
    """On-screen-keyboard password prompt for secured Wi-Fi networks."""

    def __init__(
        self,
        ssid: str,
        on_connect: Callable[[str, str], None],
        on_cancel: Optional[Callable[[], None]] = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.ssid = ssid
        self._on_connect = on_connect
        self._on_cancel = on_cancel
        self._caps = False
        self.ids.ssidLabel.text = f"Connect to {ssid}"
        self.ids.virtualKeyboard.bind(on_key_up=self._on_key_up)

    def _on_key_up(self, keyboard, keycode, *args):
        if keycode == "backspace":
            self.ids.passwordInput.do_backspace()
            return
        if keycode in ("enter",):
            self.connect()
            return
        if keycode in ("escape", "layout"):
            self.cancel()
            return
        if keycode == "tab":
            return
        if keycode in ("capslock", "shift"):
            self._caps = not self._caps
            return
        text = " " if keycode == "spacebar" else keycode
        if self._caps:
            text = text.upper()
        self.ids.passwordInput.insert_text(text)
        if keyboard.have_capslock:
            self._caps = False
            keyboard.have_capslock = False
            keyboard.active_keys.clear()

    def connect(self):
        password = self.ids.passwordInput.text
        if not password:
            self.ids.messageLabel.text = "Enter the Wi-Fi password."
            return
        self.dismiss()
        self._on_connect(self.ssid, password)

    def cancel(self):
        self.dismiss()
        if self._on_cancel is not None:
            self._on_cancel()


def _extract_datetime(local_time: str) -> str:
    """Pull 'YYYY-MM-DD HH:MM:SS' out of timedatectl's human TimeUSec text."""
    match = re.search(r"(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})", local_time or "")
    return match.group(1) if match else ""


_COMMON_TIMEZONES = [
    "Europe/Stockholm",
    "Europe/Oslo",
    "Europe/Copenhagen",
    "Europe/Helsinki",
    "Europe/London",
    "Europe/Berlin",
    "Europe/Paris",
    "Europe/Madrid",
    "Europe/Rome",
    "Europe/Amsterdam",
    "Europe/Warsaw",
    "America/New_York",
    "America/Chicago",
    "America/Denver",
    "America/Los_Angeles",
    "America/Toronto",
    "America/Sao_Paulo",
    "Asia/Tokyo",
    "Asia/Shanghai",
    "Asia/Singapore",
    "Asia/Kolkata",
    "Asia/Dubai",
    "Australia/Sydney",
    "Pacific/Auckland",
    "UTC",
]
_TIMEZONE_REGIONS = [
    "Common",
    "Europe",
    "America",
    "Asia",
    "Africa",
    "Australia",
    "Pacific",
    "Other",
]
_AMERICA_ALIASES = {"US", "Canada", "Brazil", "Mexico", "Chile"}


def _timezone_region(zone: str) -> str:
    prefix = zone.split("/", 1)[0]
    if prefix in _AMERICA_ALIASES:
        return "America"
    if prefix in _TIMEZONE_REGIONS and prefix != "Common":
        return prefix
    return "Other"


def _normalize_search(text: str) -> str:
    return text.lower().replace("_", " ")


def _timezone_matches(zone: str, query: str) -> bool:
    haystack = _normalize_search(zone)
    tokens = _normalize_search(query).split()
    return all(token in haystack for token in tokens)


class DeviceTimeField(Button):
    """Field that launches the on-screen keyboard when tapped."""

    edit_callback = ObjectProperty(None, allownone=True)

    def on_release(self):
        if self.edit_callback is not None:
            self.edit_callback()


class DeviceTextInputPopup(ModalView):
    # pylint: disable=too-many-instance-attributes
    """Single-line text prompt with the app's virtual keyboard."""

    def __init__(
        self,
        title: str = "Enter text",
        value: str = "",
        hint_text: str = "",
        submit_text: str = "Done",
        on_submit: Optional[Callable[[str], None]] = None,
        on_cancel: Optional[Callable[[], None]] = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._on_submit = on_submit
        self._on_cancel = on_cancel
        self._caps = False
        self.ids.titleLabel.text = title
        self.ids.submitButton.text = submit_text
        self.ids.textInput.hint_text = hint_text
        self.ids.textInput.text = value
        self.ids.virtualKeyboard.bind(on_key_up=self._on_key_up)

    def _on_key_up(self, keyboard, keycode, *args):
        if keycode == "backspace":
            self.ids.textInput.do_backspace()
            return
        if keycode == "enter":
            self.submit()
            return
        if keycode in ("escape", "layout"):
            self.cancel()
            return
        if keycode == "tab":
            return
        if keycode in ("capslock", "shift"):
            self._caps = not self._caps
            return
        text = " " if keycode == "spacebar" else keycode
        if self._caps:
            text = text.upper()
        self.ids.textInput.insert_text(text)
        if keyboard.have_capslock:
            self._caps = False
            keyboard.have_capslock = False
            keyboard.active_keys.clear()

    def submit(self):
        value = self.ids.textInput.text.strip()
        self.dismiss()
        if self._on_submit is not None:
            self._on_submit(value)

    def cancel(self):
        self.dismiss()
        if self._on_cancel is not None:
            self._on_cancel()


class TimezoneButton(Button):
    is_current = BooleanProperty(False)


class TimezoneRegionButton(Button):
    is_active = BooleanProperty(False)


class TimezonePickerPopup(ModalView):
    # pylint: disable=too-many-instance-attributes
    """Searchable, region-grouped timezone picker sized for touch screens."""

    def __init__(
        self,
        timezones: List[str],
        current: str,
        on_select: Callable[[str], None],
        searchPopupFactory: Callable = DeviceTextInputPopup,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.timezones = sorted(set(timezones))
        self.current = current
        self._on_select = on_select
        self._searchPopupFactory = searchPopupFactory
        self._searchPopup = None
        self._query = ""
        self._region = "Common"
        self._region_buttons = {}
        self._build_regions()
        self._render_zones()

    def _build_regions(self):
        for name in _TIMEZONE_REGIONS:
            button = TimezoneRegionButton(text=name)
            button.bind(on_release=lambda _btn, region=name: self.select_region(region))
            self._region_buttons[name] = button
            self.ids.regionGrid.add_widget(button)

    def select_region(self, region: str):
        self._region = region
        self.set_query("")
        self._update_region_buttons()
        self._render_zones()

    def _update_region_buttons(self):
        for name, button in self._region_buttons.items():
            button.is_active = self._region == name and not self._query

    def open_search(self):
        self._searchPopup = self._searchPopupFactory(
            title="Search city or region",
            value=self._query,
            hint_text="City or region",
            submit_text="Search",
            on_submit=self.set_query,
            on_cancel=lambda: None,
        )
        self._searchPopup.open()

    def set_query(self, query: str):
        self._query = query.strip()
        if self._query:
            self._region = None
        elif self._region is None:
            self._region = "Common"
        self.ids.searchButton.text = (
            f"Search: {self._query}" if self._query else "Search city or region"
        )
        self.ids.clearSearchButton.disabled = not bool(self._query)
        self._update_region_buttons()
        self._render_zones()

    def clear_search(self):
        self.select_region("Common")

    def _zones_to_show(self) -> List[str]:
        if self._query:
            return [
                zone for zone in self.timezones if _timezone_matches(zone, self._query)
            ]
        if self._region == "Common":
            common = [self.current] if self.current in self.timezones else []
            common.extend(
                zone
                for zone in _COMMON_TIMEZONES
                if zone in self.timezones and zone not in common
            )
            if len(common) <= 1 and len(self.timezones) <= 50:
                common = list(self.timezones)
            return common
        return [
            zone for zone in self.timezones if _timezone_region(zone) == self._region
        ]

    def _render_zones(self):
        grid = self.ids.zoneGrid
        grid.clear_widgets()
        zones = self._zones_to_show()
        if not zones:
            label = DevicePopupButton(
                text="No matching timezones",
                disabled=True,
                size_hint_y=None,
                height=42,
            )
            grid.add_widget(label)
            return
        for zone in zones:
            button = TimezoneButton(
                text=zone.replace("_", " "),
                is_current=zone == self.current,
            )
            button.bind(on_release=lambda _btn, value=zone: self.select_zone(value))
            grid.add_widget(button)

    def select_zone(self, zone: str):
        self.dismiss()
        self._on_select(zone)

    def close(self):
        if self._searchPopup is not None and self._searchPopup in self.children:
            self._searchPopup.dismiss(animation=False)
        self.dismiss()


class DateTimePopup(ModalView):
    # pylint: disable=too-many-instance-attributes
    """Show and change timezone, NTP and the manual clock."""

    _SYNC_POLL_SECONDS = 2.0

    def __init__(
        self,
        timeService: Optional[TimeService] = None,
        popupFactory: Callable = ErrorMessagePopup,
        timezonePickerFactory: Callable = TimezonePickerPopup,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.timeService = timeService or TimeService()
        self._popupFactory = popupFactory
        self._timezonePickerFactory = timezonePickerFactory
        self._loading = True
        self._status: Optional[TimeStatus] = None
        self._timezones: List[str] = []
        self._timezonePicker = None
        self._manualTimePopup = None
        self._clock_event = None
        self._sync_event = None
        self._poll_in_flight = False
        self._manual_mode = False
        self.ids.manualTimeInput.edit_callback = self.edit_manual_time
        Clock.schedule_once(lambda _dt: self.refresh(), 0)

    def on_open(self):
        super().on_open()
        self._update_time_label()
        if self._clock_event is None:
            self._clock_event = Clock.schedule_interval(self._update_time_label, 1)
        if self._status is None:
            self._set_sync_state("Checking internet time...", True)
        else:
            self._ensure_sync_poll()

    def on_dismiss(self):
        if self._clock_event is not None:
            self._clock_event.cancel()
            self._clock_event = None
        if self._sync_event is not None:
            self._sync_event.cancel()
            self._sync_event = None
        self.ids.syncSpinner.active = False
        return super().on_dismiss()

    def _update_time_label(self, *_args):
        getter = getattr(self.timeService, "current_time", None)
        if callable(getter):
            try:
                self.ids.timeLabel.text = getter()
                return
            except (DeviceError, OSError):
                pass
        if self._status is not None:
            self.ids.timeLabel.text = self._status.local_time

    def _set_sync_state(self, text: str, syncing: bool):
        self.ids.syncLabel.text = text
        self.ids.syncSpinnerBox.width = 26 if syncing else 0
        self.ids.syncSpinnerBox.opacity = 1 if syncing else 0
        self.ids.syncSpinner.active = syncing

    def _set_mode_buttons_enabled(self, enabled: bool):
        self.ids.automaticModeButton.disabled = not enabled
        self.ids.manualModeButton.disabled = not enabled
        self.ids.timezoneButton.disabled = not enabled

    def _set_manual_mode(self, manual: bool, available: bool = True):
        self._manual_mode = manual
        self.ids.automaticModeButton.is_active = not manual
        self.ids.manualModeButton.is_active = manual
        self.ids.automaticBox.height = 0 if manual else 28
        self.ids.automaticBox.opacity = 0 if manual else 1
        self.ids.manualBox.height = 42 if manual else 0
        self.ids.manualBox.opacity = 1 if manual else 0
        self.ids.manualTimeInput.disabled = not available or not manual
        self.ids.manualTimeButton.disabled = not available or not manual

    def _apply_status(self, status: TimeStatus):
        self.ids.statusLabel.text = f"Timezone: {status.timezone}"
        self.ids.timezoneButton.text = "Change timezone"
        self._set_mode_buttons_enabled(True)
        self._set_manual_mode(not status.ntp, available=True)
        if not status.ntp:
            self._set_sync_state("Manual time selected", False)
        elif status.synchronized:
            self._set_sync_state("Time synchronized with the internet", False)
        else:
            self._set_sync_state("Synchronizing time with the internet...", True)

    def refresh(self):
        self._loading = True
        self._set_mode_buttons_enabled(False)
        self.ids.statusLabel.text = "Loading time settings..."
        self._set_sync_state("Checking internet time...", True)
        threading.Thread(target=self._load_worker, daemon=True).start()

    def _load_worker(self):
        try:
            status = self.timeService.status()
            zones = self.timeService.list_timezones()
        except (DeviceError, OSError) as error:
            self._on_load_failed(str(error))
            return
        self._on_loaded(status, zones)

    @mainthread
    def _on_load_failed(self, message: str):
        self._loading = False
        self.ids.statusLabel.text = message
        self._set_sync_state("Internet time unavailable", False)
        self._set_mode_buttons_enabled(False)
        self._set_manual_mode(self._manual_mode, available=False)

    @mainthread
    def _on_loaded(self, status: TimeStatus, zones: List[str]):
        self._status = status
        self._timezones = zones
        self._apply_status(status)
        self.ids.manualTimeInput.text = _extract_datetime(status.local_time)
        self._loading = False
        self._update_time_label()
        self._ensure_sync_poll()

    def _ensure_sync_poll(self):
        should_poll = (
            self._clock_event is not None
            and self._status is not None
            and self._status.ntp
            and not self._status.synchronized
        )
        if should_poll and self._sync_event is None:
            self._sync_event = Clock.schedule_interval(
                self._poll_sync_status, self._SYNC_POLL_SECONDS
            )
        elif not should_poll and self._sync_event is not None:
            self._sync_event.cancel()
            self._sync_event = None

    def _poll_sync_status(self, _dt):
        if self._loading or self._poll_in_flight or self._status is None:
            return
        self._poll_in_flight = True
        threading.Thread(target=self._sync_poll_worker, daemon=True).start()

    def _sync_poll_worker(self):
        try:
            status = self.timeService.status()
        except (DeviceError, OSError):
            self._on_sync_poll_finished(None)
            return
        self._on_sync_poll_finished(status)

    @mainthread
    def _on_sync_poll_finished(self, status: Optional[TimeStatus]):
        self._poll_in_flight = False
        if status is None or self._clock_event is None or self._loading:
            return
        if self._status is not None and status.ntp != self._status.ntp:
            return
        self._status = status
        self._apply_status(status)
        self._ensure_sync_poll()

    def _set_ntp_mode(self, enabled: bool):
        if self._status is None or self._loading or self._status.ntp == enabled:
            return
        try:
            self.timeService.set_ntp(enabled)
        except (DeviceError, OSError) as error:
            self._popupFactory(str(error)).open()
            return
        self.refresh()

    def select_automatic(self):
        self._set_ntp_mode(True)

    def select_manual(self):
        self._set_ntp_mode(False)

    def choose_timezone(self):
        if not self._timezones or self._status is None:
            return
        self._timezonePicker = self._timezonePickerFactory(
            timezones=self._timezones,
            current=self._status.timezone,
            on_select=self._on_timezone_selected,
        )
        self._timezonePicker.open()

    def _on_timezone_selected(self, zone: str):
        if self._status is not None and zone == self._status.timezone:
            return
        self.set_timezone(zone)

    def set_timezone(self, zone: str):
        try:
            self.timeService.set_timezone(zone)
        except (DeviceError, OSError) as error:
            self._popupFactory(str(error)).open()
            return
        self.refresh()

    def set_manual_time(self):
        if self._status is None or self._status.ntp:
            return
        value = self.ids.manualTimeInput.text.strip()
        try:
            self.timeService.set_time(value)
        except (DeviceError, OSError) as error:
            self._popupFactory(str(error)).open()
            return
        self.refresh()

    def edit_manual_time(self):
        if self.ids.manualTimeInput.disabled:
            return
        self._manualTimePopup = DeviceTextInputPopup(
            title="Set date & time",
            value=self.ids.manualTimeInput.text,
            hint_text="YYYY-MM-DD HH:MM:SS",
            on_submit=self._on_manual_time_entered,
        )
        self._manualTimePopup.open()

    def _on_manual_time_entered(self, value: str):
        self.ids.manualTimeInput.text = value

    def close(self):
        self.dismiss()


class SystemInfoPopup(ModalView):
    """Read-only support summary of versions, network, disk and hardware."""

    def __init__(
        self,
        systemInfoService: Optional[SystemInfoService] = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.systemInfoService = systemInfoService or SystemInfoService()
        self._populate()

    def _populate(self):
        try:
            items = self.systemInfoService.collect()
        except (DeviceError, OSError) as error:
            items = [("Error", str(error))]
        for label, value in items:
            label_widget = DevicePopupButton(
                text=str(label), disabled=True, size_hint_y=None, height=42
            )
            value_widget = DevicePopupButton(
                text=str(value), disabled=True, size_hint_y=None, height=42
            )
            self.ids.infoList.add_widget(label_widget)
            self.ids.infoList.add_widget(value_widget)

    def close(self):
        self.dismiss()


class PowerController:
    """Confirmation + progress flow for reboot, shutdown and restart."""

    def __init__(
        self,
        powerService: Optional[PowerService] = None,
        restartCallback: Callable = None,
        popupFactory: Callable = ErrorMessagePopup,
        progressFactory: Callable = ProgressPopup,
        beforePoweroff: Optional[Callable[[], None]] = None,
        delay_seconds: float = 0.5,
    ):
        self.powerService = powerService or PowerService()
        self._restartCallback = restartCallback
        self._popupFactory = popupFactory
        self._progressFactory = progressFactory
        self._beforePoweroff = beforePoweroff
        self._delay = delay_seconds
        self._progress: Optional[ProgressPopup] = None

    def _confirm(self, question: str, action_label: str, on_confirm: Callable):
        popup = RemoveConfirmationPopup(
            question_text=question,
            custom_remove_button_text=action_label,
        )
        popup.bind(on_removed=lambda *_args: on_confirm())
        popup.open()

    def restart_application(self):
        self._confirm(
            "Restart the application?",
            "Restart",
            self._do_restart_application,
        )

    def _do_restart_application(self):
        self._show_progress("Restarting application...\nPlease wait.")
        Clock.schedule_once(
            lambda _dt: self._restartCallback()
            if self._restartCallback is not None
            else None,
            self._delay,
        )

    def reboot(self):
        self._confirm(
            "Reboot the device?\nThe app will be unavailable for a moment.",
            "Reboot",
            self._do_reboot,
        )

    def _do_reboot(self):
        self._run_power_action(
            "Rebooting device...\nPlease wait.", self.powerService.reboot
        )

    def shutdown(self):
        self._confirm(
            "Shut down the device?\nPower it off only after the screen turns off.",
            "Shut down",
            self._do_shutdown,
        )

    def _do_shutdown(self):
        self._run_power_action(
            "Shutting down device...\nPlease wait.", self.powerService.poweroff
        )

    def _run_power_action(self, message: str, action: Callable):
        self._show_progress(message)
        if self._beforePoweroff is not None:
            try:
                self._beforePoweroff()
            except (DeviceError, OSError) as error:
                self._on_power_failed(str(error))
                return
        threading.Thread(target=self._power_worker, args=(action,), daemon=True).start()

    def _power_worker(self, action: Callable):
        try:
            for handler in logging.getLogger().handlers:
                try:
                    handler.flush()
                except (OSError, ValueError):
                    pass
            action()
        except (DeviceError, OSError) as error:
            self._on_power_failed(str(error))

    @mainthread
    def _on_power_failed(self, message: str):
        if self._progress is not None:
            self._progress.dismiss(animation=False)
            self._progress = None
        self._popupFactory(message).open()

    def _show_progress(self, message: str):
        if self._progress is None:
            self._progress = self._progressFactory(message=message)
            self._progress.open()
        else:
            self._progress.set_message(message)
