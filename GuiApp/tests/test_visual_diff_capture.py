"""Capture app screenshots for the visual diff dashboard.

Set VISUAL_DIFF_OUT to a directory to run this test; the regular suite skips it.
Screens are entered directly without tapping so no transient popup state leaks
into the captures, and animated images are frozen on their first frame.
"""

# pylint: disable=redefined-outer-name,protected-access

import json
import os
from pathlib import Path

import pytest
from app_types import Credits
from kivy.core.window import Window
from kivy.uix.image import Image as KivyImage
from tests.helpers import wait_frames

OUT_ENV = "VISUAL_DIFF_OUT"
WINDOW_SIZE = (800, 480)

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

pytestmark = pytest.mark.skipif(
    not os.environ.get(OUT_ENV), reason="VISUAL_DIFF_OUT is not set"
)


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


async def capture_screen(app, screen_name, out_dir, screen_id):
    """Enter a screen, wait for it to render and save its PNG."""
    screen_manager = app.screenManager
    screen_manager.transitionToScreen(screen_name)
    await wait_frames(12)
    assert screen_manager.current == screen_name, f"could not enter {screen_name}"

    target = out_dir / f"{screen_id}.png"
    for stale in out_dir.glob(f"{screen_id}0*.png"):
        stale.unlink()
    Window.screenshot(str(out_dir / f"{screen_id}.png"))
    shots = sorted(out_dir.glob(f"{screen_id}0*.png"))
    assert shots, f"no screenshot written for {screen_name}"
    target.unlink(missing_ok=True)
    shots[-1].replace(target)
    assert target.is_file(), f"missing screenshot for {screen_name}"


def manifest_entry(screen_id, screen_name, display_name):
    return {
        "id": screen_id,
        "key": screen_name,
        "name": display_name,
        "file": f"{screen_id}.png",
    }


@pytest.mark.asyncio
async def test_capture_visual_diff_screens(app, log_dir):
    out_dir = Path(os.environ[OUT_ENV])
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in out_dir.glob("*.png"):
        stale.unlink()
    (Path(log_dir) / "snackattack.log").write_bytes(SAMPLE_LOG.encode("utf-8"))

    Window.size = WINDOW_SIZE
    Window.rotation = 0
    await wait_frames(6)

    screen_manager = app.screenManager
    patrons = screen_manager.database.getAllPatrons()
    snacks = screen_manager.database.getAllSnacks()
    freeze_animated_images(screen_manager)

    manifest = []
    for screen_id, screen_name, display_name in SCREENS:
        if screen_name not in PUBLIC_SCREENS:
            continue
        await capture_screen(app, screen_name, out_dir, screen_id)
        manifest.append(manifest_entry(screen_id, screen_name, display_name))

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

    for screen_id, screen_name, display_name in SCREENS:
        if screen_name in PUBLIC_SCREENS:
            continue
        setup = contexts.get(screen_name)
        if setup:
            setup()
        await capture_screen(app, screen_name, out_dir, screen_id)
        manifest.append(manifest_entry(screen_id, screen_name, display_name))

    capture = {"window": list(WINDOW_SIZE), "screens": manifest}
    (out_dir / "capture.json").write_text(
        json.dumps(capture, indent=2) + "\n", encoding="utf-8"
    )
    print(f"CAPTURE_OK {len(manifest)} screens -> {out_dir}")
