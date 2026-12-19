"""Tests for the application log screen and its log line rows."""

# pylint: disable=duplicate-code,protected-access,redefined-outer-name
import logging

import pytest
from kivy.core.window import Window

import logger as app_logger
from tests.helpers import wait_frames, wait_for, wait_for_screen, wait_until_stable
from widgets.logLine import LogLine
from widgets.logScreen import LogScreen
from widgets.popups.removeConfirmationPopup import RemoveConfirmationPopup
from widgets.settingsManager import SettingName
from widgets.uiElements.buttons import PressButton

CLEAR_LOGS_QUESTION = (
    "Are you sure you want to clear all logs?\nThis action cannot be undone."
)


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


def find_clear_popup():
    return next(
        (
            child
            for child in Window.children
            if isinstance(child, RemoveConfirmationPopup)
        ),
        None,
    )


async def open_clear_logs_popup(screen):
    screen.ids.clearLogsButton.dispatch("on_release")
    await wait_until_stable(
        lambda: find_clear_popup() is not None and find_clear_popup().height,
        frames=2,
    )
    popup = find_clear_popup()
    assert popup is not None
    return popup


def press_button_with_text(popup, text):
    return next(
        widget
        for widget in popup.walk()
        if isinstance(widget, PressButton) and widget.text == text
    )


def log_line_rows(recycle_view):
    if not recycle_view.children:
        return []
    return [
        child
        for child in recycle_view.children[0].children
        if isinstance(child, LogLine)
    ]


def log_lines(*lines):
    return [{"log_text": line} for line in lines]


@pytest.fixture
def fake_log_dir(tmp_path, monkeypatch):
    """Point the logger module at an empty temporary log directory."""
    log_path = tmp_path / "logs"
    log_path.mkdir()
    monkeypatch.setattr(app_logger, "LOG_DIR", str(log_path))
    monkeypatch.setattr(app_logger, "LOG_FILE", str(log_path / "snackattack.log"))
    return log_path


@pytest.mark.asyncio
async def test_admin_log_option_opens_log_screen_with_existing_logs(app, fake_log_dir):
    (fake_log_dir / "snackattack.log").write_text(
        "alpha line\nbeta line\n", encoding="utf-8"
    )
    admin_screen = await open_admin_screen(app)
    assert admin_screen.ids.logOption.text == "Application logs"

    admin_screen.ids.logOption.dispatch("on_release")
    await wait_for_screen(app.screenManager, "logScreen")

    screen = app.screenManager.current_screen
    assert isinstance(screen, LogScreen)
    assert screen.ids.header.page_name == "Application logs"
    assert screen.ids.logRecycleView.data == log_lines(
        "===== snackattack.log =====",
        "alpha line",
        "beta line",
    )
    assert screen.ids.logRecycleView.scroll_y == 0


@pytest.mark.asyncio
async def test_log_screen_back_button_returns_to_admin_screen(app, fake_log_dir):
    screen = await open_log_screen(app)

    screen.ids.header.ids.backButton.dispatch("on_release")
    await wait_for_screen(app.screenManager, "adminScreen")

    assert app.screenManager.current_screen is app.screenManager.get_screen(
        "adminScreen"
    )
    assert app.screenManager.transition.direction == "right"


@pytest.mark.asyncio
async def test_log_screen_shows_message_when_no_log_files_exist(app, fake_log_dir):
    screen = await open_log_screen(app)
    assert screen.ids.logRecycleView.data == log_lines("No log files found.")

    (fake_log_dir / "snackattack.log").write_text("one\ntwo\n", encoding="utf-8")
    screen.refresh_logs()

    assert screen.ids.logRecycleView.data == log_lines(
        "===== snackattack.log =====",
        "one",
        "two",
    )


@pytest.mark.asyncio
async def test_refresh_logs_keeps_only_last_5000_lines(app, fake_log_dir, monkeypatch):
    screen = await open_log_screen(app)
    recycle_view = screen.ids.logRecycleView
    lines = [f"line {index}" for index in range(5005)]
    monkeypatch.setattr(app_logger, "collect_all_logs", lambda: "\n".join(lines))
    recycle_view.scroll_y = 0.5

    screen.refresh_logs()

    assert recycle_view.scroll_y == 0
    assert len(recycle_view.data) == 5000
    assert recycle_view.data[0] == {"log_text": "line 5"}
    assert recycle_view.data[-1] == {"log_text": "line 5004"}


@pytest.mark.asyncio
async def test_clear_logs_duplicate_taps_open_single_popup(app, fake_log_dir):
    screen = await open_log_screen(app)

    screen.ids.clearLogsButton.dispatch("on_release")
    screen.ids.clearLogsButton.dispatch("on_release")
    await wait_until_stable(
        lambda: find_clear_popup() is not None and find_clear_popup().height,
        frames=2,
    )

    popups = [
        child for child in Window.children if isinstance(child, RemoveConfirmationPopup)
    ]
    assert len(popups) == 1

    press_button_with_text(popups[0], "Cancel").dispatch("on_release")
    await wait_for(lambda: popups[0].parent is None, message="popup was not dismissed")
    assert find_clear_popup() is None

    await open_clear_logs_popup(screen)
    assert find_clear_popup() is not None
    press_button_with_text(find_clear_popup(), "Cancel").dispatch("on_release")
    await wait_for(
        lambda: find_clear_popup() is None, message="second popup was not dismissed"
    )


@pytest.mark.asyncio
async def test_clear_logs_cancel_keeps_files_and_rows(app, fake_log_dir):
    log_file = fake_log_dir / "snackattack.log"
    log_file.write_text("keep me\n", encoding="utf-8")
    screen = await open_log_screen(app)
    recycle_view = screen.ids.logRecycleView
    rows_before = list(recycle_view.data)

    popup = await open_clear_logs_popup(screen)
    assert popup.ids.question_label.text == CLEAR_LOGS_QUESTION
    assert popup.ids.remove_button.text == "Clear"

    press_button_with_text(popup, "Cancel").dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")

    assert find_clear_popup() is None
    assert log_file.read_text(encoding="utf-8") == "keep me\n"
    assert recycle_view.data == rows_before
    assert app.screenManager.current == "logScreen"


@pytest.mark.asyncio
async def test_clear_logs_confirm_truncates_files_and_refreshes(
    app, fake_log_dir, caplog
):
    main_log = fake_log_dir / "snackattack.log"
    backup_log = fake_log_dir / "snackattack.log.1"
    other_log = fake_log_dir / "other.txt"
    main_log.write_text("main log line\n", encoding="utf-8")
    backup_log.write_text("backup log line\n", encoding="utf-8")
    other_log.write_text("unrelated\n", encoding="utf-8")
    screen = await open_log_screen(app)
    recycle_view = screen.ids.logRecycleView
    assert {"log_text": "main log line"} in recycle_view.data

    popup = await open_clear_logs_popup(screen)
    with caplog.at_level(logging.INFO, logger="widgets.logScreen"):
        popup.ids.remove_button.dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")

    assert main_log.read_text(encoding="utf-8") == ""
    assert backup_log.read_text(encoding="utf-8") == ""
    assert other_log.read_text(encoding="utf-8") == "unrelated\n"
    assert "Cleared 2 log files" in caplog.messages
    assert {"log_text": "===== snackattack.log ====="} in recycle_view.data
    assert {"log_text": "===== snackattack.log.1 ====="} in recycle_view.data
    assert all("log line" not in row["log_text"] for row in recycle_view.data)


@pytest.mark.asyncio
async def test_clear_logs_reports_entries_that_cannot_be_cleared(
    app, fake_log_dir, caplog
):
    good_log = fake_log_dir / "snackattack.log"
    good_log.write_text("good log line\n", encoding="utf-8")
    # Opening a directory for writing raises OSError on every platform.
    blocked_entry = fake_log_dir / "snackattack.log.backup"
    blocked_entry.mkdir()
    screen = await open_log_screen(app)

    popup = await open_clear_logs_popup(screen)
    with caplog.at_level(logging.INFO, logger="widgets.logScreen"):
        popup.ids.remove_button.dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="popup was not dismissed")

    assert good_log.read_text(encoding="utf-8") == ""
    assert blocked_entry.is_dir()
    assert "Cleared 1 log files" in caplog.messages
    assert any(
        message.startswith("Failed to clear snackattack.log.backup: ")
        for message in caplog.messages
    )


@pytest.mark.asyncio
async def test_log_line_refresh_view_attrs_sets_text_and_height(app):
    line = LogLine()
    assert line.height == 20
    assert line.ids.logLabel.text == ""

    line.refresh_view_attrs(None, 0, {"log_text": "hello"})

    assert line.ids.logLabel.text == "hello"
    assert line._height_set is False
    await wait_for(lambda: line._height_set, message="log line height was not set")
    assert line.height == line.ids.logLabel.texture_size[1] + 2
    assert line.height > 20


@pytest.mark.asyncio
async def test_log_line_grows_for_multiline_text(app):
    line = LogLine()
    multiline_text = "\n".join(f"traceback line {index}" for index in range(6))

    line.refresh_view_attrs(None, 0, {"log_text": multiline_text})

    await wait_for(lambda: line._height_set, message="log line height was not set")
    assert line.height == line.ids.logLabel.texture_size[1] + 2
    assert line.height > 20 * 2


@pytest.mark.asyncio
async def test_log_line_resets_to_minimum_height_for_missing_text(app):
    line = LogLine()
    line.refresh_view_attrs(None, 0, {"log_text": "some text"})
    await wait_for(lambda: line._height_set, message="log line height was not set")
    assert line.height > 20

    line.refresh_view_attrs(None, 0, {})

    assert line.ids.logLabel.text == ""
    assert line._height_set is False
    await wait_for(lambda: line._height_set, message="log line height was not set")
    assert line.height == 20


@pytest.mark.asyncio
async def test_log_line_set_height_runs_once_per_refresh(app):
    line = LogLine()
    line.refresh_view_attrs(None, 0, {"log_text": "short"})
    await wait_for(lambda: line._height_set, message="log line height was not set")
    height_after_first_pass = line.height

    line.ids.logLabel.text = "word " * 200
    await wait_frames(2)
    assert line.ids.logLabel.texture_size[1] + 2 > height_after_first_pass

    line._set_height(0)

    assert line._height_set is True
    assert line.height == height_after_first_pass


@pytest.mark.asyncio
async def test_log_recycleview_renders_log_lines_with_fitted_heights(app, fake_log_dir):
    long_line = "word " * 120
    (fake_log_dir / "snackattack.log").write_text(
        f"short\n{long_line}\n", encoding="utf-8"
    )
    screen = await open_log_screen(app)
    recycle_view = screen.ids.logRecycleView

    await wait_for(
        lambda: log_line_rows(recycle_view)
        and all(row._height_set for row in log_line_rows(recycle_view)),
        message="log rows were not rendered",
    )

    rows_by_text = {row.ids.logLabel.text: row for row in log_line_rows(recycle_view)}
    assert set(rows_by_text) == {"===== snackattack.log =====", "short", long_line}
    short_row = rows_by_text["short"]
    long_row = rows_by_text[long_line]
    assert short_row.height == short_row.ids.logLabel.texture_size[1] + 2
    assert long_row.height == long_row.ids.logLabel.texture_size[1] + 2
    assert long_row.height > short_row.height
