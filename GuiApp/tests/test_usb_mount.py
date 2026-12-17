"""Tests for udisksctl mount and unmount support in USBManager."""

import subprocess
from io import StringIO

import usb_manager
from usb_manager import USBManager


class TestUdisksMount:
    """Test udisksctl mount behaviour of _try_mount_drive."""

    # pylint: disable=protected-access

    def test_udisks_mount_success(self, monkeypatch):
        """udisksctl output should be parsed into the mount point."""
        monkeypatch.setattr(
            usb_manager.shutil, "which", lambda name: "/usr/bin/udisksctl"
        )
        calls = []

        def fake_run(args, **kwargs):
            calls.append((args, kwargs))
            return subprocess.CompletedProcess(
                args, 0, "Mounted /dev/sda1 at /media/pi/USB.\n", ""
            )

        monkeypatch.setattr(usb_manager.subprocess, "run", fake_run)

        target, err = USBManager._try_mount_drive("/dev/sda1")

        assert target == "/media/pi/USB"
        assert err == ""
        assert calls[0][0] == [
            "/usr/bin/udisksctl",
            "mount",
            "-b",
            "/dev/sda1",
            "--no-user-interaction",
        ]
        assert calls[0][1]["timeout"] == 20

    def test_udisks_mount_falls_back_to_proc_mounts(self, monkeypatch):
        """When udisksctl output is unparsable, /proc/mounts provides the path."""
        monkeypatch.setattr(
            usb_manager.shutil, "which", lambda name: "/usr/bin/udisksctl"
        )
        monkeypatch.setattr(
            usb_manager.subprocess,
            "run",
            lambda args, **kwargs: subprocess.CompletedProcess(args, 0, "", ""),
        )
        monkeypatch.setattr(
            USBManager, "_resolve_mount_point", lambda device: "/media/pi/USB"
        )

        target, err = USBManager._try_mount_drive("/dev/sda1")

        assert target == "/media/pi/USB"
        assert err == ""

    def test_udisks_mount_failure_returns_stderr(self, monkeypatch):
        """A failing udisksctl call should report its error output."""
        monkeypatch.setattr(
            usb_manager.shutil, "which", lambda name: "/usr/bin/udisksctl"
        )
        monkeypatch.setattr(
            usb_manager.subprocess,
            "run",
            lambda args, **kwargs: subprocess.CompletedProcess(
                args, 1, "", "Error mounting /dev/sda1: Device is busy\n"
            ),
        )

        target, err = USBManager._try_mount_drive("/dev/sda1")

        assert target is None
        assert "Device is busy" in err

    def test_udisks_mount_without_mount_point_reports_error(self, monkeypatch):
        """No parsed path and no /proc/mounts entry should report an error."""
        monkeypatch.setattr(
            usb_manager.shutil, "which", lambda name: "/usr/bin/udisksctl"
        )
        monkeypatch.setattr(
            usb_manager.subprocess,
            "run",
            lambda args, **kwargs: subprocess.CompletedProcess(args, 0, "", ""),
        )
        monkeypatch.setattr(USBManager, "_resolve_mount_point", lambda device: None)

        target, err = USBManager._try_mount_drive("/dev/sda1")

        assert target is None
        assert "did not report a mount point" in err

    def test_udisks_mount_timeout(self, monkeypatch):
        """A hanging udisksctl call should return a timeout error."""
        monkeypatch.setattr(
            usb_manager.shutil, "which", lambda name: "/usr/bin/udisksctl"
        )

        def timeout_run(args, **kwargs):
            raise subprocess.TimeoutExpired(args, 20)

        monkeypatch.setattr(usb_manager.subprocess, "run", timeout_run)

        target, err = USBManager._try_mount_drive("/dev/sda1")

        assert target is None
        assert "timed out" in err


class TestUnmountDrive:
    """Test _find_device_for_mount and unmount_drive."""

    # pylint: disable=protected-access

    def test_find_device_for_mount(self, monkeypatch):
        """The block device for a mount point should be returned."""
        original_open = open

        def mock_open(path, *args, **kwargs):
            if str(path).replace("\\", "/") == "/proc/mounts":
                return StringIO(
                    "/dev/sda1 /media/pi/MY\\040USB vfat rw 0 0\n"
                    "/dev/mmcblk0p2 / ext4 rw 0 0\n"
                )
            return original_open(path, *args, **kwargs)

        monkeypatch.setattr("builtins.open", mock_open)

        assert USBManager._find_device_for_mount("/media/pi/MY USB") == "/dev/sda1"
        assert USBManager._find_device_for_mount("/media/pi/OTHER") is None

    def test_unmount_uses_udisksctl(self, monkeypatch):
        """unmount_drive should call udisksctl unmount for the device."""
        monkeypatch.setattr(
            USBManager, "_find_device_for_mount", lambda drive: "/dev/sda1"
        )
        monkeypatch.setattr(
            usb_manager.shutil, "which", lambda name: "/usr/bin/udisksctl"
        )
        calls = []

        def fake_run(args, **kwargs):
            calls.append(args)
            return subprocess.CompletedProcess(args, 0, "", "")

        monkeypatch.setattr(usb_manager.subprocess, "run", fake_run)

        assert USBManager.unmount_drive("/media/pi/USB") is True
        assert calls == [
            [
                "/usr/bin/udisksctl",
                "unmount",
                "-b",
                "/dev/sda1",
                "--no-user-interaction",
            ]
        ]

    def test_unmount_without_device_returns_false(self, monkeypatch):
        """An unknown mount point cannot be unmounted."""
        monkeypatch.setattr(USBManager, "_find_device_for_mount", lambda drive: None)

        assert USBManager.unmount_drive("/media/pi/USB") is False

    def test_unmount_without_udisksctl_returns_false(self, monkeypatch):
        """Without udisksctl the drive is left mounted."""
        monkeypatch.setattr(
            USBManager, "_find_device_for_mount", lambda drive: "/dev/sda1"
        )
        monkeypatch.setattr(usb_manager.shutil, "which", lambda name: None)

        assert USBManager.unmount_drive("/media/pi/USB") is False

    def test_unmount_failure_returns_false(self, monkeypatch):
        """A failing udisksctl unmount should return False."""
        monkeypatch.setattr(
            USBManager, "_find_device_for_mount", lambda drive: "/dev/sda1"
        )
        monkeypatch.setattr(
            usb_manager.shutil, "which", lambda name: "/usr/bin/udisksctl"
        )
        monkeypatch.setattr(
            usb_manager.subprocess,
            "run",
            lambda args, **kwargs: subprocess.CompletedProcess(
                args, 1, "", "Error unmounting: target is busy"
            ),
        )

        assert USBManager.unmount_drive("/media/pi/USB") is False

    def test_unmount_timeout_returns_false(self, monkeypatch):
        """A hanging udisksctl unmount should return False."""
        monkeypatch.setattr(
            USBManager, "_find_device_for_mount", lambda drive: "/dev/sda1"
        )
        monkeypatch.setattr(
            usb_manager.shutil, "which", lambda name: "/usr/bin/udisksctl"
        )

        def timeout_run(args, **kwargs):
            raise subprocess.TimeoutExpired(args, 20)

        monkeypatch.setattr(usb_manager.subprocess, "run", timeout_run)

        assert USBManager.unmount_drive("/media/pi/USB") is False
