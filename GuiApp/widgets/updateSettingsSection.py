"""Software update section for the System Settings screen."""

# pylint: disable=duplicate-code

import threading
from typing import Callable, Optional

from app_restart import restart_app
from device.errors import DeviceError
from device.updater import UpdateError, UpdateService, UpdateStatus
from kivy.clock import Clock, mainthread
from logger import get_logger
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.progressPopup import ProgressPopup
from version import APP_VERSION

logger = get_logger(__name__)


class UpdateSectionController:  # pylint: disable=too-many-instance-attributes
    """Check GitHub releases and install a newer version from the settings UI."""

    def __init__(
        self,
        settings_manager,
        updateService: Optional[UpdateService] = None,
        popupFactory: Callable = ErrorMessagePopup,
        progressFactory: Callable = ProgressPopup,
        restartCallback: Callable = restart_app,
        restartDelay: float = 0.5,
        currentVersion: Optional[str] = None,
    ):
        self.settings_manager = settings_manager
        self.updateService = updateService or UpdateService()
        self._popupFactory = popupFactory
        self._progressFactory = progressFactory
        self._restartCallback = restartCallback
        self._restartDelay = restartDelay
        self.currentVersion = currentVersion or APP_VERSION
        self._row = None
        self._progress = None
        self._status: Optional[UpdateStatus] = None
        self._available_release = None
        self._checking = False
        self._updating = False

    def attach(self, row):
        self._row = row

    def reset(self):
        """Clear transient UI state (used when tests reset the screen)."""
        self._checking = False
        self._updating = False
        self._status = None
        self._available_release = None
        self._set_row("Software update", "Check for updates", False)

    def _set_row(self, option_name: str, button_text: str, disabled: bool):
        if self._row is None:
            return
        self._row.ids.optionName.text = option_name
        self._row.ids.button.text = button_text
        self._row.ids.button.disabled = disabled

    def check_for_updates(self, force: bool = False):
        if self._checking or self._updating:
            return
        self._checking = True
        self._available_release = None
        self._set_row("Software update", "Checking...", True)
        threading.Thread(target=self._check_worker, args=(force,), daemon=True).start()

    def _check_worker(self, force: bool):
        try:
            status = self.updateService.check(force=force)
        except (UpdateError, DeviceError, OSError) as error:
            self._on_check_failed(str(error))
            return
        except Exception as error:  # pylint: disable=broad-exception-caught
            logger.exception("Unexpected update check failure")
            self._on_check_failed(str(error))
            return
        self._on_checked(status)

    @mainthread
    def _on_check_failed(self, message: str):
        self._checking = False
        self._set_row("Update check failed", "Retry", False)
        logger.warning("Update check failed: %s", message)

    @mainthread
    def _on_checked(self, status: UpdateStatus):
        self._checking = False
        self._status = status
        if status.update_available and status.release is not None:
            self._available_release = status.release
            self._set_row(
                f"Update available: v{status.latest_version}",
                "Update",
                False,
            )
            return
        self._set_row("Software update", "Up to date", True)

    def on_row_pressed(self):
        if self._checking or self._updating:
            return
        if self._available_release is not None:
            self._start_update()
        else:
            self.check_for_updates(force=True)

    def _start_update(self):
        release = self._available_release
        if release is None:
            return
        self._updating = True
        self._set_row(f"Updating to v{release.version}", "Updating...", True)
        self._show_progress("Downloading update...\nPlease wait.")
        threading.Thread(
            target=self._update_worker, args=(release,), daemon=True
        ).start()

    def _update_worker(self, release):
        try:
            self.updateService.install_update(release, progress=self._set_progress)
        except (UpdateError, DeviceError, OSError) as error:
            self._on_update_failed(str(error))
            return
        except Exception as error:  # pylint: disable=broad-exception-caught
            logger.exception("Unexpected update installation failure")
            self._on_update_failed(str(error))
            return
        self._on_update_succeeded(release)

    @mainthread
    def _set_progress(self, message: str):
        if self._progress is not None:
            self._progress.set_message(f"{message}\nPlease wait.")

    def _show_progress(self, message: str):
        if self._progress is None:
            self._progress = self._progressFactory(message=message)
            self._progress.open()
        else:
            self._progress.set_message(message)

    def _hide_progress(self):
        if self._progress is not None:
            dismiss = getattr(self._progress, "dismiss", None)
            if callable(dismiss):
                dismiss(animation=False)
            self._progress = None

    @mainthread
    def _on_update_failed(self, message: str):
        self._updating = False
        self._hide_progress()
        if self._available_release is not None:
            self._set_row(
                f"Update available: v{self._available_release.version}",
                "Update",
                False,
            )
        else:
            self._set_row("Update check failed", "Retry", False)
        logger.warning("Update installation failed: %s", message)
        self._popupFactory(message).open()

    @mainthread
    def _on_update_succeeded(self, release):
        self._updating = False
        logger.info("Update installed; restarting application")
        if self._progress is not None:
            self._progress.set_message("Update installed.\nRestarting application...")
        Clock.schedule_once(lambda _dt: self._restartCallback(), self._restartDelay)


def create_update_settings_section(
    settings_manager,
    updateService: Optional[UpdateService] = None,
    popupFactory: Callable = ErrorMessagePopup,
    progressFactory: Callable = ProgressPopup,
    restartCallback: Callable = restart_app,
    restartDelay: float = 0.5,
    currentVersion: Optional[str] = None,
):
    """Build the Updates section for the system settings screen."""
    from widgets.editSystemSettingsScreen import (  # pylint: disable=import-outside-toplevel
        ButtonOptionRow,
        SettingsSection,
    )

    version = currentVersion or APP_VERSION
    section = SettingsSection(sectionName="Updates")
    controller = UpdateSectionController(
        settings_manager=settings_manager,
        updateService=updateService,
        popupFactory=popupFactory,
        progressFactory=progressFactory,
        restartCallback=restartCallback,
        restartDelay=restartDelay,
        currentVersion=version,
    )

    version_row = ButtonOptionRow(
        optionName="App version",
        buttonText=f"v{version}",
        settingManager=settings_manager,
    )
    version_row.ids.button.disabled = True
    section.ids["sectionContent"].add_widget(version_row)

    update_row = ButtonOptionRow(
        optionName="Software update",
        buttonText="Check for updates",
        settingManager=settings_manager,
    )
    update_row.bind(on_option_button_released=lambda _row: controller.on_row_pressed())
    section.ids["sectionContent"].add_widget(update_row)
    controller.attach(update_row)

    section.updateRows = {"version": version_row, "update": update_row}
    section.updateController = controller
    return section
