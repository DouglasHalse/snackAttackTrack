"""Tests for AlphabetStrip touch handling and floating preview behaviour."""

# pylint: disable=protected-access
import pytest

from tests.helpers import FakeTouch, wait_for, wait_frames
from widgets.uiElements.alphabetStrip import AlphabetStrip

STRIP_WIDTH = 290.0
STRIP_HEIGHT = 20.0
SLOT_WIDTH = STRIP_WIDTH / len(AlphabetStrip.LETTERS)


async def make_strip():
    strip = AlphabetStrip(pos=(0, 0), size=(STRIP_WIDTH, STRIP_HEIGHT))
    await wait_frames(1)
    assert len(strip._letter_labels) == len(AlphabetStrip.LETTERS)
    return strip


def x_for_letter(letter):
    return AlphabetStrip.LETTERS.index(letter) * SLOT_WIDTH + SLOT_WIDTH / 2


def collect_selected(strip):
    selected = []
    strip.bind(on_letter_selected=lambda _instance, letter: selected.append(letter))
    return selected


def label_color(strip, letter):
    return tuple(strip._letter_labels[letter].color)


def pop_in_finished(strip):
    return abs(strip.floating_y - (strip.height + 10)) < 0.01


@pytest.mark.asyncio
async def test_tap_dispatches_letter_highlights_and_shows_preview(app_with_nothing):
    strip = await make_strip()
    selected = collect_selected(strip)
    touch = FakeTouch(x_for_letter("C"), STRIP_HEIGHT / 2)

    assert strip.on_touch_down(touch) is True

    assert selected == ["C"]
    assert strip._touch_uid == touch.uid
    assert strip._current_letter == "C"
    assert strip._last_dispatched_letter == "C"
    assert label_color(strip, "C") == strip._COLOR_ACTIVE
    assert strip.floating_text == "C"
    assert strip.floating_opacity == 1
    assert strip._did_animate_in is True
    assert strip.floating_y == pytest.approx(STRIP_HEIGHT * 0.6)

    await wait_for(
        lambda: pop_in_finished(strip),
        timeout=2.0,
        message="pop-in animation did not finish",
    )


@pytest.mark.asyncio
async def test_set_available_letters_dims_unavailable_and_keeps_highlight(
    app_with_nothing,
):
    strip = await make_strip()
    selected = collect_selected(strip)

    strip.set_available_letters({"A", "B"})
    assert label_color(strip, "A") == strip._COLOR_ACTIVE
    assert label_color(strip, "B") == strip._COLOR_ACTIVE
    assert label_color(strip, "C") == strip._COLOR_DIM

    touch = FakeTouch(x_for_letter("C"), STRIP_HEIGHT / 2)
    assert strip.on_touch_down(touch) is True
    assert selected == ["C"]
    assert label_color(strip, "C") == strip._COLOR_ACTIVE

    # Refreshing styles while "C" is held must not dim the active letter
    strip.set_available_letters({"A"})
    assert label_color(strip, "C") == strip._COLOR_ACTIVE
    assert label_color(strip, "B") == strip._COLOR_DIM

    assert strip.on_touch_up(touch) is True
    assert strip._touch_uid is None
    assert strip._last_dispatched_letter is None
    assert strip._did_animate_in is False
    assert strip._current_letter is None
    assert label_color(strip, "C") == strip._COLOR_DIM
    await wait_for(
        lambda: strip.floating_opacity == 0,
        timeout=2.0,
        message="floating preview did not fade out",
    )


@pytest.mark.asyncio
async def test_dragging_across_letters_updates_preview_and_dispatches_once(
    app_with_nothing,
):
    strip = await make_strip()
    selected = collect_selected(strip)
    y = STRIP_HEIGHT / 2
    touch = FakeTouch(x_for_letter("A"), y)

    assert strip.on_touch_down(touch) is True
    assert selected == ["A"]
    await wait_for(
        lambda: pop_in_finished(strip),
        timeout=2.0,
        message="pop-in animation did not finish",
    )
    popped_y = strip.floating_y

    touch.move_to(x_for_letter("B"), y)
    assert strip.on_touch_move(touch) is True
    assert selected == ["A", "B"]
    assert strip._current_letter == "B"
    assert strip.floating_text == "B"
    assert label_color(strip, "A") == strip._COLOR_ACTIVE
    assert strip.floating_y == pytest.approx(popped_y)

    # Still within B: no new dispatch
    touch.move_to(x_for_letter("B") + 1.0, y)
    assert strip.on_touch_move(touch) is True
    assert selected == ["A", "B"]
    assert strip.floating_y == pytest.approx(popped_y)

    touch.move_to(x_for_letter("D"), y)
    assert strip.on_touch_move(touch) is True
    assert selected == ["A", "B", "D"]
    assert strip._current_letter == "D"
    assert strip.floating_text == "D"
    assert label_color(strip, "A") == strip._COLOR_ACTIVE
    assert label_color(strip, "B") == strip._COLOR_ACTIVE
    assert strip.floating_y == pytest.approx(popped_y)

    # Moving off the strip keeps the last letter but dispatches nothing
    touch.move_to(-50.0, y)
    assert strip.on_touch_move(touch) is True
    assert selected == ["A", "B", "D"]
    assert strip._current_letter == "D"
    assert strip.floating_text == "D"

    assert strip.on_touch_up(touch) is True
    await wait_for(
        lambda: strip.floating_opacity == 0,
        timeout=2.0,
        message="floating preview did not fade out",
    )


@pytest.mark.asyncio
async def test_touch_outside_bounds_is_ignored(app_with_nothing):
    strip = await make_strip()
    selected = collect_selected(strip)

    for x, y in ((-5.0, 10.0), (295.0, 10.0), (x_for_letter("A"), 25.0)):
        touch = FakeTouch(x, y)
        assert not strip.on_touch_down(touch)
        assert not selected
        assert strip._touch_uid is None
        assert strip._did_animate_in is False
        assert strip.floating_text == ""

    # pos inside the strip while x/y are outside hits the letter lookup guard
    divergent = FakeTouch(-10.0, 10.0, pos=(5.0, 10.0))
    assert not strip.on_touch_down(divergent)
    assert not selected
    assert strip._touch_uid is None


@pytest.mark.asyncio
async def test_letter_at_pos_clamps_to_strip_edges(app_with_nothing):
    strip = await make_strip()

    assert strip._letter_at_pos(0.0, 10.0) == "A"
    assert strip._letter_at_pos(SLOT_WIDTH * 0.99, 10.0) == "A"
    assert strip._letter_at_pos(SLOT_WIDTH * 1.5, 10.0) == "B"
    assert strip._letter_at_pos(285.0, 10.0) == "Ö"
    # The right edge still counts as inside and clamps to the last letter
    assert strip._letter_at_pos(STRIP_WIDTH, 10.0) == "Ö"
    assert strip._letter_at_pos(-0.1, 10.0) is None
    assert strip._letter_at_pos(STRIP_WIDTH + 0.1, 10.0) is None

    for index, letter in enumerate(AlphabetStrip.LETTERS):
        assert strip._letter_at_pos(SLOT_WIDTH * index + 5.0, 10.0) == letter


@pytest.mark.asyncio
async def test_preview_without_current_letter(app_with_nothing):
    strip = await make_strip()

    # First call with no active letter flips the flag but starts no animation
    strip._update_floating_preview(0.0, 0.0)
    assert strip._did_animate_in is True
    assert strip.floating_text == ""
    assert strip.floating_opacity == 0

    # With the flag already set and no active letter, nothing changes
    strip.floating_text = "A"
    strip._update_floating_preview(0.0, 0.0)
    assert strip.floating_text == "A"
    assert strip.floating_opacity == 0


@pytest.mark.asyncio
async def test_highlight_letter_ignores_unknown_letters(app_with_nothing):
    strip = await make_strip()

    strip._highlight_letter("A")
    assert strip._current_letter == "A"
    assert label_color(strip, "A") == strip._COLOR_ACTIVE

    strip._highlight_letter("!")
    assert strip._current_letter == "!"
    assert label_color(strip, "A") == strip._COLOR_ACTIVE

    strip._highlight_letter("B")
    assert strip._current_letter == "B"
    assert label_color(strip, "B") == strip._COLOR_ACTIVE


@pytest.mark.asyncio
async def test_touch_up_with_unknown_current_letter_skips_restore(app_with_nothing):
    strip = await make_strip()
    touch = FakeTouch(x_for_letter("A"), STRIP_HEIGHT / 2)
    assert strip.on_touch_down(touch) is True

    strip._highlight_letter("!")
    assert strip.on_touch_up(touch) is True
    assert strip._touch_uid is None
    assert strip._current_letter is None


@pytest.mark.asyncio
async def test_other_touches_are_ignored(app_with_nothing):
    strip = await make_strip()
    selected = collect_selected(strip)
    y = STRIP_HEIGHT / 2
    first = FakeTouch(x_for_letter("A"), y, uid="touch-1")
    other = FakeTouch(x_for_letter("C"), y, uid="touch-2")

    assert strip.on_touch_down(first) is True
    assert selected == ["A"]

    assert not strip.on_touch_move(other)
    assert selected == ["A"]
    assert strip._current_letter == "A"
    assert strip.floating_text == "A"

    assert not strip.on_touch_up(other)
    assert strip._touch_uid == first.uid
    assert strip._current_letter == "A"
    assert strip._did_animate_in is True

    first.move_to(x_for_letter("C"), y)
    assert strip.on_touch_move(first) is True
    assert selected == ["A", "C"]
    assert strip.on_touch_up(first) is True
    assert strip._touch_uid is None
