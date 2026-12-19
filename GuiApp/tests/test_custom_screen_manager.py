"""Tests for CustomScreenManager lifecycle, touch dedup and widget management."""

# pylint: disable=protected-access,redefined-outer-name

import gc
import logging
import weakref
from types import SimpleNamespace

import pytest
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.uix.screenmanager import Screen, ScreenManager, ScreenManagerException
from kivy.uix.widget import Widget

from device import touch as touch_module
from tests.helpers import wait_for, wait_for_screen
from widgets import customScreenManager as csm_module
from widgets.customScreenManager import CustomScreenManager
from widgets.popups.noPaymentMethodPopup import NoPaymentMethodPopup
from widgets.settingsManager import SettingName, SettingsManager


def _login_patron(app):
    """Log the second seeded patron in through the screen manager."""
    screen_manager = app.screenManager
    screen_manager.settingsManager.set_setting_value(
        SettingName.AUTO_LOGOUT_ON_IDLE_TIME, 600.0
    )
    patron_id = screen_manager.database.getPatronIdByCardId("123456789")
    screen_manager.login(patron_id)
    return screen_manager.getCurrentPatron()


def _no_payment_method_popups():
    return [
        child for child in Window.children if isinstance(child, NoPaymentMethodPopup)
    ]


def _install_test_touch_dedup(monkeypatch):
    """Install a fresh dedup handler around a recording original handler."""
    harness = SimpleNamespace(
        original_calls=[],
        reset_idle_calls=0,
        now=100.0,
        handler=None,
        state=None,
    )

    def fake_original(touch):
        harness.original_calls.append(touch)
        return "pass-through"

    class _StubScreenManager:
        @staticmethod
        def _reset_idle_timer():
            harness.reset_idle_calls += 1

    monkeypatch.setattr(Window, "on_touch_down", fake_original)
    monkeypatch.setattr(Window, "on_touch_move", fake_original)
    monkeypatch.setattr(Window, "on_touch_up", fake_original)
    monkeypatch.setattr(touch_module, "_touch_dedup_installed", False)
    monkeypatch.setattr(
        touch_module, "_touch_dedup_state", {"time": 0.0, "pos": (0.0, 0.0)}
    )
    monkeypatch.setattr(touch_module, "_ignored_touch_uids", {})
    monkeypatch.setattr(touch_module, "_dedup_hit_count", 0)
    monkeypatch.setattr(touch_module, "time_monotonic", lambda: harness.now)
    monkeypatch.setattr(touch_module, "_screen_manager_ref", _StubScreenManager())
    touch_module.install_touch_dedup()
    harness.handler = Window.on_touch_down
    harness.move_handler = Window.on_touch_move
    harness.up_handler = Window.on_touch_up
    harness.state = touch_module._touch_dedup_state
    harness.ignored_uids = touch_module._ignored_touch_uids
    return harness


def _make_isolated_screen_manager(kivy_app, tmp_path, monkeypatch):
    """Build a detached CustomScreenManager so app screens stay untouched."""
    monkeypatch.setattr(touch_module, "_screen_manager_ref", kivy_app.screenManager)
    settings_manager = SettingsManager(str(tmp_path / "isolated_settings.json"))
    return CustomScreenManager(
        settingsManager=settings_manager, database=kivy_app.database
    )


@pytest.mark.asyncio
async def test_install_touch_dedup_returns_when_already_installed(kivy_app):
    installed_handler = Window.on_touch_down
    assert touch_module._touch_dedup_installed is True

    touch_module.install_touch_dedup()

    assert Window.on_touch_down is installed_handler


@pytest.mark.asyncio
async def test_touch_dedup_consumes_duplicate_touch(kivy_app, monkeypatch):
    dedup = _install_test_touch_dedup(monkeypatch)
    dedup.state["time"] = 100.0
    dedup.state["pos"] = (100.0, 200.0)
    dedup.now = 100.05
    touch = SimpleNamespace(x=105.0, y=210.0)

    assert dedup.handler(touch) is True

    assert dedup.original_calls == []
    assert dedup.reset_idle_calls == 0
    assert touch_module._dedup_hit_count == 1


@pytest.mark.asyncio
async def test_touch_dedup_logs_first_hits_and_periodic_heartbeat(
    kivy_app, monkeypatch, caplog
):
    dedup = _install_test_touch_dedup(monkeypatch)
    dedup.state["time"] = 100.0
    dedup.state["pos"] = (10.0, 10.0)
    dedup.now = 100.01

    with caplog.at_level(logging.DEBUG, logger=touch_module.__name__):
        monkeypatch.setattr(touch_module, "_dedup_hit_count", 4)
        assert dedup.handler(SimpleNamespace(x=10.0, y=10.0)) is True
        monkeypatch.setattr(touch_module, "_dedup_hit_count", 5)
        assert dedup.handler(SimpleNamespace(x=10.0, y=10.0)) is True
        monkeypatch.setattr(touch_module, "_dedup_hit_count", 99)
        assert dedup.handler(SimpleNamespace(x=10.0, y=10.0)) is True

    assert touch_module._dedup_hit_count == 100
    messages = [record.getMessage() for record in caplog.records]
    assert any("Touch dedup #5 consumed duplicate" in message for message in messages)
    assert any(
        "Touch dedup active — 100 duplicates consumed so far" in message
        for message in messages
    )


@pytest.mark.asyncio
async def test_touch_dedup_passes_genuine_touch_and_resets_idle_timer(
    kivy_app, monkeypatch
):
    dedup = _install_test_touch_dedup(monkeypatch)
    touch = SimpleNamespace(x=42.0, y=24.0)
    dedup.now = 200.0

    assert dedup.handler(touch) == "pass-through"

    assert dedup.original_calls == [touch]
    assert dedup.reset_idle_calls == 1
    assert dedup.state == {"time": 200.0, "pos": (42.0, 24.0)}


@pytest.mark.asyncio
async def test_touch_dedup_passes_touch_without_screen_manager(kivy_app, monkeypatch):
    dedup = _install_test_touch_dedup(monkeypatch)
    monkeypatch.setattr(touch_module, "_screen_manager_ref", None)
    touch = SimpleNamespace(x=1.0, y=2.0)
    dedup.now = 300.0

    assert dedup.handler(touch) == "pass-through"

    assert dedup.original_calls == [touch]
    assert dedup.reset_idle_calls == 0


@pytest.mark.asyncio
async def test_touch_dedup_passes_far_apart_or_slow_touches(kivy_app, monkeypatch):
    dedup = _install_test_touch_dedup(monkeypatch)
    dedup.state["time"] = 100.0
    dedup.state["pos"] = (50.0, 50.0)
    dedup.now = 100.01
    far_touch = SimpleNamespace(x=100.0, y=50.0)

    assert dedup.handler(far_touch) == "pass-through"
    assert dedup.reset_idle_calls == 1

    dedup.now = 100.2
    slow_touch = SimpleNamespace(x=100.0, y=50.0)

    assert dedup.handler(slow_touch) == "pass-through"
    assert dedup.reset_idle_calls == 2
    assert dedup.original_calls == [far_touch, slow_touch]


@pytest.mark.asyncio
async def test_touch_dedup_consumes_duplicate_move_and_up_sequence(
    kivy_app, monkeypatch
):
    dedup = _install_test_touch_dedup(monkeypatch)
    dedup.state["time"] = 100.0
    dedup.state["pos"] = (100.0, 200.0)
    dedup.now = 100.05
    duplicate_down = SimpleNamespace(uid="dup", x=105.0, y=210.0)

    assert dedup.handler(duplicate_down) is True
    assert "dup" in dedup.ignored_uids

    duplicate_move = SimpleNamespace(uid="dup", x=112.0, y=220.0)
    assert dedup.move_handler(duplicate_move) is True

    duplicate_up = SimpleNamespace(uid="dup", x=112.0, y=220.0)
    assert dedup.up_handler(duplicate_up) is True

    assert dedup.original_calls == []
    assert "dup" not in dedup.ignored_uids


@pytest.mark.asyncio
async def test_touch_dedup_passes_genuine_move_and_up(kivy_app, monkeypatch):
    dedup = _install_test_touch_dedup(monkeypatch)
    touch = SimpleNamespace(uid="genuine", x=42.0, y=24.0)
    move = SimpleNamespace(uid="genuine", x=43.0, y=24.0)
    up = SimpleNamespace(uid="genuine", x=43.0, y=24.0)
    dedup.now = 200.0

    assert dedup.handler(touch) == "pass-through"
    assert dedup.move_handler(move) == "pass-through"
    assert dedup.up_handler(up) == "pass-through"

    assert dedup.original_calls == [touch, move, up]


@pytest.mark.asyncio
async def test_touch_dedup_ignores_down_for_already_ignored_uid(kivy_app, monkeypatch):
    dedup = _install_test_touch_dedup(monkeypatch)
    dedup.ignored_uids["dup"] = (dedup.now - 1.0, None)
    duplicate = SimpleNamespace(uid="dup", x=1.0, y=2.0)

    assert dedup.handler(duplicate) is True
    assert touch_module._dedup_hit_count == 0
    assert dedup.original_calls == []


@pytest.mark.asyncio
async def test_touch_dedup_consumes_uidless_duplicate_move_and_up(
    kivy_app, monkeypatch
):
    dedup = _install_test_touch_dedup(monkeypatch)
    dedup.state["time"] = 100.0
    dedup.state["pos"] = (100.0, 200.0)
    dedup.now = 100.05
    duplicate = SimpleNamespace(x=105.0, y=210.0)

    assert dedup.handler(duplicate) is True
    assert dedup.move_handler(duplicate) is True
    assert dedup.up_handler(duplicate) is True

    assert dedup.original_calls == []
    assert not dedup.ignored_uids


@pytest.mark.asyncio
async def test_touch_dedup_prunes_ignored_touch_when_release_never_arrives(
    kivy_app, monkeypatch
):
    dedup = _install_test_touch_dedup(monkeypatch)
    dedup.state["time"] = 100.0
    dedup.state["pos"] = (100.0, 200.0)
    dedup.now = 100.05
    duplicate = SimpleNamespace(x=105.0, y=210.0)

    assert dedup.handler(duplicate) is True
    assert dedup.ignored_uids

    dedup.now = 100.05 + touch_module._IGNORED_TOUCH_TTL + 1.0
    dedup.state["time"] = 0.0
    fresh = SimpleNamespace(x=1.0, y=1.0)

    assert dedup.handler(fresh) == "pass-through"
    assert not dedup.ignored_uids
    assert dedup.original_calls == [fresh]


@pytest.mark.asyncio
async def test_reset_idle_timer_without_current_patron_does_not_schedule(
    app_with_only_users,
):
    screen_manager = app_with_only_users.screenManager
    assert screen_manager.getCurrentPatron() is None

    screen_manager._reset_idle_timer()

    assert screen_manager.log_out_timer is None


@pytest.mark.asyncio
async def test_reset_idle_timer_skipped_when_auto_logout_disabled(
    app_with_only_users,
):
    screen_manager = app_with_only_users.screenManager
    screen_manager.settingsManager.set_setting_value(
        settingName=SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, value=False
    )

    patron = _login_patron(app_with_only_users)

    assert screen_manager.getCurrentPatron() is patron
    assert screen_manager.log_out_timer is None


@pytest.mark.asyncio
async def test_reset_idle_timer_cancels_old_timer_when_settings_fail(
    app_with_only_users, monkeypatch, caplog
):
    screen_manager = app_with_only_users.screenManager
    screen_manager.settingsManager.set_setting_value(
        settingName=SettingName.DEBUG_AUTO_LOGOUT_TIMER, value=True
    )
    _login_patron(app_with_only_users)
    timer_before = screen_manager.log_out_timer
    debug_event = screen_manager._idle_display_event
    assert timer_before is not None
    assert debug_event is not None
    assert screen_manager._logout_deadline > 0

    def _raise(*_args, **_kwargs):
        raise RuntimeError("settings unavailable")

    monkeypatch.setattr(screen_manager.settingsManager, "get_setting_value", _raise)

    with caplog.at_level(logging.ERROR, logger=csm_module.__name__):
        screen_manager._reset_idle_timer()

    assert screen_manager.log_out_timer is None
    assert screen_manager._logout_deadline == 0
    assert timer_before not in Clock.get_events()
    assert screen_manager._idle_display_event is None
    assert debug_event not in Clock.get_events()
    assert screen_manager.idle_timer_remaining == 0
    assert "Failed to reset the auto-logout timer" in caplog.messages


@pytest.mark.asyncio
async def test_reset_idle_timer_stops_debug_display_when_auto_logout_disabled(
    app_with_only_users,
):
    screen_manager = app_with_only_users.screenManager
    settings_manager = screen_manager.settingsManager
    settings_manager.set_setting_value(
        settingName=SettingName.DEBUG_AUTO_LOGOUT_TIMER, value=True
    )
    _login_patron(app_with_only_users)
    debug_event = screen_manager._idle_display_event
    assert debug_event is not None

    # Disable without going through the change callback to leave a stale countdown.
    settings_manager.settings[SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE.value][
        "value"
    ] = False

    screen_manager._reset_idle_timer()

    assert screen_manager.log_out_timer is None
    assert screen_manager._logout_deadline == 0
    assert screen_manager._idle_display_event is None
    assert debug_event not in Clock.get_events()
    assert screen_manager.idle_timer_remaining == 0


@pytest.mark.asyncio
async def test_reset_idle_timer_starts_debug_countdown_when_enabled(
    app_with_only_users,
):
    screen_manager = app_with_only_users.screenManager
    screen_manager.settingsManager.set_setting_value(
        settingName=SettingName.DEBUG_AUTO_LOGOUT_TIMER, value=True
    )
    assert screen_manager._idle_display_event is None

    _login_patron(app_with_only_users)

    assert screen_manager.log_out_timer is not None
    assert screen_manager._idle_display_event is not None
    assert screen_manager.idle_timer_remaining > 0


@pytest.mark.asyncio
async def test_start_and_stop_debug_display(app_with_only_users):
    screen_manager = app_with_only_users.screenManager
    settings_manager = screen_manager.settingsManager

    screen_manager._start_debug_display()
    assert screen_manager._idle_display_event is None

    settings_manager.set_setting_value(
        settingName=SettingName.DEBUG_AUTO_LOGOUT_TIMER, value=True
    )
    screen_manager._logout_deadline = Clock.get_time() + 30.0

    screen_manager._start_debug_display()
    first_event = screen_manager._idle_display_event
    assert first_event is not None
    # Float rounding can push the computed remaining time slightly above 30.
    assert screen_manager.idle_timer_remaining == pytest.approx(30.0)

    screen_manager._start_debug_display()
    second_event = screen_manager._idle_display_event
    assert second_event is not None
    assert second_event is not first_event
    assert first_event not in Clock.get_events()

    screen_manager._stop_debug_display()
    assert screen_manager._idle_display_event is None
    assert screen_manager.idle_timer_remaining == 0


@pytest.mark.asyncio
async def test_update_debug_display_tracks_deadline_and_stops_when_disabled(
    app_with_only_users,
):
    screen_manager = app_with_only_users.screenManager
    settings_manager = screen_manager.settingsManager
    settings_manager.set_setting_value(
        settingName=SettingName.DEBUG_AUTO_LOGOUT_TIMER, value=True
    )
    screen_manager._logout_deadline = Clock.get_time() + 25.0

    screen_manager._update_debug_display(0)
    assert screen_manager.idle_timer_remaining == pytest.approx(25.0)

    settings_manager.set_setting_value(
        settingName=SettingName.DEBUG_AUTO_LOGOUT_TIMER, value=False
    )
    assert screen_manager.idle_timer_remaining == 0

    screen_manager._update_debug_display(0)
    assert screen_manager.idle_timer_remaining == 0


@pytest.mark.asyncio
async def test_debug_timer_toggle_starts_countdown_for_logged_in_patron(
    app_with_only_users,
):
    screen_manager = app_with_only_users.screenManager
    settings_manager = screen_manager.settingsManager
    _login_patron(app_with_only_users)
    assert screen_manager._idle_display_event is None

    settings_manager.set_setting_value(
        settingName=SettingName.DEBUG_AUTO_LOGOUT_TIMER, value=True
    )

    assert screen_manager._idle_display_event is not None
    assert screen_manager.idle_timer_remaining > 0

    settings_manager.set_setting_value(
        settingName=SettingName.DEBUG_AUTO_LOGOUT_TIMER, value=False
    )
    assert screen_manager._idle_display_event is None
    assert screen_manager.idle_timer_remaining == 0


@pytest.mark.asyncio
async def test_debug_timer_toggle_skipped_when_auto_logout_disabled(
    app_with_only_users,
):
    screen_manager = app_with_only_users.screenManager
    settings_manager = screen_manager.settingsManager
    settings_manager.set_setting_value(
        settingName=SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, value=False
    )
    _login_patron(app_with_only_users)
    assert screen_manager.log_out_timer is None
    assert screen_manager._logout_deadline == 0

    settings_manager.set_setting_value(
        settingName=SettingName.DEBUG_AUTO_LOGOUT_TIMER, value=True
    )

    assert screen_manager._idle_display_event is None
    assert screen_manager.idle_timer_remaining == 0


@pytest.mark.asyncio
async def test_start_debug_display_requires_future_deadline(app_with_only_users):
    screen_manager = app_with_only_users.screenManager
    screen_manager.settingsManager.set_setting_value(
        settingName=SettingName.DEBUG_AUTO_LOGOUT_TIMER, value=True
    )
    screen_manager.idle_timer_remaining = 12.0
    screen_manager._logout_deadline = Clock.get_time() - 1.0

    screen_manager._start_debug_display()

    assert screen_manager._idle_display_event is None
    assert screen_manager.idle_timer_remaining == 0


@pytest.mark.asyncio
async def test_start_debug_display_clears_event_when_settings_fail(
    app_with_only_users, monkeypatch
):
    screen_manager = app_with_only_users.screenManager
    settings_manager = screen_manager.settingsManager
    settings_manager.set_setting_value(
        settingName=SettingName.DEBUG_AUTO_LOGOUT_TIMER, value=True
    )
    screen_manager._logout_deadline = Clock.get_time() + 30.0
    screen_manager._start_debug_display()
    debug_event = screen_manager._idle_display_event
    assert debug_event is not None

    def _raise(*_args, **_kwargs):
        raise RuntimeError("settings unavailable")

    monkeypatch.setattr(settings_manager, "get_setting_value", _raise)

    with pytest.raises(RuntimeError, match="settings unavailable"):
        screen_manager._start_debug_display()

    assert screen_manager._idle_display_event is None
    assert debug_event not in Clock.get_events()
    assert screen_manager.idle_timer_remaining == 0


@pytest.mark.asyncio
async def test_disabling_auto_logout_stops_timer_and_debug_display(
    app_with_only_users,
):
    screen_manager = app_with_only_users.screenManager
    settings_manager = screen_manager.settingsManager
    settings_manager.set_setting_value(
        settingName=SettingName.DEBUG_AUTO_LOGOUT_TIMER, value=True
    )
    _login_patron(app_with_only_users)
    timer = screen_manager.log_out_timer
    debug_event = screen_manager._idle_display_event
    assert timer is not None
    assert debug_event is not None

    settings_manager.set_setting_value(
        settingName=SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, value=False
    )

    assert screen_manager.getCurrentPatron() is not None
    assert screen_manager.log_out_timer is None
    assert timer not in Clock.get_events()
    assert screen_manager._idle_display_event is None
    assert debug_event not in Clock.get_events()
    assert screen_manager._logout_deadline == 0
    assert screen_manager.idle_timer_remaining == 0

    screen_manager._reset_idle_timer()

    assert screen_manager.getCurrentPatron() is not None
    assert screen_manager.log_out_timer is None
    assert screen_manager._idle_display_event is None


@pytest.mark.asyncio
async def test_reenabling_auto_logout_restarts_timer_and_debug_display(
    app_with_only_users,
):
    screen_manager = app_with_only_users.screenManager
    settings_manager = screen_manager.settingsManager
    settings_manager.set_setting_value(
        settingName=SettingName.DEBUG_AUTO_LOGOUT_TIMER, value=True
    )
    _login_patron(app_with_only_users)
    settings_manager.set_setting_value(
        settingName=SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, value=False
    )
    assert screen_manager.log_out_timer is None

    settings_manager.set_setting_value(
        settingName=SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, value=True
    )

    assert screen_manager.log_out_timer is not None
    assert screen_manager._logout_deadline > Clock.get_time()
    assert screen_manager._idle_display_event is not None
    assert screen_manager.idle_timer_remaining > 0


@pytest.mark.asyncio
async def test_enabling_auto_logout_without_patron_does_not_schedule(
    app_with_only_users,
):
    screen_manager = app_with_only_users.screenManager
    settings_manager = screen_manager.settingsManager
    settings_manager.set_setting_value(
        settingName=SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, value=False
    )

    settings_manager.set_setting_value(
        settingName=SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, value=True
    )

    assert screen_manager.getCurrentPatron() is None
    assert screen_manager.log_out_timer is None
    assert screen_manager._idle_display_event is None


@pytest.mark.asyncio
async def test_auto_logout_callbacks_registered_once_per_manager(
    app_with_only_users,
):
    screen_manager = app_with_only_users.screenManager
    settings_manager = screen_manager.settingsManager
    callback_names = (
        SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE.value,
        SettingName.DEBUG_AUTO_LOGOUT_TIMER.value,
    )
    before = {name: len(settings_manager.callbacks[name]) for name in callback_names}

    _login_patron(app_with_only_users)
    screen_manager._reset_idle_timer()
    screen_manager.logout()
    screen_manager._reset_idle_timer()

    after = {name: len(settings_manager.callbacks[name]) for name in callback_names}
    assert after == before
    auto_logout_callbacks = [
        settings_manager._resolve_callback(entry)
        for entry in settings_manager.callbacks[
            SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE.value
        ]
    ]
    debug_callbacks = [
        settings_manager._resolve_callback(entry)
        for entry in settings_manager.callbacks[
            SettingName.DEBUG_AUTO_LOGOUT_TIMER.value
        ]
    ]
    assert screen_manager._on_auto_logout_setting_changed in auto_logout_callbacks
    assert len(auto_logout_callbacks) >= 2
    assert screen_manager._on_debug_timer_setting_changed in debug_callbacks


@pytest.mark.asyncio
async def test_discarded_screen_manager_callbacks_are_not_kept_alive(
    kivy_app, tmp_path, monkeypatch
):
    screen_manager = _make_isolated_screen_manager(kivy_app, tmp_path, monkeypatch)
    settings_manager = screen_manager.settingsManager
    manager_ref = weakref.ref(screen_manager)
    touch_module._screen_manager_ref = kivy_app.screenManager

    del screen_manager
    gc.collect()

    assert manager_ref() is None
    for name in (
        SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE,
        SettingName.DEBUG_AUTO_LOGOUT_TIMER,
    ):
        assert all(
            settings_manager._resolve_callback(entry) is None
            for entry in settings_manager.callbacks[name.value]
        )


@pytest.mark.asyncio
async def test_logout_resets_logout_deadline(app_with_only_users):
    screen_manager = app_with_only_users.screenManager
    _login_patron(app_with_only_users)
    assert screen_manager._logout_deadline > 0

    screen_manager.logout()

    assert screen_manager._logout_deadline == 0


@pytest.mark.asyncio
async def test_login_with_unknown_patron_logs_warning_and_keeps_state(
    app_with_only_users, caplog
):
    screen_manager = app_with_only_users.screenManager
    patron = _login_patron(app_with_only_users)
    timer = screen_manager.log_out_timer
    assert timer is not None

    with caplog.at_level(logging.WARNING, logger=csm_module.__name__):
        screen_manager.login(999999)

    assert "Login failed: no patron found for ID 999999" in caplog.messages
    assert screen_manager.getCurrentPatron() is patron
    assert screen_manager.logged_in_user is patron
    assert screen_manager.log_out_timer is timer


@pytest.mark.asyncio
async def test_auto_logout_without_current_patron(app_with_only_users, caplog):
    screen_manager = app_with_only_users.screenManager
    assert screen_manager.getCurrentPatron() is None

    with caplog.at_level(logging.INFO, logger=csm_module.__name__):
        screen_manager.auto_logout()

    assert "Auto-logout triggered" in caplog.messages
    await wait_for_screen(screen_manager, "splashScreen")
    assert screen_manager.getCurrentPatron() is None
    assert screen_manager.logged_in_user is None
    assert screen_manager.log_out_timer is None


@pytest.mark.asyncio
async def test_logout_clears_buy_screen_snack_stash(app_on_buy_screen):
    screen_manager = app_on_buy_screen.screenManager
    buy_screen = screen_manager.get_screen("buyScreen")
    buy_screen.snackStash = {"snack": 2}
    screen_manager.top_up_requestee = "buyScreen"

    screen_manager.logout()

    assert buy_screen.snackStash == {}
    assert screen_manager.top_up_requestee is None


@pytest.mark.asyncio
async def test_logout_clears_stashed_cart_and_selection_without_top_up(
    app_on_buy_screen,
):
    screen_manager = app_on_buy_screen.screenManager
    buy_screen = screen_manager.get_screen("buyScreen")
    wheel_screen = screen_manager.get_screen("wheelOfSnacksScreen")
    buy_screen.snackStash = {"snack": 2}
    wheel_screen.selected_snacks_stash = [1, 2]
    assert screen_manager.top_up_requestee is None

    screen_manager.logout()

    assert buy_screen.snackStash == {}
    assert wheel_screen.selected_snacks_stash == []


@pytest.mark.asyncio
async def test_logout_dismisses_no_payment_method_popup(app_with_only_users):
    screen_manager = app_with_only_users.screenManager
    screen_manager.show_no_payment_method_popup()
    popup = screen_manager.no_payment_method_popup
    assert popup is not None
    await wait_for(
        lambda: popup in _no_payment_method_popups(),
        message="no payment method popup was not attached to the window",
    )

    screen_manager.logout()

    assert screen_manager.no_payment_method_popup is None
    await wait_for(
        lambda: not _no_payment_method_popups(),
        message="no payment method popup was not removed from the window",
    )


@pytest.mark.asyncio
async def test_show_no_payment_method_popup_ignores_duplicate_call(
    app_with_only_users,
):
    screen_manager = app_with_only_users.screenManager
    assert not _no_payment_method_popups()

    screen_manager.show_no_payment_method_popup()
    first_popup = screen_manager.no_payment_method_popup
    assert first_popup is not None

    screen_manager.show_no_payment_method_popup()

    assert screen_manager.no_payment_method_popup is first_popup
    await wait_for(
        lambda: first_popup in _no_payment_method_popups(),
        message="no payment method popup was not attached to the window",
    )
    assert len(_no_payment_method_popups()) == 1

    first_popup.dismiss(animation=False)
    await wait_for(
        lambda: screen_manager.no_payment_method_popup is None,
        message="dismiss did not clear the screen manager reference",
    )
    await wait_for(
        lambda: not _no_payment_method_popups(),
        message="dismissed popup was not removed from the window",
    )


@pytest.mark.asyncio
async def test_add_widget_rejects_non_screen_widget(kivy_app, tmp_path, monkeypatch):
    screen_manager = _make_isolated_screen_manager(kivy_app, tmp_path, monkeypatch)

    with pytest.raises(ScreenManagerException, match="accepts only Screen widget"):
        screen_manager.add_widget(Widget())


@pytest.mark.asyncio
async def test_add_widget_rejects_screen_already_managed_by_this_manager(
    kivy_app, tmp_path, monkeypatch
):
    screen_manager = _make_isolated_screen_manager(kivy_app, tmp_path, monkeypatch)
    screen = Screen(name="firstScreen")
    screen_manager.add_widget(screen)
    assert screen_manager.current == "firstScreen"
    assert screen.manager is screen_manager

    with pytest.raises(
        ScreenManagerException, match="already managed by this ScreenManager"
    ):
        screen_manager.add_widget(screen)


@pytest.mark.asyncio
async def test_add_widget_rejects_screen_managed_by_another_manager(
    kivy_app, tmp_path, monkeypatch
):
    screen_manager = _make_isolated_screen_manager(kivy_app, tmp_path, monkeypatch)
    other_manager = ScreenManager()
    screen = Screen(name="foreignScreen")
    other_manager.add_widget(screen)
    assert screen.manager is other_manager

    with pytest.raises(
        ScreenManagerException, match="already managed by another ScreenManager"
    ):
        screen_manager.add_widget(screen)


@pytest.mark.asyncio
async def test_remove_widget_rejects_non_screen_widget(kivy_app, tmp_path, monkeypatch):
    screen_manager = _make_isolated_screen_manager(kivy_app, tmp_path, monkeypatch)

    with pytest.raises(
        ScreenManagerException, match="uses remove_widget only for removing Screens"
    ):
        screen_manager.remove_widget(Widget())


@pytest.mark.asyncio
async def test_remove_widget_ignores_unknown_screen(kivy_app, tmp_path, monkeypatch):
    screen_manager = _make_isolated_screen_manager(kivy_app, tmp_path, monkeypatch)
    known = Screen(name="knownScreen")
    screen_manager.add_widget(known)
    unknown = Screen(name="unknownScreen")

    screen_manager.remove_widget(unknown)

    assert unknown.manager is None
    assert screen_manager.screens == [known]
    assert screen_manager.current == "knownScreen"


@pytest.mark.asyncio
async def test_remove_widget_removes_non_current_screen(
    kivy_app, tmp_path, monkeypatch
):
    screen_manager = _make_isolated_screen_manager(kivy_app, tmp_path, monkeypatch)
    first = Screen(name="firstScreen")
    second = Screen(name="secondScreen")
    screen_manager.add_widget(first)
    screen_manager.add_widget(second)
    assert screen_manager.current == "firstScreen"

    screen_manager.remove_widget(second)

    assert screen_manager.current == "firstScreen"
    assert screen_manager.screens == [first]
    assert second.manager is None
    second.name = "renamedScreen"
    assert screen_manager.current == "firstScreen"


@pytest.mark.asyncio
async def test_remove_widget_current_switches_to_next_screen(
    kivy_app, tmp_path, monkeypatch
):
    screen_manager = _make_isolated_screen_manager(kivy_app, tmp_path, monkeypatch)
    first = Screen(name="firstScreen")
    second = Screen(name="secondScreen")
    screen_manager.add_widget(first)
    screen_manager.add_widget(second)
    assert screen_manager.current == "firstScreen"

    screen_manager.remove_widget(first)

    assert screen_manager.current == "secondScreen"
    assert first.manager is None
    assert screen_manager.screens == [second]
    await wait_for(
        lambda: not getattr(screen_manager.transition, "is_active", False),
        message="transition did not settle after removing the current screen",
    )


@pytest.mark.asyncio
async def test_remove_widget_last_screen_clears_current(
    kivy_app, tmp_path, monkeypatch
):
    screen_manager = _make_isolated_screen_manager(kivy_app, tmp_path, monkeypatch)
    only_screen = Screen(name="onlyScreen")
    screen_manager.add_widget(only_screen)
    assert screen_manager.current == "onlyScreen"

    screen_manager.remove_widget(only_screen)

    assert screen_manager.current is None
    assert screen_manager.current_screen is None
    assert screen_manager.screens == []
    assert only_screen.manager is None
    assert only_screen.parent is None
