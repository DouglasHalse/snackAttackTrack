"""Tests for the NetworkManager (nmcli) Wi-Fi service."""

# pylint: disable=duplicate-code

from dataclasses import dataclass
from typing import List, Optional, Tuple

import pytest

from device.errors import DeviceError
from device.network import (
    NetworkService,
    NetworkStatus,
    WifiNetwork,
    WifiProfile,
)
from device.runner import CommandResult, CommandRunner


@dataclass
class RunCall:
    args: Tuple[str, ...]
    timeout: float
    stdin_text: Optional[str]


class FakeRunner:
    """In-memory stand-in for CommandRunner; never invokes real nmcli."""

    def __init__(self, available: bool = True):
        self.available = available
        self.calls: List[RunCall] = []
        self._responses: List[Tuple[Tuple[str, ...], str, str, int]] = []

    def which(self, name: str) -> Optional[str]:
        if self.available and name == "nmcli":
            return "/usr/bin/nmcli"
        return None

    def on(
        self,
        tokens: Tuple[str, ...],
        stdout: str = "",
        stderr: str = "",
        returncode: int = 0,
    ):
        self._responses.append((tuple(tokens), stdout, stderr, returncode))

    def run(self, args, timeout=15, env=None, stdin_text=None):
        call = RunCall(tuple(args), timeout, stdin_text)
        self.calls.append(call)
        for tokens, stdout, stderr, returncode in self._responses:
            if all(token in call.args for token in tokens):
                return CommandResult(call.args, returncode, stdout, stderr)
        return CommandResult(call.args, 1, "", "unexpected command")


def make_service(available: bool = True):
    runner = FakeRunner(available=available)
    return NetworkService(runner=runner), runner


DEVICE_STATUS_WIFI_CONNECTED = (
    "wlan0:wifi:connected:HomeNet\n"
    "eth0:ethernet:unavailable:\n"
    "lo:loopback:unmanaged:\n"
)


@pytest.mark.parametrize("available", [True, False])
def test_available_reflects_nmcli_presence(available):
    service, _ = make_service(available=available)

    assert service.available() is available


def test_default_runner_is_command_runner():
    service = NetworkService()

    assert isinstance(service.runner, CommandRunner)


def test_status_unavailable_returns_unavailable_status_without_commands():
    service, runner = make_service(available=False)

    assert service.status() == NetworkStatus(available=False)
    assert not runner.calls


def test_status_parses_connected_wifi_and_ipv4():
    service, runner = make_service()
    runner.on(("device", "status"), stdout=DEVICE_STATUS_WIFI_CONNECTED)
    runner.on(
        ("device", "wifi", "list"),
        stdout="*:HomeNet:78:WPA2\n:Neighbour:50:WPA2\n",
    )
    runner.on(
        ("device", "show"),
        stdout=(
            "GENERAL.DEVICE:wlan0\n"
            "IP4.ADDRESS[1]:192.168.0.83/24\n"
            "GENERAL.DEVICE:eth0\n"
            "IP4.ADDRESS[1]:10.0.0.5/24\n"
        ),
    )
    runner.on(("radio", "wifi"), stdout="enabled\n")

    status = service.status()

    assert status == NetworkStatus(
        available=True,
        connected_ssid="HomeNet",
        signal=78,
        ipv4="192.168.0.83",
        wifi_enabled=True,
        ethernet_connected=False,
    )
    assert runner.calls[0].args == (
        "nmcli",
        "-t",
        "-f",
        "DEVICE,TYPE,STATE,CONNECTION",
        "device",
        "status",
    )
    assert runner.calls[1].args == (
        "nmcli",
        "-t",
        "-f",
        "IN-USE,SSID,SIGNAL,SECURITY",
        "device",
        "wifi",
        "list",
        "--rescan",
        "no",
    )
    assert runner.calls[2].args == (
        "nmcli",
        "-t",
        "-f",
        "GENERAL.DEVICE,IP4.ADDRESS",
        "device",
        "show",
    )
    assert runner.calls[3].args == ("nmcli", "radio", "wifi")


def test_status_parses_ethernet_connection_and_disabled_radio():
    service, runner = make_service()
    runner.on(
        ("device", "status"),
        stdout=(
            "wlan0:wifi:disconnected:\n" "eth0:ethernet:connected:Wired connection 1\n"
        ),
    )
    runner.on(("device", "wifi", "list"), stdout=":Neighbour:50:WPA2\n")
    runner.on(
        ("device", "show"),
        stdout=(
            "GENERAL.DEVICE:wlan0\n"
            "GENERAL.DEVICE:eth0\n"
            "IP4.ADDRESS[1]:10.0.0.5/24\n"
        ),
    )
    runner.on(("radio", "wifi"), stdout="disabled\n")

    status = service.status()

    assert status == NetworkStatus(
        available=True,
        connected_ssid=None,
        signal=None,
        ipv4="10.0.0.5",
        wifi_enabled=False,
        ethernet_connected=True,
    )


def test_status_falls_back_to_connection_name_without_in_use_row():
    service, runner = make_service()
    runner.on(
        ("device", "status"),
        stdout="wlan0:wifi:connected:My Profile\n",
    )
    runner.on(("device", "wifi", "list"), stdout=":Neighbour:50:WPA2\n")
    runner.on(
        ("device", "show"),
        stdout=("GENERAL.DEVICE:wlan0\n" "IP4.ADDRESS[1]:192.168.1.5/24\n"),
    )
    runner.on(("radio", "wifi"), stdout="enabled\n")

    status = service.status()

    assert status.connected_ssid == "My Profile"
    assert status.signal is None
    assert status.ipv4 == "192.168.1.5"
    assert status.wifi_enabled is True


def test_status_unescapes_ssid_with_colon_and_backslash():
    service, runner = make_service()
    runner.on(("device", "status"), stdout=DEVICE_STATUS_WIFI_CONNECTED)
    runner.on(
        ("device", "wifi", "list"),
        stdout="*:Cafe\\:Guest\\\\5G:64:WPA2\n",
    )
    runner.on(
        ("device", "show"),
        stdout=("GENERAL.DEVICE:wlan0\n" "IP4.ADDRESS[1]:192.168.0.83/24\n"),
    )
    runner.on(("radio", "wifi"), stdout="enabled\n")

    status = service.status()

    assert status.connected_ssid == "Cafe:Guest\\5G"
    assert status.signal == 64


def test_status_ignores_loopback_address_and_unknown_radio():
    service, runner = make_service()
    runner.on(
        ("device", "status"),
        stdout="wlan0:wifi:disconnected:\nlo:loopback:unmanaged:\n",
    )
    runner.on(("device", "wifi", "list"), stdout="")
    runner.on(
        ("device", "show"),
        stdout=("GENERAL.DEVICE:lo\n" "IP4.ADDRESS[1]:127.0.0.1/8\n"),
    )
    runner.on(("radio", "wifi"), stderr="Error: not supported", returncode=1)

    status = service.status()

    assert status == NetworkStatus(available=True)


def test_status_parses_device_prefixed_address_rows():
    service, runner = make_service()
    runner.on(("device", "status"), stdout=DEVICE_STATUS_WIFI_CONNECTED)
    runner.on(("device", "wifi", "list"), stdout="*:HomeNet:70:WPA2\n")
    runner.on(
        ("device", "show"),
        stdout="wlan0:IP4.ADDRESS[1]:172.16.0.9/16\n",
    )
    runner.on(("radio", "wifi"), stdout="enabled\n")

    status = service.status()

    assert status.ipv4 == "172.16.0.9"


def test_scan_parses_escaped_fields_and_marks_known_networks():
    service, runner = make_service()
    runner.on(
        ("device", "wifi", "list"),
        stdout=("*:HomeNet:80:WPA2\n" ":Cafe\\:Guest:70:WPA2\n" ":Open Cafe:55:--\n"),
    )
    runner.on(
        ("connection", "show", "UUID,NAME,TYPE"),
        stdout=(
            "uuid-1:HomeNet:802-11-wireless\n"
            "uuid-2:Cafe\\:Guest:802-11-wireless\n"
            "uuid-3:Wired connection 1:802-3-ethernet\n"
        ),
    )
    runner.on(("802-11-wireless.ssid", "uuid-1"), stdout="HomeNet\n")
    runner.on(("802-11-wireless.ssid", "uuid-2"), stdout="Cafe:Guest\n")

    networks = service.scan()

    assert networks == [
        WifiNetwork("HomeNet", 80, "WPA2", in_use=True, known=True),
        WifiNetwork("Cafe:Guest", 70, "WPA2", known=True),
        WifiNetwork("Open Cafe", 55, "", known=False),
    ]
    assert runner.calls[0].args == (
        "nmcli",
        "--wait",
        "20",
        "-t",
        "-f",
        "IN-USE,SSID,SIGNAL,SECURITY",
        "device",
        "wifi",
        "list",
        "--rescan",
        "yes",
    )
    assert runner.calls[0].timeout == 30
    assert runner.calls[0].stdin_text is None
    assert runner.calls[1].args == (
        "nmcli",
        "-t",
        "-f",
        "UUID,NAME,TYPE",
        "connection",
        "show",
    )


@pytest.mark.parametrize("rescan,expected_flag", [(True, "yes"), (False, "no")])
def test_scan_rescan_and_timeout_arguments(rescan, expected_flag):
    service, runner = make_service()
    runner.on(("device", "wifi", "list"), stdout="")

    networks = service.scan(rescan=rescan, timeout=7)

    assert not networks
    assert runner.calls[0].args == (
        "nmcli",
        "--wait",
        "7",
        "-t",
        "-f",
        "IN-USE,SSID,SIGNAL,SECURITY",
        "device",
        "wifi",
        "list",
        "--rescan",
        expected_flag,
    )
    assert runner.calls[0].timeout == 17


def test_scan_dedupes_ssid_keeping_strongest_signal_and_in_use():
    service, runner = make_service()
    runner.on(
        ("device", "wifi", "list"),
        stdout="*:Dup:40:WPA2\n:Dup:75:WPA2\n:Other:60:WPA1\n",
    )
    runner.on(
        ("connection", "show", "UUID,NAME,TYPE"),
        stdout="uuid-1:Dup:802-11-wireless\n",
    )
    runner.on(("802-11-wireless.ssid", "uuid-1"), stdout="Dup\n")

    networks = service.scan()

    assert networks == [
        WifiNetwork("Dup", 75, "WPA2", in_use=True, known=True),
        WifiNetwork("Other", 60, "WPA1", in_use=False, known=False),
    ]


def test_scan_filters_empty_ssids_and_sorts_in_use_then_signal_then_name():
    service, runner = make_service()
    runner.on(
        ("device", "wifi", "list"),
        stdout=(
            ":Zeta:30:WPA2\n"
            "*:Zeta:30:WPA2\n"
            "::60:WPA2\n"
            ":Gamma:70:WPA2\n"
            ":beta:50:WPA2\n"
            ":Alpha:50:WPA2\n"
        ),
    )

    networks = service.scan()

    assert [network.ssid for network in networks] == [
        "Zeta",
        "Gamma",
        "Alpha",
        "beta",
    ]
    assert networks[0].in_use is True


def test_scan_accepts_profile_ssid_matching(monkeypatch):
    service, runner = make_service()
    runner.on(("device", "wifi", "list"), stdout=":HomeNet:60:WPA2\n")

    def saved_profiles():
        return [WifiProfile(uuid="u1", name="Other name", ssid="HomeNet")]

    monkeypatch.setattr(service, "saved_profiles", saved_profiles)

    networks = service.scan(rescan=False)

    assert networks == [WifiNetwork("HomeNet", 60, "WPA2", known=True)]


def test_scan_unavailable_raises_device_error():
    service, runner = make_service(available=False)

    with pytest.raises(DeviceError, match="not available"):
        service.scan()
    assert not runner.calls


@pytest.mark.parametrize(
    "returncode,stderr,expected",
    [
        (
            124,
            "Timed out after 30 seconds",
            "Could not scan for Wi-Fi networks: Timed out after 30 seconds",
        ),
        (
            1,
            "Error: NetworkManager is not running.",
            "Could not scan for Wi-Fi networks: NetworkManager is not running.",
        ),
        (1, "", "Could not scan for Wi-Fi networks."),
    ],
)
def test_scan_command_failure_includes_detail(returncode, stderr, expected):
    service, runner = make_service()
    runner.on(
        ("device", "wifi", "list"),
        stderr=stderr,
        returncode=returncode,
    )

    with pytest.raises(DeviceError) as excinfo:
        service.scan()

    assert str(excinfo.value) == expected


def test_saved_profiles_parses_wireless_profiles_and_ssids():
    service, runner = make_service()
    runner.on(
        ("connection", "show", "UUID,NAME,TYPE"),
        stdout=(
            "uuid-1:HomeNet:802-11-wireless\n"
            "uuid-2:Cafe\\:Guest:802-11-wireless\n"
            "uuid-3:Wired connection 1:802-3-ethernet\n"
            "uuid-4:preconfigured:802-11-wireless\n"
            "uuid-5:Broken:802-11-wireless\n"
            ":NoUuid:802-11-wireless\n"
            "uuid-6::802-11-wireless\n"
            "short-line\n"
        ),
    )
    runner.on(("802-11-wireless.ssid", "uuid-1"), stdout="HomeNet\n")
    runner.on(("802-11-wireless.ssid", "uuid-2"), stdout="Cafe:Guest\n")
    runner.on(("802-11-wireless.ssid", "uuid-4"), stdout="DoggesWifiSlow\n")
    runner.on(
        ("802-11-wireless.ssid", "uuid-5"),
        stderr="Error: no such field",
        returncode=1,
    )

    profiles = service.saved_profiles()

    assert profiles == [
        WifiProfile(uuid="uuid-1", name="HomeNet", ssid="HomeNet"),
        WifiProfile(uuid="uuid-2", name="Cafe:Guest", ssid="Cafe:Guest"),
        WifiProfile(uuid="uuid-4", name="preconfigured", ssid="DoggesWifiSlow"),
        WifiProfile(uuid="uuid-5", name="Broken", ssid=None),
    ]
    assert profiles[2].display_name == "DoggesWifiSlow"
    assert profiles[3].display_name == "Broken"
    assert runner.calls[0].args == (
        "nmcli",
        "-t",
        "-f",
        "UUID,NAME,TYPE",
        "connection",
        "show",
    )
    assert runner.calls[1].args == (
        "nmcli",
        "-t",
        "-g",
        "802-11-wireless.ssid",
        "connection",
        "show",
        "uuid",
        "uuid-1",
    )


def test_saved_profiles_returns_empty_when_unavailable():
    service, runner = make_service(available=False)

    assert not service.saved_profiles()
    assert not runner.calls


def test_saved_profiles_returns_empty_on_command_failure():
    service, runner = make_service()
    runner.on(
        ("connection", "show", "UUID,NAME,TYPE"),
        stderr="Error: failed",
        returncode=1,
    )

    assert not service.saved_profiles()


@pytest.mark.parametrize(
    "password,hidden,timeout,expected_args,expected_stdin",
    [
        (
            None,
            False,
            60,
            ("nmcli", "--wait", "60", "device", "wifi", "connect", "HomeNet"),
            None,
        ),
        (
            "",
            False,
            60,
            ("nmcli", "--wait", "60", "device", "wifi", "connect", "HomeNet"),
            None,
        ),
        (
            None,
            True,
            30,
            (
                "nmcli",
                "--wait",
                "30",
                "device",
                "wifi",
                "connect",
                "HomeNet",
                "hidden",
                "yes",
            ),
            None,
        ),
        (
            "hunter2",
            False,
            60,
            (
                "nmcli",
                "--ask",
                "--wait",
                "60",
                "device",
                "wifi",
                "connect",
                "HomeNet",
            ),
            "hunter2\n",
        ),
        (
            "hunter2",
            True,
            45,
            (
                "nmcli",
                "--ask",
                "--wait",
                "45",
                "device",
                "wifi",
                "connect",
                "HomeNet",
                "hidden",
                "yes",
            ),
            "hunter2\n",
        ),
    ],
)
def test_connect_command_arguments(
    password, hidden, timeout, expected_args, expected_stdin
):
    service, runner = make_service()
    runner.on(("device", "wifi", "connect"), stdout="ok")

    result = service.connect(
        "HomeNet", password=password, hidden=hidden, timeout=timeout
    )

    assert result is None
    call = runner.calls[0]
    assert call.args == expected_args
    assert call.timeout == timeout + 10
    assert call.stdin_text == expected_stdin
    if password:
        assert all(password not in arg for arg in call.args)
        assert password not in " ".join(call.args)


@pytest.mark.parametrize(
    "returncode,stdout,stderr,expected",
    [
        (
            4,
            "",
            "Error: Connection activation failed: Secrets were required, "
            "but not provided.",
            "Wrong Wi-Fi password.",
        ),
        (4, "Error: Invalid password", "", "Wrong Wi-Fi password."),
        (
            4,
            "",
            "Error: No network with SSID 'Missing' found.",
            "Wi-Fi network not found.",
        ),
        (
            4,
            "",
            "Error: No network with SSID 'my-password-net' found.",
            "Wi-Fi network not found.",
        ),
        (124, "", "Timed out after 70 seconds", "Connecting to Wi-Fi timed out."),
        (3, "", "Error: Timeout expired.", "Connecting to Wi-Fi timed out."),
        (
            4,
            "",
            "Error: Device 'wlan0' not found.",
            "Could not connect to Wi-Fi: Device 'wlan0' not found.",
        ),
        (4, "", "", "Could not connect to Wi-Fi."),
    ],
)
def test_connect_maps_failures_to_friendly_errors(returncode, stdout, stderr, expected):
    service, runner = make_service()
    runner.on(
        ("device", "wifi", "connect"),
        stdout=stdout,
        stderr=stderr,
        returncode=returncode,
    )

    with pytest.raises(DeviceError) as excinfo:
        service.connect("HomeNet", password="secret")

    assert str(excinfo.value) == expected
    assert "secret" not in str(excinfo.value)


@pytest.mark.parametrize("ssid", ["", "   "])
def test_connect_rejects_empty_ssid(ssid):
    service, runner = make_service()

    with pytest.raises(DeviceError, match="required"):
        service.connect(ssid)
    assert not runner.calls


def test_connect_unavailable_raises_device_error():
    service, runner = make_service(available=False)

    with pytest.raises(DeviceError, match="not available"):
        service.connect("HomeNet")
    assert not runner.calls


def test_forget_deletes_connection_by_uuid():
    service, runner = make_service()
    runner.on(("connection", "delete"), stdout="deleted")

    result = service.forget("abc-123")

    assert result is None
    assert runner.calls[0].args == (
        "nmcli",
        "connection",
        "delete",
        "uuid",
        "abc-123",
    )


@pytest.mark.parametrize(
    "stderr,expected",
    [
        (
            "Error: unknown connection 'abc-123'.",
            "Could not forget Wi-Fi network: unknown connection 'abc-123'.",
        ),
        ("", "Could not forget Wi-Fi network."),
    ],
)
def test_forget_failure_includes_detail(stderr, expected):
    service, runner = make_service()
    runner.on(("connection", "delete"), stderr=stderr, returncode=1)

    with pytest.raises(DeviceError) as excinfo:
        service.forget("abc-123")

    assert str(excinfo.value) == expected


@pytest.mark.parametrize("uuid", ["", "   "])
def test_forget_rejects_empty_uuid(uuid):
    service, runner = make_service()

    with pytest.raises(DeviceError, match="required"):
        service.forget(uuid)
    assert not runner.calls


def test_forget_unavailable_raises_device_error():
    service, runner = make_service(available=False)

    with pytest.raises(DeviceError, match="not available"):
        service.forget("abc-123")
    assert not runner.calls
