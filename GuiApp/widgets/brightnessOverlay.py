"""Full-screen dimming overlay used by the software brightness backend."""

from kivy.graphics import Color, Rectangle
from kivy.properties import NumericProperty
from kivy.uix.widget import Widget


class BrightnessOverlay(Widget):
    """Transparent full-screen black layer; never consumes touches."""

    brightness = NumericProperty(100)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (1, 1)
        self.pos = (0, 0)
        with self.canvas:
            self._color = Color(0, 0, 0, 0)
            self._rect = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=self._redraw, size=self._redraw, brightness=self._redraw)
        self._redraw()

    def set_brightness_percent(self, percent):
        try:
            value = float(percent)
        except (TypeError, ValueError):
            value = 100.0
        self.brightness = max(5.0, min(100.0, value))

    def _redraw(self, *_args):
        darkness = (100.0 - self.brightness) / 100.0 * 0.75
        self._color.rgba = (0.0, 0.0, 0.0, darkness)
        self._rect.pos = self.pos
        self._rect.size = self.size

    def on_touch_down(self, touch):
        return False

    def on_touch_move(self, touch):
        return False

    def on_touch_up(self, touch):
        return False
