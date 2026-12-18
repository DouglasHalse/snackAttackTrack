import re
from decimal import Decimal, InvalidOperation

from kivy.clock import Clock
from kivy.properties import BooleanProperty, StringProperty
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.modalview import ModalView
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget


PERCENTAGE_INPUT_FILTER = "percentage"
NUMERIC_INPUT_FILTERS = ("float", "currency", "int", PERCENTAGE_INPUT_FILTER)


class ReadOnlyValue(Label):
    pass


class EditableValue(Widget):
    text = StringProperty("")
    hint_text = StringProperty("")
    focus = BooleanProperty(False)

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            self.focus = True
            return True
        return super().on_touch_down(touch)


def percentageDigits(text: str) -> str:
    """Return only the digits of a percentage text."""
    return re.sub(r"[^0-9]", "", text)


def formatPercentageDigits(digits: str) -> str:
    """Mask raw digits as X.XX%, e.g. "1237" -> "12.37%"."""
    digits = digits.lstrip("0") or "0"
    digits = digits.rjust(3, "0")
    return f"{digits[:-2]}.{digits[-2:]}%"


def formatPercentage(fraction: float) -> str:
    """Format a fraction as X.XX%, e.g. 0.05 -> "5.00%"."""
    return f"{fraction * 100:.2f}%"


def parsePercentage(text: str) -> float:
    """Parse an X.XX% text into a fraction, e.g. "5.00%" -> 0.05."""
    stripped = text.strip()
    if not stripped.endswith("%"):
        raise ValueError(f"Not a percentage: '{text}'")
    try:
        return float(Decimal(stripped[:-1].strip()) / 100)
    except InvalidOperation as exc:
        raise ValueError(f"Not a percentage: '{text}'") from exc


class PercentageTextInput(TextInput):
    """TextInput whose text always has the form X.XX%.

    Typed digits shift into the value from the right: 1, 2, 3, 7 turns
    0.00% into 0.01%, 0.12%, 1.23% and 12.37%. Backspace drops the last
    digit and every non-digit character is ignored. Deleting a selection
    re-masks the remaining digits, so the text keeps the X.XX% form.
    """

    # text and cursor are Kivy properties; Kivy exposes selection bounds only
    # through private fields.
    # pylint: disable=attribute-defined-outside-init,protected-access

    def insert_text(self, substring, from_undo=False):
        digits = percentageDigits(self.text) + percentageDigits(substring)
        self._setDigits(digits)

    def delete_selection(self, from_undo=False):
        if not self._selection:
            return
        start, end = sorted((self._selection_from, self._selection_to))
        remaining = self.text[:start] + self.text[end:]
        self.cancel_selection()
        self._setDigits(percentageDigits(remaining))

    def do_backspace(self, from_undo=False, mode="bkspc"):
        self._setDigits(percentageDigits(self.text)[:-1])

    def _setDigits(self, digits: str):
        self.text = formatPercentageDigits(digits)
        self.cursor = self.get_cursor_from_index(len(self.text))


def enablePercentageInput(text_input: TextInput) -> None:
    """Turn a kv-created TextInput into a PercentageTextInput."""
    text_input.__class__ = PercentageTextInput
    text_input.input_filter = None


class TextInputWithHeader(GridLayout):
    def __init__(self, enableVirtualKeyboardEntry: bool = True, **kwargs):
        super().__init__(**kwargs)
        self.enableVirtualKeyboardEntry = enableVirtualKeyboardEntry
        Clock.schedule_once(self.init_ui, 0)

    def init_ui(self, dt):
        if self.input_filter == PERCENTAGE_INPUT_FILTER:
            enablePercentageInput(self.ids["input"])
        self.ids["input"].bind(focus=self.on_focus)

    def setInputChangedCallback(self, callback):
        self.ids["input"].bind(text=callback)

    def getText(self) -> str:
        return self.ids["input"].text

    def setText(self, text: str):
        self.ids["input"].text = text

    def clearText(self):
        self.ids["input"].text = ""

    def doBackspace(self):
        self.ids["input"].do_backspace()

    def insertText(self, text: str):
        self.ids["input"].insert_text(text)

    def setFocus(self, value: bool):
        self.ids["input"].focus = value

    def on_focus(self, instance, value):
        if value and self.enableVirtualKeyboardEntry:
            TextInputPopup(
                originalTextInputWidget=self.ids["input"],
                headerText=self.header_text,
                hintText=self.hint_text,
                inputFilter=self.input_filter,
            ).open()


class TextInputPopup(ModalView):
    def __init__(
        self,
        originalTextInputWidget,
        headerText: str,
        hintText: str,
        inputFilter: str,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.originalTextInputWidget = originalTextInputWidget
        self.input_filter = inputFilter

        # Make copy of input widget
        self.ids["textInput"].header_text = headerText
        self.ids["textInput"].hint_text = hintText
        self.ids["textInput"].input_filter = (
            "float" if inputFilter == "currency" else inputFilter
        )
        self.ids["textInput"].setText(self.originalTextInputWidget.text)
        self.isCapslockActive = False

        if inputFilter in NUMERIC_INPUT_FILTERS:
            self.ids["virtualKeyboard"].layout = "keyboards/numericKeyboardLayout.json"
        else:
            self.ids["virtualKeyboard"].layout = "keyboards/swedishKeyboardLayout.json"

        self.ids["virtualKeyboard"].bind(on_key_up=self.virtualKeyboardInputUp)

    def virtualKeyboardInputUp(self, keyboard, keycode, *args):
        if keycode == "backspace":
            self.ids["textInput"].doBackspace()
            return

        if keycode in ("enter", "escape", "layout"):
            self.dismiss()
            return

        if keycode == "tab":
            return

        if keycode in ("capslock", "shift"):
            self.isCapslockActive = not self.isCapslockActive
            return

        finalSymbolToAdd = keycode

        if keycode == "spacebar":
            finalSymbolToAdd = " "

        if self.isCapslockActive:
            finalSymbolToAdd = finalSymbolToAdd.upper()

        if self.input_filter == "currency":
            current_text = self.ids["textInput"].getText()
            cursor_index = self.ids["textInput"].ids["input"].cursor_index()
            # Simulate the new text after input at the cursor position
            new_text = (
                current_text[:cursor_index]
                + finalSymbolToAdd
                + current_text[cursor_index:]
            )
            # Only allow digits and one decimal point, and max two decimals

            if not re.match(r"^\d*\.?\d{0,2}$", new_text):
                return

        self.ids["textInput"].insertText(finalSymbolToAdd)

        if keyboard.have_capslock:
            self.isCapslockActive = False
            keyboard.have_capslock = False
            keyboard.active_keys.clear()

    def on_dismiss(self):
        self.originalTextInputWidget.text = self.ids["textInput"].getText()
        self.originalTextInputWidget.focus = False
        return super().on_dismiss()
