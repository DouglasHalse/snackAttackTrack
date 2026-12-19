"""Layout tests: popup text must render in full at kiosk and desktop sizes."""

# pylint: disable=redefined-outer-name,protected-access

import pytest
import pytest_asyncio
from kivy.clock import Clock
from kivy.core.text import Label as CoreLabel
from kivy.core.window import Window

from app_types import Credits, UserData
from tests.helpers import wait_for, wait_until_stable
from widgets.popups.devicePopups import PowerController, WifiPasswordPopup
from widgets.popups.linkCardConfirmationPopup import LinkCardConfirmationPopup
from widgets.popups.removeConfirmationPopup import RemoveConfirmationPopup
from widgets.popups.WinPopup import WinPopup
from widgets.uiElements.textFit import fit_wrapped_font_size

LONG_SNACK_NAME = (
    "Extra Crunchy Peanut Butter and Chocolate Chunk Cookie Family Size Pack"
)
LONG_QUESTION = f"Are you sure you want to remove {LONG_SNACK_NAME}?"

CONFIRMATION_QUESTIONS = [
    "Reboot the device?\nThe app will be unavailable for a moment.",
    "Shut down the device?\nPower it off only after the screen turns off.",
    "Restart the application?",
    "Restore the backup from 2026-12-17 11:51?\nAll current store data will be replaced.",
    "Are you sure you want to clear all history? This action cannot be undone.",
    "Are you sure you want to clear all logs?\nThis action cannot be undone.",
    "Are you sure you want to remove Anna?",
    LONG_QUESTION,
    "Forget Wi-Fi network 'SomeLongNetworkName'?",
]


class _FakePowerService:
    """Records power actions without touching the host."""

    def __init__(self):
        self.calls = []

    def reboot(self):
        self.calls.append("reboot")

    def poweroff(self):
        self.calls.append("poweroff")


async def settle(frames=8):
    target = Clock.frames + frames
    await wait_for(lambda: Clock.frames >= target)


async def set_window_size(size):
    """Resize the window and wait until Kivy has applied the new size.

    The SDL window only updates ``Window.size`` when the resize event arrives,
    so an unawaited assignment leaves the old layout in place.
    """
    if tuple(Window.size) == tuple(size):
        return
    Window.size = size
    await wait_for(
        lambda: tuple(Window.size) == tuple(size),
        message=f"window did not resize to {size}",
    )
    await wait_until_stable(lambda: Window.size[0], frames=2)


@pytest_asyncio.fixture
async def restore_window_size():
    yield
    await set_window_size((1280, 800))


def rendered_text(label):
    return " ".join(
        word.text for line in label._label._cached_lines for word in line.words
    ).replace("\u00a0", " ")


def wrapped_height(label):
    probe = CoreLabel(
        text=label.text,
        font_size=label.font_size,
        bold=label.bold,
        halign=label.halign,
        text_size=(label.width, None),
    )
    probe.refresh()
    return probe.texture.size[1]


def assert_label_fits(label):
    assert "".join(rendered_text(label).split()) == "".join(label.text.split())
    assert wrapped_height(label) <= label.height + 1
    assert label.texture_size[0] <= label.width + 1
    assert label.texture_size[1] <= label.height + 1


def assert_label_inside_popup(popup, label):
    _, bottom = label.to_window(label.x, label.y)
    assert bottom >= popup.y - 1
    assert bottom + label.height <= popup.y + popup.height + 1


def assert_popup_wraps_content(popup, content):
    assert abs(content.height - content.minimum_height) <= 1
    assert abs(popup.height - content.height) <= 1


def assert_popup_in_window(popup, size):
    assert tuple(Window.size) == tuple(size)
    assert popup.width <= size[0]
    assert popup.height <= size[1]
    assert popup.x >= 0
    assert popup.y >= 0
    assert popup.x + popup.width <= size[0] + 1
    assert popup.y + popup.height <= size[1] + 1


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(800, 480), (1280, 800)])
@pytest.mark.parametrize("question", CONFIRMATION_QUESTIONS)
async def test_confirmation_popup_shows_full_question(
    app_with_nothing, restore_window_size, size, question
):
    await set_window_size(size)

    popup = RemoveConfirmationPopup(question, "Remove")
    popup.open()
    await settle()

    label = popup.ids.question_label
    assert_label_fits(label)
    assert_label_inside_popup(popup, label)
    assert_popup_wraps_content(popup, popup.ids.removeConfirmationContent)
    assert_popup_in_window(popup, size)
    assert popup.ids.remove_button.y >= popup.y

    popup.dismiss(animation=False)
    await settle()


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(800, 480), (1280, 800)])
@pytest.mark.parametrize("action", ["reboot", "shutdown", "restart_application"])
async def test_power_confirmation_popup_renders_full_text(
    app_with_nothing, restore_window_size, size, action
):
    await set_window_size(size)
    controller = PowerController(
        powerService=_FakePowerService(), restartCallback=lambda: None
    )

    getattr(controller, action)()
    await settle()

    popups = [
        child for child in Window.children if isinstance(child, RemoveConfirmationPopup)
    ]
    assert len(popups) == 1
    label = popups[0].ids.question_label
    assert_label_fits(label)
    assert_label_inside_popup(popups[0], label)
    assert_popup_wraps_content(popups[0], popups[0].ids.removeConfirmationContent)
    assert_popup_in_window(popups[0], size)

    popups[0].dismiss(animation=False)
    await settle()


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(800, 480), (1280, 800)])
@pytest.mark.parametrize(
    "first,last",
    [
        ("Anna", "Andersson"),
        ("Alexander Maximilian", "Andersson-Lindqvist"),
        ("Maximilian-Alexander", "Andersson-Lindqvist-Svensson"),
    ],
)
@pytest.mark.parametrize(
    "change_type",
    [
        LinkCardConfirmationPopup.NEW_CARD,
        LinkCardConfirmationPopup.EXISTING_CARD,
    ],
)
async def test_link_card_confirmation_popup_fits_patron_name(
    app_with_nothing, restore_window_size, size, first, last, change_type
):
    await set_window_size(size)

    popup = LinkCardConfirmationPopup(
        patron_to_edit=UserData(1, first, last, "12345", Credits("50.00")),
        change_type=change_type,
    )
    popup.open()
    await settle()

    for label in (popup.ids.title, popup.ids.question):
        assert_label_fits(label)
        assert_label_inside_popup(popup, label)
    assert_popup_wraps_content(popup, popup.ids.linkCardConfirmationContent)
    assert_popup_in_window(popup, size)

    popup.dismiss(animation=False)
    await settle()


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(800, 480), (1280, 800)])
@pytest.mark.parametrize(
    "won_item",
    [
        "Chips",
        "Chocolate Chip Cookie Dough Protein Bar",
        LONG_SNACK_NAME,
    ],
)
async def test_win_popup_fits_won_snack_name(
    app_with_nothing, restore_window_size, size, won_item
):
    await set_window_size(size)

    popup = WinPopup(won_item=won_item, size=(Window.width / 1.5, Window.height / 2))
    popup.open()
    await wait_for(
        lambda: popup.ids.particle_emitter.number_of_particles == 800,
        message="win popup appear animation never completed",
    )
    await settle()

    label = popup.ids.won_item_label
    assert_label_fits(label)
    assert label.font_size <= label.width / 18
    assert_label_inside_popup(popup, label)
    assert_popup_in_window(popup, size)

    popup.dismiss(animation=False)
    await settle()


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(800, 480), (480, 800)])
async def test_wifi_password_popup_title_fits_long_ssid(
    app_with_nothing, restore_window_size, size
):
    await set_window_size(size)

    popup = WifiPasswordPopup(
        ssid="AVeryLongGuestNetworkName12345678", on_connect=lambda *_args: None
    )
    popup.open()
    await settle()

    assert_label_fits(popup.ids.ssidLabel)
    assert_label_inside_popup(popup, popup.ids.ssidLabel)
    assert_popup_in_window(popup, size)

    popup.dismiss(animation=False)
    await settle()


@pytest.mark.asyncio
async def test_confirmation_popup_refits_when_window_resizes(
    app_with_nothing, restore_window_size
):
    await set_window_size((800, 480))
    popup = RemoveConfirmationPopup(LONG_QUESTION, "Remove")
    popup.open()
    await settle()
    assert_label_fits(popup.ids.question_label)
    assert_popup_in_window(popup, (800, 480))

    await set_window_size((480, 800))
    await settle()
    assert_label_fits(popup.ids.question_label)
    assert_label_inside_popup(popup, popup.ids.question_label)
    assert_popup_wraps_content(popup, popup.ids.removeConfirmationContent)
    assert_popup_in_window(popup, (480, 800))

    await set_window_size((1280, 800))
    await settle()
    assert_label_fits(popup.ids.question_label)
    assert_popup_in_window(popup, (1280, 800))

    popup.dismiss(animation=False)
    await settle()


@pytest.mark.asyncio
async def test_confirmation_popup_grows_when_question_changes(
    app_with_nothing, restore_window_size
):
    await set_window_size((800, 480))
    popup = RemoveConfirmationPopup("Are you sure you want to remove Anna?", "Remove")
    popup.open()
    await settle()
    short_height = popup.height

    popup.ids.question_label.text = LONG_QUESTION
    await settle()
    assert_label_fits(popup.ids.question_label)
    assert popup.height > short_height
    assert_popup_wraps_content(popup, popup.ids.removeConfirmationContent)
    assert_popup_in_window(popup, (800, 480))

    popup.dismiss(animation=False)
    await settle()


def test_fit_wrapped_font_size_keeps_short_text_at_max():
    assert fit_wrapped_font_size("You won: \nChips", 533, 90, 29.6) == 29.6
    assert fit_wrapped_font_size("You won: \nChips", 10, 90, 0) == 0


def test_fit_wrapped_font_size_shrinks_long_text():
    fitted = fit_wrapped_font_size(f"You won: \n{LONG_SNACK_NAME}", 533, 90, 29.6)
    assert 1 < fitted < 29.6
