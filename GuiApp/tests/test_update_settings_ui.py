"""Tests for the Updates section in System Settings."""

# pylint: disable=redefined-outer-name,protected-access

import pytest

from device.updater import ReleaseInfo, UpdateError, UpdateStatus
from tests.helpers import wait_for, wait_for_screen
from version import APP_VERSION
from widgets.editSystemSettingsScreen import ButtonOptionRow, SettingsSection
from widgets.updateSettingsSection import create_update_settings_section


class RecordingPopup:
    def __init__(self, message):
        self.message = message
        self.opened = False
        self.dismissed = False

    def open(self):
        self.opened = True

    def dismiss(self, **_kwargs):
        self.dismissed = True


class RecordingProgress(RecordingPopup):
    def __init__(self, message):
        super().__init__(message)
        self.messages = [message]

    def set_message(self, message):
        self.message = message
        self.messages.append(message)


class FakeUpdateService:
    def __init__(self, status=None, check_error=None, install_error=None):
        self.status = status
        self.check_error = check_error
        self.install_error = install_error
        self.check_calls = []
        self.install_calls = []

    def check(self, force=False):
        self.check_calls.append(force)
        if self.check_error is not None:
            raise self.check_error
        return self.status

    def install_update(self, release, progress=None):
        self.install_calls.append(release)
        if self.install_error is not None:
            raise self.install_error
        if progress is not None:
            progress("Downloading update...")
            progress("Installing update...")


def make_release(version="1.2.0"):
    return ReleaseInfo(
        version=version,
        tag=f"v{version}",
        name=f"Release {version}",
        tarball_url="https://updates.test/update.tar.gz",
    )


def available_status(version="1.2.0"):
    return UpdateStatus(
        current_version=APP_VERSION,
        latest_version=version,
        update_available=True,
        release=make_release(version),
    )


def up_to_date_status():
    return UpdateStatus(
        current_version=APP_VERSION,
        latest_version=APP_VERSION,
        update_available=False,
        release=None,
    )


def build_section(
    kivy_app,
    service,
    popups=None,
    progresses=None,
    restarts=None,
    restart_delay=0.0,
):
    popups = popups if popups is not None else []
    progresses = progresses if progresses is not None else []
    restarts = restarts if restarts is not None else []

    def popup_factory(message):
        popup = RecordingPopup(message)
        popups.append(popup)
        return popup

    def progress_factory(message):
        popup = RecordingProgress(message)
        progresses.append(popup)
        return popup

    section = create_update_settings_section(
        kivy_app.screenManager.settingsManager,
        updateService=service,
        popupFactory=popup_factory,
        progressFactory=progress_factory,
        restartCallback=lambda: restarts.append("restart"),
        restartDelay=restart_delay,
        currentVersion=APP_VERSION,
    )
    return section, popups, progresses, restarts


@pytest.mark.asyncio
async def test_update_section_has_single_version_row_that_lights_up_for_update(
    kivy_app,
):
    service = FakeUpdateService(available_status())
    section, _popups, _progresses, _restarts = build_section(kivy_app, service)

    assert section.ids.sectionNameLabel.text == "Updates"
    rows = [widget for widget in section.walk() if isinstance(widget, ButtonOptionRow)]
    assert len(rows) == 1
    update_row = section.updateRows["update"]
    assert rows == [update_row]
    assert update_row.optionName == f"Version {APP_VERSION}"
    assert update_row.ids.optionName.text == f"Version {APP_VERSION}"
    assert update_row.ids.button.text == "Update"
    assert update_row.ids.button.disabled is True
    assert update_row.ids.button.button_color_name == "button"

    section.updateController.check_for_updates()

    await wait_for(
        lambda: update_row.ids.button.disabled is False
        and update_row.ids.button.button_color_name == "green_button",
        message="update button did not light up",
    )
    assert update_row.ids.optionName.text == f"Version {APP_VERSION}"
    assert update_row.ids.button.text == "Update"
    assert service.check_calls == [False]


@pytest.mark.asyncio
async def test_update_section_shows_up_to_date_state(kivy_app):
    service = FakeUpdateService(up_to_date_status())
    section, _popups, _progresses, _restarts = build_section(kivy_app, service)
    update_row = section.updateRows["update"]

    section.updateController.check_for_updates()

    await wait_for(
        lambda: update_row.ids.button.text == "Up to date",
        message="up-to-date state did not appear",
    )
    assert update_row.ids.optionName.text == f"Version {APP_VERSION}"
    assert update_row.ids.button.disabled is True
    assert update_row.ids.button.button_color_name == "button"


@pytest.mark.asyncio
async def test_update_check_failure_shows_retry_and_rechecks(kivy_app):
    service = FakeUpdateService(check_error=UpdateError("Could not reach GitHub."))
    section, _popups, _progresses, _restarts = build_section(kivy_app, service)
    update_row = section.updateRows["update"]

    section.updateController.check_for_updates()

    await wait_for(
        lambda: update_row.ids.button.text == "Retry",
        message="retry button did not appear",
    )
    assert update_row.ids.optionName.text == f"Version {APP_VERSION}"
    assert update_row.ids.button.disabled is False
    assert update_row.ids.button.button_color_name == "orange_button"

    service.check_error = None
    service.status = available_status()
    update_row.dispatch("on_option_button_released")

    await wait_for(
        lambda: update_row.ids.button.text == "Update"
        and update_row.ids.button.disabled is False
        and update_row.ids.button.button_color_name == "green_button",
        message="retry did not show the update button",
    )
    assert service.check_calls == [False, True]


@pytest.mark.asyncio
async def test_update_button_installs_update_and_restarts(kivy_app):
    service = FakeUpdateService(available_status())
    section, _popups, progresses, restarts = build_section(kivy_app, service)
    update_row = section.updateRows["update"]

    section.updateController.check_for_updates()
    await wait_for(
        lambda: update_row.ids.button.disabled is False
        and update_row.ids.button.button_color_name == "green_button"
    )
    update_row.dispatch("on_option_button_released")

    await wait_for(
        lambda: restarts == ["restart"],
        message="update did not restart the app",
    )

    assert len(service.install_calls) == 1
    assert service.install_calls[0].version == "1.2.0"
    assert len(progresses) == 1
    assert progresses[0].opened is True
    assert progresses[0].messages[0] == "Downloading update...\nPlease wait."
    assert progresses[0].messages[-1] == "Update installed.\nRestarting application..."


@pytest.mark.asyncio
async def test_update_install_failure_shows_error_and_restores_button(kivy_app):
    service = FakeUpdateService(
        available_status(),
        install_error=UpdateError("The update archive is too large."),
    )
    section, popups, progresses, restarts = build_section(kivy_app, service)
    update_row = section.updateRows["update"]

    section.updateController.check_for_updates()
    await wait_for(
        lambda: update_row.ids.button.disabled is False
        and update_row.ids.button.button_color_name == "green_button"
    )
    update_row.dispatch("on_option_button_released")

    await wait_for(lambda: len(popups) == 1, message="update error popup did not open")

    assert popups[0].opened is True
    assert popups[0].message == "The update archive is too large."
    assert progresses[0].dismissed is True
    assert update_row.ids.optionName.text == f"Version {APP_VERSION}"
    assert update_row.ids.button.text == "Update"
    assert update_row.ids.button.disabled is False
    assert update_row.ids.button.button_color_name == "green_button"
    assert restarts == []
    assert service.install_calls == [service.status.release]


@pytest.mark.asyncio
async def test_system_settings_screen_has_updates_section(app):
    assert app.screenManager.current == "splashScreen"
    app.screenManager.RFIDReader.triggerFakeRead(card_id="555555555")
    await wait_for_screen(app.screenManager, "mainUserPage")
    app.screenManager.current_screen.ids.header.settings_button.dispatch("on_release")
    await wait_for_screen(app.screenManager, "adminScreen")
    app.screenManager.current_screen.ids.systemSettingsOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "editSystemSettingsScreen")
    screen = app.screenManager.current_screen

    await wait_for(
        lambda: any(
            isinstance(widget, SettingsSection)
            and widget.ids.sectionNameLabel.text == "Updates"
            for widget in screen.walk()
        ),
        message="Updates section was not added to System Settings",
    )
    rows = [row for row in screen.walk() if isinstance(row, ButtonOptionRow)]
    version_rows = [row for row in rows if row.optionName == f"Version {APP_VERSION}"]
    assert len(version_rows) == 1
    update_row = version_rows[0]
    assert update_row.ids.optionName.text == f"Version {APP_VERSION}"
    assert not any(row.optionName in ("App version", "Software update") for row in rows)
    await wait_for(
        lambda: update_row.ids.button.text == "Up to date",
        message="settings screen did not display the update check result",
    )
    assert update_row.ids.button.disabled is True
    assert update_row.ids.button.button_color_name == "button"
