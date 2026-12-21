"""
Tests for app startup: keyboard shortcuts, lifecycle hooks and CLI arguments.
"""

# pylint: disable=redefined-outer-name,protected-access,import-outside-toplevel

import logging
import os
import runpy
import sys
from unittest import mock

import pytest

from tests.helpers import wait_for
from widgets.settingsManager import SettingName


@pytest.fixture
def main_module():
    """Import GuiApp.main lazily so Kivy's hidden window config is applied first."""
    from GuiApp import main

    return main


class TestKeyboardShortcuts:
    """Verify the window key handler bound in snackAttackTrackApp.__init__."""

    @pytest.mark.asyncio
    async def test_f10_toggles_window_size(self, app_with_nothing):
        """F10 should switch 1280x800 -> compact native size and back."""
        from kivy.core.window import Window

        app = app_with_nothing
        compact_size = app.compact_size
        original_size = Window.size
        try:
            Window.size = (1280, 800)
            await wait_for(
                lambda: Window.size == (1280, 800),
                message="window did not resize to 1280x800",
            )

            assert app._on_keyboard_down(None, 291, None, None, None) is True
            await wait_for(
                lambda: Window.size == compact_size,
                message=f"F10 did not shrink the window to {compact_size}",
            )

            assert app._on_keyboard_down(None, 291, None, None, None) is True
            await wait_for(
                lambda: Window.size == (1280, 800),
                message="F10 did not restore the window to 1280x800",
            )
        finally:
            Window.size = original_size
            await wait_for(
                lambda: Window.size == original_size,
                message="window size was not restored after the test",
            )

    @pytest.mark.asyncio
    async def test_f11_triggers_fake_rfid_read(self, app_with_nothing):
        """F11 should trigger a fake RFID read on the screen manager reader."""
        app = app_with_nothing
        reader = app.screenManager.RFIDReader
        with mock.patch.object(reader, "triggerFakeRead") as trigger:
            assert app._on_keyboard_down(None, 292, None, None, None) is True
        trigger.assert_called_once_with()

    @pytest.mark.asyncio
    async def test_f12_takes_screenshot_of_current_screen(self, app_with_nothing):
        """F12 should screenshot the active screen name into a .png file."""
        from GuiApp import main as main_module

        app = app_with_nothing
        assert app.screenManager.current == "splashScreen"
        with mock.patch.object(main_module.Window, "screenshot") as screenshot:
            assert app._on_keyboard_down(None, 293, None, None, None) is True
        screenshot.assert_called_once_with(name="splashScreen.png")

    @pytest.mark.asyncio
    @pytest.mark.parametrize("keycode", [32, 290])
    async def test_unhandled_keys_return_false(self, app_with_nothing, keycode):
        """Keys other than F10/F11/F12 should not be consumed."""
        assert (
            app_with_nothing._on_keyboard_down(None, keycode, None, None, None) is False
        )


class TestGraphicsConfig:
    """Kivy graphics defaults applied before the window is created."""

    def test_multisampling_is_disabled(self, main_module):
        from kivy.config import Config

        assert Config.getint("graphics", "multisamples") == 0


class TestCyclicGcSettings:
    """Cyclic-GC tuning applied once the app is built."""

    def test_collection_thresholds_are_tuned(self, app):
        import gc

        assert gc.get_threshold() == (3000, 10, 10)


class TestDefaultPaths:
    """Data paths must resolve to the project root regardless of cwd."""

    def test_default_paths_are_anchored_to_project_root(self, main_module):
        assert main_module.DEFAULT_DATABASE_PATH == os.path.join(
            main_module.PROJECT_ROOT, "database.db"
        )
        assert main_module.DEFAULT_SETTINGS_PATH == os.path.join(
            main_module.PROJECT_ROOT, "settings.json"
        )
        assert os.path.isabs(main_module.DEFAULT_DATABASE_PATH)
        assert os.path.isabs(main_module.DEFAULT_SETTINGS_PATH)

    def test_app_defaults_do_not_depend_on_cwd(
        self, main_module, monkeypatch, tmp_path
    ):
        from kivy.app import App
        from device import touch as touch_module

        monkeypatch.chdir(tmp_path)
        original_manager_ref = touch_module._screen_manager_ref
        original_running_app = App._running_app
        settings_manager = mock.MagicMock()
        try:
            with mock.patch.object(
                main_module, "SettingsManager", return_value=settings_manager
            ) as settings_cls:
                with mock.patch.object(
                    main_module, "DatabaseConnector"
                ) as database_cls, mock.patch.object(main_module, "Window"):
                    main_module.snackAttackTrackApp(use_inspector=False)
        finally:
            App._running_app = original_running_app
            touch_module._screen_manager_ref = original_manager_ref

        settings_cls.assert_called_once_with(main_module.DEFAULT_SETTINGS_PATH)
        database_cls.assert_called_once_with(
            database_path=main_module.DEFAULT_DATABASE_PATH
        )
        assert not (tmp_path / "database.db").exists()
        assert not (tmp_path / "settings.json").exists()


class TestBuildInspector:
    """Verify build() creates the inspector only when requested."""

    def _make_app(self, tmp_path, use_inspector):
        from GuiApp import main as main_module

        return main_module.snackAttackTrackApp(
            use_inspector=use_inspector,
            settings_path=str(tmp_path / "settings.json"),
            database_path=str(tmp_path / "db.db"),
        )

    def _build(self, tmp_path, monkeypatch, use_inspector):
        """Build a throwaway app and restore the Kivy global singletons after."""
        from kivy.app import App
        from kivy.core.window import Window
        from device import touch as touch_module

        from GuiApp import main as main_module

        original_manager_ref = touch_module._screen_manager_ref
        original_running_app = App._running_app
        app = self._make_app(tmp_path, use_inspector=use_inspector)
        try:
            builder = mock.MagicMock()
            create_inspector = mock.MagicMock()
            monkeypatch.setattr(main_module, "Builder", builder)
            monkeypatch.setattr(
                main_module.inspector, "create_inspector", create_inspector
            )

            result = app.build()
        finally:
            App._running_app = original_running_app
            touch_module._screen_manager_ref = original_manager_ref
            Window.unbind(on_key_down=app._on_keyboard_down)
            app.database.close()
        return app, result, builder, create_inspector

    @pytest.mark.asyncio
    async def test_build_without_inspector_skips_create_inspector(
        self, kivy_app, tmp_path, monkeypatch
    ):
        """use_inspector=False should build the screens without an inspector."""
        app, result, builder, create_inspector = self._build(
            tmp_path, monkeypatch, use_inspector=False
        )

        assert result is app.screenManager
        builder.load_file.assert_called_once_with("kv/main.kv")
        create_inspector.assert_not_called()

    @pytest.mark.asyncio
    async def test_build_with_inspector_creates_inspector(
        self, kivy_app, tmp_path, monkeypatch
    ):
        """use_inspector=True should create the Kivy inspector on the screen manager."""
        from kivy.core.window import Window

        app, result, _builder, create_inspector = self._build(
            tmp_path, monkeypatch, use_inspector=True
        )

        assert result is app.screenManager
        create_inspector.assert_called_once_with(Window, app.screenManager)


class TestLifecycleHooks:
    """Verify on_stop and on_exception behaviour."""

    @pytest.mark.asyncio
    async def test_on_stop_closes_database(self, kivy_app):
        """on_stop should log the shutdown and close the database."""
        app = kivy_app
        with mock.patch.object(app, "logger") as app_logger, mock.patch.object(
            app.screenManager.database, "close"
        ) as close_database:
            app.on_stop()

        app_logger.info.assert_called_once_with(
            "Application shutting down, closing database connection"
        )
        close_database.assert_called_once_with()

    @pytest.mark.asyncio
    async def test_on_exception_logs_critical_and_stops_app(self, kivy_app):
        """on_exception should log the error, stop the app and swallow the error."""
        app = kivy_app
        error = RuntimeError("event loop failure")
        with mock.patch.object(app, "logger") as app_logger, mock.patch.object(
            app, "stop"
        ) as stop_app:
            assert app.on_exception(error) is True

        app_logger.critical.assert_called_once_with(
            "Unhandled exception in Kivy event loop: %s", error, exc_info=True
        )
        stop_app.assert_called_once_with()

    def test_app_exception_handler_forwards_to_on_exception(
        self, kivy_app, main_module
    ):
        """The Kivy ExceptionHandler bridge should call on_exception and PASS."""
        from kivy.base import ExceptionManager

        app = kivy_app
        handler = main_module.AppExceptionHandler(app)
        error = RuntimeError("event loop failure")
        with mock.patch.object(app, "on_exception") as on_exception:
            result = handler.handle_exception(error)

        on_exception.assert_called_once_with(error)
        assert result == ExceptionManager.PASS


class TestMain:
    """Verify main(): env parsing, CLI flags, settings log level and app launch."""

    @pytest.fixture
    def main_env(self, monkeypatch, main_module, configured_logger):
        """Prepare main() with a fake app, mocked Window and controlled env/argv."""
        window = mock.MagicMock()

        def _prepare(
            argv=(),
            env_log_level=None,
            setting_log_level="DEBUG",
            display_rotation=180,
            touch_calibration=None,
        ):
            app_instance = mock.MagicMock()
            app_instance.settingsManager.get_setting_value.return_value = (
                setting_log_level
            )
            factory = mock.MagicMock(return_value=app_instance)
            monkeypatch.setattr(main_module, "snackAttackTrackApp", factory)
            monkeypatch.setattr(main_module, "Window", window)
            monkeypatch.setattr(
                main_module, "resolve_display_size", lambda _profile=None: (800, 480)
            )
            device_settings = mock.MagicMock()
            values = {
                "display_rotation": display_rotation,
                "touch_calibration": touch_calibration,
            }
            device_settings.get.side_effect = values.get
            monkeypatch.setattr(
                main_module,
                "DeviceSettings",
                mock.MagicMock(return_value=device_settings),
            )
            if env_log_level is None:
                monkeypatch.delenv("SNACKATTACK_LOG_LEVEL", raising=False)
            else:
                monkeypatch.setenv("SNACKATTACK_LOG_LEVEL", env_log_level)
            monkeypatch.setattr(sys, "argv", ["main.py", *argv])
            return factory, app_instance, window

        return _prepare

    def test_runs_app_with_defaults(self, main_module, main_env):
        """Without flags the app runs with the inspector and the Pi window size."""
        factory, app_instance, window = main_env()

        main_module.main()

        factory.assert_called_once_with(use_inspector=True)
        app_instance.run.assert_called_once_with()
        assert window.size == (800, 480)
        assert window.rotation == 180
        assert window.show_cursor is True

    def test_no_inspector_flag(self, main_module, main_env):
        """--no-inspector should construct the app with use_inspector=False."""
        factory, app_instance, _window = main_env(argv=("--no-inspector",))

        main_module.main()

        factory.assert_called_once_with(use_inspector=False)
        app_instance.run.assert_called_once_with()

    @pytest.mark.parametrize("angle", [0, 90, 180, 270])
    def test_rotate_screen_flag(self, main_module, main_env, angle):
        """--rotate-screen should pass all four preset angles to Window.rotation."""
        _factory, _app_instance, window = main_env(argv=("--rotate-screen", str(angle)))

        main_module.main()

        assert window.rotation == angle
        assert window.show_cursor is True

    def test_display_rotation_comes_from_device_settings(self, main_module, main_env):
        """Without the CLI flag, display rotation comes from device settings."""
        _factory, _app_instance, window = main_env(display_rotation=90)

        main_module.main()

        assert window.rotation == 90

    def test_display_size_uses_resolved_native_resolution(
        self, main_module, main_env, monkeypatch
    ):
        """main() should use the panel/DRM resolved size instead of 800x480."""
        _factory, _app_instance, window = main_env()
        monkeypatch.setattr(
            main_module, "resolve_display_size", lambda _profile=None: (1024, 600)
        )

        main_module.main()

        assert window.size == (1024, 600)

    def test_touch_calibration_is_applied_from_device_settings(
        self, main_module, main_env, monkeypatch
    ):
        calibration = {
            "rotation": 180,
            "a": 1.0,
            "b": 0.0,
            "c": 0.0,
            "d": 0.0,
            "e": 1.0,
            "f": 0.0,
        }
        _factory, _app_instance, _window = main_env(touch_calibration=calibration)
        setter = mock.MagicMock()
        monkeypatch.setattr(main_module, "set_touch_calibration", setter)

        main_module.main()

        setter.assert_called_once_with(calibration)

    def test_cli_rotation_overrides_device_settings(self, main_module, main_env):
        """An explicit --rotate-screen overrides the stored device setting."""
        _factory, _app_instance, window = main_env(
            argv=("--rotate-screen", "270"), display_rotation=90
        )

        main_module.main()

        assert window.rotation == 270

    def test_hide_cursor_flag(self, main_module, main_env):
        """--hide-cursor should turn off Window.show_cursor."""
        _factory, _app_instance, window = main_env(argv=("--hide-cursor",))

        main_module.main()

        assert window.show_cursor is False

    @pytest.mark.parametrize("angle", ["45", "361"])
    def test_rotate_screen_invalid_angle(self, main_module, main_env, angle):
        """--rotate-screen only accepts the four orientation presets."""
        factory, _app_instance, window = main_env(argv=("--rotate-screen", angle))

        with pytest.raises(SystemExit) as exit_info:
            main_module.main()

        assert exit_info.value.code == 2
        factory.assert_not_called()
        window.size.assert_not_called()

    @pytest.mark.parametrize(
        "env_log_level,expected_level",
        [
            ("debug", logging.DEBUG),
            ("WARNING", logging.WARNING),
            ("basic_format", logging.INFO),
            ("NOT_A_LEVEL", logging.INFO),
            (None, logging.INFO),
        ],
    )
    def test_parses_env_log_level(
        self,
        main_module,
        main_env,
        env_log_level,
        expected_level,
    ):
        """SNACKATTACK_LOG_LEVEL is parsed case-insensitively, falling back to INFO."""
        main_env(env_log_level=env_log_level, setting_log_level="DEBUG")
        with mock.patch.object(main_module, "setup_logging") as setup_logging:
            main_module.main()

        setup_logging.assert_called_once_with(log_level=expected_level)

    def test_applies_log_level_from_settings(self, main_module, main_env):
        """The LOG_LEVEL setting overrides the env level on root logger and handlers."""
        _factory, app_instance, _window = main_env(
            env_log_level="WARNING", setting_log_level="DEBUG"
        )

        main_module.main()

        app_instance.settingsManager.get_setting_value.assert_called_once_with(
            settingName=SettingName.LOG_LEVEL
        )
        root_logger = logging.getLogger()
        assert root_logger.level == logging.DEBUG
        assert root_logger.handlers
        for handler in root_logger.handlers:
            assert handler.level == logging.DEBUG

    def test_applies_integer_log_level_from_settings(self, main_module, main_env):
        """A numeric LOG_LEVEL setting is used directly instead of being discarded."""
        main_env(env_log_level="ERROR", setting_log_level=logging.WARNING)

        main_module.main()

        root_logger = logging.getLogger()
        assert root_logger.level == logging.WARNING
        assert root_logger.handlers
        for handler in root_logger.handlers:
            assert handler.level == logging.WARNING

    def test_falls_back_to_env_level_for_unknown_setting(self, main_module, main_env):
        """An unparsable LOG_LEVEL setting keeps the env-derived level."""
        main_env(env_log_level="ERROR", setting_log_level="NOT_A_SETTING")

        main_module.main()

        root_logger = logging.getLogger()
        assert root_logger.level == logging.ERROR
        assert root_logger.handlers
        for handler in root_logger.handlers:
            assert handler.level == logging.ERROR

    def test_falls_back_to_env_level_for_non_string_setting(
        self, main_module, main_env
    ):
        """A non-numeric, non-string LOG_LEVEL setting keeps the env-derived level."""
        main_env(env_log_level="ERROR", setting_log_level=None)

        main_module.main()

        root_logger = logging.getLogger()
        assert root_logger.level == logging.ERROR
        assert root_logger.handlers
        for handler in root_logger.handlers:
            assert handler.level == logging.ERROR

    def test_registers_exception_handler_during_app_run(self, main_module, main_env):
        """main() should register the exception handler around app.run()."""
        from kivy.base import ExceptionManager

        _factory, app_instance, _window = main_env()
        handlers_during_run = []

        def _run():
            handlers_during_run.extend(ExceptionManager.handlers)

        app_instance.run.side_effect = _run

        main_module.main()

        assert any(
            isinstance(handler, main_module.AppExceptionHandler)
            and handler.app is app_instance
            for handler in handlers_during_run
        )
        assert not any(
            isinstance(handler, main_module.AppExceptionHandler)
            and handler.app is app_instance
            for handler in ExceptionManager.handlers
        )

    def test_running_module_as_script_runs_main(
        self, tmp_path, monkeypatch, configured_logger, main_module
    ):
        """Executing GuiApp/main.py as __main__ should invoke main()."""
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(sys, "argv", ["main.py", "--help"])

        with pytest.raises(SystemExit) as exit_info:
            runpy.run_path(main_module.__file__, run_name="__main__")

        assert exit_info.value.code == 0
