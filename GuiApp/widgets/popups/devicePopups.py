"""Popups for device settings: Wi-Fi, date/time, system info and power rows."""

import logging
import re
import threading
from typing import Callable, List, Optional

from device.errors import DeviceError
from device.network import NetworkService, NetworkStatus, WifiNetwork, WifiProfile
from device.system import PowerService, SystemInfoService, TimeService, TimeStatus
from kivy.clock import Clock, mainthread
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.modalview import ModalView
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.progressPopup import ProgressPopup
from widgets.popups.removeConfirmationPopup import RemoveConfirmationPopup


class DevicePopupActionButton(Button):
    pass


class DevicePopupButton(Button):
    pass


class WifiEntryButton(Button):
    pass


class WifiForgetButton(Button):
    pass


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


class WifiNetworkRow(BoxLayout):
    """One Wi-Fi network entry with a Forget button for saved profiles."""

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
        self.ids.ssidButton.text = _network_details(network)
        if network.in_use:
            self.ids.ssidButton.disabled = True
        else:
            self.ids.ssidButton.bind(
                on_release=lambda *_args: on_select(network) if on_select else None
            )
        if profile is not None and on_forget is not None:
            self.ids.forgetButton.bind(on_release=lambda *_args: on_forget(profile))
        else:
            self.ids.forgetButton.width = 0
            self.ids.forgetButton.opacity = 0
            self.ids.forgetButton.disabled = True


class WifiPopup(ModalView):
    """Scan for networks, connect, and forget saved Wi-Fi profiles."""

    def __init__(
        self,
        networkService: Optional[NetworkService] = None,
        popupFactory: Callable = ErrorMessagePopup,
        progressFactory: Callable = ProgressPopup,
        rescan: bool = True,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.networkService = networkService or NetworkService()
        self._popupFactory = popupFactory
        self._progressFactory = progressFactory
        self._rescan = rescan
        self._progress: Optional[ProgressPopup] = None
        Clock.schedule_once(lambda _dt: self.refresh(), 0)

    def refresh(self):
        """Reload connection status and scan for nearby networks."""
        self.ids.rescanButton.disabled = True
        if not self.networkService.available():
            self.ids.statusLabel.text = "Wi-Fi is not available on this device."
            self.ids.rescanButton.disabled = True
            return
        self.ids.statusLabel.text = "Looking for Wi-Fi networks..."
        threading.Thread(target=self._load_worker, daemon=True).start()

    def _load_worker(self):
        try:
            status = self.networkService.status()
            networks = self.networkService.scan(rescan=self._rescan)
            profiles = self.networkService.saved_profiles()
        except (DeviceError, OSError) as error:
            self._on_load_failed(str(error))
            return
        self._on_loaded(status, networks, profiles)

    @mainthread
    def _on_load_failed(self, message: str):
        self.ids.statusLabel.text = message
        self.ids.rescanButton.disabled = False

    @mainthread
    def _on_loaded(
        self,
        status: NetworkStatus,
        networks: List[WifiNetwork],
        profiles: List[WifiProfile],
    ):
        self.ids.statusLabel.text = self._status_text(status)
        self.ids.rescanButton.disabled = False
        profile_map = {profile.name: profile for profile in profiles}
        self._clear_network_list()
        if not networks:
            self.ids.statusLabel.text = (
                f"{self.ids.statusLabel.text} No networks found."
            ).strip()
            return
        for network in networks:
            row = WifiNetworkRow(
                network=network,
                profile=profile_map.get(network.ssid),
                on_select=self.select_network,
                on_forget=self.confirm_forget,
            )
            self.ids.networkList.add_widget(row)

    def _status_text(self, status: NetworkStatus) -> str:
        if status.connected_ssid:
            signal = f" · {status.signal}%" if status.signal is not None else ""
            address = f" · {status.ipv4}" if status.ipv4 else ""
            return f"Connected to {status.connected_ssid}{signal}{address}"
        if status.ethernet_connected:
            return "No Wi-Fi connection (Ethernet connected)."
        return "Not connected to Wi-Fi."

    def _clear_network_list(self):
        for child in list(self.ids.networkList.children):
            self.ids.networkList.remove_widget(child)

    def select_network(self, network: WifiNetwork):
        if network.in_use:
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
        if self._progress is not None:
            return
        self._show_progress(f"Connecting to {network.ssid}...\nPlease wait.")
        threading.Thread(
            target=self._connect_worker,
            args=(network, password),
            daemon=True,
        ).start()

    def _connect_worker(self, network: WifiNetwork, password: Optional[str]):
        try:
            self.networkService.connect(network.ssid, password=password)
        except (DeviceError, OSError) as error:
            self._on_action_failed(str(error))
            return
        self._on_connected(network.ssid)

    @mainthread
    def _on_connected(self, ssid: str):
        self._hide_progress()
        self.ids.statusLabel.text = f"Connected to {ssid}."
        self.refresh()

    def confirm_forget(self, profile: WifiProfile):
        popup = RemoveConfirmationPopup(
            question_text=f"Forget Wi-Fi network '{profile.name}'?",
            custom_remove_button_text="Forget",
        )
        popup.bind(on_removed=lambda *_args: self.forget_profile(profile))
        popup.open()

    def forget_profile(self, profile: WifiProfile):
        self._show_progress(f"Forgetting {profile.name}...\nPlease wait.")
        threading.Thread(
            target=self._forget_worker, args=(profile,), daemon=True
        ).start()

    def _forget_worker(self, profile: WifiProfile):
        try:
            self.networkService.forget(profile.uuid)
        except (DeviceError, OSError) as error:
            self._on_action_failed(str(error))
            return
        self._on_forgotten(profile.name)

    @mainthread
    def _on_forgotten(self, name: str):
        self._hide_progress()
        self.ids.statusLabel.text = f"Forgot {name}."
        self.refresh()

    @mainthread
    def _on_action_failed(self, message: str):
        self._hide_progress()
        self._popupFactory(message).open()

    def _show_progress(self, message: str):
        if self._progress is None:
            self._progress = self._progressFactory(message=message)
            self._progress.open()
        else:
            self._progress.set_message(message)

    def _hide_progress(self):
        if self._progress is not None:
            self._progress.dismiss(animation=False)
            self._progress = None

    def close(self):
        self._hide_progress()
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


class DateTimePopup(ModalView):
    """Show and change timezone, NTP and the manual clock."""

    def __init__(
        self,
        timeService: Optional[TimeService] = None,
        popupFactory: Callable = ErrorMessagePopup,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.timeService = timeService or TimeService()
        self._popupFactory = popupFactory
        self._loading = True
        self._status: Optional[TimeStatus] = None
        self._timezones: List[str] = []
        self.ids.timezoneSpinner.bind(text=self._on_timezone_changed)
        Clock.schedule_once(lambda _dt: self.refresh(), 0)

    def refresh(self):
        self._loading = True
        try:
            status = self.timeService.status()
            zones = self.timeService.list_timezones()
        except (DeviceError, OSError) as error:
            self.ids.statusLabel.text = str(error)
            self.ids.ntpButton.disabled = True
            self.ids.timezoneSpinner.disabled = True
            self.ids.manualTimeButton.disabled = True
            self._loading = False
            return
        self._status = status
        self._timezones = zones
        self.ids.statusLabel.text = (
            f"{status.local_time}\nTimezone: {status.timezone}\n"
            f"Automatic time (NTP): {'On' if status.ntp else 'Off'}"
            f"{'' if status.synchronized else ' (not synchronized)'}"
        )
        self.ids.ntpButton.text = f"Automatic time: {'On' if status.ntp else 'Off'}"
        self.ids.timezoneSpinner.values = zones or [status.timezone]
        self.ids.timezoneSpinner.text = status.timezone
        self.ids.manualTimeInput.text = _extract_datetime(status.local_time)
        self._loading = False

    def toggle_ntp(self):
        if self._status is None:
            return
        target = not self._status.ntp
        try:
            self.timeService.set_ntp(target)
        except (DeviceError, OSError) as error:
            self._popupFactory(str(error)).open()
            return
        self.refresh()

    def _on_timezone_changed(self, _spinner, text):
        if self._loading or not text or self._status is None:
            return
        if text == self._status.timezone:
            return
        self.set_timezone(text)

    def set_timezone(self, zone: str):
        try:
            self.timeService.set_timezone(zone)
        except (DeviceError, OSError) as error:
            self._popupFactory(str(error)).open()
            if self._status is not None:
                self._loading = True
                self.ids.timezoneSpinner.text = self._status.timezone
                self._loading = False
            return
        self.refresh()

    def set_manual_time(self):
        value = self.ids.manualTimeInput.text.strip()
        try:
            self.timeService.set_time(value)
        except (DeviceError, OSError) as error:
            self._popupFactory(str(error)).open()
            return
        self.refresh()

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
        threading.Thread(target=self._power_worker, args=(action,), daemon=True).start()

    def _power_worker(self, action: Callable):
        try:
            if self._beforePoweroff is not None:
                self._beforePoweroff()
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
