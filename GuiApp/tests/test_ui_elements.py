"""Tests for shared UI element widgets."""

# pylint: disable=protected-access,import-outside-toplevel

import math
import types

import pytest
from kivy.clock import Clock
from kivy.factory import Factory
from kivy.uix.widget import Widget

from tests.helpers import wait_for, wait_frames
import widgets.uiElements.labels as labels_module
import widgets.uiElements.scrollviews as scrollviews_module
import widgets.uiElements.textInputs as text_inputs_module
from widgets.clickableTable import ClickableTableEntry
from widgets.editSystemSettingsScreen import SettingToggleButton
from widgets.uiElements.buttons import (
    ClickableBoxLayout,
    PressButton,
    PressButtonBase,
)
from widgets.uiElements.labels import AutoScrollingLabel
from widgets.uiElements.navigationHeader import (
    NavigationBackButton,
    NavigationHeader,
    NavigationSettingsButton,
)
from widgets.uiElements.ParticleEmitter import ParticleEmitter
from widgets.uiElements.scrollviews import FastTouchScrollView
from widgets.uiElements.textInputs import (
    PercentageTextInput,
    TextInputPopup,
    TextInputWithHeader,
    formatPercentage,
    formatPercentageDigits,
    parsePercentage,
)


def _make_touch(x, y):
    """Create a Kivy touch positioned in window coordinates."""
    from kivy.core.window import Window
    from kivy.tests.common import UnitTestTouch

    touch = UnitTestTouch(x, y)
    touch.scale_for_screen(Window.width, Window.height)
    return touch


async def _open_text_input_popup(text="", input_filter=None):
    """Open a TextInputPopup over a fresh TextInputWithHeader field."""
    original = TextInputWithHeader(enableVirtualKeyboardEntry=False)
    await wait_frames(1)
    original.setText(text)
    popup = TextInputPopup(
        originalTextInputWidget=original.ids["input"],
        headerText="Header",
        hintText="Hint",
        inputFilter=input_filter,
    )
    popup.open()
    await wait_for(
        lambda: bool(popup.ids.textInput.ids.input._lines),
        message="popup text input did not initialise",
    )
    return original, popup


# --- TextInputWithHeader ---


@pytest.mark.asyncio
async def test_text_input_with_header_editing_helpers(kivy_app):
    field = TextInputWithHeader(
        enableVirtualKeyboardEntry=False, header_text="Name", hint_text="Enter name"
    )
    await wait_frames(2)

    field.setText("abc")
    assert field.getText() == "abc"
    field.insertText("d")
    assert field.getText() == "abcd"
    field.doBackspace()
    assert field.getText() == "abc"
    field.clearText()
    assert field.getText() == ""


@pytest.mark.asyncio
async def test_text_input_with_header_focus_without_virtual_keyboard(
    kivy_app, monkeypatch
):
    created_popups = []
    monkeypatch.setattr(
        text_inputs_module,
        "TextInputPopup",
        lambda **kwargs: created_popups.append(kwargs),
    )
    field = TextInputWithHeader(enableVirtualKeyboardEntry=False)
    await wait_frames(1)

    field.setFocus(True)
    await wait_frames(1)
    assert field.ids["input"].focus is True
    assert not created_popups

    field.setFocus(False)
    assert field.ids["input"].focus is False
    assert not created_popups


@pytest.mark.asyncio
async def test_text_input_with_header_focus_opens_popup_when_enabled(
    kivy_app, monkeypatch
):
    opened = []
    created = {}

    class FakePopup:
        def __init__(self, **kwargs):
            created.update(kwargs)

        def open(self):
            opened.append(self)

    monkeypatch.setattr(text_inputs_module, "TextInputPopup", FakePopup)
    field = TextInputWithHeader(
        enableVirtualKeyboardEntry=True,
        header_text="Name",
        hint_text="Enter name",
        input_filter="int",
    )
    await wait_frames(1)

    field.setFocus(True)
    await wait_frames(1)
    assert len(opened) == 1
    assert created["originalTextInputWidget"] is field.ids["input"]
    assert created["headerText"] == "Name"
    assert created["hintText"] == "Enter name"
    assert created["inputFilter"] == "int"

    field.setFocus(False)
    await wait_frames(1)
    assert len(opened) == 1


def test_percentage_helpers_format_and_parse():
    assert formatPercentageDigits("000") == "0.00%"
    assert formatPercentageDigits("5") == "0.05%"
    assert formatPercentageDigits("1237") == "12.37%"
    assert formatPercentageDigits("40005") == "400.05%"
    assert formatPercentage(0.05) == "5.00%"
    assert formatPercentage(4.0005) == "400.05%"
    assert parsePercentage("0.00%") == 0.0
    assert parsePercentage("5.00%") == 0.05
    assert parsePercentage("12.37%") == 0.1237
    assert parsePercentage("66.60%") == 0.666
    assert math.isnan(parsePercentage("nan%"))
    assert math.isinf(parsePercentage("inf%"))
    with pytest.raises(ValueError):
        parsePercentage("5.00")
    with pytest.raises(ValueError):
        parsePercentage("abc%")
    with pytest.raises(ValueError):
        parsePercentage("%")


@pytest.mark.asyncio
async def test_percentage_text_input_masks_typed_digits(kivy_app):
    text_input = PercentageTextInput()
    await wait_frames(1)
    text_input.text = "0.00%"

    for digit, expected in zip("1237", ("0.01%", "0.12%", "1.23%", "12.37%")):
        text_input.insert_text(digit)
        assert text_input.text == expected

    text_input.insert_text("a.%")
    assert text_input.text == "12.37%"

    text_input.do_backspace()
    assert text_input.text == "1.23%"

    text_input.text = "0.00%"
    text_input.insert_text("40005")
    assert text_input.text == "400.05%"


@pytest.mark.asyncio
async def test_percentage_text_input_selection_delete_remasks(kivy_app):
    text_input = PercentageTextInput()
    await wait_frames(1)

    text_input.text = "12.37%"
    text_input.select_all()
    text_input.delete_selection()
    assert text_input.text == "0.00%"

    text_input.text = "12.37%"
    text_input.select_text(0, 3)
    text_input.delete_selection()
    assert text_input.text == "0.37%"

    text_input.text = "12.37%"
    text_input.delete_selection()
    assert text_input.text == "12.37%"


@pytest.mark.asyncio
async def test_text_input_with_header_percentage_filter(kivy_app):
    changes = []
    field = TextInputWithHeader(
        enableVirtualKeyboardEntry=False, input_filter="percentage"
    )
    await wait_frames(2)
    assert isinstance(field.ids["input"], PercentageTextInput)
    field.setInputChangedCallback(lambda instance, value: changes.append(value))

    field.setText("0.00%")
    changes.clear()
    field.insertText("1237")
    field.insertText("7")

    assert field.getText() == "123.77%"
    assert changes[-1] == "123.77%"

    field.doBackspace()
    assert field.getText() == "12.37%"


# --- TextInputPopup ---


@pytest.mark.asyncio
async def test_text_input_popup_swedish_layout_and_initial_state(kivy_app):
    field = TextInputWithHeader(enableVirtualKeyboardEntry=False)
    await wait_frames(1)
    field.setText("hello")

    popup = TextInputPopup(
        originalTextInputWidget=field.ids["input"],
        headerText="Name",
        hintText="Enter name",
        inputFilter=None,
    )

    assert popup.ids.virtualKeyboard.layout == "keyboards/swedishKeyboardLayout.json"
    assert popup.ids.textInput.header_text == "Name"
    assert popup.ids.textInput.hint_text == "Enter name"
    assert popup.ids.textInput.ids["input"].input_filter is None
    assert popup.ids.textInput.getText() == "hello"
    assert popup.isCapslockActive is False


@pytest.mark.asyncio
async def test_text_input_popup_numeric_layouts(kivy_app):
    field = TextInputWithHeader(enableVirtualKeyboardEntry=False)
    await wait_frames(1)

    for input_filter in ("float", "currency", "int", "percentage"):
        popup = TextInputPopup(
            originalTextInputWidget=field.ids["input"],
            headerText="Amount",
            hintText="0.00",
            inputFilter=input_filter,
        )

        assert (
            popup.ids.virtualKeyboard.layout == "keyboards/numericKeyboardLayout.json"
        )
        expected_filter = "float" if input_filter == "currency" else input_filter
        if input_filter == "percentage":
            expected_filter = None
        assert popup.ids.textInput.ids["input"].input_filter == expected_filter


@pytest.mark.asyncio
async def test_text_input_popup_keyboard_handlers(kivy_app):
    _, popup = await _open_text_input_popup(text="ab")
    dismiss_calls = []
    original_dismiss = popup.dismiss
    popup.dismiss = lambda *args, **kwargs: dismiss_calls.append((args, kwargs))
    try:
        vkb = popup.ids.virtualKeyboard

        vkb.dispatch("on_key_up", "x", *[])
        assert popup.ids.textInput.getText() == "abx"

        vkb.dispatch("on_key_up", "backspace", *[])
        assert popup.ids.textInput.getText() == "ab"

        vkb.dispatch("on_key_up", "tab", *[])
        assert popup.ids.textInput.getText() == "ab"
        assert not dismiss_calls

        vkb.dispatch("on_key_up", "shift", *[])
        assert popup.isCapslockActive is True
        vkb.dispatch("on_key_up", "c", *[])
        assert popup.ids.textInput.getText() == "abC"

        vkb.dispatch("on_key_up", "capslock", *[])
        assert popup.isCapslockActive is False

        vkb.dispatch("on_key_up", "spacebar", *[])
        assert popup.ids.textInput.getText() == "abC "

        for key in ("layout", "escape", "enter"):
            vkb.dispatch("on_key_up", key, *[])
        assert len(dismiss_calls) == 3
    finally:
        popup.dismiss = original_dismiss
        popup.dismiss(animation=False)


@pytest.mark.asyncio
async def test_text_input_popup_resets_keyboard_capslock_state(kivy_app):
    _, popup = await _open_text_input_popup(text="")
    try:
        vkb = popup.ids.virtualKeyboard
        popup.isCapslockActive = True
        vkb.have_capslock = True
        vkb.active_keys[-1] = (0, 0)

        vkb.dispatch("on_key_up", "z", *[])

        assert popup.ids.textInput.getText() == "Z"
        assert popup.isCapslockActive is False
        assert vkb.have_capslock is False
        assert len(vkb.active_keys) == 0
    finally:
        popup.dismiss(animation=False)


@pytest.mark.asyncio
async def test_text_input_popup_currency_filter_rejects_invalid_input(kivy_app):
    _, popup = await _open_text_input_popup(input_filter="currency")
    try:
        assert popup.ids.textInput.input_filter == "float"
        vkb = popup.ids.virtualKeyboard

        for key in ("1", "2", ".", "3", "4"):
            vkb.dispatch("on_key_up", key, *[])
        assert popup.ids.textInput.getText() == "12.34"

        for key in ("5", ".", "a"):
            vkb.dispatch("on_key_up", key, *[])
        assert popup.ids.textInput.getText() == "12.34"
    finally:
        popup.dismiss(animation=False)


@pytest.mark.asyncio
async def test_text_input_popup_currency_filter_uses_cursor_position(kivy_app):
    _, popup = await _open_text_input_popup(input_filter="currency")
    try:
        text_input = popup.ids.textInput
        inner_input = text_input.ids["input"]
        vkb = popup.ids.virtualKeyboard
        text_input.setText("1.23")
        inner_input.cursor = (0, 0)
        assert inner_input.cursor_index() == 0

        vkb.dispatch("on_key_up", "0", *[])

        assert text_input.getText() == "01.23"

        inner_input.cursor = (1, 0)
        vkb.dispatch("on_key_up", ".", *[])

        assert text_input.getText() == "01.23"
    finally:
        popup.dismiss(animation=False)


@pytest.mark.asyncio
async def test_text_input_popup_dismiss_copies_text_to_original(kivy_app):
    original, popup = await _open_text_input_popup(text="1")
    vkb = popup.ids.virtualKeyboard

    vkb.dispatch("on_key_up", "2", *[])
    assert popup.ids.textInput.getText() == "12"

    vkb.dispatch("on_key_up", "enter", *[])

    assert original.getText() == "12"
    assert original.ids["input"].focus is False
    await wait_for(
        lambda: popup.parent is None, message="popup was not removed from the window"
    )


@pytest.mark.asyncio
async def test_text_input_popup_percentage_filter_masks_keys(kivy_app):
    original, popup = await _open_text_input_popup(
        text="0.00%", input_filter="percentage"
    )
    await wait_frames(1)
    try:
        assert popup.input_filter == "percentage"
        assert (
            popup.ids.virtualKeyboard.layout == "keyboards/numericKeyboardLayout.json"
        )
        assert isinstance(popup.ids.textInput.ids["input"], PercentageTextInput)
        vkb = popup.ids.virtualKeyboard

        for key in ("1", "2", "3", "7"):
            vkb.dispatch("on_key_up", key, *[])
        assert popup.ids.textInput.getText() == "12.37%"

        vkb.dispatch("on_key_up", "backspace", *[])
        assert popup.ids.textInput.getText() == "1.23%"

        vkb.dispatch("on_key_up", ".", *[])
        assert popup.ids.textInput.getText() == "1.23%"
    finally:
        popup.dismiss(animation=False)
    assert original.getText() == "1.23%"


# --- FastTouchScrollView ---


@pytest.mark.asyncio
async def test_fast_touch_scroll_view_dispatches_touch_down_to_children(kivy_app):
    class RecordingChild(Widget):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.touches = []

        def on_touch_down(self, touch):
            self.touches.append(touch)
            return True

    scroll = FastTouchScrollView(size=(200, 200), pos=(0, 0))
    child = RecordingChild(size_hint=(None, None), size=(400, 400))
    scroll.add_widget(child)
    await wait_frames(2)

    touch = _make_touch(50, 50)
    try:
        assert scroll.on_scroll_start(touch) is True
        assert child.touches == [touch]
        assert scroll._touch is touch
    finally:
        scroll.cancel_active_scroll()


@pytest.mark.asyncio
async def test_fast_touch_scroll_view_stops_dispatch_after_child_claims_touch(kivy_app):
    class RecordingChild(Widget):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.touches = []
            self.claims = False

        def on_touch_down(self, touch):
            self.touches.append(touch)
            return self.claims

    scroll = FastTouchScrollView(size=(200, 200), pos=(0, 0))
    for _ in range(3):
        # ScrollView.add_widget allows one child; add three directly to
        # exercise the fast-path loop with multiple children.
        Widget.add_widget(
            scroll, RecordingChild(size_hint=(None, None), size=(400, 400))
        )
    await wait_frames(2)
    first, second, third = scroll.children
    first.claims = False
    second.claims = True
    third.claims = True

    touch = _make_touch(50, 50)
    try:
        assert scroll.on_scroll_start(touch) is True
        assert first.touches == [touch]
        assert second.touches == [touch]
        assert third.touches == []
    finally:
        scroll.cancel_active_scroll()


@pytest.mark.asyncio
async def test_fast_touch_scroll_view_falls_back_for_outside_and_disabled(kivy_app):
    scroll = FastTouchScrollView(size=(200, 200), pos=(0, 0))
    await wait_frames(2)

    outside_touch = _make_touch(500, 500)
    assert scroll.on_scroll_start(outside_touch) is None
    assert scroll._touch is None

    scroll.disabled = True
    inside_touch = _make_touch(50, 50)
    assert scroll.on_scroll_start(inside_touch) is True
    assert scroll._touch is None


@pytest.mark.asyncio
async def test_fast_touch_scroll_view_cancel_active_scroll_resets_state(
    kivy_app, monkeypatch
):
    class VelocityEvent:
        def __init__(self):
            self.cancelled = False

        def cancel(self):
            self.cancelled = True

    scroll = FastTouchScrollView(size=(200, 200), pos=(0, 0))
    scroll.add_widget(Widget())
    await wait_frames(2)

    touch = _make_touch(50, 50)
    touch.grab(scroll)
    assert scroll.on_scroll_start(touch) is True
    scroll.effect_x.velocity = 5
    scroll.effect_y.velocity = -3
    velocity_event = VelocityEvent()
    scroll._velocity_check_ev = velocity_event

    unscheduled = []
    real_unschedule = Clock.unschedule

    def record_unschedule(callback):
        unscheduled.append(callback)
        real_unschedule(callback)

    monkeypatch.setattr(
        scrollviews_module,
        "Clock",
        types.SimpleNamespace(unschedule=record_unschedule),
    )
    scroll.cancel_active_scroll()

    assert scroll._touch is None
    assert scroll._velocity_check_ev is None
    assert velocity_event.cancelled is True
    assert not touch.grab_list
    assert scroll.effect_x.velocity == 0
    assert scroll.effect_y.velocity == 0
    assert scroll._change_touch_mode in unscheduled


@pytest.mark.asyncio
async def test_fast_touch_scroll_view_cancel_active_scroll_ignores_cleanup_errors(
    kivy_app, monkeypatch
):
    class FailingTouch:
        def ungrab(self, widget):
            raise RuntimeError("ungrab failed")

    class FailingEffect:
        def __init__(self):
            self.velocity = 10
            self.cancel_calls = 0

        def bind(self, **kwargs):
            pass

        def cancel(self):
            self.cancel_calls += 1
            raise RuntimeError("cancel failed")

    class FailingClock:
        @staticmethod
        def unschedule(callback):
            raise RuntimeError("unschedule failed")

    scroll = FastTouchScrollView(size=(200, 200), pos=(0, 0))
    await wait_frames(2)
    effect = FailingEffect()
    scroll.effect_x = None
    scroll.effect_y = effect
    scroll._touch = FailingTouch()
    monkeypatch.setattr(scrollviews_module, "Clock", FailingClock)

    scroll.cancel_active_scroll()

    assert scroll._touch is None
    assert effect.velocity == 0
    assert effect.cancel_calls == 1


# --- ParticleEmitter ---


@pytest.mark.asyncio
async def test_particle_emitter_point_on_edge_axis_aligned_directions(kivy_app):
    emitter = ParticleEmitter()

    # direction 0: dy == 0, edge is on the right side
    assert emitter.point_on_edge(100, 100, 40, 20, 0) == (120.0, 100.0)

    # direction pi/2: cos is ~6.1e-17 (within the axis tolerance), top side
    assert emitter.point_on_edge(100, 100, 40, 20, math.pi / 2) == pytest.approx(
        (100.0, 110.0)
    )


@pytest.mark.asyncio
async def test_particle_emitter_update_particles_dispatches_completion(kivy_app):
    emitter = ParticleEmitter()
    completed = []
    emitter.bind(on_emitting_complete=lambda *args: completed.append(True))

    emitter.update_particles(0.016)
    assert completed == [True]

    emitter.point_lifetimes = [0.0, -1.0]
    emitter.particle_coordinates = [0.0, 0.0, 1.0, 1.0]
    emitter.point_velocities = [0.0, 0.0, 0.0, 0.0]
    emitter.update_particles(0.016)
    assert completed == [True, True]


@pytest.mark.asyncio
async def test_particle_emitter_update_particles_skips_dead_particles(kivy_app):
    emitter = ParticleEmitter()
    emitter.point_lifetimes = [0.0, 1.0]
    emitter.particle_coordinates = [10.0, 10.0, 20.0, 20.0]
    emitter.point_velocities = [100.0, 100.0, 5.0, 5.0]
    emitter.number_of_particles = 2

    emitter.update_particles(0.016)

    assert emitter.particle_coordinates[0] == 10.0
    assert emitter.particle_coordinates[1] == 10.0
    assert emitter.particle_coordinates[2] == pytest.approx(20.0 + 5.0 * 0.016)
    assert emitter.point_lifetimes == [0.0, pytest.approx(1.0 - 0.016)]


@pytest.mark.asyncio
async def test_particle_emitter_emit_burst_draws_particles(kivy_app):
    emitter = ParticleEmitter()
    emitted = []
    emitter.bind(on_particles_emitted=lambda *args: emitted.append(True))

    emitter.emit_burst(
        colors=[(1.0, 0.0, 0.0, 1.0), (0.0, 1.0, 0.0, 1.0)],
        particle_count=4,
        particle_size=6,
    )
    try:
        assert emitted == [True]
        assert emitter.number_of_particles == 4
        assert emitter.point_size == 6
        assert len(emitter.particle_coordinates) == 8
        assert len(emitter.point_velocities) == 8
        assert len(emitter.point_lifetimes) == 4

        emitter.update_particles(0.016)
        assert emitter.canvas.children
    finally:
        Clock.unschedule(emitter.update_particles)


# --- NavigationHeader ---


@pytest.mark.asyncio
async def test_navigation_header_toggles_settings_button(kivy_app):
    header = NavigationHeader()
    await wait_frames(1)
    right_content = header.ids.rightContent
    initial_children = len(right_content.children)

    header.use_settings_button = True
    assert isinstance(header.settings_button, NavigationSettingsButton)
    assert header.settings_button in right_content.children
    assert len(right_content.children) == initial_children + 1

    header.use_settings_button = False
    assert header.settings_button is None
    assert len(right_content.children) == initial_children

    # Turning it off again with no button present is a no-op
    header.on_use_settings_button(None, False)
    assert header.settings_button is None
    assert len(right_content.children) == initial_children


@pytest.mark.asyncio
async def test_navigation_header_welcome_text_with_page_name(kivy_app):
    header = NavigationHeader()

    header.set_welcome_name("Alice")
    assert header.ids.welcomeTextLabel.text == "Welcome, Alice"

    header.page_name = "Buy"
    header.set_welcome_name("Alice")
    assert header.ids.welcomeTextLabel.text == "Welcome, Alice - Buy"


@pytest.mark.asyncio
async def test_navigation_header_debug_timer_text(kivy_app):
    header = NavigationHeader()

    header._update_debug_timer(None, 12.34)
    assert header.idle_timer_text == "Auto-logout:\n12.3s"

    header._update_debug_timer(None, 0)
    assert header.idle_timer_text == ""


# --- PressAnimator ---


class _TouchStub:
    """Minimal touch double for ButtonBehavior press handling."""

    def __init__(self, pos):
        self.x, self.y = pos
        self.pos = pos
        self.grab_current = None
        self.ud = {}
        self.is_mouse_scrolling = False

    def grab(self, widget):
        self.grab_current = widget

    def ungrab(self, widget):
        if self.grab_current is widget:
            self.grab_current = None


@pytest.mark.asyncio
async def test_press_animator_animates_on_press_and_release(kivy_app):
    button = PressButtonBase(size=(100, 50), pos=(10, 10))
    touch = _TouchStub((50, 35))

    button.on_touch_down(touch)
    await wait_for(
        lambda: button.press_offset == pytest.approx(4),
        message="press animation did not reach full offset",
    )

    button.on_touch_up(touch)
    await wait_for(
        lambda: button.press_offset == pytest.approx(0),
        message="release animation did not return to zero",
    )


@pytest.mark.asyncio
async def test_press_animator_resets_offset_on_touch_up_outside(kivy_app):
    button = PressButtonBase(size=(100, 50), pos=(10, 10))
    touch = _TouchStub((50, 35))

    button.on_touch_down(touch)
    await wait_for(
        lambda: button.press_offset == pytest.approx(4),
        message="press animation did not reach full offset",
    )

    touch.pos = (500, 500)
    touch.x, touch.y = touch.pos
    button.on_touch_up(touch)
    await wait_for(
        lambda: button.press_offset == pytest.approx(0),
        message="touch-up outside did not reset the offset",
    )

    # Touches not grabbed by the button pass straight through
    button.on_touch_up(_TouchStub((50, 35)))


@pytest.mark.asyncio
async def test_factory_resolves_renamed_widget_classes(kivy_app):
    assert Factory.get("ClickableBoxLayout") is ClickableBoxLayout
    assert Factory.get("ClickableTableEntry") is ClickableTableEntry
    assert Factory.get("SettingToggleButton") is SettingToggleButton
    assert Factory.get("PressButtonBase") is PressButtonBase
    assert Factory.get("PressButton") is PressButton
    assert Factory.get("NavigationBackButton") is NavigationBackButton
    assert Factory.get("NavigationSettingsButton") is NavigationSettingsButton


@pytest.mark.asyncio
async def test_about_popup_close_button_uses_clickable_box_layout(kivy_app):
    popup = Factory.AboutPopup()
    popup.open()
    await wait_for(lambda: popup.parent is not None, message="AboutPopup did not open")
    close_buttons = [
        widget for widget in popup.walk() if isinstance(widget, ClickableBoxLayout)
    ]
    assert len(close_buttons) == 1
    close_buttons[0].dispatch("on_release")
    await wait_for(lambda: popup.parent is None, message="AboutPopup did not close")


# --- AutoScrollingLabel ---


@pytest.mark.asyncio
async def test_auto_scrolling_label_animation_cycle(kivy_app, monkeypatch):
    clock = {"now": 1000.0}
    monkeypatch.setattr(labels_module, "time", lambda: clock["now"])

    label = AutoScrollingLabel(
        text="A long long long long long text value", size=(80, 30)
    )
    await wait_frames(2)
    Clock.unschedule(label.updateText)

    assert label.widthOverhang > 0
    assert label.ids.label.x == label.startPosition

    # Before the start delay the label does not move
    clock["now"] = label.timeOfStart - 0.5
    label.updateText(0)
    assert label.ids.label.x == label.startPosition

    # Mid-animation the label moves linearly across the overhang
    clock["now"] = label.timeOfStart + label.animationTime / 2
    label.updateText(0)
    assert label.ids.label.x == pytest.approx(
        label.startPosition - label.widthOverhang * 0.5
    )

    # After animationTime it queues resetAndStartAnimation
    label.postAnimationTime = 0.05
    clock["now"] = label.timeOfStart + label.animationTime + 0.1
    label.updateText(0)
    await wait_for(
        lambda: label.ids.label.x == label.startPosition,
        message="reset animation did not restore the start position",
    )
    assert label.timeOfStart == pytest.approx(clock["now"] + label.animationStartDelay)
    Clock.unschedule(label.updateText)
