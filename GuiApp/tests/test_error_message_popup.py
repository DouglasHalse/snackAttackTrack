"""Layout tests for ErrorMessagePopup across screen resolutions."""

# pylint: disable=redefined-outer-name,protected-access

import pytest
from kivy.clock import Clock
from kivy.core.window import Window

from app_types import presentableFullName
from backup import BackupInfo
from tests.helpers import wait_for
from widgets.popups.backupSelectionPopup import BackupSelectionPopup
from widgets.popups.errorMessagePopup import ErrorMessagePopup

BACKUP_MESSAGE = (
    "Backup saved to the USB stick:\n"
    "snackattack_backups/snackattack-backup-20261217-115144.zip\n\n"
    "16 users, 4 snacks, 412 transactions\n\n"
    "The USB stick was unmounted. You can remove it now."
)


async def settle():
    target = Clock.frames + 3
    await wait_for(lambda: Clock.frames >= target)


@pytest.fixture
def restore_window_size():
    yield
    Window.size = (1280, 800)


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(800, 480), (1280, 800)])
async def test_error_popup_text_fits_window(
    app_with_nothing, restore_window_size, size
):
    Window.size = size
    await settle()

    popup = ErrorMessagePopup(BACKUP_MESSAGE)
    popup.open()
    await settle()

    label = popup.ids.errorMessagePopupLabel
    assert popup.width <= size[0]
    assert popup.height <= size[1]
    assert popup.y >= 0
    assert label.texture_size[0] <= label.width + 1
    assert label.texture_size[1] <= label.height + 1
    assert popup.ids.errorMessageContent.height <= popup.height + 1

    popup.dismiss(animation=False)
    await settle()


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(800, 480), (1280, 800)])
async def test_backup_selection_entries_fit_window(
    app_with_nothing, restore_window_size, size
):
    Window.size = size
    await settle()
    backups = [
        BackupInfo(
            archive_path=f"/usb/backup-{index}.zip",
            created_at="2026-12-17T10:51:44+00:00",
            app_version="1.0.0",
            schema_version=3,
            counts={
                "Patrons": 16 + index,
                "Snacks": 4,
                "Transactions": 412 + index,
            },
        )
        for index in range(3)
    ]
    popup = BackupSelectionPopup(backups=backups)
    popup.open()
    await settle()

    assert popup.width <= size[0]
    assert popup.height <= size[1]
    assert popup.y >= 0
    buttons = popup.ids.backupList.children
    assert len(buttons) == 3
    for button in buttons:
        assert button.texture_size[0] <= button.width + 1
        assert button.texture_size[1] <= button.height + 1
        assert "users" in button.text
        assert "snacks" in button.text
        assert "transactions" in button.text

    popup.dismiss(animation=False)
    await settle()


@pytest.mark.asyncio
async def test_error_popup_button_is_centered(app_with_nothing, restore_window_size):
    Window.size = (800, 480)
    await settle()

    popup = ErrorMessagePopup(
        "Orientation changed. Restart the app to apply it.",
        button_text="Restart",
    )
    popup.open()
    await settle()

    button = popup.ids.closeButton
    assert button.text == "Restart"
    assert abs(button.center_x - popup.center_x) <= 2
    assert button.x >= popup.x - 1
    assert button.right <= popup.right + 1
    assert popup.height <= 480

    popup.dismiss(animation=False)
    await settle()


def rendered_label_lines(label):
    return [
        " ".join(word.text for word in line.words).replace("\u00a0", " ")
        for line in label._label._cached_lines
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(800, 480), (1280, 800)])
async def test_duplicate_card_message_keeps_full_name_on_one_line(
    app_with_nothing, restore_window_size, size
):
    Window.size = size
    await settle()
    first, last = "User2FirstName", "User2LastName"

    popup = ErrorMessagePopup(
        errorMessage=f"Card ID is already used by {presentableFullName(first, last)}"
    )
    popup.open()
    await settle()

    label = popup.ids.errorMessagePopupLabel
    assert label.texture_size[0] <= label.width + 1
    assert label.texture_size[1] <= label.height + 1
    lines = rendered_label_lines(label)
    assert lines
    assert all(last not in line or first in line for line in lines)
    assert any(first in line and last in line for line in lines)

    popup.dismiss(animation=False)
    await settle()


@pytest.mark.asyncio
async def test_error_popup_text_refits_after_resize(
    app_with_nothing, restore_window_size
):
    Window.size = (1280, 800)
    await settle()

    popup = ErrorMessagePopup(BACKUP_MESSAGE)
    popup.open()
    await settle()

    Window.size = (800, 480)
    await settle()

    label = popup.ids.errorMessagePopupLabel
    assert popup.height <= 480
    assert popup.y >= 0
    assert label.texture_size[0] <= label.width + 1
    assert label.texture_size[1] <= label.height + 1

    popup.dismiss(animation=False)
    await settle()
