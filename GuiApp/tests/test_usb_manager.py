"""
Tests for the USB manager module (usb_manager.py).

All tests are non-Kivy, function-scoped, and use tmp_path for isolation.
"""

import ctypes
import errno
import os
import shutil
from io import StringIO

import pytest
import usb_manager
from usb_manager import (
    NoUSBDeviceError,
    USBCopyError,
    USBDiskFullError,
    USBError,
    USBManager,
    USBPermissionError,
)


class TestUSBExceptions:
    """Verify the exception hierarchy."""

    def test_all_exceptions_inherit_from_usb_error(self):
        """Every USB exception should be catchable as USBError."""
        assert issubclass(NoUSBDeviceError, USBError)
        assert issubclass(USBPermissionError, USBError)
        assert issubclass(USBDiskFullError, USBError)
        assert issubclass(USBCopyError, USBError)


class TestCopyLogs:
    """Test the copy_logs static method directly."""

    @pytest.fixture
    def source_files(self, tmp_path):
        """Create a few test log files to copy."""
        src = tmp_path / "source"
        src.mkdir()
        (src / "snackattack.log").write_text("line1\nline2\n")
        (src / "snackattack.log.1").write_text("old\n")
        return [str(src / "snackattack.log"), str(src / "snackattack.log.1")]

    @pytest.fixture
    def target_dir(self, tmp_path):
        """Return a writable target directory path."""
        tgt = tmp_path / "usb_drive"
        tgt.mkdir()
        return str(tgt)

    def test_copy_logs_copies_files(self, source_files, target_dir):
        """Files should be copied and correct count returned."""
        count = USBManager.copy_logs(source_files, target_dir)
        assert count == 2
        assert os.path.isfile(
            os.path.join(target_dir, "snackattack_logs", "snackattack.log")
        )
        assert os.path.isfile(
            os.path.join(target_dir, "snackattack_logs", "snackattack.log.1")
        )

    def test_copy_logs_raises_permission_error(
        self, source_files, tmp_path, monkeypatch
    ):
        """Unwritable target should raise USBPermissionError."""
        unwritable = tmp_path / "unwritable"
        unwritable.mkdir()

        # Mock _is_writable_mount to simulate a non-writable directory
        monkeypatch.setattr(USBManager, "_is_writable_mount", lambda path: False)

        with pytest.raises(USBPermissionError):
            USBManager.copy_logs(source_files, str(unwritable))

    def test_copy_logs_raises_copy_error(self, source_files, target_dir, monkeypatch):
        """A generic OSError during copy should raise USBCopyError."""

        def failing_copy2(src, dst, *args, **kwargs):
            raise OSError("Connection broke")

        monkeypatch.setattr(shutil, "copy2", failing_copy2)

        with pytest.raises(USBCopyError):
            USBManager.copy_logs(source_files, target_dir)

    def test_copy_logs_raises_disk_full(self, source_files, target_dir, monkeypatch):
        """An OSError with errno.ENOSPC should raise USBDiskFullError."""

        def failing_copy2(src, dst, *args, **kwargs):
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(shutil, "copy2", failing_copy2)

        with pytest.raises(USBDiskFullError):
            USBManager.copy_logs(source_files, target_dir)

    def test_copy_logs_makedirs_permission_error(
        self, source_files, target_dir, monkeypatch
    ):
        """PermissionError creating the target directory should map to USBPermissionError."""

        def failing_makedirs(*args, **kwargs):
            raise PermissionError("denied")

        monkeypatch.setattr(os, "makedirs", failing_makedirs)

        with pytest.raises(USBPermissionError) as exc:
            USBManager.copy_logs(source_files, target_dir)
        assert "Cannot create target directory" in str(exc.value)

    def test_copy_logs_makedirs_os_error(self, source_files, target_dir, monkeypatch):
        """A generic OSError creating the target directory should map to USBCopyError."""

        def failing_makedirs(*args, **kwargs):
            raise OSError("disk gone")

        monkeypatch.setattr(os, "makedirs", failing_makedirs)

        with pytest.raises(USBCopyError) as exc:
            USBManager.copy_logs(source_files, target_dir)
        assert "Failed to create target directory" in str(exc.value)

    def test_copy_logs_copy_permission_error(
        self, source_files, target_dir, monkeypatch
    ):
        """PermissionError during copy should map to USBPermissionError."""

        def failing_copy2(src, dst, *args, **kwargs):
            raise PermissionError("denied")

        monkeypatch.setattr(shutil, "copy2", failing_copy2)

        with pytest.raises(USBPermissionError) as exc:
            USBManager.copy_logs(source_files, target_dir)
        assert "Permission denied when copying snackattack.log" in str(exc.value)


class TestDetectDrives:
    """Test the detect_drives static method."""

    def test_detect_drives_raises_if_none_found(self, monkeypatch):
        """When no drives are detected, NoUSBDeviceError should be raised."""
        # Mock platform to Linux so we scan /media etc.
        monkeypatch.setattr("platform.system", lambda: "Linux")
        monkeypatch.setattr("os.path.isdir", lambda p: False)

        with pytest.raises(NoUSBDeviceError):
            USBManager.detect_drives()


class TestDetectAndCopy:
    """Test the combined detect_and_copy method."""

    def test_detect_and_copy_raises_no_device(self, monkeypatch):
        """When no drive is detected, NoUSBDeviceError should propagate."""
        monkeypatch.setattr("platform.system", lambda: "Linux")
        monkeypatch.setattr("os.path.isdir", lambda p: False)

        with pytest.raises(NoUSBDeviceError):
            USBManager.detect_and_copy([])

    def test_detect_and_copy_happy_path(self, tmp_path, monkeypatch):
        """detect_and_copy should copy to the first drive and return the target dir."""
        source = tmp_path / "snackattack.log"
        source.write_text("log line\n")
        drive = tmp_path / "usb_drive"
        drive.mkdir()
        monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])

        result = USBManager.detect_and_copy([str(source)])

        expected_dir = os.path.join(str(drive), "snackattack_logs")
        assert result == expected_dir
        assert os.path.isfile(os.path.join(expected_dir, "snackattack.log"))


class TestIsWritableMount:
    """Test the _is_writable_mount static method."""

    # pylint: disable=protected-access

    def test_writable_directory(self, tmp_path):
        """A writable directory should return True."""
        assert USBManager._is_writable_mount(str(tmp_path))

    def test_unwritable_directory(self, tmp_path, monkeypatch):
        """An unwritable directory should return False."""

        # Mock open to fail with PermissionError
        def failing_open(*args, **kwargs):
            raise PermissionError("Permission denied")

        monkeypatch.setattr("builtins.open", failing_open)
        assert not USBManager._is_writable_mount(str(tmp_path))


class TestResolveMountPoint:
    """Test the _resolve_mount_point static method."""

    # pylint: disable=protected-access

    def test_device_found(self, monkeypatch):
        """A device listed in /proc/mounts should return its mount point."""
        original_open = open

        def mock_open(path, *a, **kw):
            normalized = path.replace("\\", "/")
            if normalized == "/proc/mounts":
                return StringIO(
                    "/dev/sda1 /media/pi/USB vfat rw,relatime 0 0\n"
                    "/dev/mmcblk0p2 / ext4 rw,relatime 0 0\n"
                )
            return original_open(path, *a, **kw)

        monkeypatch.setattr("builtins.open", mock_open)
        result = USBManager._resolve_mount_point("/dev/sda1")
        assert result == "/media/pi/USB"

    def test_device_not_found(self, monkeypatch):
        """A device not in /proc/mounts should return None."""
        original_open = open

        def mock_open(path, *a, **kw):
            normalized = path.replace("\\", "/")
            if normalized == "/proc/mounts":
                return StringIO("/dev/mmcblk0p2 / ext4 rw,relatime 0 0\n")
            return original_open(path, *a, **kw)

        monkeypatch.setattr("builtins.open", mock_open)
        result = USBManager._resolve_mount_point("/dev/sdb1")
        assert result is None

    def test_unreadable_proc_mounts_returns_none(self, monkeypatch):
        """An OSError reading /proc/mounts should return None."""

        def failing_open(*args, **kwargs):
            raise OSError("no proc")

        monkeypatch.setattr("builtins.open", failing_open)
        assert USBManager._resolve_mount_point("/dev/sda1") is None


class TestGetRemovableBlockDevices:
    """Test the _get_removable_block_devices static method."""

    # pylint: disable=protected-access

    def test_removable_mounted(self, monkeypatch):
        """Removable device that is mounted should appear with mount point."""
        original_open = open

        def mock_open(path, *a, **kw):
            normalized = path.replace("\\", "/")
            if normalized.endswith("removable"):
                return StringIO("1\n")
            if normalized == "/proc/mounts":
                return StringIO("/dev/sda1 /media/pi/USB vfat rw 0 0\n")
            return original_open(path, *a, **kw)

        monkeypatch.setattr("builtins.open", mock_open)
        monkeypatch.setattr(
            "os.listdir", lambda p: (["sda"] if p.endswith("block") else ["sda1"])
        )
        monkeypatch.setattr("os.path.isdir", lambda p: True)
        monkeypatch.setattr("os.path.isfile", lambda p: p.endswith("removable"))

        devices = USBManager._get_removable_block_devices()
        assert ("/dev/sda1", "/media/pi/USB") in devices

    def test_removable_not_mounted(self, monkeypatch):
        """Removable device that is not mounted should have None mount."""
        original_open = open

        def mock_open(path, *a, **kw):
            normalized = path.replace("\\", "/")
            if normalized.endswith("removable"):
                return StringIO("1\n")
            if normalized == "/proc/mounts":
                return StringIO("/dev/mmcblk0p2 / ext4 rw 0 0\n")
            return original_open(path, *a, **kw)

        monkeypatch.setattr("builtins.open", mock_open)
        monkeypatch.setattr(
            "os.listdir", lambda p: (["sda"] if p.endswith("block") else ["sda1"])
        )
        monkeypatch.setattr("os.path.isdir", lambda p: True)
        monkeypatch.setattr("os.path.isfile", lambda p: p.endswith("removable"))

        devices = USBManager._get_removable_block_devices()
        assert ("/dev/sda1", None) in devices

    def test_internal_drive_ignored(self, monkeypatch):
        """Internal drives (removable=0) should not appear in results."""
        original_open = open

        def mock_open(path, *a, **kw):
            normalized = path.replace("\\", "/")
            if normalized.endswith("removable"):
                return StringIO("0\n")  # Not removable
            return original_open(path, *a, **kw)

        monkeypatch.setattr("builtins.open", mock_open)
        monkeypatch.setattr(
            "os.listdir", lambda p: (["mmcblk0"] if p.endswith("block") else [])
        )
        monkeypatch.setattr("os.path.isdir", lambda p: True)
        monkeypatch.setattr("os.path.isfile", lambda p: p.endswith("removable"))

        devices = USBManager._get_removable_block_devices()
        assert len(devices) == 0

    def test_unreadable_proc_mounts_still_scans_devices(self, monkeypatch):
        """If /proc/mounts cannot be read, devices are still listed as unmounted."""
        original_open = open

        def mock_open(path, *a, **kw):
            normalized = path.replace("\\", "/")
            if normalized == "/proc/mounts":
                raise OSError("no proc")
            if normalized.endswith("removable"):
                return StringIO("1\n")
            return original_open(path, *a, **kw)

        monkeypatch.setattr("builtins.open", mock_open)
        monkeypatch.setattr(
            "os.listdir", lambda p: (["sda"] if p.endswith("block") else ["sda1"])
        )
        monkeypatch.setattr("os.path.isdir", lambda p: True)
        monkeypatch.setattr("os.path.isfile", lambda p: p.endswith("removable"))

        devices = USBManager._get_removable_block_devices()
        assert devices == [("/dev/sda1", None)]

    def test_malformed_proc_mounts_line_skipped(self, monkeypatch):
        """A /proc/mounts line with fewer than two fields should be ignored."""
        original_open = open

        def mock_open(path, *a, **kw):
            normalized = path.replace("\\", "/")
            if normalized.endswith("removable"):
                return StringIO("1\n")
            if normalized == "/proc/mounts":
                return StringIO(
                    "/proc/self/short\n/dev/sda1 /media/pi/USB vfat rw 0 0\n"
                )
            return original_open(path, *a, **kw)

        monkeypatch.setattr("builtins.open", mock_open)
        monkeypatch.setattr(
            "os.listdir", lambda p: (["sda"] if p.endswith("block") else ["sda1"])
        )
        monkeypatch.setattr("os.path.isdir", lambda p: True)
        monkeypatch.setattr("os.path.isfile", lambda p: p.endswith("removable"))

        devices = USBManager._get_removable_block_devices()
        assert devices == [("/dev/sda1", "/media/pi/USB")]

    def test_block_entries_without_removable_file_skipped(self, monkeypatch):
        """Block entries that have no removable file should be skipped."""
        original_open = open

        def mock_open(path, *a, **kw):
            normalized = path.replace("\\", "/")
            if normalized.endswith("removable"):
                return StringIO("1\n")
            if normalized == "/proc/mounts":
                return StringIO("/dev/sda1 /media/pi/USB vfat rw 0 0\n")
            return original_open(path, *a, **kw)

        monkeypatch.setattr("builtins.open", mock_open)
        monkeypatch.setattr(
            "os.listdir",
            lambda p: (["loop0", "sda"] if p.endswith("block") else ["sda1"]),
        )
        monkeypatch.setattr("os.path.isdir", lambda p: True)
        monkeypatch.setattr(
            "os.path.isfile", lambda p: p.replace("\\", "/").endswith("sda/removable")
        )

        devices = USBManager._get_removable_block_devices()
        assert devices == [("/dev/sda1", "/media/pi/USB")]

    def test_unreadable_removable_file_skipped(self, monkeypatch):
        """An OSError reading a device's removable file should skip that device."""
        original_open = open

        def mock_open(path, *a, **kw):
            normalized = path.replace("\\", "/")
            if normalized.endswith("removable"):
                if "/sda/" in normalized:
                    raise OSError("denied")
                return StringIO("1\n")
            if normalized == "/proc/mounts":
                return StringIO("/dev/sdb1 /media/pi/USB vfat rw 0 0\n")
            return original_open(path, *a, **kw)

        monkeypatch.setattr("builtins.open", mock_open)
        monkeypatch.setattr(
            "os.listdir",
            lambda p: (
                ["sda", "sdb"]
                if p.endswith("block")
                else (["sdb1"] if p.endswith("sdb") else ["sda1"])
            ),
        )
        monkeypatch.setattr("os.path.isdir", lambda p: True)
        monkeypatch.setattr("os.path.isfile", lambda p: p.endswith("removable"))

        devices = USBManager._get_removable_block_devices()
        assert devices == [("/dev/sdb1", "/media/pi/USB")]

    def test_missing_device_dir_falls_back_to_whole_device(self, monkeypatch):
        """If a device directory does not exist, the whole device is listed instead."""
        original_open = open

        def mock_open(path, *a, **kw):
            normalized = path.replace("\\", "/")
            if normalized.endswith("removable"):
                return StringIO("1\n")
            if normalized == "/proc/mounts":
                return StringIO("/dev/sdc /media/pi/WHOLE vfat rw 0 0\n")
            return original_open(path, *a, **kw)

        monkeypatch.setattr("builtins.open", mock_open)
        monkeypatch.setattr(
            "os.listdir", lambda p: ["sdc"] if p.endswith("block") else []
        )
        monkeypatch.setattr(
            "os.path.isdir", lambda p: p.replace("\\", "/") == "/sys/block"
        )
        monkeypatch.setattr("os.path.isfile", lambda p: p.endswith("removable"))

        devices = USBManager._get_removable_block_devices()
        assert devices == [("/dev/sdc", "/media/pi/WHOLE")]

    def test_partition_listing_oserror_falls_back_to_whole_device(self, monkeypatch):
        """An OSError listing partitions should fall back to the whole device."""
        original_open = open

        def mock_open(path, *a, **kw):
            normalized = path.replace("\\", "/")
            if normalized.endswith("removable"):
                return StringIO("1\n")
            if normalized == "/proc/mounts":
                return StringIO("")
            return original_open(path, *a, **kw)

        def fake_listdir(path):
            normalized = path.replace("\\", "/")
            if normalized == "/sys/block":
                return ["sda"]
            raise OSError("denied")

        monkeypatch.setattr("builtins.open", mock_open)
        monkeypatch.setattr("os.listdir", fake_listdir)
        monkeypatch.setattr("os.path.isdir", lambda p: True)
        monkeypatch.setattr("os.path.isfile", lambda p: p.endswith("removable"))

        devices = USBManager._get_removable_block_devices()
        assert devices == [("/dev/sda", None)]

    def test_sys_block_listdir_oserror(self, monkeypatch):
        """An OSError listing /sys/block should return an empty list."""
        original_open = open

        def mock_open(path, *a, **kw):
            normalized = path.replace("\\", "/")
            if normalized == "/proc/mounts":
                return StringIO("")
            return original_open(path, *a, **kw)

        def failing_listdir(path):
            raise OSError("denied")

        monkeypatch.setattr("builtins.open", mock_open)
        monkeypatch.setattr("os.listdir", failing_listdir)
        monkeypatch.setattr("os.path.isdir", lambda p: True)

        assert USBManager._get_removable_block_devices() == []


class TestScanMountDirectoriesFallback:
    """Test the _scan_mount_directories_fallback static method."""

    # pylint: disable=protected-access

    def test_finds_writable_mount(self, monkeypatch):
        """A writable mount at 2-level depth should be found."""

        def fake_listdir(path):
            normalized = path.replace("\\", "/")
            if normalized == "/media":
                return ["pi"]
            if normalized == "/media/pi":
                return ["KINGSTON"]
            return []

        monkeypatch.setattr("os.listdir", fake_listdir)
        monkeypatch.setattr("os.path.isdir", lambda p: True)
        monkeypatch.setattr(
            "os.path.ismount",
            lambda p: (
                p.replace("\\", "/").endswith("KINGSTON")
                or p.replace("\\", "/").endswith("/media/pi/KINGSTON")
            ),
        )
        monkeypatch.setattr(
            USBManager,
            "_is_writable_mount",
            lambda p: p.replace("\\", "/").endswith("KINGSTON"),
        )

        result = USBManager._scan_mount_directories_fallback()
        assert any(p.replace("\\", "/").endswith("KINGSTON") for p in result)

    def test_returns_empty_when_no_mounts(self, monkeypatch):
        """When no writable mounts exist, an empty list should be returned."""
        monkeypatch.setattr("os.path.isdir", lambda p: False)
        result = USBManager._scan_mount_directories_fallback()
        assert result == []

    def test_depth_one_mount_and_non_mount_branches(self, monkeypatch):
        """Depth-1 mounts are found directly; non-dirs and unwritable mounts skipped."""

        def fake_listdir(path):
            normalized = path.replace("\\", "/")
            if normalized == "/media":
                return ["note.txt", "mmc", "pi"]
            if normalized == "/media/mmc":
                return []
            if normalized == "/media/pi":
                return ["plain", "notmount", "unwritable", "writable"]
            if normalized == "/mnt":
                return ["usb"]
            return []

        def fake_ismount(path):
            normalized = path.replace("\\", "/")
            return normalized in {
                "/media/mmc",
                "/media/pi/notmount_unused",
                "/media/pi/unwritable",
                "/media/pi/writable",
                "/mnt/usb",
            }

        monkeypatch.setattr("os.listdir", fake_listdir)
        monkeypatch.setattr(
            "os.path.isdir",
            lambda p: p.replace("\\", "/")
            not in {"/media/note.txt", "/media/pi/plain"},
        )
        monkeypatch.setattr("os.path.ismount", fake_ismount)
        monkeypatch.setattr(
            USBManager,
            "_is_writable_mount",
            lambda p: p.replace("\\", "/") in {"/media/pi/writable", "/mnt/usb"},
        )

        result = USBManager._scan_mount_directories_fallback()
        assert {p.replace("\\", "/") for p in result} == {
            "/media/pi/writable",
            "/mnt/usb",
        }

    def test_permission_errors_are_skipped(self, monkeypatch):
        """PermissionError listing a base or level-1 directory should be skipped."""

        def fake_listdir(path):
            normalized = path.replace("\\", "/")
            if normalized == "/media":
                return ["pi"]
            if normalized == "/media/pi":
                raise PermissionError("denied")
            if normalized == "/run/media":
                raise PermissionError("denied")
            return []

        monkeypatch.setattr("os.listdir", fake_listdir)
        monkeypatch.setattr("os.path.isdir", lambda p: True)
        monkeypatch.setattr("os.path.ismount", lambda p: False)

        assert USBManager._scan_mount_directories_fallback() == []


class TestTryMountDrive:
    """Test the _try_mount_drive static method."""

    # pylint: disable=protected-access

    def test_mount_success(self, monkeypatch):
        """Exit code 0 should return the mount target and empty error."""
        calls = []
        monkeypatch.setattr(usb_manager.shutil, "which", lambda name: None)
        monkeypatch.setattr(os, "system", lambda cmd: calls.append(cmd) or 0)

        target, err = USBManager._try_mount_drive("/dev/sda1")

        assert target == "/mnt/snackattack_usb"
        assert err == ""
        assert len(calls) == 1
        assert "/dev/sda1" in calls[0]

    def test_mount_failure(self, monkeypatch):
        """Non-zero exit code should return None and the exit code message."""
        monkeypatch.setattr(usb_manager.shutil, "which", lambda name: None)
        monkeypatch.setattr(os, "system", lambda cmd: 32)

        target, err = USBManager._try_mount_drive("/dev/sda1")

        assert target is None
        assert err == "mount failed (exit code 32)"


class TestDetectLinuxDrives:
    """Test the _detect_linux_drives static method."""

    # pylint: disable=protected-access

    def test_uses_already_mounted(self, monkeypatch):
        """An already-mounted writable drive should be used directly."""
        monkeypatch.setattr(
            USBManager,
            "_get_removable_block_devices",
            lambda: [("/dev/sda1", "/media/pi/USB")],
        )
        monkeypatch.setattr(USBManager, "_is_writable_mount", lambda p: True)
        monkeypatch.setattr(USBManager, "_scan_mount_directories_fallback", lambda: [])

        result = USBManager._detect_linux_drives()
        assert "/media/pi/USB" in result

    def test_mounts_unmounted_device(self, monkeypatch):
        """An unmounted device should be auto-mounted via _try_mount_drive."""
        monkeypatch.setattr(
            USBManager,
            "_get_removable_block_devices",
            lambda: [("/dev/sda1", None)],
        )
        monkeypatch.setattr(
            USBManager,
            "_try_mount_drive",
            lambda d: ("/mnt/snackattack_usb", ""),
        )
        monkeypatch.setattr(USBManager, "_is_writable_mount", lambda p: True)
        monkeypatch.setattr(USBManager, "_scan_mount_directories_fallback", lambda: [])

        result = USBManager._detect_linux_drives()
        assert "/mnt/snackattack_usb" in result

    def test_raises_no_device_when_none_found(self, monkeypatch):
        """When no removable devices exist, NoUSBDeviceError should be raised."""
        monkeypatch.setattr(USBManager, "_get_removable_block_devices", lambda: [])
        monkeypatch.setattr(USBManager, "_scan_mount_directories_fallback", lambda: [])

        with pytest.raises(NoUSBDeviceError) as exc:
            USBManager._detect_linux_drives()
        assert "Devices detected" in str(exc.value)

    def test_mounted_but_unwritable_drive_is_skipped(self, monkeypatch):
        """Mounted drives that cannot be written to should be skipped."""
        monkeypatch.setattr(
            USBManager,
            "_get_removable_block_devices",
            lambda: [("/dev/sda1", "/media/pi/USB")],
        )
        monkeypatch.setattr(USBManager, "_is_writable_mount", lambda p: False)
        monkeypatch.setattr(USBManager, "_scan_mount_directories_fallback", lambda: [])

        with pytest.raises(NoUSBDeviceError) as exc:
            USBManager._detect_linux_drives()
        message = str(exc.value)
        assert "Insert a USB drive and try again." in message

    def test_mount_failure_message_has_error_and_retry_hint(self, monkeypatch):
        """Mount failure should report the error and suggest reinserting the drive."""
        monkeypatch.setattr(
            USBManager, "_get_removable_block_devices", lambda: [("/dev/sda1", None)]
        )
        monkeypatch.setattr(
            USBManager,
            "_try_mount_drive",
            lambda d: (None, "mount failed (exit code 32)"),
        )
        monkeypatch.setattr(USBManager, "_scan_mount_directories_fallback", lambda: [])

        with pytest.raises(NoUSBDeviceError) as exc:
            USBManager._detect_linux_drives()
        message = str(exc.value)
        assert "Devices detected: ['/dev/sda1']." in message
        assert "Mount failed: mount failed (exit code 32)." in message
        assert "Remove the USB drive and insert it again." in message

    def test_mount_failure_without_message_uses_unknown_error(self, monkeypatch):
        """An empty mount error string should be reported as unknown error."""
        monkeypatch.setattr(
            USBManager, "_get_removable_block_devices", lambda: [("/dev/sda1", None)]
        )
        monkeypatch.setattr(USBManager, "_try_mount_drive", lambda d: (None, ""))
        monkeypatch.setattr(USBManager, "_scan_mount_directories_fallback", lambda: [])

        with pytest.raises(NoUSBDeviceError) as exc:
            USBManager._detect_linux_drives()
        assert "Mount failed: unknown error." in str(exc.value)

    def test_mount_target_unwritable_reports_error(self, monkeypatch):
        """A mount target that is not writable should be rejected."""
        monkeypatch.setattr(
            USBManager, "_get_removable_block_devices", lambda: [("/dev/sda1", None)]
        )
        monkeypatch.setattr(
            USBManager,
            "_try_mount_drive",
            lambda d: ("/mnt/snackattack_usb", ""),
        )
        monkeypatch.setattr(USBManager, "_is_writable_mount", lambda p: False)
        monkeypatch.setattr(USBManager, "_scan_mount_directories_fallback", lambda: [])

        with pytest.raises(NoUSBDeviceError) as exc:
            USBManager._detect_linux_drives()
        assert "Mount failed: unknown error." in str(exc.value)

    def test_fallback_scan_dedupes_duplicate_mounts(self, monkeypatch):
        """Duplicate fallback mounts should be collapsed to a single candidate."""
        monkeypatch.setattr(USBManager, "_get_removable_block_devices", lambda: [])
        monkeypatch.setattr(
            USBManager,
            "_scan_mount_directories_fallback",
            lambda: ["/media/pi/USB", "/media/pi/USB"],
        )

        assert USBManager._detect_linux_drives() == ["/media/pi/USB"]


class TestDetectDrivesLinux:
    """Test detect_drives on Linux (integration-style with mocks)."""

    # pylint: disable=protected-access

    def test_detect_drives_linux_success(self, monkeypatch):
        """When Linux detection finds drives, detect_drives should return them."""
        monkeypatch.setattr("platform.system", lambda: "Linux")
        monkeypatch.setattr(
            USBManager,
            "_detect_linux_drives",
            lambda: ["/media/pi/USB"],
        )

        result = USBManager.detect_drives()
        assert "/media/pi/USB" in result

    def test_detect_drives_linux_raises(self, monkeypatch):
        """When Linux detection fails, NoUSBDeviceError should be raised."""
        monkeypatch.setattr("platform.system", lambda: "Linux")
        monkeypatch.setattr(
            USBManager,
            "_detect_linux_drives",
            lambda: (_ for _ in ()).throw(
                NoUSBDeviceError(
                    "Devices detected: none. Insert a USB drive and try again."
                )
            ),
        )

        with pytest.raises(NoUSBDeviceError) as exc:
            USBManager.detect_drives()
        assert "Devices detected" in str(exc.value)


class TestDetectWindowsDrives:
    """Test the _detect_windows_drives static method with mocked ctypes."""

    # pylint: disable=protected-access

    def test_returns_only_removable_drives(self, monkeypatch):
        """Only drives whose GetDriveTypeW returns 2 (DRIVE_REMOVABLE) are returned."""

        class FakeKernel32:
            """Stand-in for ctypes.windll.kernel32."""

            @staticmethod
            def GetLogicalDrives():
                # B: (index 1, outside range), D: (fixed), E: (removable)
                return (1 << 1) | (1 << 3) | (1 << 4)

            @staticmethod
            def GetDriveTypeW(root):
                return 2 if root == "E:\\" else 3

        class FakeWindll:
            """Stand-in for ctypes.windll."""

            kernel32 = FakeKernel32

        monkeypatch.setattr(ctypes, "windll", FakeWindll, raising=False)

        assert USBManager._detect_windows_drives() == ["E:\\"]

    def test_returns_empty_when_no_removable_drives(self, monkeypatch):
        """A bitmask with only fixed drives should produce an empty list."""

        class FakeKernel32:
            """Stand-in for ctypes.windll.kernel32."""

            @staticmethod
            def GetLogicalDrives():
                return 1 << 2

            @staticmethod
            def GetDriveTypeW(root):
                return 3

        class FakeWindll:
            """Stand-in for ctypes.windll."""

            kernel32 = FakeKernel32

        monkeypatch.setattr(ctypes, "windll", FakeWindll, raising=False)

        assert USBManager._detect_windows_drives() == []


class TestDetectDrivesWindows:
    """Test detect_drives on Windows."""

    # pylint: disable=protected-access

    def test_detect_drives_windows_success(self, monkeypatch):
        """On Windows, detect_drives should return drives from _detect_windows_drives."""
        monkeypatch.setattr("platform.system", lambda: "Windows")
        monkeypatch.setattr(USBManager, "_detect_windows_drives", lambda: ["E:\\"])

        assert USBManager.detect_drives() == ["E:\\"]

    def test_detect_drives_windows_raises_when_empty(self, monkeypatch):
        """On Windows with no removable drives, NoUSBDeviceError should be raised."""
        monkeypatch.setattr("platform.system", lambda: "Windows")
        monkeypatch.setattr(USBManager, "_detect_windows_drives", lambda: [])

        with pytest.raises(NoUSBDeviceError) as exc:
            USBManager.detect_drives()
        assert "No removable USB drive detected" in str(exc.value)
