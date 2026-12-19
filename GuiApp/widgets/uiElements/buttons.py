from kivy.properties import NumericProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.floatlayout import FloatLayout
from widgets.uiElements.layouts import ClickableRoundedTwoColorGridLayout
from widgets.uiElements.behaviors import PressAnimator
from widgets.uiElements.textFit import fit_label_font_size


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
