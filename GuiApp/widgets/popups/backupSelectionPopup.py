"""Popup listing backups found on a USB drive for restore."""

from typing import List

from backup import BackupInfo
from kivy.uix.button import Button
from kivy.uix.modalview import ModalView


class BackupEntryButton(Button):
    pass


class BackupSelectionPopup(ModalView):
    __events__ = ("on_selected", "on_canceled")

    def __init__(self, backups: List[BackupInfo], **kwargs):
        super().__init__(**kwargs)
        self.backups = backups
        for backup in backups:
            button = BackupEntryButton(
                text=f"{backup.display_time}   (v{backup.app_version})"
            )
            button.bind(on_release=lambda _button, item=backup: self.select(item))
            self.ids.backupList.add_widget(button)

    def select(self, backup: BackupInfo):
        self.dispatch("on_selected", backup)
        self.dismiss()

    def cancel_button_pressed(self):
        self.dispatch("on_canceled")
        self.dismiss()

    def on_selected(self, backup: BackupInfo):
        pass

    def on_canceled(self):
        pass
