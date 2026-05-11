import json
import os
from enum import Enum
from typing import Any, Callable, Dict

from logger import get_logger


logger = get_logger(__name__)


class SettingName(Enum):
    SPILL_FACTOR = "spill_factor"
    AUTO_LOGOUT_ON_IDLE_ENABLE = "auto_logout_on_idle_enable"
    AUTO_LOGOUT_ON_IDLE_TIME = "auto_logout_on_idle_time"
    AUTO_LOGOUT_AFTER_PURCHASE = "auto_logout_after_purchase"
    PURCHASE_FEE = "purchase_fee"
    PAYMENT_METHOD = "payment_method"
    PAYMENT_SWISH_NUMBER = "payment_swish_number"
    GO_TO_SPLASH_SCREEN_ON_IDLE_ENABLE = "go_to_splash_screen_on_idle_enable"
    GO_TO_SPLASH_SCREEN_ON_IDLE_TIME = "go_to_splash_screen_on_idle_time"
    ORDER_INVENTORY_BY_MOST_PURCHASED = "order_inventory_by_most_purchased"
    ENABLE_GAMBLING = "enable_gambling"
    EXCITING_GAMBLING = "exciting_gambling"
    LOG_LEVEL = "log_level"
    DEBUG_AUTO_LOGOUT_TIMER = "debug_auto_logout_timer"


class PaymentMethodType(Enum):
    """Supported payment method options."""

    SWISH = "swish"

    def display_name(self) -> str:
        """Return a human-readable name for this payment method."""
        return self.value.replace("_", " ").title()

    @classmethod
    def _missing_(cls, value):
        # EnumSettingRow constructs members from stored values; unknown ones fall back.
        return cls.SWISH


def get_presentable_setting_name(settingName: SettingName):
    return settingName.value.replace("_", " ").title()


class SettingDataType(Enum):
    INT = "int"
    FLOAT = "float"
    BOOL = "bool"
    STRING = "string"
    ENUM = "enum"


class SettingsManager:
    def __init__(self, file_path):
        self.file_path = file_path
        self.settings = {}
        self.callbacks: Dict[str, Callable[[Any], None]] = {}
        self.load_settings()

    def _add_setting(
        self,
        settingName: SettingName,
        default_value,
        datatype: SettingDataType,
        min_value=None,
        max_value=None,
    ):
        if settingName.value not in self.settings:
            setting = {
                "value": default_value,
                "default_value": default_value,
                "datatype": datatype.value,
            }
            if min_value is not None:
                setting["min_value"] = min_value
            if max_value is not None:
                setting["max_value"] = max_value
            self.settings[settingName.value] = setting

    def add_bool_setting(self, settingName: SettingName, default: bool):
        if not isinstance(default, bool):
            raise ValueError(f"Default for '{settingName.value}' must be a bool")
        self._add_setting(settingName, default, SettingDataType.BOOL)

    def add_float_setting(
        self,
        settingName: SettingName,
        default: float,
        min_value: float,
        max_value: float,
    ):
        if not isinstance(default, (float, int)):
            raise ValueError(f"Default for '{settingName.value}' must be a number")
        self._add_setting(
            settingName, default, SettingDataType.FLOAT, min_value, max_value
        )

    def add_int_setting(
        self, settingName: SettingName, default: int, min_value: int, max_value: int
    ):
        if not isinstance(default, int):
            raise ValueError(f"Default for '{settingName.value}' must be an int")
        self._add_setting(
            settingName, default, SettingDataType.INT, min_value, max_value
        )

    def add_string_setting(self, settingName: SettingName, default: str):
        if not isinstance(default, str):
            raise ValueError(f"Default for '{settingName.value}' must be a string")
        self._add_setting(settingName, default, SettingDataType.STRING)

    def add_enum_setting(self, settingName: SettingName, default, enum_type):
        if not isinstance(default, enum_type):
            raise ValueError(
                f"Default for '{settingName.value}' must be a member of "
                f"{enum_type.__name__}"
            )
        self._add_setting(settingName, default.value, SettingDataType.ENUM)

    def get_setting_value(self, settingName: SettingName):
        return self.settings[settingName.value]["value"]

    def is_value_within_range(self, settingName: SettingName, value):
        setting = self.settings[settingName.value]
        if setting["datatype"] not in (
            SettingDataType.INT.value,
            SettingDataType.FLOAT.value,
        ):
            raise ValueError(
                "Range check is only supported for numeric settings, "
                f"'{settingName.value}' is {setting['datatype']}"
            )
        return setting["min_value"] <= value <= setting["max_value"]

    def set_setting_value(self, settingName: SettingName, value):
        if settingName.value in self.settings:
            old_value = self.settings[settingName.value].get("value", None)
            setting = self.settings[settingName.value]
            datatype = setting["datatype"]

            if datatype == SettingDataType.INT.value:
                min_value = setting["min_value"]
                max_value = setting["max_value"]
                if not isinstance(value, int):
                    raise ValueError(
                        f"Value for {get_presentable_setting_name(settingName)} must be an integer"
                    )
                if not self.is_value_within_range(settingName, value):
                    raise ValueError(
                        f"Value for {get_presentable_setting_name(settingName)} must be between {min_value} and {max_value}"
                    )
            elif datatype == SettingDataType.FLOAT.value:
                min_value = setting["min_value"]
                max_value = setting["max_value"]
                if not isinstance(value, (float, int)):
                    raise ValueError(
                        f"Value for {get_presentable_setting_name(settingName)} must be a float"
                    )
                if not self.is_value_within_range(settingName, value):
                    raise ValueError(
                        f"Value for {get_presentable_setting_name(settingName)} must be between {min_value} and {max_value}"
                    )
            elif datatype == SettingDataType.BOOL.value:
                if not isinstance(value, bool):
                    raise ValueError(
                        f"Value for {get_presentable_setting_name(settingName)} must be a boolean"
                    )
            elif datatype == SettingDataType.STRING.value:
                if not isinstance(value, str):
                    raise ValueError(
                        f"Value for {get_presentable_setting_name(settingName)} must be a string"
                    )

            self.settings[settingName.value]["value"] = value
            logger.info(
                "Setting '%s' changed: '%s' -> '%s'",
                settingName.value,
                old_value,
                value,
            )
            self.save_settings()
            self._notify_setting_change(settingName, value)
        else:
            raise KeyError(f"Setting {settingName.value} not found")

    def load_settings(self):
        if os.path.exists(self.file_path):
            with open(self.file_path, "r", encoding="utf-8") as file:
                self.settings = json.load(file)
        else:
            self.settings = {}

    def save_settings(self):
        numeric_datatypes = (
            SettingDataType.INT.value,
            SettingDataType.FLOAT.value,
        )
        for setting in self.settings.values():
            if setting.get("datatype") not in numeric_datatypes:
                setting.pop("min_value", None)
                setting.pop("max_value", None)
        with open(self.file_path, "w", encoding="utf-8") as file:
            json.dump(self.settings, file, indent=4)

    def reset_setting(self, key: SettingName):
        if key.value in self.settings:
            self.settings[key.value]["value"] = self.settings[key.value][
                "default_value"
            ]
            self.save_settings()
            self._notify_setting_change(key, self.settings[key.value]["value"])

    def register_on_setting_change_callback(
        self, settingName: SettingName, callback: Callable[[Any], None]
    ):
        self.callbacks[settingName.value] = callback

    def _notify_setting_change(self, settingName: SettingName, value):
        if settingName.value in self.callbacks:
            self.callbacks[settingName.value](value)

    def is_payment_method_ready(self) -> bool:
        """Check whether the currently selected payment method is fully configured."""
        method = PaymentMethodType(
            self.get_setting_value(settingName=SettingName.PAYMENT_METHOD)
        )
        if method == PaymentMethodType.SWISH:
            number = self.get_setting_value(
                settingName=SettingName.PAYMENT_SWISH_NUMBER
            )
            return isinstance(number, str) and bool(number.strip())
        return False
