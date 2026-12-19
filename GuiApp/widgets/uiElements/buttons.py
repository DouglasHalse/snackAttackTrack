from kivy.core.text import Label as CoreLabel
from kivy.properties import NumericProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from widgets.uiElements.layouts import ClickableRoundedTwoColorGridLayout
from widgets.uiElements.behaviors import PressAnimator

_BASE_FONT_WIDTH_DIVISOR = 8.0
_FIT_TEXT_WIDTH_RATIO = 0.87


def _measure_bold_text_width(text, font_size):
    label = CoreLabel(text=text, font_size=font_size, bold=True)
    label.refresh()
    return label.texture.size[0]


def fit_label_font_size(text, width):
    """Largest font size up to ``width / 8`` that keeps the text within 87% of ``width``."""
    base_font_size = width / _BASE_FONT_WIDTH_DIVISOR
    if not text or width <= 0:
        return base_font_size
    max_text_width = width * _FIT_TEXT_WIDTH_RATIO
    measured_width = _measure_bold_text_width(text, base_font_size)
    if measured_width <= max_text_width:
        return base_font_size
    font_size = base_font_size * max_text_width / measured_width
    # Glyph widths round to whole pixels: re-measure and shrink until the
    # rendered text is genuinely within the limit.
    for _ in range(4):
        measured_width = _measure_bold_text_width(text, font_size)
        if measured_width <= max_text_width:
            break
        font_size *= max_text_width / measured_width
    return font_size


class ClickableBoxLayout(ButtonBehavior, BoxLayout):
    pass


class PressButtonBase(PressAnimator, ButtonBehavior, FloatLayout):
    pass


class PressButton(PressButtonBase):
    button_color_name = StringProperty("green_button")


class GreenButton(PressButton):
    pass


class OrangeButton(PressButton):
    pass


class RedButton(PressButton):
    pass


class ImageAndTextButton(ClickableRoundedTwoColorGridLayout):
    text = StringProperty("")
    image_path = StringProperty("")
    fitted_font_size = NumericProperty(0.0)

    def on_kv_post(self, _):
        self.ids.text.bind(width=self._update_fitted_font_size)
        self._update_fitted_font_size()

    def on_text(self, *_args):
        self._update_fitted_font_size()

    def _update_fitted_font_size(self, *_args):
        label = self.ids.get("text")
        width = label.width if label is not None else self.width
        self.fitted_font_size = fit_label_font_size(self.text, width)
