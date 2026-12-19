"""Capture app screenshots for the visual diff dashboard.

Set VISUAL_DIFF_OUT to a directory to run this test; the regular suite skips it.
Screens are entered directly without tapping so no transient popup state leaks
into the captures, and animated images are frozen on their first frame. Popups
are captured over a plain backdrop so popup changes are isolated from screen
changes. Dynamic popups (live clock, Wi-Fi scan, system info) and animated
popups (credits counter, progress spinner) are intentionally not captured.
"""

# pylint: disable=redefined-outer-name,protected-access

import json
import os
from datetime import datetime
from pathlib import Path

import pytest
from app_types import (
    Credits,
    HistoryData,
    SnackData,
    TransactionType,
    UserData,
    presentableFullName,
)
from backup import BackupInfo
from device_settings import DeviceSettings
from kivy.animation import Animation
from kivy.core.window import Window
from kivy.factory import Factory
from kivy.graphics import Color, Rectangle
from kivy.uix.image import Image as KivyImage
from kivy.uix.modalview import ModalView
from kivy.uix.screenmanager import Screen
from tests.helpers import wait_for, wait_frames
from widgets.deviceSettingsSection import (
    OrientationPickerPopup,
    TouchCalibrationPopup,
    TouchTestPopup,
)
from widgets.popups.addedSnackPricePopup import AddedSnackPricePopup
from widgets.popups.backupSelectionPopup import BackupSelectionPopup
from widgets.popups.createUserOrLinkCardPopup import CreateUserOrLinkCardPopup
from widgets.popups.devicePopups import (
    DeviceTextInputPopup,
    TimezonePickerPopup,
    WifiPasswordPopup,
)
from widgets.popups.editSummaryPopup import EditSummaryPopup
from widgets.popups.errorMessagePopup import ErrorMessagePopup
from widgets.popups.gambleSummaryPopup import GambleSummaryPopup
from widgets.popups.insufficientFundsPopup import InsufficientFundsPopup
from widgets.popups.linkCardConfirmationPopup import LinkCardConfirmationPopup
from widgets.popups.noPaymentMethodPopup import NoPaymentMethodPopup
from widgets.popups.purchaseSummaryPopup import PurchaseSummaryPopup
from widgets.popups.removalReasonPopup import RemovalReasonPopup
from widgets.popups.removeConfirmationPopup import RemoveConfirmationPopup
from widgets.popups.topUpSummaryPopup import TopUpSummaryPopup
from widgets.popups.WinPopup import WinPopup

OUT_ENV = "VISUAL_DIFF_OUT"
WINDOW_SIZE = (800, 480)
BACKDROP_SCREEN = "__visual_diff_backdrop__"

SCREENS = [
    ("splash", "splashScreen", "Splash"),
    ("login", "loginScreen", "Log in"),
    ("main-user-page", "mainUserPage", "Main user screen"),
    ("create-user", "createUserScreen", "Create user"),
    ("admin", "adminScreen", "Admin screen"),
    ("edit-snacks", "editSnacksScreen", "Edit snacks"),
    ("edit-users", "editUsersScreen", "Edit users"),
    ("add-snack", "addSnackScreen", "Add snack"),
    ("top-up-amount", "topUpAmountScreen", "Top-up amount"),
    ("top-up-payment", "topUpPaymentScreen", "Top-up payment"),
    ("buy", "buyScreen", "Buy screen"),
    ("edit-user", "editUserScreen", "Edit user"),
    ("history", "historyScreen", "History"),
    ("edit-snack", "editSnackScreen", "Edit snack"),
    ("edit-system-settings", "editSystemSettingsScreen", "System settings"),
    ("link-card", "linkCardScreen", "Link card"),
    ("wheel-of-snacks", "wheelOfSnacksScreen", "Wheel of Snacks"),
    ("profile", "profileScreen", "Profile"),
    ("user-statistics", "userStatisticsScreen", "User statistics"),
    ("store-statistics", "storeStatsScreen", "Store statistics"),
    ("application-logs", "logScreen", "Application logs"),
]

PUBLIC_SCREENS = ("splashScreen", "loginScreen")

SAMPLE_LOG = (
    "\n".join(
        [
            "[2026-01-05 09:00:01] INFO     [main] Application starting",
            "[2026-01-05 09:00:01] INFO     [main] Display size: (800, 480)",
            "[2026-01-05 09:00:02] INFO     [main] Kivy app starting main loop",
            "[2026-01-05 09:00:05] INFO     [RFIDReader] RFID reader thread started",
            "[2026-01-05 09:01:12] INFO     [customScreenManager] User logged in: Anna Andersson (ID: 1)",
            "[2026-01-05 09:01:20] INFO     [customScreenManager] Screen transition: mainUserPage -> buyScreen",
            "[2026-01-05 09:01:43] INFO     [buyScreen] Purchase completed: 2 snack(s), 42.00 credits",
            "[2026-01-05 09:02:05] INFO     [customScreenManager] Auto-logout triggered for Anna Andersson",
            "[2026-01-05 09:02:05] INFO     [customScreenManager] Screen transition: mainUserPage -> splashScreen",
            "[2026-01-05 09:05:30] INFO     [RFIDReader] RFID reader thread started",
            "[2026-01-05 09:05:38] INFO     [customScreenManager] User logged in: Erik Eriksson (ID: 2)",
            "[2026-01-05 09:06:01] INFO     [topUpPaymentScreen] Top-up succeeded: patronId=2 amount=100.00",
            "[2026-01-05 09:07:15] INFO     [customScreenManager] User logged out: Erik Eriksson (ID: 2)",
            "[2026-01-05 09:10:02] INFO     [RFIDReader] RFID reader thread started",
            "[2026-01-05 09:10:09] WARNING  [customScreenManager] Login failed: no patron found for ID 1234",
            "[2026-01-05 09:12:44] INFO     [logScreen] Log screen refreshed (16 lines)",
            "[2026-01-05 09:15:00] INFO     [device.updater] Update check complete: up to date",
        ]
    )
    + "\n"
)

LONG_SNACK_NAME = (
    "Extra Crunchy Peanut Butter and Chocolate Chunk Cookie Family Size Pack"
)
WIN_SNACK_NAME = "Chocolate Chip Cookie Dough Protein Bar"
LONG_SSID = "AVeryLongGuestNetworkName12345678"
LONG_PATRON = UserData(
    patronId=1,
    firstName="Maximilian-Alexander",
    lastName="Andersson-Lindqvist-Svensson",
    employeeID="987654321",
    totalCredits=Credits("11.00"),
)
FIXED_DATE = datetime(2026, 1, 5, 9, 1, 43)
TIMEZONES = [
    "Europe/Stockholm",
    "Europe/Oslo",
    "America/New_York",
    "Asia/Tokyo",
    "Australia/Sydney",
    "Pacific/Auckland",
]

pytestmark = pytest.mark.skipif(
    not os.environ.get(OUT_ENV), reason="VISUAL_DIFF_OUT is not set"
)


def _remove_confirmation(question, button=None):
    if button is None:
        return RemoveConfirmationPopup(question_text=question)
    return RemoveConfirmationPopup(
        question_text=question, custom_remove_button_text=button
    )


def _history_history(history_type, before, after, items):
    return HistoryData(
        transactionId=1,
        transactionType=history_type,
        transactionDate=FIXED_DATE,
        amountBeforeTransaction=Credits(before),
        amountAfterTransaction=Credits(after),
        transactionItems=items,
    )


def _win_popup(_app, _tmp):
    popup = WinPopup(won_item=WIN_SNACK_NAME)
    # Particle burst positions are random, so only the animation's completion
    # callback runs (the fitted font is computed there). A linear curve reaches
    # the final size only at animation end; the out_back curve overshoots.
    popup.ids.particle_emitter.emit_burst = lambda *args, **kwargs: None
    animation = Animation(size=(400, 200), duration=0.1, t="linear")
    animation.bind(on_complete=popup.on_animation_complete)
    popup.appearAnimation = animation
    popup._vdiff_ready = lambda: (
        popup.width >= 399.99
        and popup.height >= 199.99
        and not getattr(popup, "_animating", False)
    )
    return popup


def _backup_selection(_app, _tmp):
    backups = [
        BackupInfo(
            archive_path="snackattack-backup-20261217-115100.zip",
            created_at="2026-12-17T11:51:00",
            app_version="0.1.0",
            schema_version=3,
            counts={"Patrons": 3, "Snacks": 5, "Transactions": 42},
        ),
        BackupInfo(
            archive_path="snackattack-backup-20261210-083000.zip",
            created_at="2026-12-10T08:30:00",
            app_version="0.1.0",
            schema_version=3,
            counts={"Patrons": 2, "Snacks": 4, "Transactions": 30},
        ),
    ]
    return BackupSelectionPopup(backups=backups)


def _touch_calibration(_app, tmp_path):
    settings = DeviceSettings(str(Path(tmp_path) / "device_settings.json"))
    return TouchCalibrationPopup(deviceSettings=settings, rotation=0)


def _timezone_picker(_app, _tmp):
    return TimezonePickerPopup(
        timezones=TIMEZONES, current="Europe/Stockholm", on_select=lambda zone: None
    )


def _device_text_input(_app, _tmp):
    return DeviceTextInputPopup(
        title="Search city or region",
        value="Stockholm",
        hint_text="Enter a city or region",
        submit_text="Search",
    )


POPUP_VIEWS = [
    (
        "popup-confirm-reboot",
        "Popup: Reboot confirmation",
        lambda app, tmp: _remove_confirmation(
            "Reboot the device?\nThe app will be unavailable for a moment.", "Reboot"
        ),
    ),
    (
        "popup-confirm-shutdown",
        "Popup: Shutdown confirmation",
        lambda app, tmp: _remove_confirmation(
            "Shut down the device?\nPower it off only after the screen turns off.",
            "Shut down",
        ),
    ),
    (
        "popup-confirm-restart-app",
        "Popup: Restart application confirmation",
        lambda app, tmp: _remove_confirmation("Restart the application?", "Restart"),
    ),
    (
        "popup-confirm-restore-backup",
        "Popup: Restore backup confirmation",
        lambda app, tmp: _remove_confirmation(
            "Restore the backup from 2026-12-17 11:51?\n"
            "All current store data will be replaced.",
            "Restore",
        ),
    ),
    (
        "popup-confirm-clear-history",
        "Popup: Clear history confirmation",
        lambda app, tmp: _remove_confirmation(
            "Are you sure you want to clear all history? This action cannot be undone.",
            "Clear",
        ),
    ),
    (
        "popup-confirm-clear-logs",
        "Popup: Clear logs confirmation",
        lambda app, tmp: _remove_confirmation(
            "Are you sure you want to clear all logs?\nThis action cannot be undone.",
            "Clear",
        ),
    ),
    (
        "popup-confirm-remove-user",
        "Popup: Remove user confirmation",
        lambda app, tmp: _remove_confirmation("Are you sure you want to remove Anna?"),
    ),
    (
        "popup-confirm-remove-snack",
        "Popup: Remove snack confirmation",
        lambda app, tmp: _remove_confirmation(
            f"Are you sure you want to remove {LONG_SNACK_NAME}?"
        ),
    ),
    (
        "popup-confirm-forget-wifi",
        "Popup: Forget Wi-Fi confirmation",
        lambda app, tmp: _remove_confirmation(
            f"Forget Wi-Fi network '{LONG_SSID}'?", "Forget"
        ),
    ),
    (
        "popup-link-card-new",
        "Popup: Link card (new card)",
        lambda app, tmp: LinkCardConfirmationPopup(
            patron_to_edit=LONG_PATRON,
            change_type=LinkCardConfirmationPopup.NEW_CARD,
        ),
    ),
    (
        "popup-link-card-existing",
        "Popup: Link card (change card)",
        lambda app, tmp: LinkCardConfirmationPopup(
            patron_to_edit=LONG_PATRON,
            change_type=LinkCardConfirmationPopup.EXISTING_CARD,
        ),
    ),
    ("popup-win", "Popup: Win snack", _win_popup),
    (
        "popup-wifi-password",
        "Popup: Wi-Fi password",
        lambda app, tmp: WifiPasswordPopup(
            ssid=LONG_SSID, on_connect=lambda ssid, password: None
        ),
    ),
    (
        "popup-wifi-password-portrait",
        "Popup: Wi-Fi password (portrait)",
        lambda app, tmp: WifiPasswordPopup(
            ssid=LONG_SSID, on_connect=lambda ssid, password: None
        ),
    ),
    (
        "popup-error-message",
        "Popup: Error message",
        lambda app, tmp: ErrorMessagePopup(
            errorMessage=(
                "Card ID is already used by "
                + presentableFullName("Annabelle", "Montgomery-Wellington")
            )
        ),
    ),
    (
        "popup-added-snack-price",
        "Popup: Added snack price",
        lambda app, tmp: AddedSnackPricePopup(),
    ),
    (
        "popup-purchase-summary",
        "Popup: Purchase summary",
        lambda app, tmp: PurchaseSummaryPopup(
            historyData=_history_history(
                TransactionType.PURCHASE,
                "100.00",
                "57.50",
                [
                    SnackData(
                        1,
                        "Chocolate Chip Cookie Dough Protein Bar",
                        2,
                        "",
                        Credits("15.00"),
                    ),
                    SnackData(2, "Salted Caramel Popcorn", 1, "", Credits("12.50")),
                ],
            )
        ),
    ),
    (
        "popup-top-up-summary",
        "Popup: Top-up summary",
        lambda app, tmp: TopUpSummaryPopup(
            historyData=_history_history(TransactionType.TOP_UP, "57.50", "157.50", [])
        ),
    ),
    (
        "popup-edit-summary",
        "Popup: Edit summary",
        lambda app, tmp: EditSummaryPopup(
            historyData=_history_history(TransactionType.EDIT, "157.50", "161.50", [])
        ),
    ),
    (
        "popup-gamble-summary",
        "Popup: Gamble summary",
        lambda app, tmp: GambleSummaryPopup(
            historyData=_history_history(
                TransactionType.GAMBLE,
                "50.00",
                "40.00",
                [
                    SnackData(
                        1,
                        "Chocolate Chip Cookie Dough Protein Bar",
                        1,
                        "",
                        Credits("15.00"),
                    )
                ],
            )
        ),
    ),
    (
        "popup-removal-reason",
        "Popup: Removal reason",
        lambda app, tmp: RemovalReasonPopup(),
    ),
    (
        "popup-insufficient-funds",
        "Popup: Insufficient funds",
        lambda app, tmp: InsufficientFundsPopup(
            screen_manager=app.screenManager, credits_needed=Credits("15.00")
        ),
    ),
    (
        "popup-no-payment-method",
        "Popup: Payment method not configured",
        lambda app, tmp: NoPaymentMethodPopup(screen_manager=app.screenManager),
    ),
    (
        "popup-about",
        "Popup: About",
        lambda app, tmp: Factory.AboutPopup(),
    ),
    (
        "popup-create-user-or-link-card",
        "Popup: Create user or link card",
        lambda app, tmp: CreateUserOrLinkCardPopup(
            screenManager=app.screenManager, readCard="0001234567"
        ),
    ),
    ("popup-backup-selection", "Popup: Backup selection", _backup_selection),
    ("popup-device-text-input", "Popup: Device text input", _device_text_input),
    ("popup-timezone-picker", "Popup: Timezone picker", _timezone_picker),
    (
        "popup-orientation-picker",
        "Popup: Orientation picker",
        lambda app, tmp: OrientationPickerPopup(current=180, touchAvailable=True),
    ),
    ("popup-touch-calibration", "Popup: Touch calibration", _touch_calibration),
    (
        "popup-touch-test",
        "Popup: Touch test",
        lambda app, tmp: TouchTestPopup(),
    ),
]

# Views captured at a different window size; some popups only wrap at narrower
# widths (portrait panel orientation).
POPUP_WINDOW_SIZES = {
    "popup-wifi-password-portrait": (480, 800),
}


def freeze_animated_images(root):
    """Stop animated GIFs on their first frame so captures stay deterministic."""
    for widget in root.walk():
        if not isinstance(widget, KivyImage):
            continue
        if not str(widget.source or "").lower().endswith(".gif"):
            continue
        widget.anim_delay = -1
        core = widget._coreimage
        if core is None or not getattr(core, "anim_available", False):
            continue
        core.anim_reset(False)
        core._anim_index = 0
        core._anim()


def pin_device_settings(app):
    """Fix the settings screen's orientation row to the fresh-checkout default.

    A local gitignored device_settings.json would otherwise show up as a diff
    between checkouts (the kiosk default is 180 degrees).
    """
    screen = app.screenManager.get_screen("editSystemSettingsScreen")
    for widget in screen.walk():
        if getattr(widget, "optionName", None) == "Screen orientation":
            widget.ids.button.text = "180°"
            break


def save_screenshot(out_dir, view_id):
    """Save the window content for one view as <view_id>.png."""
    target = out_dir / f"{view_id}.png"
    for stale in out_dir.glob(f"{view_id}0*.png"):
        stale.unlink()
    Window.screenshot(str(out_dir / f"{view_id}.png"))
    shots = sorted(out_dir.glob(f"{view_id}0*.png"))
    assert shots, f"no screenshot written for {view_id}"
    target.unlink(missing_ok=True)
    shots[-1].replace(target)
    assert target.is_file(), f"missing screenshot for {view_id}"


async def capture_screen(app, out_dir, screen_name, view_id):
    """Enter a screen, wait for it to render and save its PNG."""
    screen_manager = app.screenManager
    screen_manager.transitionToScreen(screen_name)
    await wait_frames(12)
    assert screen_manager.current == screen_name, f"could not enter {screen_name}"
    save_screenshot(out_dir, view_id)


def ensure_backdrop(app):
    """Add a plain screen so popups render over a constant background."""
    screen_manager = app.screenManager
    for screen in screen_manager.screens:
        if screen.name == BACKDROP_SCREEN:
            return
    backdrop = Screen(name=BACKDROP_SCREEN)
    with backdrop.canvas.before:
        Color(*app.colors["background"])
        rect = Rectangle(pos=backdrop.pos, size=backdrop.size)
    backdrop.bind(
        pos=lambda _widget, value: setattr(rect, "pos", value),
        size=lambda _widget, value: setattr(rect, "size", value),
    )
    screen_manager.add_widget(backdrop)


def close_popup(popup):
    if isinstance(popup, ModalView):
        popup.dismiss(animation=False, force=True)
    else:
        popup.dismiss()


async def capture_popup(app, out_dir, view_id, builder, tmp_path, size=WINDOW_SIZE):
    """Show one popup over the backdrop, save its PNG and close it."""
    screen_manager = app.screenManager
    screen_manager.transitionToScreen(BACKDROP_SCREEN)
    if tuple(Window.size) != tuple(size):
        Window.size = size
        Window.rotation = 0
    await wait_frames(10)
    popup = builder(app, tmp_path)
    # The fade-in animation would make the dim overlay's alpha depend on timing.
    popup.open(animation=False)
    ready = getattr(popup, "_vdiff_ready", None)
    if ready is not None:
        await wait_for(ready, message=f"{view_id} did not settle")
        await wait_frames(4)
    else:
        await wait_frames(14)
    save_screenshot(out_dir, view_id)
    close_popup(popup)
    await wait_frames(4)
    if tuple(size) != WINDOW_SIZE:
        Window.size = WINDOW_SIZE
        Window.rotation = 0
        await wait_frames(10)


def manifest_entry(view_id, screen_name, display_name, group=None):
    entry = {
        "id": view_id,
        "key": screen_name,
        "name": display_name,
        "file": f"{view_id}.png",
    }
    if group:
        entry["group"] = group
    return entry


async def capture_screens(app, out_dir):
    screen_manager = app.screenManager
    patrons = screen_manager.database.getAllPatrons()
    snacks = screen_manager.database.getAllSnacks()

    manifest = []
    for view_id, screen_name, display_name in SCREENS:
        if screen_name not in PUBLIC_SCREENS:
            continue
        await capture_screen(app, out_dir, screen_name, view_id)
        manifest.append(manifest_entry(view_id, screen_name, display_name))

    screen_manager.login(patrons[0].patronId)

    def set_amount():
        screen_manager.get_screen("topUpPaymentScreen").amount_to_be_payed = Credits(
            "100.00"
        )

    contexts = {
        "editUserScreen": lambda: setattr(
            screen_manager.get_screen("editUserScreen"), "user_to_edit", patrons[1]
        ),
        "editSnackScreen": lambda: setattr(
            screen_manager.get_screen("editSnackScreen"), "snack_to_edit", snacks[0]
        ),
        "topUpPaymentScreen": set_amount,
    }

    for view_id, screen_name, display_name in SCREENS:
        if screen_name in PUBLIC_SCREENS:
            continue
        setup = contexts.get(screen_name)
        if setup:
            setup()
        await capture_screen(app, out_dir, screen_name, view_id)
        manifest.append(manifest_entry(view_id, screen_name, display_name))
    return manifest


async def capture_popups(app, out_dir, tmp_path):
    ensure_backdrop(app)
    manifest = []
    for view_id, display_name, builder in POPUP_VIEWS:
        size = POPUP_WINDOW_SIZES.get(view_id, WINDOW_SIZE)
        await capture_popup(app, out_dir, view_id, builder, tmp_path, size)
        manifest.append(manifest_entry(view_id, view_id, display_name, group="popup"))
    return manifest


@pytest.mark.asyncio
async def test_capture_visual_diff_screens(app, log_dir, tmp_path):
    out_dir = Path(os.environ[OUT_ENV])
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in out_dir.glob("*.png"):
        stale.unlink()
    (Path(log_dir) / "snackattack.log").write_bytes(SAMPLE_LOG.encode("utf-8"))

    Window.size = WINDOW_SIZE
    Window.rotation = 0
    await wait_frames(6)
    freeze_animated_images(app.screenManager)
    pin_device_settings(app)

    manifest = await capture_screens(app, out_dir)
    manifest.extend(await capture_popups(app, out_dir, tmp_path))

    capture = {"window": list(WINDOW_SIZE), "screens": manifest}
    (out_dir / "capture.json").write_text(
        json.dumps(capture, indent=2) + "\n", encoding="utf-8"
    )
    print(f"CAPTURE_OK {len(manifest)} views -> {out_dir}")
