"""Tests for the RFID reader module (RFIDReader.py)."""

# pylint: disable=duplicate-code

import importlib
import logging
import platform
import sys
import types

import pytest

import RFIDReader as rfid_module
from RFIDReader import RFIDReader, mock_gpio
from tests.helpers import wait_for

_MOCK_ENV_VALUES = [
    "1",
    "y",
    "yes",
    "Y",
    "YES",
    "on",
    "ON",
    "true",
    "True",
    "TRUE",
]


def _recording_gpio_class():
    """Return a GPIO stand-in that records cleanup calls."""
    calls = []

    class RecordingGPIO:
        @staticmethod
        def cleanup():
            calls.append(True)

    return RecordingGPIO, calls


def _scripted_reader_class(stop_event, script):
    """Return a SimpleMFRC522 stand-in replaying ``script``.

    Values are replayed in order, exceptions are raised, and once the script
    is exhausted the fake blocks on ``stop_event`` and returns None.
    """
    reads = []
    pending = list(script)

    class ScriptedMFRC522:
        def read_id_no_block(self):
            if not pending:
                stop_event.wait(5)
                return None
            value = pending.pop(0)
            reads.append(value)
            if isinstance(value, BaseException):
                raise value
            return value

    return ScriptedMFRC522, reads


def _install_scripted_reader(monkeypatch, reader, script):
    scripted_cls, reads = _scripted_reader_class(reader.running, script)
    monkeypatch.setattr(rfid_module, "SimpleMFRC522", scripted_cls)
    return reads


class TestMockGpio:
    """Tests for the mock_gpio platform and environment checks."""

    def test_windows_returns_true(self, monkeypatch):
        monkeypatch.setattr(platform, "system", lambda: "Windows")
        monkeypatch.delenv("MOCK_RFID_READER", raising=False)
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        assert mock_gpio() is True

    @pytest.mark.parametrize("value", _MOCK_ENV_VALUES)
    def test_mock_env_values_return_true(self, monkeypatch, value):
        monkeypatch.setattr(platform, "system", lambda: "Linux")
        monkeypatch.setenv("MOCK_RFID_READER", value)
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        assert mock_gpio() is True

    @pytest.mark.parametrize("value", ["", "0", "no", "false", "off"])
    def test_unrecognized_mock_env_values_fall_through(self, monkeypatch, value):
        monkeypatch.setattr(platform, "system", lambda: "Linux")
        monkeypatch.setenv("MOCK_RFID_READER", value)
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        assert mock_gpio() is False

    def test_github_actions_returns_true(self, monkeypatch):
        monkeypatch.setattr(platform, "system", lambda: "Linux")
        monkeypatch.delenv("MOCK_RFID_READER", raising=False)
        monkeypatch.setenv("GITHUB_ACTIONS", "true")
        assert mock_gpio() is True

    def test_returns_false_when_nothing_is_mocked(self, monkeypatch):
        monkeypatch.setattr(platform, "system", lambda: "Linux")
        monkeypatch.delenv("MOCK_RFID_READER", raising=False)
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
        assert mock_gpio() is False

    def test_mock_gpio_cleanup_logs_debug(self, caplog):
        if getattr(rfid_module.GPIO, "__module__", None) != rfid_module.__name__:
            pytest.skip("module was imported with hardware GPIO")
        with caplog.at_level(logging.DEBUG, logger="RFIDReader"):
            rfid_module.GPIO.cleanup()
        assert "GPIO cleanup called" in caplog.messages


class TestModuleImport:
    """Tests for the import-time mock/hardware module selection."""

    def test_imports_hardware_drivers_when_gpio_is_not_mocked(self):
        class HardwareMFRC522:
            pass

        class HardwareGPIO:
            pass

        fake_mfrc522 = types.ModuleType("mfrc522")
        fake_mfrc522.SimpleMFRC522 = HardwareMFRC522
        fake_rpi = types.ModuleType("RPi")
        fake_rpi.GPIO = HardwareGPIO

        try:
            with pytest.MonkeyPatch.context() as monkeypatch:
                monkeypatch.setattr(platform, "system", lambda: "Linux")
                monkeypatch.delenv("MOCK_RFID_READER", raising=False)
                monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
                monkeypatch.setitem(sys.modules, "mfrc522", fake_mfrc522)
                monkeypatch.setitem(sys.modules, "RPi", fake_rpi)
                reloaded = importlib.reload(rfid_module)
                assert reloaded.SimpleMFRC522 is HardwareMFRC522
                assert reloaded.GPIO is HardwareGPIO
        finally:
            with pytest.MonkeyPatch.context() as monkeypatch:
                monkeypatch.setattr(platform, "system", lambda: "Windows")
                importlib.reload(rfid_module)

    def test_falls_back_to_mock_devices_when_hardware_imports_fail(self, caplog):
        try:
            with pytest.MonkeyPatch.context() as monkeypatch:
                monkeypatch.setattr(platform, "system", lambda: "Linux")
                monkeypatch.delenv("MOCK_RFID_READER", raising=False)
                monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
                monkeypatch.setitem(sys.modules, "mfrc522", None)
                monkeypatch.setitem(sys.modules, "RPi", None)
                with caplog.at_level(logging.WARNING, logger="RFIDReader"):
                    reloaded = importlib.reload(rfid_module)
                assert reloaded.SimpleMFRC522.__module__ == rfid_module.__name__
                assert reloaded.GPIO.__module__ == rfid_module.__name__
                assert reloaded.SimpleMFRC522().read_id_no_block() is None
                assert (
                    "RFID hardware libraries not available; using mock devices"
                    in caplog.messages
                )
        finally:
            with pytest.MonkeyPatch.context() as monkeypatch:
                monkeypatch.setattr(platform, "system", lambda: "Windows")
                importlib.reload(rfid_module)

    @pytest.mark.parametrize(
        ("failing_module", "error_source"),
        [
            ("mfrc522", "raise RuntimeError('driver initialization failed')\n"),
            (
                "RPi",
                "raise RuntimeError('This module can only be run on a Raspberry Pi!')\n",
            ),
            ("RPi", "raise OSError('libgpiod shared library is missing')\n"),
        ],
    )
    def test_falls_back_to_mock_devices_when_hardware_import_raises_non_import_error(
        self, tmp_path, caplog, failing_module, error_source
    ):
        modules = {
            "mfrc522": "class SimpleMFRC522:\n    pass\n",
            "RPi": "class GPIO:\n    pass\n",
        }
        modules[failing_module] = error_source
        for name, source in modules.items():
            (tmp_path / f"{name}.py").write_text(source, encoding="utf-8")

        try:
            with pytest.MonkeyPatch.context() as monkeypatch:
                monkeypatch.setattr(platform, "system", lambda: "Linux")
                monkeypatch.delenv("MOCK_RFID_READER", raising=False)
                monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
                monkeypatch.syspath_prepend(str(tmp_path))
                monkeypatch.delitem(sys.modules, "mfrc522", raising=False)
                monkeypatch.delitem(sys.modules, "RPi", raising=False)
                with caplog.at_level(logging.WARNING, logger="RFIDReader"):
                    reloaded = importlib.reload(rfid_module)
                assert reloaded.SimpleMFRC522.__module__ == rfid_module.__name__
                assert reloaded.GPIO.__module__ == rfid_module.__name__
                assert (
                    "RFID hardware libraries not available; using mock devices"
                    in caplog.messages
                )
        finally:
            with pytest.MonkeyPatch.context() as monkeypatch:
                monkeypatch.setattr(platform, "system", lambda: "Windows")
                importlib.reload(rfid_module)


class TestTriggerFakeRead:
    """Tests for triggerFakeRead guards and callback delivery."""

    def test_invokes_callback_and_stores_last_read_id(self):
        reader = RFIDReader()
        reads = []
        reader.callback = reads.append
        reader.triggerFakeRead(card_id="12345678")
        assert reads == ["12345678"]
        assert reader.last_read_id == "12345678"

    def test_integer_card_id_is_stringified(self, caplog):
        reader = RFIDReader()
        reads = []
        reader.callback = reads.append
        reader.triggerFakeRead(card_id=12345678)
        assert reads == ["12345678"]
        assert reader.last_read_id == "12345678"

        with caplog.at_level(logging.WARNING, logger="RFIDReader"):
            reader.triggerFakeRead(card_id="12345678")
        assert "Will not trigger read, card_id is same as last" in caplog.messages
        assert reads == ["12345678"]

    def test_warns_when_card_id_is_none(self, caplog):
        reader = RFIDReader()
        reads = []
        reader.callback = reads.append
        with caplog.at_level(logging.WARNING, logger="RFIDReader"):
            reader.triggerFakeRead(card_id=None)
        assert "Will not trigger read, card_id is None" in caplog.messages
        assert not reads
        assert reader.last_read_id is None

    def test_warns_when_card_id_equals_last_read_id(self, caplog):
        reader = RFIDReader()
        reads = []
        reader.callback = reads.append
        reader.last_read_id = "12345678"
        with caplog.at_level(logging.WARNING, logger="RFIDReader"):
            reader.triggerFakeRead(card_id="12345678")
        assert "Will not trigger read, card_id is same as last" in caplog.messages
        assert not reads

    def test_warns_when_callback_is_none(self, caplog):
        reader = RFIDReader()
        with caplog.at_level(logging.WARNING, logger="RFIDReader"):
            reader.triggerFakeRead(card_id="12345678")
        assert "Will not trigger read, callback is None" in caplog.messages
        assert reader.last_read_id is None


class TestClearLastReadId:
    """Tests for clearLastReadId."""

    def test_clears_stored_card_id(self):
        reader = RFIDReader()
        reader.last_read_id = "12345678"
        reader.clearLastReadId()
        assert reader.last_read_id is None


class TestReaderThread:
    """Tests for the background reader thread managed by start() and stop()."""

    @pytest.mark.asyncio
    async def test_start_converts_integer_card_id_and_schedules_callback(
        self, kivy_app, monkeypatch
    ):
        monkeypatch.setattr(platform, "system", lambda: "Windows")
        gpio_cls, cleanup_calls = _recording_gpio_class()
        monkeypatch.setattr(rfid_module, "GPIO", gpio_cls)
        reader = RFIDReader()
        reads = _install_scripted_reader(monkeypatch, reader, [987654321])
        received = []
        reader.start(received.append)
        try:
            await wait_for(
                lambda: received == ["987654321"],
                message="callback was not scheduled with the stringified card id",
            )
            assert reads == [987654321]
            assert reader.last_read_id == "987654321"
        finally:
            reader.stop()
        assert reader.callback is None
        assert reader.last_read_id is None
        assert reader.reader_thread is not None
        assert not reader.reader_thread.is_alive()
        assert not cleanup_calls

    @pytest.mark.asyncio
    async def test_thread_suppresses_duplicates_and_skips_none_reads(
        self, kivy_app, monkeypatch
    ):
        monkeypatch.setattr(platform, "system", lambda: "Linux")
        gpio_cls, cleanup_calls = _recording_gpio_class()
        monkeypatch.setattr(rfid_module, "GPIO", gpio_cls)
        reader = RFIDReader()
        reads = _install_scripted_reader(monkeypatch, reader, [None, 111, 111, "222"])
        received = []
        reader.start(received.append)
        try:
            await wait_for(
                lambda: received == ["111", "222"],
                message="duplicate card ids were not suppressed",
            )
            assert reads == [None, 111, 111, "222"]
            assert reader.last_read_id == "222"
        finally:
            reader.stop()
        assert cleanup_calls == [True]

    @pytest.mark.asyncio
    async def test_scheduled_callback_survives_stop_before_clock_tick(
        self, kivy_app, monkeypatch
    ):
        monkeypatch.setattr(platform, "system", lambda: "Windows")
        gpio_cls, cleanup_calls = _recording_gpio_class()
        monkeypatch.setattr(rfid_module, "GPIO", gpio_cls)
        scheduled = []
        monkeypatch.setattr(
            rfid_module,
            "Clock",
            types.SimpleNamespace(
                schedule_once=lambda callback, timeout=0: scheduled.append(callback)
            ),
        )
        reader = RFIDReader()
        _install_scripted_reader(monkeypatch, reader, [999])
        received = []
        reader.start(received.append)
        try:
            await wait_for(
                lambda: len(scheduled) == 1,
                message="callback was not scheduled",
            )
            reader.stop()
        finally:
            if reader.reader_thread and reader.reader_thread.is_alive():
                reader.stop()
        assert reader.callback is None
        assert not cleanup_calls

        scheduled[0](0)

        assert received == ["999"]

    @pytest.mark.asyncio
    async def test_skips_scheduling_when_callback_is_none(self, monkeypatch):
        monkeypatch.setattr(platform, "system", lambda: "Windows")
        reader = RFIDReader()
        reader.last_read_id = "stale"
        reads = _install_scripted_reader(monkeypatch, reader, [555])
        reader.start(None)
        try:
            await wait_for(
                lambda: reads == [555], message="reader thread did not read the card"
            )
            assert reader.last_read_id is None
            assert reader.callback is None
        finally:
            reader.stop()

    def test_logs_runtime_error(self, monkeypatch, caplog):
        monkeypatch.setattr(platform, "system", lambda: "Windows")
        gpio_cls, cleanup_calls = _recording_gpio_class()
        monkeypatch.setattr(rfid_module, "GPIO", gpio_cls)
        reader = RFIDReader()
        _install_scripted_reader(monkeypatch, reader, [RuntimeError("reader exploded")])
        with caplog.at_level(logging.ERROR, logger="RFIDReader"):
            reader.start(lambda card_id: None)
            reader.reader_thread.join(timeout=5)
        assert reader.reader_thread is not None
        assert not reader.reader_thread.is_alive()
        assert "RFID runtime error: reader exploded" in caplog.messages
        assert not cleanup_calls
        reader.stop()
        assert not cleanup_calls

    def test_logs_io_error_and_cleans_up_gpio_on_non_windows(self, monkeypatch, caplog):
        monkeypatch.setattr(platform, "system", lambda: "Linux")
        gpio_cls, cleanup_calls = _recording_gpio_class()
        monkeypatch.setattr(rfid_module, "GPIO", gpio_cls)
        reader = RFIDReader()
        _install_scripted_reader(monkeypatch, reader, [IOError("bus failure")])
        with caplog.at_level(logging.ERROR, logger="RFIDReader"):
            reader.start(lambda card_id: None)
            reader.reader_thread.join(timeout=5)
        assert reader.reader_thread is not None
        assert not reader.reader_thread.is_alive()
        assert "RFID I/O error: bus failure" in caplog.messages
        assert cleanup_calls == [True]
        reader.stop()
        assert cleanup_calls == [True]

    def test_stop_without_start_does_not_call_gpio_cleanup(self, monkeypatch):
        monkeypatch.setattr(platform, "system", lambda: "Linux")
        gpio_cls, cleanup_calls = _recording_gpio_class()
        monkeypatch.setattr(rfid_module, "GPIO", gpio_cls)
        reader = RFIDReader()
        reader.callback = lambda card_id: None
        reader.last_read_id = "12345678"
        reader.stop()
        assert reader.reader_thread is None
        assert reader.callback is None
        assert reader.last_read_id is None
        assert not cleanup_calls

    def test_stop_on_windows_skips_gpio_cleanup(self, monkeypatch):
        monkeypatch.setattr(platform, "system", lambda: "Windows")
        gpio_cls, cleanup_calls = _recording_gpio_class()
        monkeypatch.setattr(rfid_module, "GPIO", gpio_cls)
        reader = RFIDReader()
        reader.stop()
        assert not cleanup_calls

    def test_constructor_failure_logs_and_cleans_up_gpio(self, monkeypatch, caplog):
        monkeypatch.setattr(platform, "system", lambda: "Linux")
        gpio_cls, cleanup_calls = _recording_gpio_class()
        monkeypatch.setattr(rfid_module, "GPIO", gpio_cls)

        class FailingMFRC522:
            def __init__(self):
                raise RuntimeError("RFID hardware not responding")

        monkeypatch.setattr(rfid_module, "SimpleMFRC522", FailingMFRC522)
        reader = RFIDReader()
        with caplog.at_level(logging.ERROR, logger="RFIDReader"):
            reader.start(lambda card_id: None)
            reader.reader_thread.join(timeout=5)
        assert not reader.reader_thread.is_alive()
        assert "RFID runtime error: RFID hardware not responding" in caplog.messages
        assert cleanup_calls == [True]
        reader.stop()
        assert cleanup_calls == [True]

    def test_unexpected_constructor_failure_still_cleans_up_gpio(self, monkeypatch):
        monkeypatch.setattr(platform, "system", lambda: "Linux")
        gpio_cls, cleanup_calls = _recording_gpio_class()
        monkeypatch.setattr(rfid_module, "GPIO", gpio_cls)
        errors = []
        monkeypatch.setattr(rfid_module.threading, "excepthook", errors.append)

        class BrokenMFRC522:
            def __init__(self):
                raise ValueError("bad reader configuration")

        monkeypatch.setattr(rfid_module, "SimpleMFRC522", BrokenMFRC522)
        reader = RFIDReader()
        reader.start(lambda card_id: None)
        reader.reader_thread.join(timeout=5)
        assert not reader.reader_thread.is_alive()
        assert cleanup_calls == [True]
        assert len(errors) == 1
        assert isinstance(errors[0].exc_value, ValueError)

    def test_thread_start_failure_cleans_up_gpio(self, monkeypatch):
        monkeypatch.setattr(platform, "system", lambda: "Linux")
        gpio_cls, cleanup_calls = _recording_gpio_class()
        monkeypatch.setattr(rfid_module, "GPIO", gpio_cls)

        class FailingThread:
            def __init__(self, *args, **kwargs):
                pass

            def start(self):
                raise RuntimeError("can't start new thread")

            def is_alive(self):
                return False

        monkeypatch.setattr(rfid_module.threading, "Thread", FailingThread)
        reader = RFIDReader()
        with pytest.raises(RuntimeError, match="can't start new thread"):
            reader.start(lambda card_id: None)
        assert cleanup_calls == [True]
