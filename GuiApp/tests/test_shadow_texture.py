"""Tests for the cached ShadowTexture instruction that replaces BoxShadow."""

# pylint: disable=redefined-outer-name,protected-access

import pytest
from kivy.graphics import BoxShadow

from widgets.uiElements import shadowTexture
from widgets.uiElements.shadowTexture import (
    ShadowTexture,
    _alpha_byte,
    _four_radii,
    get_shadow_texture,
)

APP_STYLES = [
    # buttons and rounded layouts
    {
        "offset": (-8, -8),
        "blur_radius": 8.0,
        "spread_radius": (-1, -1),
        "border_radius": (10, 10, 10, 10),
    },
    # table entries, settings rows and device rows
    {
        "offset": (10, -10),
        "blur_radius": 15.0,
        "spread_radius": (-5, -5),
        "border_radius": (2, 2, 2, 2),
    },
    # stat cards
    {
        "offset": (10, -10),
        "blur_radius": 15.0,
        "spread_radius": (-5, -5),
        "border_radius": (20, 20, 20, 20),
    },
]


@pytest.fixture(autouse=True)
def clear_shadow_cache():
    shadowTexture._TEXTURE_CACHE.clear()
    yield
    shadowTexture._TEXTURE_CACHE.clear()


def test_four_radii_accepts_scalar_and_sequence():
    assert _four_radii(4) == (4.0, 4.0, 4.0, 4.0)
    assert _four_radii([1, 2, 3, 4]) == (1.0, 2.0, 3.0, 4.0)


def test_alpha_byte_clamps_and_follows_sigmoid():
    # far inside the box -> fully opaque, far outside -> fully transparent
    assert _alpha_byte(0.0, 0.0, 50.0, 50.0, [0, 0, 0, 0], 4.0) == 255
    assert _alpha_byte(500.0, 500.0, 50.0, 50.0, [0, 0, 0, 0], 4.0) == 0
    # exactly on the boundary: sigmoid(0) = 0.5 -> alpha 2*(1-0.5) = 1.0
    assert _alpha_byte(50.0, 0.0, 50.0, 50.0, [0, 0, 0, 0], 4.0) == 255
    # half a blur step outside: (1 - sigmoid(1)) * 2 ~ 0.54
    alpha = _alpha_byte(54.0, 0.0, 50.0, 50.0, [0, 0, 0, 0], 4.0)
    assert 130 <= alpha <= 140
    # corner radius shortens the alpha along the diagonal
    assert _alpha_byte(49.0, 49.0, 50.0, 50.0, [0, 0, 0, 0], 4.0) == 255
    assert _alpha_byte(49.0, 49.0, 50.0, 50.0, [30, 30, 30, 30], 4.0) < _alpha_byte(
        49.0, 49.0, 50.0, 50.0, [0, 0, 0, 0], 4.0
    )


VALIDATION = [
    # (width, height, blur_radius, border_radius): symmetric and corner states
    ((345.0, 105.0), 15.0, (2, 2, 2, 2)),
    ((300.0, 60.0), 8.0, (10, 10, 10, 10)),
    ((400.0, 90.0), 15.0, (20, 20, 20, 20)),
    ((120.0, 120.0), 1.0, (0, 0, 0, 0)),
    ((250.5, 70.5), 12.0, (2, 18, 2, 18)),
]


def _reference_pixels(width, height, blur_radius, border_radius):
    """Texel-by-texel reference through the public SDF helpers."""
    field = shadowTexture._field(width, height, blur_radius, border_radius)
    resolution = shadowTexture._RESOLUTION
    pixels = bytearray()
    for row in range(resolution):
        for col in range(resolution):
            alpha = _alpha_byte(
                (col + 0.5) / resolution * width - field.half[0],
                (row + 0.5) / resolution * height - field.half[1],
                field.box[0],
                field.box[1],
                field.radius,
                field.softness,
            )
            pixels += b"\xff\xff\xff" + bytes((alpha,))
    return bytes(pixels)


@pytest.mark.parametrize("geometry", VALIDATION)
def test_build_pixels_is_texel_identical_to_reference(geometry):
    (width, height), blur_radius, border_radius = geometry
    assert shadowTexture._build_pixels(
        width, height, blur_radius, border_radius
    ) == _reference_pixels(width, height, blur_radius, border_radius)


def test_geometry_and_texture_match_box_shadow(kivy_app):
    for style in APP_STYLES:
        pos = (40.0, 70.0)
        size = (300.0, 60.0)
        shadow = ShadowTexture(pos=pos, size=size, **style)
        reference = BoxShadow(pos=pos, size=size, **style)
        assert shadow._rect.pos == pytest.approx(tuple(reference.pos))
        assert shadow._rect.size == pytest.approx(tuple(reference.size))
        assert shadow._rect.texture is not None
        assert shadow._rect.texture.size == (100, 100)


def test_scalar_radius_matches_four_value_radius(kivy_app):
    first = ShadowTexture(
        pos=(0, 0),
        size=(200, 50),
        blur_radius=15.0,
        spread_radius=(-5, -5),
        border_radius=6,
    )
    second = ShadowTexture(
        pos=(0, 0),
        size=(200, 50),
        blur_radius=15.0,
        spread_radius=(-5, -5),
        border_radius=(6, 6, 6, 6),
    )
    assert first._rect.texture is second._rect.texture


def test_texture_cache_reuses_and_evicts(kivy_app, monkeypatch):
    monkeypatch.setattr(shadowTexture, "_CACHE_LIMIT", 2)
    first = get_shadow_texture((300, 60), 15.0, (2, 2, 2, 2))
    again = get_shadow_texture((300.24, 60.0), 15.0, (2, 2, 2, 2))
    assert first is again
    other = get_shadow_texture((400, 60), 15.0, (2, 2, 2, 2))
    assert other is not first
    third = get_shadow_texture((500, 60), 15.0, (2, 2, 2, 2))
    assert third is not other
    assert len(shadowTexture._TEXTURE_CACHE) == 2
    # the oldest entry was evicted, so the first geometry is rebuilt
    assert get_shadow_texture((300, 60), 15.0, (2, 2, 2, 2)) is not first


def test_texture_alpha_profile_falls_off_outside_the_box(kivy_app):
    texture = get_shadow_texture((300.0, 90.0), 15.0, (2, 2, 2, 2))
    pixels = texture.pixels
    res = 100
    center_alpha = pixels[(50 * res + 50) * 4 + 3]
    corner_alpha = pixels[3]
    assert center_alpha == 255
    assert corner_alpha == 0
    row_alpha = [pixels[(50 * res + col) * 4 + 3] for col in range(res)]
    assert row_alpha[:50] == sorted(row_alpha[:50])
    assert row_alpha[50:] == sorted(row_alpha[50:], reverse=True)
    assert row_alpha[0] < row_alpha[6] < row_alpha[12]
    assert row_alpha[12] == 255


def test_zero_size_hides_rect_and_resize_restores(kivy_app):
    shadow = ShadowTexture(pos=(10, 10), size=(0, 50))
    assert shadow._rect.size == (0.0, 0.0)
    shadow.size = (200, 50)
    assert shadow._rect.size[0] == pytest.approx(200 + 45)
    assert shadow._rect.texture.size == (100, 100)


def test_property_assignment_updates_geometry(kivy_app):
    shadow = ShadowTexture(
        pos=(100, 100),
        size=(200, 60),
        offset=(10, -10),
        blur_radius=15.0,
        spread_radius=(-5, -5),
        border_radius=(2, 2, 2, 2),
    )
    base_pos = tuple(shadow._rect.pos)
    base_size = tuple(shadow._rect.size)
    shadow.pos = (150, 100)
    assert shadow._rect.pos == pytest.approx((base_pos[0] + 50, base_pos[1]))
    shadow.blur_radius = 30.0
    assert shadow._rect.size[0] == pytest.approx(base_size[0] + 45)
    assert shadow.blur_radius == 30.0
    assert shadow.pos == (150, 100)
    assert not hasattr(shadow, "does_not_exist")


@pytest.mark.asyncio
async def test_app_screens_use_shadow_texture_instructions(app):
    found_shadows = 0
    for screen in app.screenManager.screens:
        for widget in screen.walk():
            for canvas in (widget.canvas, widget.canvas.before, widget.canvas.after):
                for child in canvas.children:
                    assert not isinstance(child, BoxShadow), widget
                    if isinstance(child, ShadowTexture):
                        found_shadows += 1
    assert found_shadows > 0
