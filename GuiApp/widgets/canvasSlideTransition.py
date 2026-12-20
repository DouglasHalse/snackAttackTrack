"""Slide transition that translates the screens' canvases instead of their pos."""

from kivy.animation import AnimationTransition
from kivy.graphics import PopMatrix, PushMatrix, Translate
from kivy.uix.screenmanager import SlideTransition, TransitionBase

GROUP = "canvas_slide_transition"


class CanvasSlideTransition(SlideTransition):
    """Slide between screens by translating canvases, leaving Screen.pos alone.

    SlideTransition writes ``screen_in.x`` / ``screen_out.x`` every frame.
    GridLayoutScreen screens bind ``pos`` to a layout trigger, so every frame
    re-lays out both widget trees and re-evaluates their kv rules (17-23 ms of
    Clock work per frame on the Pi 3B+). Wrapping each screen's canvas in a
    PushMatrix/Translate/PopMatrix context renders the same sliding picture
    without touching any widget geometry.

    Screens rest at ``manager.pos`` (where ScreenManager puts them) and the
    wrapper's Translate carries the slide offset relative to that.
    """

    GROUP = GROUP

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._wrappers = {}

    def add_screen(self, screen):
        super().add_screen(screen)
        self._wrap(self.screen_in)
        self._wrap(self.screen_out)

    def on_progress(self, progression):
        in_x, in_y, out_x, out_y = self._offsets(progression)
        self._set_offset(self.screen_in, in_x, in_y)
        self._set_offset(self.screen_out, out_x, out_y)

    def on_complete(self):
        for screen in list(self._wrappers):
            self._unwrap(screen)
        for screen in (self.screen_in, self.screen_out):
            if screen is not None and screen.pos != self.manager.pos:
                screen.pos = self.manager.pos
        # Skip SlideTransition.on_complete: its unconditional pos reset would
        # trigger a relayout of the outgoing screen on the normal path.
        TransitionBase.on_complete(self)

    def offset(self, screen):
        """Return the current canvas translation ``(x, y)`` of ``screen``."""
        wrapper = self._wrappers.get(screen)
        if wrapper is None:
            return 0.0, 0.0
        return wrapper[1].x, wrapper[1].y

    def _offsets(self, progression):
        width, height = self.manager.size
        progression = AnimationTransition.out_quad(progression)
        direction = self.direction
        if direction == "left":
            return width * (1 - progression), 0.0, -width * progression, 0.0
        if direction == "right":
            return -width * (1 - progression), 0.0, width * progression, 0.0
        if direction == "down":
            return 0.0, height * (1 - progression), 0.0, -height * progression
        return 0.0, -height * (1 - progression), 0.0, height * progression

    def _wrap(self, screen):
        if screen is None or screen in self._wrappers:
            return
        push = PushMatrix(group=self.GROUP)
        translate = Translate(group=self.GROUP)
        pop = PopMatrix(group=self.GROUP)
        screen.canvas.before.insert(0, push)
        screen.canvas.before.insert(1, translate)
        screen.canvas.after.add(pop)
        self._wrappers[screen] = (push, translate, pop)

    def _unwrap(self, screen):
        wrapper = self._wrappers.pop(screen, None)
        if wrapper is None:
            return
        push, translate, pop = wrapper
        screen.canvas.before.remove(push)
        screen.canvas.before.remove(translate)
        screen.canvas.after.remove(pop)

    def _set_offset(self, screen, x, y):
        wrapper = self._wrappers.get(screen)
        if wrapper is not None:
            wrapper[1].x = x
            wrapper[1].y = y
