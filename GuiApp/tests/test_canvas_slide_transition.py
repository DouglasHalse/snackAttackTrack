"""Tests for CanvasSlideTransition (canvas-translate slide between screens)."""

# pylint: disable=protected-access,redefined-outer-name

from types import SimpleNamespace

import pytest
from kivy.uix.screenmanager import SlideTransition

from tests.helpers import FakeTouch, wait_for, wait_for_screen
from widgets.canvasSlideTransition import GROUP, CanvasSlideTransition


def _wrapper_count(canvas):
    """Count transition-owned instructions in a screen's before/after canvases."""
    return sum(
        1
        for canvas_group in (canvas.before, canvas.after)
        for child in canvas_group.children
        if getattr(child, "group", None) == GROUP
    )


async def _leave_to_splash(sm):
    """Return the app to the splash screen with an instant transition."""
    if getattr(sm.transition, "is_active", False):
        sm.transition.stop()
    sm.transition = CanvasSlideTransition(direction="left", duration=0)
    if sm.current != "splashScreen":
        sm.current = "splashScreen"
    await wait_for_screen(sm, "splashScreen")


@pytest.mark.parametrize("direction", ["left", "right", "up", "down"])
def test_offsets_match_kivy_slide_transition(direction):
    manager = SimpleNamespace(pos=(0, 0), size=(800.0, 480.0))
    kivy_transition = SlideTransition(direction=direction)
    kivy_transition.manager = manager
    kivy_transition.screen_in = SimpleNamespace(x=0.0, y=0.0)
    kivy_transition.screen_out = SimpleNamespace(x=0.0, y=0.0)
    canvas_transition = CanvasSlideTransition(direction=direction)
    canvas_transition.manager = manager

    for progression in (0.0, 0.25, 0.5, 0.75, 1.0):
        kivy_transition.on_progress(progression)
        in_x, in_y, out_x, out_y = canvas_transition._offsets(progression)
        assert (in_x, in_y) == pytest.approx(
            (kivy_transition.screen_in.x, kivy_transition.screen_in.y)
        )
        assert (out_x, out_y) == pytest.approx(
            (kivy_transition.screen_out.x, kivy_transition.screen_out.y)
        )


@pytest.mark.asyncio
async def test_slide_translates_canvases_and_leaves_screen_pos_alone(app):
    sm = app.screenManager
    login_screen = sm.get_screen("loginScreen")
    splash_screen = sm.get_screen("splashScreen")
    assert sm.current == "splashScreen"
    assert _wrapper_count(login_screen.canvas) == 0
    assert _wrapper_count(splash_screen.canvas) == 0
    transition = CanvasSlideTransition(direction="left", duration=4.0)
    sm.transition = transition
    try:
        sm.current = "loginScreen"
        assert transition.is_active
        # The incoming screen starts one manager width to the right.
        assert transition.offset(login_screen) == pytest.approx((sm.width, 0.0))
        assert transition.offset(splash_screen) == pytest.approx((0.0, 0.0))
        assert login_screen.pos == sm.pos
        assert splash_screen.pos == sm.pos
        assert _wrapper_count(login_screen.canvas) == 3
        assert _wrapper_count(splash_screen.canvas) == 3

        await wait_for(
            lambda: transition.offset(login_screen)[0] < sm.width,
            message="slide did not advance",
        )
        in_x, in_y = transition.offset(login_screen)
        out_x, out_y = transition.offset(splash_screen)
        assert 0.0 < in_x < sm.width
        assert in_y == pytest.approx(0.0)
        assert -sm.width < out_x < 0.0
        assert out_y == pytest.approx(0.0)
        assert login_screen.pos == sm.pos
        assert splash_screen.pos == sm.pos
    finally:
        transition.stop()
        transition.duration = 0
    assert not transition.is_active
    assert transition.offset(login_screen) == (0.0, 0.0)
    assert _wrapper_count(login_screen.canvas) == 0
    assert _wrapper_count(splash_screen.canvas) == 0
    assert splash_screen not in sm.children

    # Natural completion removes the wrappers too.
    sm.transition = CanvasSlideTransition(direction="right", duration=0)
    sm.current = "splashScreen"
    await wait_for_screen(sm, "splashScreen")
    assert _wrapper_count(splash_screen.canvas) == 0
    assert _wrapper_count(login_screen.canvas) == 0
    assert login_screen not in sm.children


@pytest.mark.asyncio
async def test_stop_removes_canvas_wrappers(app):
    sm = app.screenManager
    login_screen = sm.get_screen("loginScreen")
    splash_screen = sm.get_screen("splashScreen")
    transition = CanvasSlideTransition(direction="left", duration=5.0)
    sm.transition = transition
    try:
        sm.current = "loginScreen"
        assert _wrapper_count(login_screen.canvas) == 3
        assert _wrapper_count(splash_screen.canvas) == 3
        await wait_for(
            lambda: transition.offset(login_screen)[0] < sm.width,
            message="slide did not advance",
        )
        assert transition.is_active
    finally:
        transition.stop()
        transition.duration = 0
    assert not transition.is_active
    assert transition.offset(login_screen) == (0.0, 0.0)
    assert _wrapper_count(login_screen.canvas) == 0
    assert _wrapper_count(splash_screen.canvas) == 0
    await _leave_to_splash(sm)


@pytest.mark.asyncio
async def test_retargeting_mid_transition_reuses_the_transition(app):
    sm = app.screenManager
    login_screen = sm.get_screen("loginScreen")
    splash_screen = sm.get_screen("splashScreen")
    transition = CanvasSlideTransition(direction="left", duration=0.5)
    sm.transition = transition

    sm.current = "loginScreen"
    assert transition.is_active
    # Re-requesting the screen already being slid to is a no-op.
    sm.transitionToScreen("loginScreen")
    assert sm.current == "loginScreen"
    assert sm.transition is transition
    assert transition.is_active

    # Retargeting mid-slide reuses the live transition instead of orphaning it.
    sm.transitionToScreen("splashScreen")
    assert sm.transition is transition
    assert transition.is_active
    assert transition.screen_in is splash_screen
    assert transition.screen_out is login_screen
    assert splash_screen in sm.children
    assert login_screen in sm.children
    assert _wrapper_count(splash_screen.canvas) == 3
    assert _wrapper_count(login_screen.canvas) == 3

    await wait_for_screen(sm, "splashScreen")
    assert sm.current_screen is splash_screen
    assert login_screen not in sm.children
    assert _wrapper_count(splash_screen.canvas) == 0
    assert _wrapper_count(login_screen.canvas) == 0
    await _leave_to_splash(sm)


@pytest.mark.asyncio
async def test_touches_are_ignored_while_transitioning(app, monkeypatch):
    sm = app.screenManager
    login_screen = sm.get_screen("loginScreen")
    calls = []
    monkeypatch.setattr(
        login_screen, "on_touch_down", lambda touch: calls.append(touch) or True
    )
    sm.transition = CanvasSlideTransition(direction="left", duration=0.08)
    sm.current = "loginScreen"
    sm.on_touch_down(FakeTouch(x=10.0, y=10.0))
    assert not calls

    await wait_for_screen(sm, "loginScreen")
    assert sm.on_touch_down(FakeTouch(x=10.0, y=10.0)) is True
    assert len(calls) == 1
    await _leave_to_splash(sm)


@pytest.mark.asyncio
async def test_transition_to_screen_reuses_canvas_slide_transition(app):
    sm = app.screenManager
    sm.transitionToScreen("loginScreen")
    assert isinstance(sm.transition, CanvasSlideTransition)
    transition = sm.transition
    await wait_for_screen(sm, "loginScreen")
    sm.transitionToScreen("splashScreen", transitionDirection="right")
    assert sm.transition is transition
    assert sm.transition.direction == "right"
    await wait_for_screen(sm, "splashScreen")
    sm.transitionToScreen("splashScreen")
    assert sm.transition is transition
