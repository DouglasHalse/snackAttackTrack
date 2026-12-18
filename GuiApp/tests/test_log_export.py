"""Tests for exporting application log files to a USB stick from the log screen."""

# pylint: disable=duplicate-code,redefined-outer-name,protected-access,too-many-locals
import threading

import pytest

import logger as app_logger
from tests.helpers import find_popup, wait_for, wait_frames, wait_for_screen
from usb_manager import NoUSBDeviceError, USBCopyError, USBManager
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.progressPopup import ProgressPopup
from widgets.popups.removeConfirmationPopup import RemoveConfirmationPopup
from widgets.settingsManager import SettingName
from widgets.uiElements.buttons import OrangeButton


async def login(app, card_id="555555555"):
    """Keep the session alive long enough and log in through the RFID reader."""
    app.screenManager.settingsManager.set_setting_value(
        SettingName.AUTO_LOGOUT_ON_IDLE_TIME, 600.0
    )
    app.screenManager.settingsManager.set_setting_value(
        SettingName.GO_TO_SPLASH_SCREEN_ON_IDLE_TIME, 600.0
    )
    assert app.screenManager.current == "splashScreen"
    app.screenManager.RFIDReader.triggerFakeRead(card_id=card_id)
    await wait_for_screen(app.screenManager, "mainUserPage")


async def open_admin_screen(app):
    await login(app)
    app.screenManager.current_screen.ids.header.settings_button.dispatch("on_release")
    await wait_for_screen(app.screenManager, "adminScreen")
    return app.screenManager.current_screen


async def open_log_screen(app):
    await open_admin_screen(app)
    app.screenManager.current_screen.ids.logOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "logScreen")
    return app.screenManager.current_screen


async def wait_popup(popup_class, message):
    await wait_for(lambda: find_popup(popup_class) is not None, message=message)
    return find_popup(popup_class)


async def dismiss_popup(popup):
    popup.dismiss(animation=False)
    await wait_for(
        lambda: find_popup(type(popup)) is None, message="popup did not close"
    )


def make_drive(tmp_path):
    drive = tmp_path / "usb"
    drive.mkdir()
    return drive


@pytest.fixture
def fake_log_dir(tmp_path, monkeypatch):
    """Point the logger module at an empty temporary log directory."""
    log_path = tmp_path / "logs"
    log_path.mkdir()
    monkeypatch.setattr(app_logger, "LOG_DIR", str(log_path))
    monkeypatch.setattr(app_logger, "LOG_FILE", str(log_path / "snackattack.log"))
    return log_path


def fake_usb(tmp_path, monkeypatch):
    """Monkeypatch USB detection to a writable temp drive; return (drive, unmounts)."""
    drive = make_drive(tmp_path)
    unmounts = []
    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])
    monkeypatch.setattr(
        USBManager,
        "unmount_drive",
        lambda target: unmounts.append(target) or True,
    )
    return drive, unmounts


@pytest.mark.asyncio
async def test_log_screen_has_export_button(app, fake_log_dir):
    screen = await open_log_screen(app)

    button = screen.ids.exportLogsButton
    assert button.text == "Export logs"
    assert isinstance(button, OrangeButton)
    assert button.disabled is False
    assert screen.ids.clearLogsButton.disabled is False


@pytest.mark.asyncio
async def test_export_logs_writes_all_logs_to_usb_and_unmounts(
    app, fake_log_dir, tmp_path, monkeypatch
):
    (fake_log_dir / "snackattack.log").write_text("main log line\n", encoding="utf-8")
    (fake_log_dir / "snackattack.log.1").write_text(
        "rotated log line\n", encoding="utf-8"
    )
    (fake_log_dir / "other.txt").write_text("unrelated\n", encoding="utf-8")
    drive, unmounts = fake_usb(tmp_path, monkeypatch)
    screen = await open_log_screen(app)

    screen.ids.exportLogsButton.dispatch("on_release")

    popup = await wait_popup(ErrorMessagePopup, "export popup did not open")
    message = popup.ids.errorMessagePopupLabel.text
    exported = drive / "snackattack_logs"
    assert (exported / "snackattack.log").read_text(
        encoding="utf-8"
    ) == "main log line\n"
    assert (exported / "snackattack.log.1").read_text(
        encoding="utf-8"
    ) == "rotated log line\n"
    assert not (exported / "other.txt").exists()
    assert "Logs saved to the USB stick:" in message
    assert "snackattack_logs" in message
    assert "2 log files" in message
    assert "The USB stick was unmounted. You can remove it now." in message
    assert str(drive) not in message
    assert unmounts == [str(drive), str(drive)]
    assert screen._exportLogsBusy is False
    assert screen.ids.exportLogsButton.disabled is False
    assert screen.ids.clearLogsButton.disabled is False
    assert find_popup(ProgressPopup) is None
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_export_logs_without_usb_shows_error(app, fake_log_dir, monkeypatch):
    (fake_log_dir / "snackattack.log").write_text("main log line\n", encoding="utf-8")

    def no_drive():
        raise NoUSBDeviceError("No removable USB drive detected.")

    monkeypatch.setattr(USBManager, "detect_drives", no_drive)
    screen = await open_log_screen(app)

    screen.ids.exportLogsButton.dispatch("on_release")

    popup = await wait_popup(ErrorMessagePopup, "error popup did not open")
    assert popup.ids.errorMessagePopupLabel.text == "No removable USB drive detected."
    assert screen._exportLogsBusy is False
    assert screen.ids.exportLogsButton.disabled is False
    assert screen.ids.clearLogsButton.disabled is False
    assert find_popup(ProgressPopup) is None
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_export_logs_without_log_files_shows_error(
    app, fake_log_dir, tmp_path, monkeypatch
):
    drive = make_drive(tmp_path)
    calls = []

    def detect_drives():
        calls.append(True)
        return [str(drive)]

    monkeypatch.setattr(USBManager, "detect_drives", detect_drives)
    screen = await open_log_screen(app)

    screen.ids.exportLogsButton.dispatch("on_release")

    popup = await wait_popup(ErrorMessagePopup, "error popup did not open")
    assert popup.ids.errorMessagePopupLabel.text == "No log files found to copy."
    assert not calls
    assert screen._exportLogsBusy is False
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_export_logs_error_releases_stick_when_copy_fails(
    app, fake_log_dir, tmp_path, monkeypatch
):
    (fake_log_dir / "snackattack.log").write_text("main log line\n", encoding="utf-8")
    drive, unmounts = fake_usb(tmp_path, monkeypatch)

    def failing_copy(_file_paths, _drive):
        raise USBCopyError("write exploded")

    monkeypatch.setattr(USBManager, "copy_logs", failing_copy)
    screen = await open_log_screen(app)

    screen.ids.exportLogsButton.dispatch("on_release")

    popup = await wait_popup(ErrorMessagePopup, "error popup did not open")
    assert "write exploded" in popup.ids.errorMessagePopupLabel.text
    assert unmounts == [str(drive)]
    assert screen._exportLogsBusy is False
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_export_logs_error_when_unmount_fails(
    app, fake_log_dir, tmp_path, monkeypatch
):
    (fake_log_dir / "snackattack.log").write_text("main log line\n", encoding="utf-8")
    drive = make_drive(tmp_path)
    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])
    monkeypatch.setattr(USBManager, "unmount_drive", lambda _target: False)
    screen = await open_log_screen(app)

    screen.ids.exportLogsButton.dispatch("on_release")

    popup = await wait_popup(ErrorMessagePopup, "error popup did not open")
    assert "Could not finish writing to the USB stick." in (
        popup.ids.errorMessagePopupLabel.text
    )
    assert screen._exportLogsBusy is False
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_export_logs_error_when_logs_missing_after_remount(
    app, fake_log_dir, tmp_path, monkeypatch
):
    (fake_log_dir / "snackattack.log").write_text("main log line\n", encoding="utf-8")
    drive = make_drive(tmp_path)
    unmounts = []

    def lose_logs(target):
        import shutil  # pylint: disable=import-outside-toplevel

        shutil.rmtree(drive / "snackattack_logs", ignore_errors=True)
        unmounts.append(target)
        return True

    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])
    monkeypatch.setattr(USBManager, "unmount_drive", lose_logs)
    screen = await open_log_screen(app)

    screen.ids.exportLogsButton.dispatch("on_release")

    popup = await wait_popup(ErrorMessagePopup, "error popup did not open")
    assert "The logs were not found on the USB stick after saving." in (
        popup.ids.errorMessagePopupLabel.text
    )
    assert len(unmounts) == 2
    assert screen._exportLogsBusy is False
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_export_logs_error_when_stick_not_detected_after_saving(
    app, fake_log_dir, tmp_path, monkeypatch
):
    (fake_log_dir / "snackattack.log").write_text("main log line\n", encoding="utf-8")
    drive = make_drive(tmp_path)
    unmounts = []

    def detect_drives():
        if unmounts:
            raise NoUSBDeviceError("No removable USB drive detected.")
        return [str(drive)]

    monkeypatch.setattr(USBManager, "detect_drives", detect_drives)
    monkeypatch.setattr(
        USBManager, "unmount_drive", lambda target: unmounts.append(target) or True
    )
    screen = await open_log_screen(app)

    screen.ids.exportLogsButton.dispatch("on_release")

    popup = await wait_popup(ErrorMessagePopup, "error popup did not open")
    assert (
        popup.ids.errorMessagePopupLabel.text
        == "The USB stick was not detected after saving the logs."
    )
    assert unmounts == [str(drive)]
    assert screen._exportLogsBusy is False
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_export_logs_error_when_log_size_differs(
    app, fake_log_dir, tmp_path, monkeypatch
):
    (fake_log_dir / "snackattack.log").write_text("main log line\n", encoding="utf-8")
    drive = make_drive(tmp_path)
    unmounts = []

    def truncate_log(target):
        (drive / "snackattack_logs" / "snackattack.log").write_bytes(b"")
        unmounts.append(target)
        return True

    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])
    monkeypatch.setattr(USBManager, "unmount_drive", truncate_log)
    screen = await open_log_screen(app)

    screen.ids.exportLogsButton.dispatch("on_release")

    popup = await wait_popup(ErrorMessagePopup, "error popup did not open")
    assert "The logs could not be verified on the USB stick." in (
        popup.ids.errorMessagePopupLabel.text
    )
    assert unmounts == [str(drive), str(drive)]
    assert screen._exportLogsBusy is False
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_export_logs_succeeds_when_logs_grow_during_export(
    app, fake_log_dir, tmp_path, monkeypatch
):
    log_file = fake_log_dir / "snackattack.log"
    log_file.write_text("first line\n", encoding="utf-8")
    drive = make_drive(tmp_path)
    orig_copy_logs = USBManager.copy_logs

    def detect_drives():
        # Mounting the stick logs to snackattack.log, growing it before the copy
        with open(log_file, "a", encoding="utf-8") as log:
            log.write("Mounted /dev/sda1 at usb\n")
        return [str(drive)]

    def copy_logs(file_paths, target_drive):
        # The app can keep logging after the sizes were read, before the copy
        with open(log_file, "a", encoding="utf-8") as log:
            log.write("line logged during copy\n")
        return orig_copy_logs(file_paths, target_drive)

    monkeypatch.setattr(USBManager, "detect_drives", detect_drives)
    monkeypatch.setattr(USBManager, "unmount_drive", lambda _target: True)
    monkeypatch.setattr(USBManager, "copy_logs", copy_logs)
    screen = await open_log_screen(app)

    screen.ids.exportLogsButton.dispatch("on_release")

    popup = await wait_popup(ErrorMessagePopup, "export popup did not open")
    assert "Logs saved to the USB stick:" in popup.ids.errorMessagePopupLabel.text
    assert (drive / "snackattack_logs" / "snackattack.log").read_text(
        encoding="utf-8"
    ) == "first line\nMounted /dev/sda1 at usb\nline logged during copy\n"
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_export_logs_shows_progress_while_copying(
    app, fake_log_dir, tmp_path, monkeypatch
):
    (fake_log_dir / "snackattack.log").write_text("main log line\n", encoding="utf-8")
    drive = make_drive(tmp_path)
    gate = threading.Event()

    def slow_copy(_file_paths, _drive):
        gate.wait(timeout=5)
        raise USBCopyError("cancelled for test")

    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])
    monkeypatch.setattr(USBManager, "unmount_drive", lambda _target: True)
    monkeypatch.setattr(USBManager, "copy_logs", slow_copy)
    screen = await open_log_screen(app)

    screen.ids.exportLogsButton.dispatch("on_release")

    progress = await wait_popup(ProgressPopup, "progress popup did not open")
    assert "Exporting logs to the USB stick" in progress.ids.progressLabel.text
    assert screen._exportLogsBusy is True
    assert screen.ids.exportLogsButton.disabled is True
    assert screen.ids.clearLogsButton.disabled is True
    gate.set()
    error = await wait_popup(ErrorMessagePopup, "error popup did not open")
    assert "cancelled for test" in error.ids.errorMessagePopupLabel.text
    await wait_for(
        lambda: find_popup(ProgressPopup) is None,
        message="progress popup did not close",
    )
    assert screen._exportLogsBusy is False
    assert screen.ids.exportLogsButton.disabled is False
    assert screen.ids.clearLogsButton.disabled is False
    await dismiss_popup(error)


@pytest.mark.asyncio
async def test_export_logs_ignored_while_busy(app, fake_log_dir, tmp_path, monkeypatch):
    (fake_log_dir / "snackattack.log").write_text("main log line\n", encoding="utf-8")
    drive = make_drive(tmp_path)
    calls = []

    def detect_drives():
        calls.append(True)
        return [str(drive)]

    monkeypatch.setattr(USBManager, "detect_drives", detect_drives)
    screen = await open_log_screen(app)

    screen._exportLogsBusy = True
    try:
        screen.ids.exportLogsButton.dispatch("on_release")
        await wait_frames(2)

        assert not calls
        assert find_popup(ErrorMessagePopup) is None
        assert find_popup(ProgressPopup) is None
    finally:
        screen._exportLogsBusy = False


@pytest.mark.asyncio
async def test_clear_logs_ignored_while_export_busy(app, fake_log_dir):
    log_file = fake_log_dir / "snackattack.log"
    log_file.write_text("keep me\n", encoding="utf-8")
    screen = await open_log_screen(app)

    screen._exportLogsBusy = True
    try:
        screen.clear_logs()
        await wait_frames(2)

        assert find_popup(RemoveConfirmationPopup) is None
        assert log_file.read_text(encoding="utf-8") == "keep me\n"
    finally:
        screen._exportLogsBusy = False
