import json
from enum import Enum

import pytest

from GuiApp.widgets.settingsManager import (
    PaymentMethodType,
    SettingName,
    SettingsManager,
)

# Fixtures are counted as redefine-outer-name
# pylint: disable=redefined-outer-name


@pytest.fixture
def settings_file(tmp_path):
    return tmp_path / "settings.json"


@pytest.fixture
def settings_manager(settings_file):
    return SettingsManager(settings_file)


def test_add_setting_if_undefined(settings_manager):
    settings_manager.add_float_setting(SettingName.SPILL_FACTOR, 1.0, 0.0, 10.0)
    assert settings_manager.get_setting_value(SettingName.SPILL_FACTOR) == 1.0


def test_get_setting_value(settings_manager):
    settings_manager.add_bool_setting(SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, True)
    assert (
        settings_manager.get_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE)
        is True
    )


def test_set_setting_value(settings_manager):
    settings_manager.add_float_setting(
        SettingName.AUTO_LOGOUT_ON_IDLE_TIME, 30.0, 10.0, 60.0
    )
    settings_manager.set_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_TIME, 45)
    assert (
        settings_manager.get_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_TIME) == 45
    )


def test_set_setting_value_invalid_type(settings_manager):
    settings_manager.add_float_setting(
        SettingName.AUTO_LOGOUT_ON_IDLE_TIME, 30.0, 10.0, 60.0
    )
    with pytest.raises(ValueError):
        settings_manager.set_setting_value(
            SettingName.AUTO_LOGOUT_ON_IDLE_TIME, "invalid"
        )


def test_set_setting_value_out_of_range(settings_manager):
    settings_manager.add_float_setting(
        SettingName.AUTO_LOGOUT_ON_IDLE_TIME, 30.0, 10.0, 60.0
    )
    with pytest.raises(ValueError):
        settings_manager.set_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_TIME, 70)


def test_reset_setting(settings_manager):
    settings_manager.add_float_setting(
        SettingName.AUTO_LOGOUT_ON_IDLE_TIME, 30.0, 10.0, 60.0
    )
    settings_manager.set_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_TIME, 45)
    settings_manager.reset_setting(SettingName.AUTO_LOGOUT_ON_IDLE_TIME)
    assert (
        settings_manager.get_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_TIME) == 30
    )


def test_load_settings(settings_file):
    settings = {
        SettingName.SPILL_FACTOR.value: {
            "value": 1.0,
            "default_value": 1.0,
            "datatype": "float",
            "min_value": 0.0,
            "max_value": 10.0,
        }
    }
    with open(settings_file, "w", encoding="utf-8") as file:
        json.dump(settings, file)

    settings_manager = SettingsManager(settings_file)
    assert settings_manager.get_setting_value(SettingName.SPILL_FACTOR) == 1.0


def test_stored_swish_number_is_kept_on_load(settings_file):
    settings = {
        SettingName.PAYMENT_SWISH_NUMBER.value: {
            "value": "0700000000",
            "default_value": "",
            "datatype": "string",
            "min_value": 0,
            "max_value": 0,
        }
    }
    with open(settings_file, "w", encoding="utf-8") as file:
        json.dump(settings, file)

    settings_manager = SettingsManager(settings_file)
    assert (
        settings_manager.get_setting_value(SettingName.PAYMENT_SWISH_NUMBER)
        == "0700000000"
    )


def test_save_settings(settings_manager, settings_file):
    settings_manager.add_float_setting(SettingName.SPILL_FACTOR, 1.0, 0.0, 10.0)
    settings_manager.save_settings()

    with open(settings_file, "r", encoding="utf-8") as file:
        settings = json.load(file)
        assert settings[SettingName.SPILL_FACTOR.value]["value"] == 1.0


def test_register_on_setting_change_callback(settings_manager):
    callback_called = False

    def callback(value):
        nonlocal callback_called
        callback_called = True

    settings_manager.register_on_setting_change_callback(
        SettingName.SPILL_FACTOR, callback
    )
    settings_manager.add_float_setting(SettingName.SPILL_FACTOR, 1.0, 0.0, 10.0)
    settings_manager.set_setting_value(SettingName.SPILL_FACTOR, 2.0)
    assert callback_called


def test_callback_invoked_with_correct_value(settings_manager):
    callback_value = None

    def callback(value):
        nonlocal callback_value
        callback_value = value

    settings_manager.register_on_setting_change_callback(
        SettingName.SPILL_FACTOR, callback
    )
    settings_manager.add_float_setting(SettingName.SPILL_FACTOR, 1.0, 0.0, 10.0)
    settings_manager.set_setting_value(SettingName.SPILL_FACTOR, 2.0)
    assert callback_value == 2.0


def test_callback_not_invoked_for_different_setting(settings_manager):
    callback_called = False

    def callback(value):
        nonlocal callback_called
        callback_called = True

    settings_manager.register_on_setting_change_callback(
        SettingName.SPILL_FACTOR, callback
    )
    settings_manager.add_bool_setting(SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, True)
    settings_manager.set_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, False)
    assert not callback_called


class SampleEnum(Enum):
    FIRST = "first"
    SECOND = "second"


NON_NUMERIC_SETTINGS = (
    SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE,
    SettingName.PAYMENT_SWISH_NUMBER,
    SettingName.LOG_LEVEL,
)


def _add_non_numeric_settings(settings_manager):
    settings_manager.add_bool_setting(SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, True)
    settings_manager.add_string_setting(SettingName.PAYMENT_SWISH_NUMBER, "0723071057")
    settings_manager.add_enum_setting(
        SettingName.LOG_LEVEL, SampleEnum.FIRST, SampleEnum
    )


def test_non_numeric_adders_omit_range_keys(settings_manager):
    _add_non_numeric_settings(settings_manager)

    for name in NON_NUMERIC_SETTINGS:
        assert "min_value" not in settings_manager.settings[name.value]
        assert "max_value" not in settings_manager.settings[name.value]


def test_numeric_adders_store_range_keys(settings_manager):
    settings_manager.add_int_setting(SettingName.DEBUG_AUTO_LOGOUT_TIMER, 5, 1, 10)
    settings_manager.add_float_setting(SettingName.SPILL_FACTOR, 1.0, 0.0, 10.0)

    int_setting = settings_manager.settings[SettingName.DEBUG_AUTO_LOGOUT_TIMER.value]
    float_setting = settings_manager.settings[SettingName.SPILL_FACTOR.value]
    assert int_setting["min_value"] == 1
    assert int_setting["max_value"] == 10
    assert float_setting["min_value"] == 0.0
    assert float_setting["max_value"] == 10.0


def test_save_settings_omits_range_keys_for_non_numeric(
    settings_manager, settings_file
):
    _add_non_numeric_settings(settings_manager)
    settings_manager.save_settings()

    with open(settings_file, "r", encoding="utf-8") as file:
        settings = json.load(file)
    for name in NON_NUMERIC_SETTINGS:
        assert "min_value" not in settings[name.value]
        assert "max_value" not in settings[name.value]


def test_set_non_numeric_settings_without_range_keys(settings_manager):
    _add_non_numeric_settings(settings_manager)

    settings_manager.set_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, False)
    settings_manager.set_setting_value(SettingName.PAYMENT_SWISH_NUMBER, "555")
    settings_manager.set_setting_value(SettingName.LOG_LEVEL, SampleEnum.SECOND.value)

    assert (
        settings_manager.get_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE)
        is False
    )
    assert settings_manager.get_setting_value(SettingName.PAYMENT_SWISH_NUMBER) == "555"
    assert settings_manager.get_setting_value(SettingName.LOG_LEVEL) == "second"


def test_reset_non_numeric_settings_without_range_keys(settings_manager):
    _add_non_numeric_settings(settings_manager)
    settings_manager.set_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, False)
    settings_manager.set_setting_value(SettingName.PAYMENT_SWISH_NUMBER, "555")
    settings_manager.set_setting_value(SettingName.LOG_LEVEL, SampleEnum.SECOND.value)

    for name in NON_NUMERIC_SETTINGS:
        settings_manager.reset_setting(name)

    assert (
        settings_manager.get_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE)
        is True
    )
    assert (
        settings_manager.get_setting_value(SettingName.PAYMENT_SWISH_NUMBER)
        == "0723071057"
    )
    assert settings_manager.get_setting_value(SettingName.LOG_LEVEL) == "first"


def test_is_value_within_range_rejects_non_numeric(settings_manager):
    _add_non_numeric_settings(settings_manager)

    for name in NON_NUMERIC_SETTINGS:
        with pytest.raises(ValueError):
            settings_manager.is_value_within_range(name, 0)


def test_save_settings_strips_legacy_range_keys_from_non_numeric(settings_file):
    legacy_settings = {
        SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE.value: {
            "value": False,
            "default_value": True,
            "datatype": "bool",
            "min_value": 0,
            "max_value": 1,
        },
        SettingName.PAYMENT_SWISH_NUMBER.value: {
            "value": "0723071057",
            "default_value": "0723071057",
            "datatype": "string",
            "min_value": 0,
            "max_value": 0,
        },
        SettingName.LOG_LEVEL.value: {
            "value": "DEBUG",
            "default_value": "INFO",
            "datatype": "enum",
            "min_value": 0,
            "max_value": 0,
        },
        SettingName.SPILL_FACTOR.value: {
            "value": 1.05,
            "default_value": 1.05,
            "datatype": "float",
            "min_value": 1.0,
            "max_value": 10.0,
        },
    }
    with open(settings_file, "w", encoding="utf-8") as file:
        json.dump(legacy_settings, file)

    settings_manager = SettingsManager(settings_file)
    settings_manager.save_settings()

    with open(settings_file, "r", encoding="utf-8") as file:
        settings = json.load(file)

    bool_entry = settings[SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE.value]
    assert bool_entry == {
        "value": False,
        "default_value": True,
        "datatype": "bool",
    }
    string_entry = settings[SettingName.PAYMENT_SWISH_NUMBER.value]
    assert string_entry == {
        "value": "0723071057",
        "default_value": "0723071057",
        "datatype": "string",
    }
    enum_entry = settings[SettingName.LOG_LEVEL.value]
    assert enum_entry == {
        "value": "DEBUG",
        "default_value": "INFO",
        "datatype": "enum",
    }
    float_entry = settings[SettingName.SPILL_FACTOR.value]
    assert float_entry["min_value"] == 1.0
    assert float_entry["max_value"] == 10.0


def test_set_setting_value_self_heals_legacy_non_numeric_entry(settings_file):
    legacy_settings = {
        SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE.value: {
            "value": True,
            "default_value": True,
            "datatype": "bool",
            "min_value": 0,
            "max_value": 1,
        },
    }
    with open(settings_file, "w", encoding="utf-8") as file:
        json.dump(legacy_settings, file)

    settings_manager = SettingsManager(settings_file)
    settings_manager.set_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, False)

    assert (
        settings_manager.get_setting_value(SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE)
        is False
    )
    with open(settings_file, "r", encoding="utf-8") as file:
        saved = json.load(file)
    assert saved[SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE.value] == {
        "value": False,
        "default_value": True,
        "datatype": "bool",
    }


class TestPaymentMethodType:
    def test_swish_display_name(self):
        assert PaymentMethodType.SWISH.display_name() == "Swish"

    def test_known_value(self):
        assert PaymentMethodType("swish") == PaymentMethodType.SWISH

    def test_unknown_value_falls_back_to_swish(self):
        assert PaymentMethodType("klarna") == PaymentMethodType.SWISH

    def test_empty_value_falls_back_to_swish(self):
        assert PaymentMethodType("") == PaymentMethodType.SWISH


# --- SettingsManager.is_payment_method_ready tests ---


@pytest.fixture
def settings_manager_with_payment_methods(settings_manager):
    settings_manager.add_string_setting(SettingName.PAYMENT_METHOD, "swish")
    settings_manager.add_string_setting(SettingName.PAYMENT_SWISH_NUMBER, "")
    return settings_manager


class TestIsPaymentMethodReady:
    def test_swish_with_number(self, settings_manager_with_payment_methods):
        sm = settings_manager_with_payment_methods
        sm.set_setting_value(SettingName.PAYMENT_SWISH_NUMBER, "1234567890")
        assert sm.is_payment_method_ready() is True

    def test_legacy_placeholder_is_treated_as_unconfigured(self, settings_file):
        legacy_settings = {
            SettingName.PAYMENT_SWISH_NUMBER.value: {
                "value": "0723071057",
                "default_value": "0723071057",
                "datatype": "string",
                "min_value": 0,
                "max_value": 0,
            }
        }
        settings_file.write_text(json.dumps(legacy_settings), encoding="utf-8")

        sm = SettingsManager(settings_file)
        sm.add_enum_setting(
            SettingName.PAYMENT_METHOD, PaymentMethodType.SWISH, PaymentMethodType
        )
        sm.add_string_setting(SettingName.PAYMENT_SWISH_NUMBER, "")

        assert sm.get_setting_value(SettingName.PAYMENT_SWISH_NUMBER) == ""
        assert (
            sm.settings[SettingName.PAYMENT_SWISH_NUMBER.value]["default_value"] == ""
        )
        assert sm.is_payment_method_ready() is False

    def test_legacy_placeholder_migration_preserves_other_settings(self, settings_file):
        legacy_settings = {
            SettingName.PAYMENT_SWISH_NUMBER.value: {
                "value": "0723071057",
                "default_value": "0723071057",
                "datatype": "string",
                "min_value": 0,
                "max_value": 0,
            },
            SettingName.SPILL_FACTOR.value: {
                "value": 2.5,
                "default_value": 1.05,
                "datatype": "float",
                "min_value": 1.0,
                "max_value": 10.0,
            },
        }
        settings_file.write_text(json.dumps(legacy_settings), encoding="utf-8")

        sm = SettingsManager(settings_file)
        sm.add_float_setting(SettingName.SPILL_FACTOR, 1.05, 1.0, 10.0)
        sm.add_enum_setting(
            SettingName.PAYMENT_METHOD, PaymentMethodType.SWISH, PaymentMethodType
        )
        sm.add_string_setting(SettingName.PAYMENT_SWISH_NUMBER, "")

        assert sm.get_setting_value(SettingName.SPILL_FACTOR) == 2.5
        assert sm.is_payment_method_ready() is False

    def test_custom_saved_number_with_legacy_default_is_ready_and_preserved(
        self, settings_file
    ):
        legacy_settings = {
            SettingName.PAYMENT_SWISH_NUMBER.value: {
                "value": "0700000000",
                "default_value": "0723071057",
                "datatype": "string",
                "min_value": 0,
                "max_value": 0,
            }
        }
        settings_file.write_text(json.dumps(legacy_settings), encoding="utf-8")

        sm = SettingsManager(settings_file)
        sm.add_enum_setting(
            SettingName.PAYMENT_METHOD, PaymentMethodType.SWISH, PaymentMethodType
        )
        sm.add_string_setting(SettingName.PAYMENT_SWISH_NUMBER, "")

        assert sm.get_setting_value(SettingName.PAYMENT_SWISH_NUMBER) == "0700000000"
        assert (
            sm.settings[SettingName.PAYMENT_SWISH_NUMBER.value]["default_value"] == ""
        )
        assert sm.is_payment_method_ready() is True

    def test_custom_saved_placeholder_number_stays_ready(self, settings_file):
        settings_file.write_text(
            json.dumps(
                {
                    SettingName.PAYMENT_SWISH_NUMBER.value: {
                        "value": "0723071057",
                        "default_value": "",
                        "datatype": "string",
                    }
                }
            ),
            encoding="utf-8",
        )

        sm = SettingsManager(settings_file)
        sm.add_enum_setting(
            SettingName.PAYMENT_METHOD, PaymentMethodType.SWISH, PaymentMethodType
        )
        sm.add_string_setting(SettingName.PAYMENT_SWISH_NUMBER, "")

        assert sm.get_setting_value(SettingName.PAYMENT_SWISH_NUMBER) == "0723071057"
        assert sm.is_payment_method_ready() is True

    def test_new_empty_default_is_unconfigured(self, settings_file):
        sm = SettingsManager(settings_file)
        sm.add_enum_setting(
            SettingName.PAYMENT_METHOD, PaymentMethodType.SWISH, PaymentMethodType
        )
        sm.add_string_setting(SettingName.PAYMENT_SWISH_NUMBER, "")

        assert sm.get_setting_value(SettingName.PAYMENT_SWISH_NUMBER) == ""
        assert sm.is_payment_method_ready() is False

    def test_swish_without_number(self, settings_manager_with_payment_methods):
        sm = settings_manager_with_payment_methods
        sm.set_setting_value(SettingName.PAYMENT_SWISH_NUMBER, "")
        assert sm.is_payment_method_ready() is False

    def test_swish_with_whitespace_number(self, settings_manager_with_payment_methods):
        sm = settings_manager_with_payment_methods
        sm.set_setting_value(SettingName.PAYMENT_SWISH_NUMBER, "   ")
        assert sm.is_payment_method_ready() is False

    def test_unknown_method_falls_back_to_swish(self, settings_manager):
        settings_manager.add_string_setting(SettingName.PAYMENT_METHOD, "unknown")
        settings_manager.add_string_setting(
            SettingName.PAYMENT_SWISH_NUMBER, "1234567890"
        )
        assert settings_manager.is_payment_method_ready() is True

    def test_unset_method_falls_back_to_swish(self, settings_manager):
        settings_manager.add_string_setting(SettingName.PAYMENT_METHOD, "")
        settings_manager.add_string_setting(
            SettingName.PAYMENT_SWISH_NUMBER, "1234567890"
        )
        assert settings_manager.is_payment_method_ready() is True


# --- SettingsManager validation tests ---


def test_add_setting_keeps_existing_value(settings_manager):
    settings_manager.add_float_setting(SettingName.SPILL_FACTOR, 1.0, 0.0, 10.0)
    settings_manager.set_setting_value(SettingName.SPILL_FACTOR, 2.0)

    settings_manager.add_float_setting(SettingName.SPILL_FACTOR, 5.0, 0.0, 10.0)

    assert settings_manager.get_setting_value(SettingName.SPILL_FACTOR) == 2.0


def test_add_bool_setting_rejects_non_bool_default(settings_manager):
    with pytest.raises(ValueError, match="must be a bool"):
        settings_manager.add_bool_setting(SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, 1)


def test_add_float_setting_rejects_non_numeric_default(settings_manager):
    with pytest.raises(ValueError, match="must be a number"):
        settings_manager.add_float_setting(SettingName.SPILL_FACTOR, "1.0", 0.0, 10.0)


def test_add_float_setting_rejects_bool_default(settings_manager):
    with pytest.raises(ValueError, match="must be a number"):
        settings_manager.add_float_setting(SettingName.SPILL_FACTOR, True, 0.0, 10.0)


def test_add_int_setting_rejects_non_int_default(settings_manager):
    with pytest.raises(ValueError, match="must be an int"):
        settings_manager.add_int_setting(
            SettingName.DEBUG_AUTO_LOGOUT_TIMER, 5.0, 1, 10
        )


def test_add_int_setting_rejects_bool_default(settings_manager):
    with pytest.raises(ValueError, match="must be an int"):
        settings_manager.add_int_setting(
            SettingName.DEBUG_AUTO_LOGOUT_TIMER, True, 1, 10
        )


def test_add_string_setting_rejects_non_string_default(settings_manager):
    with pytest.raises(ValueError, match="must be a string"):
        settings_manager.add_string_setting(SettingName.PAYMENT_SWISH_NUMBER, 123)


def test_add_enum_setting_rejects_wrong_enum_default(settings_manager):
    with pytest.raises(ValueError, match="must be a member of SampleEnum"):
        settings_manager.add_enum_setting(SettingName.LOG_LEVEL, "first", SampleEnum)


def test_set_int_setting_value(settings_manager):
    settings_manager.add_int_setting(SettingName.DEBUG_AUTO_LOGOUT_TIMER, 5, 1, 10)
    settings_manager.set_setting_value(SettingName.DEBUG_AUTO_LOGOUT_TIMER, 7)
    assert settings_manager.get_setting_value(SettingName.DEBUG_AUTO_LOGOUT_TIMER) == 7


def test_set_int_setting_rejects_non_integer(settings_manager):
    settings_manager.add_int_setting(SettingName.DEBUG_AUTO_LOGOUT_TIMER, 5, 1, 10)
    with pytest.raises(ValueError, match="must be an integer"):
        settings_manager.set_setting_value(SettingName.DEBUG_AUTO_LOGOUT_TIMER, "7")


def test_set_int_setting_rejects_bool_value(settings_manager):
    settings_manager.add_int_setting(SettingName.DEBUG_AUTO_LOGOUT_TIMER, 5, 1, 10)
    with pytest.raises(ValueError, match="must be an integer"):
        settings_manager.set_setting_value(SettingName.DEBUG_AUTO_LOGOUT_TIMER, True)


def test_set_float_setting_rejects_bool_value(settings_manager):
    settings_manager.add_float_setting(SettingName.SPILL_FACTOR, 1.0, 0.0, 10.0)
    with pytest.raises(ValueError, match="must be a float"):
        settings_manager.set_setting_value(SettingName.SPILL_FACTOR, True)


def test_set_int_setting_rejects_out_of_range(settings_manager):
    settings_manager.add_int_setting(SettingName.DEBUG_AUTO_LOGOUT_TIMER, 5, 1, 10)
    with pytest.raises(ValueError, match="must be between 1 and 10"):
        settings_manager.set_setting_value(SettingName.DEBUG_AUTO_LOGOUT_TIMER, 11)


def test_set_bool_setting_rejects_non_bool_value(settings_manager):
    settings_manager.add_bool_setting(SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, True)
    with pytest.raises(ValueError, match="must be a boolean"):
        settings_manager.set_setting_value(
            SettingName.AUTO_LOGOUT_ON_IDLE_ENABLE, "true"
        )


def test_set_string_setting_rejects_non_string_value(settings_manager):
    settings_manager.add_string_setting(SettingName.PAYMENT_SWISH_NUMBER, "0723071057")
    with pytest.raises(ValueError, match="must be a string"):
        settings_manager.set_setting_value(SettingName.PAYMENT_SWISH_NUMBER, 123)


def test_add_enum_setting_stores_allowed_values(settings_manager):
    settings_manager.add_enum_setting(
        SettingName.LOG_LEVEL, SampleEnum.FIRST, SampleEnum
    )

    assert settings_manager.settings[SettingName.LOG_LEVEL.value]["allowed_values"] == [
        "first",
        "second",
    ]
    settings_manager.set_setting_value(SettingName.LOG_LEVEL, SampleEnum.SECOND.value)
    assert settings_manager.get_setting_value(SettingName.LOG_LEVEL) == "second"


def test_set_enum_setting_rejects_unknown_value(settings_manager):
    settings_manager.add_enum_setting(
        SettingName.LOG_LEVEL, SampleEnum.FIRST, SampleEnum
    )

    with pytest.raises(ValueError, match="must be one of"):
        settings_manager.set_setting_value(SettingName.LOG_LEVEL, "third")

    assert settings_manager.get_setting_value(SettingName.LOG_LEVEL) == "first"


def test_add_enum_setting_backfills_allowed_values_for_loaded_setting(settings_file):
    legacy_settings = {
        SettingName.LOG_LEVEL.value: {
            "value": "second",
            "default_value": "first",
            "datatype": "enum",
        }
    }
    with open(settings_file, "w", encoding="utf-8") as file:
        json.dump(legacy_settings, file)

    settings_manager = SettingsManager(settings_file)
    settings_manager.add_enum_setting(
        SettingName.LOG_LEVEL, SampleEnum.FIRST, SampleEnum
    )

    assert settings_manager.get_setting_value(SettingName.LOG_LEVEL) == "second"
    assert settings_manager.settings[SettingName.LOG_LEVEL.value]["allowed_values"] == [
        "first",
        "second",
    ]
    with pytest.raises(ValueError, match="must be one of"):
        settings_manager.set_setting_value(SettingName.LOG_LEVEL, "third")


def test_set_unknown_setting_raises_key_error(settings_manager):
    with pytest.raises(KeyError):
        settings_manager.set_setting_value(SettingName.SPILL_FACTOR, 1.0)


def test_reset_unknown_setting_is_noop(settings_manager, settings_file):
    settings_manager.reset_setting(SettingName.SPILL_FACTOR)
    assert settings_manager.settings == {}
    assert not settings_file.exists()


class _FuturePaymentMethod(Enum):
    """Stand-in for a hypothetical non-Swish payment method."""

    SWISH = "swish"
    CARD = "card"


def test_is_payment_method_ready_false_for_non_swish_method(
    settings_manager, monkeypatch
):
    monkeypatch.setattr(
        "GuiApp.widgets.settingsManager.PaymentMethodType", _FuturePaymentMethod
    )
    settings_manager.add_string_setting(SettingName.PAYMENT_METHOD, "card")
    settings_manager.add_string_setting(SettingName.PAYMENT_SWISH_NUMBER, "1234567890")
    assert settings_manager.is_payment_method_ready() is False
