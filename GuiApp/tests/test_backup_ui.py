"""Tests for the System Settings backup and restore UI flows."""

# pylint: disable=redefined-outer-name,protected-access,too-many-locals

import shutil
import sqlite3
import threading
from datetime import datetime

import pytest
from kivy.core.window import Window

import logger as app_logger
from backup import BACKUP_DIR_NAME, BackupError, create_backup
from tests.helpers import wait_for
from usb_manager import NoUSBDeviceError, USBManager
from version import APP_VERSION
from widgets.editSystemSettingsScreen import ButtonOptionRow, SettingsSection
from widgets.popups.backupSelectionPopup import BackupSelectionPopup
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.progressPopup import ProgressPopup
from widgets.popups.removeConfirmationPopup import RemoveConfirmationPopup


def settings_screen(app):
    return app.screenManager.get_screen("editSystemSettingsScreen")


def find_popup(popup_class):
    return next(
        (child for child in Window.children if isinstance(child, popup_class)), None
    )


async def wait_popup(popup_class, message):
    await wait_for(lambda: find_popup(popup_class) is not None, message=message)
    return find_popup(popup_class)


async def dismiss_popup(popup):
    popup.dismiss(animation=False)
    await wait_for(
        lambda: find_popup(type(popup)) is None, message="popup did not close"
    )


def find_option_row(screen, option_name):
    return next(
        row
        for row in screen.walk()
        if isinstance(row, ButtonOptionRow) and row.optionName == option_name
    )


def make_log_dir(tmp_path, monkeypatch):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "snackattack.log").write_text("log line\n", encoding="utf-8")
    monkeypatch.setattr(app_logger, "LOG_DIR", str(logs))
    return logs


@pytest.mark.asyncio
async def test_system_settings_has_backup_and_restore_rows(app_with_nothing):
    screen = settings_screen(app_with_nothing)

    def backup_section():
        return next(
            (
                section
                for section in screen.walk()
                if isinstance(section, SettingsSection)
                and section.ids["sectionNameLabel"].text == "Backup & restore"
            ),
            None,
        )

    await wait_for(lambda: backup_section() is not None)
    backup_row = find_option_row(screen, "Back up data")
    restore_row = find_option_row(screen, "Restore data")
    assert backup_row.ids.button.text == "Back up"
    assert restore_row.ids.button.text == "Restore"


@pytest.mark.asyncio
async def test_backup_writes_archive_to_usb_drive(
    app_with_nothing, tmp_path, monkeypatch
):
    app = app_with_nothing
    screen = settings_screen(app)
    drive = tmp_path / "usb"
    drive.mkdir()
    make_log_dir(tmp_path, monkeypatch)
    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])
    unmounts = []
    monkeypatch.setattr(
        USBManager,
        "unmount_drive",
        lambda target: unmounts.append(target) or True,
    )
    await wait_for(lambda: screen._backupRow is not None)

    screen._backupRow.ids.button.dispatch("on_release")

    popup = await wait_popup(ErrorMessagePopup, "backup popup did not open")
    message = popup.ids.errorMessagePopupLabel.text
    archives = list((drive / BACKUP_DIR_NAME).glob("snackattack-backup-*.zip"))
    assert len(archives) == 1
    assert f"{BACKUP_DIR_NAME}/{archives[0].name}" in message
    assert str(drive) not in message
    assert "Backup saved to the USB stick:" in message
    assert "0 users, 0 snacks, 0 transactions" in message
    assert "You can remove it now." in message
    assert unmounts == [str(drive), str(drive)]
    assert screen._backupRestoreBusy is False
    assert screen._backupRow.ids.button.disabled is False
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_backup_error_when_archive_missing_after_remount(
    app_with_nothing, tmp_path, monkeypatch
):
    screen = settings_screen(app_with_nothing)
    drive = tmp_path / "usb"
    drive.mkdir()
    make_log_dir(tmp_path, monkeypatch)
    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])

    def lose_archive(_target):
        shutil.rmtree(drive / BACKUP_DIR_NAME, ignore_errors=True)
        return True

    monkeypatch.setattr(USBManager, "unmount_drive", lose_archive)
    await wait_for(lambda: screen._backupRow is not None)

    screen._backupRow.ids.button.dispatch("on_release")

    popup = await wait_popup(ErrorMessagePopup, "error popup did not open")
    assert "not found on the USB stick" in popup.ids.errorMessagePopupLabel.text
    assert "Backup saved to:" not in popup.ids.errorMessagePopupLabel.text
    assert screen._backupRestoreBusy is False
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_backup_error_releases_stick_when_writing_fails(
    app_with_nothing, tmp_path, monkeypatch
):
    screen = settings_screen(app_with_nothing)
    drive = tmp_path / "usb"
    drive.mkdir()
    unmounts = []
    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])
    monkeypatch.setattr(
        USBManager,
        "unmount_drive",
        lambda target: unmounts.append(target) or True,
    )

    def failing_backup(**_kwargs):
        raise BackupError("write exploded")

    monkeypatch.setattr(
        "widgets.editSystemSettingsScreen.create_backup", failing_backup
    )
    await wait_for(lambda: screen._backupRow is not None)

    screen._backupRow.ids.button.dispatch("on_release")

    popup = await wait_popup(ErrorMessagePopup, "error popup did not open")
    assert "write exploded" in popup.ids.errorMessagePopupLabel.text
    assert unmounts == [str(drive)]
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_backup_error_when_unmount_fails(app_with_nothing, tmp_path, monkeypatch):
    screen = settings_screen(app_with_nothing)
    drive = tmp_path / "usb"
    drive.mkdir()
    make_log_dir(tmp_path, monkeypatch)
    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])
    monkeypatch.setattr(USBManager, "unmount_drive", lambda _target: False)
    await wait_for(lambda: screen._backupRow is not None)

    screen._backupRow.ids.button.dispatch("on_release")

    popup = await wait_popup(ErrorMessagePopup, "error popup did not open")
    assert "Could not finish writing to the USB stick." in (
        popup.ids.errorMessagePopupLabel.text
    )
    assert screen._backupRestoreBusy is False
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_backup_shows_progress_while_saving(
    app_with_nothing, tmp_path, monkeypatch
):
    screen = settings_screen(app_with_nothing)
    await wait_for(lambda: screen._backupRow is not None)
    gate = threading.Event()

    def slow_backup(**_kwargs):
        gate.wait(timeout=5)
        raise BackupError("cancelled for test")

    monkeypatch.setattr("widgets.editSystemSettingsScreen.create_backup", slow_backup)
    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(tmp_path)])
    monkeypatch.setattr(USBManager, "unmount_drive", lambda target: True)

    screen._backupRow.ids.button.dispatch("on_release")

    progress = await wait_popup(ProgressPopup, "progress popup did not open")
    assert "Backing up data" in progress.ids.progressLabel.text
    assert screen._backupRestoreBusy is True
    gate.set()
    error = await wait_popup(ErrorMessagePopup, "error popup did not open")
    assert "cancelled for test" in error.ids.errorMessagePopupLabel.text
    await wait_for(
        lambda: find_popup(ProgressPopup) is None,
        message="progress popup did not close",
    )
    await dismiss_popup(error)


@pytest.mark.asyncio
async def test_backup_without_usb_shows_error(app_with_nothing, monkeypatch):
    screen = settings_screen(app_with_nothing)
    await wait_for(lambda: screen._backupRow is not None)

    def no_drive():
        raise NoUSBDeviceError("No removable USB drive detected.")

    monkeypatch.setattr(USBManager, "detect_drives", no_drive)

    screen._backupRow.ids.button.dispatch("on_release")

    popup = await wait_popup(ErrorMessagePopup, "error popup did not open")
    assert popup.ids.errorMessagePopupLabel.text == "No removable USB drive detected."
    assert screen._backupRestoreBusy is False
    assert screen._restoreRow.ids.button.disabled is False
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_restore_without_backups_shows_error(
    app_with_nothing, tmp_path, monkeypatch
):
    screen = settings_screen(app_with_nothing)
    drive = tmp_path / "usb"
    drive.mkdir()
    unmounts = []
    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])
    monkeypatch.setattr(
        USBManager,
        "unmount_drive",
        lambda target: unmounts.append(target) or True,
    )
    await wait_for(lambda: screen._restoreRow is not None)

    screen._restoreRow.ids.button.dispatch("on_release")

    popup = await wait_popup(ErrorMessagePopup, "error popup did not open")
    assert "No backups were found" in popup.ids.errorMessagePopupLabel.text
    assert unmounts == [str(drive)]
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_restore_selection_lists_backups_newest_first_with_counts(
    app_with_nothing, tmp_path, monkeypatch
):
    app = app_with_nothing
    screen = settings_screen(app)
    drive = tmp_path / "usb"
    drive.mkdir()
    logs = make_log_dir(tmp_path, monkeypatch)
    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])
    older = create_backup(
        destination_drive=str(drive),
        database_path=app.screenManager.database.database_path,
        settings_path=app.settingsManager.file_path,
        log_dir=str(logs),
        now=datetime(2026, 12, 17, 9, 0, 0),
    )
    app.screenManager.database.addPatron(
        first_name="Ada", last_name="Lovelace", employee_id="123123123"
    )
    newer = create_backup(
        destination_drive=str(drive),
        database_path=app.screenManager.database.database_path,
        settings_path=app.settingsManager.file_path,
        log_dir=str(logs),
        now=datetime(2026, 12, 17, 11, 0, 0),
    )
    await wait_for(lambda: screen._restoreRow is not None)

    screen._restoreRow.ids.button.dispatch("on_release")

    selection = await wait_popup(
        BackupSelectionPopup, "backup selection popup did not open"
    )
    assert selection.backups == [newer, older]
    texts = [button.text for button in selection.ids.backupList.children]
    assert len(texts) == 2
    assert any(
        "11:00" in text and "1 user, 0 snacks, 0 transactions" in text for text in texts
    )
    assert any(
        "09:00" in text and "0 users, 0 snacks, 0 transactions" in text
        for text in texts
    )
    assert all(f"v{APP_VERSION}" in text for text in texts)
    selection.cancel_button_pressed()
    await wait_for(
        lambda: find_popup(BackupSelectionPopup) is None,
        message="selection popup did not close",
    )


@pytest.mark.asyncio
async def test_restore_selection_cancel_unmounts_usb_stick(
    app_with_nothing, tmp_path, monkeypatch
):
    app = app_with_nothing
    screen = settings_screen(app)
    drive = tmp_path / "usb"
    drive.mkdir()
    logs = make_log_dir(tmp_path, monkeypatch)
    unmounts = []
    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])
    monkeypatch.setattr(
        USBManager,
        "unmount_drive",
        lambda target: unmounts.append(target) or True,
    )
    create_backup(
        destination_drive=str(drive),
        database_path=app.screenManager.database.database_path,
        settings_path=app.settingsManager.file_path,
        log_dir=str(logs),
        now=datetime(2026, 12, 17, 9, 0, 0),
    )
    await wait_for(lambda: screen._restoreRow is not None)

    screen._restoreRow.ids.button.dispatch("on_release")
    selection = await wait_popup(
        BackupSelectionPopup, "backup selection popup did not open"
    )
    selection.cancel_button_pressed()

    await wait_for(
        lambda: find_popup(BackupSelectionPopup) is None,
        message="selection popup did not close",
    )
    await wait_for(
        lambda: unmounts == [str(drive)],
        message="USB stick was not unmounted after cancel",
    )
    assert screen._backupRestoreBusy is False


@pytest.mark.asyncio
async def test_restore_confirmation_cancel_unmounts_usb_stick(
    app_with_nothing, tmp_path, monkeypatch
):
    app = app_with_nothing
    screen = settings_screen(app)
    drive = tmp_path / "usb"
    drive.mkdir()
    logs = make_log_dir(tmp_path, monkeypatch)
    unmounts = []
    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])
    monkeypatch.setattr(
        USBManager,
        "unmount_drive",
        lambda target: unmounts.append(target) or True,
    )
    create_backup(
        destination_drive=str(drive),
        database_path=app.screenManager.database.database_path,
        settings_path=app.settingsManager.file_path,
        log_dir=str(logs),
        now=datetime(2026, 12, 17, 9, 0, 0),
    )
    await wait_for(lambda: screen._restoreRow is not None)

    screen._restoreRow.ids.button.dispatch("on_release")
    selection = await wait_popup(
        BackupSelectionPopup, "backup selection popup did not open"
    )
    selection.ids.backupList.children[0].dispatch("on_release")
    confirm = await wait_popup(
        RemoveConfirmationPopup, "confirmation popup did not open"
    )
    confirm.cancel_button_pressed()

    await wait_for(
        lambda: find_popup(RemoveConfirmationPopup) is None,
        message="confirmation popup did not close",
    )
    await wait_for(
        lambda: unmounts == [str(drive)],
        message="USB stick was not unmounted after cancel",
    )
    assert find_popup(ErrorMessagePopup) is None
    assert screen._backupRestoreBusy is False


@pytest.mark.asyncio
async def test_restore_failure_unmounts_usb_stick(
    app_with_nothing, tmp_path, monkeypatch
):
    app = app_with_nothing
    screen = settings_screen(app)
    drive = tmp_path / "usb"
    drive.mkdir()
    logs = make_log_dir(tmp_path, monkeypatch)
    unmounts = []
    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])
    monkeypatch.setattr(
        USBManager,
        "unmount_drive",
        lambda target: unmounts.append(target) or True,
    )
    create_backup(
        destination_drive=str(drive),
        database_path=app.screenManager.database.database_path,
        settings_path=app.settingsManager.file_path,
        log_dir=str(logs),
        now=datetime(2026, 12, 17, 9, 0, 0),
    )

    def failing_stage(**_kwargs):
        raise BackupError("broken archive")

    monkeypatch.setattr("widgets.editSystemSettingsScreen.stage_restore", failing_stage)
    await wait_for(lambda: screen._restoreRow is not None)

    screen._restoreRow.ids.button.dispatch("on_release")
    selection = await wait_popup(
        BackupSelectionPopup, "backup selection popup did not open"
    )
    selection.ids.backupList.children[0].dispatch("on_release")
    confirm = await wait_popup(
        RemoveConfirmationPopup, "confirmation popup did not open"
    )
    confirm.remove_button_pressed()

    popup = await wait_popup(ErrorMessagePopup, "error popup did not open")
    assert "broken archive" in popup.ids.errorMessagePopupLabel.text
    assert unmounts[-1] == str(drive)
    await dismiss_popup(popup)


@pytest.mark.asyncio
async def test_restore_backup_replaces_data_and_restarts(
    app_with_nothing, tmp_path, monkeypatch
):
    app = app_with_nothing
    screen = settings_screen(app)
    drive = tmp_path / "usb"
    drive.mkdir()
    logs = make_log_dir(tmp_path, monkeypatch)
    monkeypatch.setattr(USBManager, "detect_drives", lambda: [str(drive)])
    monkeypatch.setattr(USBManager, "unmount_drive", lambda target: True)
    restarts = []
    monkeypatch.setattr(
        "widgets.editSystemSettingsScreen.restart_app",
        lambda: restarts.append(True),
    )
    info = create_backup(
        destination_drive=str(drive),
        database_path=app.screenManager.database.database_path,
        settings_path=app.settingsManager.file_path,
        log_dir=str(logs),
        now=datetime(2026, 12, 17, 11, 0, 0),
    )
    app.screenManager.database.addPatron(
        first_name="Grace", last_name="Hopper", employee_id="999999999"
    )
    await wait_for(lambda: screen._restoreRow is not None)

    screen._restoreRow.ids.button.dispatch("on_release")

    selection = await wait_popup(
        BackupSelectionPopup, "backup selection popup did not open"
    )
    assert selection.backups == [info]
    buttons = selection.ids.backupList.children
    assert len(buttons) == 1
    assert "2026-12-17" in buttons[0].text
    assert f"v{APP_VERSION}" in buttons[0].text
    assert "0 users, 0 snacks, 0 transactions" in buttons[0].text
    buttons[0].dispatch("on_release")
    await wait_for(
        lambda: find_popup(BackupSelectionPopup) is None,
        message="selection popup did not close",
    )

    confirm = await wait_popup(
        RemoveConfirmationPopup, "confirmation popup did not open"
    )
    assert "Restore the backup from 2026-12-17" in confirm.ids.question_label.text
    confirm.remove_button_pressed()

    complete = await wait_popup(ErrorMessagePopup, "restore popup did not open")
    assert "Restore complete" in complete.ids.errorMessagePopupLabel.text
    assert "Restart" in complete.ids.errorMessagePopupLabel.text
    assert complete.ids.closeButton.text == "Restart"
    assert complete.auto_dismiss is False
    assert not restarts
    complete.close_button_pressed()
    progress = await wait_popup(ProgressPopup, "restart progress did not open")
    assert "Restarting application" in progress.ids.progressLabel.text
    await wait_for(
        lambda: restarts == [True], timeout=3.0, message="app did not restart"
    )
    connection = sqlite3.connect(app.screenManager.database.database_path)
    names = [row[0] for row in connection.execute("SELECT FirstName FROM Patrons")]
    connection.close()
    assert "Grace" not in names
    await dismiss_popup(complete)
