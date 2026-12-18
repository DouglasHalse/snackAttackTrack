"""NetworkManager (nmcli) network service used by device settings."""

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Set, Tuple

from device.errors import DeviceError
from device.runner import CommandResult, CommandRunner

WIFI_UNAVAILABLE = "Wi-Fi is not available on this device"
ETHERNET_UNAVAILABLE = "Ethernet is not available on this device"

_ETHERNET_STATE_LABELS = {
    "connected": "Connected",
    "disconnected": "Disconnected",
    "unplugged": "Unplugged",
    "unavailable": "Unavailable",
    "unmanaged": "Unmanaged",
}


@dataclass
class WifiNetwork:
    ssid: str
    signal: int
    security: str
    in_use: bool = False
    known: bool = False


@dataclass
class EthernetInterface:
    """State NetworkManager reports for one wired interface."""

    device: str
    state: str
    connection: str = ""
    ipv4: Optional[str] = None

    @property
    def connected(self) -> bool:
        return self.state == "connected"

    @property
    def state_label(self) -> str:
        """Human-facing state, tolerating nmcli's detailed state strings."""
        state = (self.state or "").strip()
        if not state:
            return "Unknown"
        base = state.split(" (", 1)[0]
        return _ETHERNET_STATE_LABELS.get(base, base[:1].upper() + base[1:])


@dataclass
class NetworkCapabilities:
    """Interface types present on this device according to NetworkManager."""

    wifi: bool = False
    ethernet: bool = False

    @property
    def any(self) -> bool:
        return self.wifi or self.ethernet


@dataclass
class NetworkStatus:
    available: bool
    connected_ssid: Optional[str] = None
    signal: Optional[int] = None
    ipv4: Optional[str] = None
    wifi_enabled: Optional[bool] = None
    ethernet_connected: bool = False
    ethernet: Optional[EthernetInterface] = None


@dataclass
class WifiProfile:
    uuid: str
    name: str
    ssid: Optional[str] = None

    @property
    def display_name(self) -> str:
        """Human-facing name, preferring the SSID over the profile name."""
        return self.ssid or self.name


def _split_terse(line: str) -> List[str]:
    """Split one line of nmcli terse output, honouring backslash escapes."""
    fields: List[str] = []
    current: List[str] = []
    index = 0
    length = len(line)
    while index < length:
        char = line[index]
        if char == "\\" and index + 1 < length:
            current.append(line[index + 1])
            index += 2
            continue
        if char == ":":
            fields.append("".join(current))
            current = []
        else:
            current.append(char)
        index += 1
    fields.append("".join(current))
    return fields


def _parse_int(value: str, default: int = 0) -> int:
    try:
        return int(value.strip())
    except (TypeError, ValueError):
        return default


def _result_detail(result: CommandResult) -> str:
    detail = result.detail
    if detail.lower().startswith("error:"):
        detail = detail[len("error:") :].strip()
    return detail


def _parse_wifi_rows(output: str) -> List[WifiNetwork]:
    networks: List[WifiNetwork] = []
    for line in output.splitlines():
        if not line:
            continue
        fields = _split_terse(line)
        if len(fields) < 4:
            continue
        ssid = fields[1]
        if not ssid.strip():
            continue
        security = fields[3].strip()
        if security == "--":
            security = ""
        networks.append(
            WifiNetwork(
                ssid=ssid,
                signal=_parse_int(fields[2]),
                security=security,
                in_use=fields[0].strip() == "*",
            )
        )
    return networks


def _merge_networks(entries: List[WifiNetwork]) -> List[WifiNetwork]:
    """Collapse duplicate SSIDs, keeping the strongest signal."""
    merged: Dict[str, WifiNetwork] = {}
    for entry in entries:
        existing = merged.get(entry.ssid)
        if existing is None:
            merged[entry.ssid] = entry
            continue
        in_use = existing.in_use or entry.in_use
        if entry.signal > existing.signal:
            merged[entry.ssid] = WifiNetwork(
                ssid=entry.ssid,
                signal=entry.signal,
                security=entry.security,
                in_use=in_use,
            )
        else:
            existing.in_use = in_use
    return list(merged.values())


def _parse_device_status(output: str) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for line in output.splitlines():
        if not line:
            continue
        fields = _split_terse(line)
        if len(fields) < 3:
            continue
        rows.append(
            {
                "device": fields[0],
                "type": fields[1],
                "state": fields[2],
                "connection": fields[3] if len(fields) > 3 else "",
            }
        )
    return rows


def _primary_ethernet_row(rows: List[Dict[str, str]]) -> Optional[Dict[str, str]]:
    """Pick the wired interface to show: an active one wins over idle ones."""
    ethernet_rows = [row for row in rows if row["type"] == "ethernet"]
    for row in ethernet_rows:
        if row["state"] == "connected":
            return row
    return ethernet_rows[0] if ethernet_rows else None


def _build_ethernet_interface(
    row: Optional[Dict[str, str]], addresses: Dict[str, str]
) -> Optional[EthernetInterface]:
    if row is None:
        return None
    state = row["state"] or "unknown"
    address = addresses.get(row["device"]) if state == "connected" else None
    return EthernetInterface(
        device=row["device"],
        state=state,
        connection=row["connection"],
        ipv4=address,
    )


def _store_address(addresses: Dict[str, str], device: str, value: str) -> None:
    address = value.strip().split("/")[0].strip()
    if address and device not in addresses:
        addresses[device] = address


def _parse_ipv4_addresses(output: str) -> Dict[str, str]:
    addresses: Dict[str, str] = {}
    current_device = ""
    for line in output.splitlines():
        if not line.strip():
            continue
        fields = _split_terse(line)
        if not fields:
            continue
        first = fields[0]
        if first in ("GENERAL.DEVICE", "DEVICE") and len(fields) > 1:
            current_device = fields[1]
            continue
        if first.startswith("IP4.ADDRESS"):
            if len(fields) > 1:
                _store_address(addresses, current_device, fields[1])
            continue
        if len(fields) >= 3 and fields[1].startswith("IP4.ADDRESS"):
            _store_address(addresses, first, fields[2])
    return addresses


def _parse_wifi_enabled(output: str) -> Optional[bool]:
    for line in output.splitlines():
        text = line.strip().lower()
        if not text:
            continue
        for separator in ("=", ":"):
            if separator in text:
                text = text.rsplit(separator, 1)[-1].strip()
                break
        if text in ("enabled", "disabled"):
            return text == "enabled"
    return None


class NetworkService:
    """Query and manage wired and wireless connections through nmcli."""

    def __init__(self, runner: Optional[CommandRunner] = None):
        self.runner = runner if runner is not None else CommandRunner()

    def available(self) -> bool:
        return self.runner.which("nmcli") is not None

    def capabilities(self) -> NetworkCapabilities:
        """Report whether NetworkManager sees Wi-Fi and/or Ethernet hardware."""
        if not self.available():
            return NetworkCapabilities()
        result = self.runner.run(
            ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"]
        )
        if not result.ok:
            # nmcli exists but the query failed (e.g. NetworkManager is down):
            # keep both options so the popup can surface the failure.
            return NetworkCapabilities(wifi=True, ethernet=True)
        rows = _parse_device_status(result.stdout)
        types = {row["type"] for row in rows}
        return NetworkCapabilities(
            wifi="wifi" in types,
            ethernet="ethernet" in types,
        )

    def status(self) -> NetworkStatus:
        if not self.available():
            return NetworkStatus(available=False)

        device_output = self._run_quiet(
            ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"]
        )
        wifi_output = self._run_quiet(
            [
                "nmcli",
                "-t",
                "-f",
                "IN-USE,SSID,SIGNAL,SECURITY",
                "device",
                "wifi",
                "list",
                "--rescan",
                "no",
            ]
        )
        address_output = self._run_quiet(
            ["nmcli", "-t", "-f", "GENERAL.DEVICE,IP4.ADDRESS", "device", "show"]
        )
        radio_output = self._run_quiet(["nmcli", "radio", "wifi"])

        rows = _parse_device_status(device_output)
        wifi_row = next(
            (
                row
                for row in rows
                if row["type"] == "wifi" and row["state"] == "connected"
            ),
            None,
        )
        ethernet_row = _primary_ethernet_row(rows)
        wifi_rows = _parse_wifi_rows(wifi_output)
        connected_ssid, signal = _connected_wifi_info(wifi_rows, wifi_row)
        addresses = _parse_ipv4_addresses(address_output)
        ethernet = _build_ethernet_interface(ethernet_row, addresses)
        connected_ethernet_row = (
            ethernet_row if ethernet is not None and ethernet.connected else None
        )
        return NetworkStatus(
            available=True,
            connected_ssid=connected_ssid,
            signal=signal,
            ipv4=_select_ipv4(addresses, wifi_row, connected_ethernet_row),
            wifi_enabled=_parse_wifi_enabled(radio_output),
            ethernet_connected=ethernet is not None and ethernet.connected,
            ethernet=ethernet,
        )

    def scan(self, rescan: bool = True, timeout: int = 20) -> List[WifiNetwork]:
        if not self.available():
            raise DeviceError(WIFI_UNAVAILABLE)
        args = [
            "nmcli",
            "--wait",
            str(timeout),
            "-t",
            "-f",
            "IN-USE,SSID,SIGNAL,SECURITY",
            "device",
            "wifi",
            "list",
            "--rescan",
            "yes" if rescan else "no",
        ]
        result = self.runner.run(args, timeout=timeout + 10)
        if not result.ok:
            detail = _result_detail(result)
            if detail:
                raise DeviceError(f"Could not scan for Wi-Fi networks: {detail}")
            raise DeviceError("Could not scan for Wi-Fi networks.")

        known = self._known_identifiers()
        networks = _merge_networks(_parse_wifi_rows(result.stdout))
        for network in networks:
            network.known = network.ssid in known
        networks.sort(
            key=lambda network: (
                not network.in_use,
                -network.signal,
                network.ssid.lower(),
            )
        )
        return networks

    def saved_profiles(self) -> List[WifiProfile]:
        if not self.available():
            return []
        result = self.runner.run(
            ["nmcli", "-t", "-f", "UUID,NAME,TYPE", "connection", "show"]
        )
        if not result.ok:
            return []
        profiles: List[WifiProfile] = []
        for line in result.stdout.splitlines():
            if not line:
                continue
            fields = _split_terse(line)
            if len(fields) < 3:
                continue
            uuid, name, connection_type = fields[0], fields[1], fields[2]
            if connection_type != "802-11-wireless" or not uuid or not name:
                continue
            profiles.append(
                WifiProfile(uuid=uuid, name=name, ssid=self._profile_ssid(uuid))
            )
        return profiles

    def _profile_ssid(self, uuid: str) -> Optional[str]:
        result = self.runner.run(
            [
                "nmcli",
                "-t",
                "-g",
                "802-11-wireless.ssid",
                "connection",
                "show",
                "uuid",
                uuid,
            ]
        )
        if not result.ok:
            return None
        ssid = result.stdout.rstrip("\r\n")
        if not ssid.strip():
            return None
        return ssid

    def connect(
        self,
        ssid: str,
        password: Optional[str] = None,
        hidden: bool = False,
        timeout: int = 60,
    ) -> None:
        """Join a Wi-Fi network.

        Secured networks are passed with nmcli's ``--ask`` option and the
        password is fed through stdin, never argv, so it cannot be exposed in
        the process argument list. The password is never logged.
        """
        if not ssid or not ssid.strip():
            raise DeviceError("Wi-Fi network name is required.")
        if not self.available():
            raise DeviceError(WIFI_UNAVAILABLE)

        secured = bool(password)
        args = ["nmcli"]
        if secured:
            args.append("--ask")
        args.extend(["--wait", str(timeout), "device", "wifi", "connect", ssid])
        if hidden:
            args.extend(["hidden", "yes"])

        stdin_text = f"{password}\n" if secured else None
        result = self.runner.run(args, timeout=timeout + 10, stdin_text=stdin_text)
        if result.ok:
            return
        raise DeviceError(self._connect_error(result))

    def forget(self, uuid: str) -> None:
        if not uuid or not uuid.strip():
            raise DeviceError("Wi-Fi profile is required.")
        if not self.available():
            raise DeviceError(WIFI_UNAVAILABLE)
        result = self.runner.run(["nmcli", "connection", "delete", "uuid", uuid])
        if result.ok:
            return
        detail = _result_detail(result)
        if detail:
            raise DeviceError(f"Could not forget Wi-Fi network: {detail}")
        raise DeviceError("Could not forget Wi-Fi network.")

    def connect_ethernet(self, device: Optional[str] = None, timeout: int = 45) -> None:
        """Activate an Ethernet interface with NetworkManager's default profile."""
        target = self._resolve_ethernet_device(device)
        result = self.runner.run(
            ["nmcli", "--wait", str(timeout), "device", "connect", target],
            timeout=timeout + 10,
        )
        if result.ok:
            return
        raise DeviceError(self._ethernet_error("connect", result))

    def disconnect_ethernet(self, device: Optional[str] = None) -> None:
        """Disconnect the active connection on an Ethernet interface."""
        target = self._resolve_ethernet_device(device)
        result = self.runner.run(["nmcli", "device", "disconnect", target])
        if result.ok:
            return
        raise DeviceError(self._ethernet_error("disconnect", result))

    def _resolve_ethernet_device(self, device: Optional[str]) -> str:
        if not self.available():
            raise DeviceError(ETHERNET_UNAVAILABLE)
        target = (device or "").strip()
        if target:
            return target
        result = self.runner.run(
            ["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device", "status"]
        )
        row = _primary_ethernet_row(
            _parse_device_status(result.stdout if result.ok else "")
        )
        if row is None or not row["device"]:
            raise DeviceError(ETHERNET_UNAVAILABLE)
        return row["device"]

    def _run_quiet(self, args: Sequence[str]) -> str:
        result = self.runner.run(args)
        return result.stdout if result.ok else ""

    def _known_identifiers(self) -> Set[str]:
        identifiers: Set[str] = set()
        for profile in self.saved_profiles():
            if profile.name:
                identifiers.add(profile.name)
            if profile.ssid:
                identifiers.add(profile.ssid)
        return identifiers

    @staticmethod
    def _connect_error(result: CommandResult) -> str:
        combined = f"{result.stderr}\n{result.stdout}".lower()
        if (
            result.returncode == 124
            or result.returncode == 3
            or "timed out" in combined
            or "timeout expired" in combined
        ):
            return "Connecting to Wi-Fi timed out."
        if "no network with ssid" in combined:
            return "Wi-Fi network not found."
        if "secrets were required" in combined or "password" in combined:
            return "Wrong Wi-Fi password."
        detail = _result_detail(result)
        if detail:
            return f"Could not connect to Wi-Fi: {detail}"
        return "Could not connect to Wi-Fi."

    @staticmethod
    def _ethernet_error(action: str, result: CommandResult) -> str:
        combined = f"{result.stderr}\n{result.stdout}".lower()
        if action == "connect" and (
            result.returncode in (124, 3)
            or "timed out" in combined
            or "timeout expired" in combined
        ):
            return "Connecting to Ethernet timed out."
        verb = "connect to" if action == "connect" else "disconnect"
        detail = _result_detail(result)
        if detail:
            return f"Could not {verb} Ethernet: {detail}"
        return f"Could not {verb} Ethernet."


def _connected_wifi_info(
    wifi_rows: List[WifiNetwork], wifi_row: Optional[Dict[str, str]]
) -> Tuple[Optional[str], Optional[int]]:
    in_use_rows = [row for row in wifi_rows if row.in_use]
    if in_use_rows:
        strongest = max(in_use_rows, key=lambda row: row.signal)
        return strongest.ssid, strongest.signal
    if wifi_row and wifi_row["connection"]:
        return wifi_row["connection"], None
    return None, None


def _select_ipv4(
    addresses: Dict[str, str],
    wifi_row: Optional[Dict[str, str]],
    ethernet_row: Optional[Dict[str, str]],
) -> Optional[str]:
    for row in (wifi_row, ethernet_row):
        if row is not None and addresses.get(row["device"]):
            return addresses[row["device"]]
    for device, address in addresses.items():
        if device != "lo":
            return address
    return None
