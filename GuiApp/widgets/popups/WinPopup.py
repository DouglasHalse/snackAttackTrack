from kivy.animation import Animation
from kivy.properties import NumericProperty
from kivy.uix.modalview import ModalView

from widgets.uiElements.textFit import fit_wrapped_font_size

_WON_ITEM_FONT_WIDTH_DIVISOR = 18.0


class WinPopup(ModalView):
    fitted_font_size = NumericProperty(0)

    def __init__(self, won_item, size=(400, 200), **kwargs):
        self._animating = False
        super().__init__(**kwargs)
        self.ids.won_item_label.text = f"You won: \n{won_item}"
        self.ids.won_item_label.bind(size=self._fit_won_item_label)
        self.appearAnimation = Animation(size=size, duration=0.2, t="out_back")
        self.appearAnimation.bind(on_complete=self.on_animation_complete)

    def _fit_won_item_label(self, label, *_args):
        # Fitting on every frame of the appear animation lays the text out
        # dozens of times while the label grows; the final size is fitted once.
        if self._animating or label.width <= 1 or label.height <= 1:
            return
        self.fitted_font_size = fit_wrapped_font_size(
            label.text,
            label.width,
            label.height,
            label.width / _WON_ITEM_FONT_WIDTH_DIVISOR,
        )

    def open(self, *largs, **kwargs):
        super().open(*largs, **kwargs)
        self._animating = True
        self.appearAnimation.start(self)

    def on_animation_complete(self, *args):
        self._animating = False
        self._fit_won_item_label(self.ids.won_item_label)
        self.ids.particle_emitter.emit_burst(
            particle_count=800,
            colors=[
                (8 / 255, 127 / 255, 140 / 255),
                (255 / 255, 169 / 255, 194 / 255),
                (165 / 255, 231 / 255, 234 / 255),
            ],
            particle_size=self.width / 80,
        )
