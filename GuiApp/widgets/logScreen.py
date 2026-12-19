"""
LogScreen — displays application logs in a scrollable RecycleView.

Reads aggregated log content via logger.collect_all_logs(), can export the
log files to an inserted USB stick, and can clear the log files after
confirmation with RemoveConfirmationPopup.
"""

import logging
import os
import threading
from kivy.clock import mainthread
import logger as app_logger
from logger import get_logger
from usb_manager import (
    LOG_EXPORT_DIR_NAME,
    NoUSBDeviceError,
    USBCopyError,
    USBError,
    USBManager,
)
from widgets.GridLayoutScreen import GridLayoutScreen
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.progressPopup import ProgressPopup
from widgets.popups.removeConfirmationPopup import RemoveConfirmationPopup


logger = get_logger(__name__)


class LogScreen(GridLayoutScreen):
    """Screen that displays application and crash logs."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.ids.header.bind(on_back_button_pressed=self.on_back_button_pressed)
        self.ids.clearLogsButton.bind(on_release=self.clear_logs)
        self._exportLogsBusy = False
        self._exportProgressPopup = None
        self.ids.exportLogsButton.bind(on_release=self.export_logs)

    def on_back_button_pressed(self, *args):
        """Navigate back to admin screen."""
        self.manager.transitionToScreen("adminScreen", transitionDirection="right")

    def on_pre_enter(self, *args):
        """Populate log content when the screen is shown."""
        self.refresh_logs()

    def refresh_logs(self, *_args):
        """Re-read all log files and populate the RecycleView, scrolling to bottom."""
        log_text = app_logger.collect_all_logs()
        # Split into individual lines for RecycleView virtual scrolling
        log_lines = log_text.splitlines()
        # Keep only last 5000 lines (RecycleView handles this efficiently)
        MAX_LOG_LINES = 5000
        if len(log_lines) > MAX_LOG_LINES:
            log_lines = log_lines[-MAX_LOG_LINES:]
        self.ids.logRecycleView.data = [{"log_text": line} for line in log_lines]
        # Scroll to bottom (0 = bottom for RecycleView)
        self.ids.logRecycleView.scroll_y = 0
        logger.debug("Log screen refreshed (%d lines)", len(log_lines))

    def _setExportBusy(self, busy: bool):
        self._exportLogsBusy = busy
        self.ids.exportLogsButton.disabled = busy
        self.ids.clearLogsButton.disabled = busy

    def _showExportProgress(self, message: str):
        if self._exportProgressPopup is None:
            self._exportProgressPopup = ProgressPopup(message=message)
            self._exportProgressPopup.open()
        else:
            self._exportProgressPopup.set_message(message)

    def _hideExportProgress(self):
        if self._exportProgressPopup is not None:
            self._exportProgressPopup.dismiss(animation=False)
            self._exportProgressPopup = None

    def export_logs(self, *_args):
        """Export the application log files to the inserted USB stick."""
        if self._exportLogsBusy:
            return
        self._setExportBusy(True)
        self._showExportProgress("Exporting logs to the USB stick...\nPlease wait.")
        threading.Thread(target=self._runExportLogsWorker, daemon=True).start()

    @staticmethod
    def _checkLogsOnStick(drive: str, file_paths, sizes: dict):
        for path in file_paths:
            copied = os.path.join(drive, LOG_EXPORT_DIR_NAME, os.path.basename(path))
            if not os.path.isfile(copied):
                raise USBCopyError(
                    "The logs were not found on the USB stick after saving."
                )
            # The log keeps growing while it is copied; only a shorter copy is a failure.
            if os.path.getsize(copied) < sizes[path]:
                raise USBCopyError("The logs could not be verified on the USB stick.")

    def _runExportLogsWorker(self):
        mounted_drive = None
        try:
            file_paths = app_logger.get_all_log_file_paths()
            if not file_paths:
                raise USBCopyError("No log files found to copy.")
            for handler in logging.getLogger().handlers:
                handler.flush()
            mounted_drive = USBManager.detect_drives()[0]
            # detect_drives() logs while mounting, which grows these very files.
            sizes = {path: os.path.getsize(path) for path in file_paths}
            copied = USBManager.copy_logs(file_paths, mounted_drive)
            if not USBManager.unmount_drive(mounted_drive):
                raise USBCopyError("Could not finish writing to the USB stick.")
            mounted_drive = None
            try:
                mounted_drive = USBManager.detect_drives()[0]
            except NoUSBDeviceError as error:
                raise USBCopyError(
                    "The USB stick was not detected after saving the logs."
                ) from error
            self._checkLogsOnStick(mounted_drive, file_paths, sizes)
            unmounted = USBManager.unmount_drive(mounted_drive)
        except (USBError, OSError) as error:
            if mounted_drive:
                USBManager.unmount_drive(mounted_drive)
            self._onExportFailed(str(error))
            return
        self._onExportFinished(copied, mounted_drive, unmounted)

    @mainthread
    def _onExportFinished(self, count: int, drive: str, unmounted: bool):
        self._hideExportProgress()
        self._setExportBusy(False)
        removable = (
            "The USB stick was unmounted. You can remove it now."
            if unmounted
            else "Close this message, then remove the USB stick."
        )
        files_label = "log file" if count == 1 else "log files"
        ErrorMessagePopup(
            "Logs saved to the USB stick:\n"
            f"{LOG_EXPORT_DIR_NAME}\n\n"
            f"{count} {files_label}\n\n"
            f"{removable}"
        ).open()
        logger.info("Exported %d log files to %s", count, drive)

    @mainthread
    def _onExportFailed(self, message: str):
        self._hideExportProgress()
        self._setExportBusy(False)
        ErrorMessagePopup(message).open()
        logger.warning("Log export failed: %s", message)

    def clear_logs(self, *_args):
        """Show confirmation popup, then clear all log files."""
        if self._exportLogsBusy:
            return
        if not self.actions.try_start("clear-logs"):
            return

        def on_confirmed(*_args):
            # Flush all logging handlers to avoid partial writes
            for handler in logging.getLogger().handlers:
                handler.flush()

            log_dir = app_logger.LOG_DIR
            cleared_count = 0
            for entry in os.listdir(log_dir):
                if entry.startswith("snackattack.log"):
                    file_path = os.path.join(log_dir, entry)
                    try:
                        with open(file_path, "w", encoding="utf-8") as f:
                            f.truncate(0)
                        cleared_count += 1
                    except OSError as e:
                        logger.error("Failed to clear %s: %s", entry, e)

            logger.info("Cleared %d log files", cleared_count)
            self.refresh_logs()

        popup = RemoveConfirmationPopup(
            question_text="Are you sure you want to clear all logs?\nThis action cannot be undone.",
            custom_remove_button_text="Clear",
        )
        popup.bind(
            on_removed=on_confirmed,
            on_dismiss=lambda *_args: self.actions.finish("clear-logs"),
        )
        popup.open()
