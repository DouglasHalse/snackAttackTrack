"""Shrink bold text until it fits a box, measured on the rendered CoreLabel layout."""

from kivy.core.text import Label as CoreLabel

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


def wrapped_text_fits(text, font_size, width, height):
    """Whether the wrapped text renders every line inside a ``width`` x ``height`` box."""
    free = CoreLabel(text=text, font_size=font_size, bold=True, text_size=(width, None))
    free.refresh()
    boxed = CoreLabel(
        text=text,
        font_size=font_size,
        bold=True,
        text_size=(width, height),
        halign="center",
        valign="middle",
    )
    boxed.refresh()
    # A fixed-height text_size either drops lines past the box or keeps them and
    # clamps the texture, so a texture-height comparison alone passes on clipped
    # text: the line count is the check that catches the dropped lines.
    # pylint: disable-next=protected-access
    return len(boxed._cached_lines) >= len(free._cached_lines) and (
        boxed.texture.size[1] >= free.texture.size[1]
    )


def fit_wrapped_font_size(text, width, height, max_font_size):
    """Largest bold font up to ``max_font_size`` whose wrapped text fits the box.

    Shrinks by 8% per step with no legible floor: every line always renders, so
    an absurdly long string ends up very small instead of cut off.
    """
    font_size = max_font_size
    while font_size > 1 and not wrapped_text_fits(text, font_size, width, height):
        font_size *= 0.92
    return font_size
