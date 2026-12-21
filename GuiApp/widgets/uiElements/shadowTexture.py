"""ShadowTexture: a cached-texture replacement for kivy.graphics.BoxShadow.

Kivy 2.3's BoxShadow gives every instruction its own FBO with its own GLSL program
and links that program on first draw (glLinkProgram per instance, ~10 ms each on a
Raspberry Pi 3). This instruction evaluates the same signed-distance field on the
CPU once per shadow geometry, caches the resulting 100x100 texture, and draws it
exactly like BoxShadow's texture container, so no per-instance shader is created.
"""

# pylint: disable=too-many-instance-attributes

from collections import OrderedDict
import math
from types import SimpleNamespace

from kivy.factory import Factory
from kivy.graphics import Rectangle
from kivy.graphics.instructions import InstructionGroup
from kivy.graphics.texture import Texture

_RESOLUTION = 100
# One full walk across all screens uses about 76 distinct shadow geometries; the
# limit keeps every one cached so a revisit never rebuilds a texture mid-slide.
_CACHE_LIMIT = 192
_TEXTURE_CACHE = OrderedDict()
_TEXEL = tuple(b"\xff\xff\xff" + bytes((alpha,)) for alpha in range(256))

_PROPERTY_NAMES = frozenset(
    ("pos", "size", "offset", "blur_radius", "spread_radius", "border_radius")
)


def _four_radii(value):
    if isinstance(value, (int, float)):
        return (float(value),) * 4
    return tuple(float(component) for component in value)


def _rounded_box_sdf(px, py, half_w, half_h, radius):
    """Python port of roundedBoxSDF() from Kivy's SHADOW_fs fragment shader."""
    # radius order matches the shader: 0=top-left, 1=top-right, 2=bottom-right, 3=bottom-left
    if px <= 0.0:
        corner = radius[0] if py > 0.0 else radius[3]
    else:
        corner = radius[1] if py > 0.0 else radius[2]
    qx = abs(px) - half_w + corner
    qy = abs(py) - half_h + corner
    outside = math.hypot(max(qx, 0.0), max(qy, 0.0))
    return min(max(qx, qy), 0.0) + outside - corner


def _alpha_byte(px, py, half_w, half_h, radius, softness):
    value = _rounded_box_sdf(px, py, half_w, half_h, radius) / softness
    if value > 40.0:
        sigmoid = 1.0
    elif value < -40.0:
        sigmoid = 0.0
    else:
        sigmoid = 1.0 / (1.0 + math.exp(-value))
    alpha = (1.0 - sigmoid) * 2.0
    if alpha <= 0.0:
        return 0
    if alpha >= 1.0:
        return 255
    return int(round(alpha * 255.0))


def _clamped_radius(border_radius, box_half_w, box_half_h):
    limit = min(box_half_w, box_half_h)
    return [min(max(component, -limit), limit) for component in border_radius]


def _field(width, height, blur_radius, border_radius):
    """Collect the SDF field constants for one shadow geometry."""
    half = (width / 2.0, height / 2.0)
    box = (
        half[0] - (blur_radius * 1.5 + 2.0),
        half[1] - (blur_radius * 1.5 + 2.0),
    )
    radius = _clamped_radius(border_radius, box[0], box[1])
    return SimpleNamespace(
        half=half,
        box=box,
        radius=radius,
        softness=max(1.0, blur_radius) / 4.0,
        symmetric=len(set(radius)) == 1,
    )


def _quadrant_alpha(xs, ys, box, corner, softness):
    """Alpha bytes for texel rows at pixel offsets ``xs`` / ``ys``.

    One corner radius applies here, so the signed-offset corner selection of
    _rounded_box_sdf collapses to abs() terms; xs/ys already carry the sign.
    """
    # pylint: disable=too-many-locals,too-many-branches
    box_w, box_h = box
    sqrt = math.sqrt
    exp = math.exp
    rows = []
    for py in ys:
        qy = abs(py) - box_h + corner
        line = bytearray(len(xs))
        for index, px in enumerate(xs):
            qx = abs(px) - box_w + corner
            if qx > 0.0 or qy > 0.0:
                dx = qx if qx > 0.0 else 0.0
                dy = qy if qy > 0.0 else 0.0
                sdf = sqrt(dx * dx + dy * dy) - corner
            else:
                sdf = (qx if qx > qy else qy) - corner
            value = sdf / softness
            if value > 40.0:
                continue
            if value < -40.0:
                line[index] = 255
                continue
            alpha = (1.0 - 1.0 / (1.0 + exp(-value))) * 2.0
            if alpha >= 1.0:
                line[index] = 255
            elif alpha > 0.0:
                line[index] = int(round(alpha * 255.0))
        rows.append(line)
    return rows


def _symmetric_rows(xs, ys, half, field):
    quad_rows = _quadrant_alpha(
        xs[:half], ys[:half], field.box, field.radius[0], field.softness
    )
    half_rows = [bytes(line) + bytes(line[::-1]) for line in quad_rows]
    return half_rows + half_rows[::-1]


def _asymmetric_rows(xs, ys, half, field):
    r0, r1, r2, r3 = field.radius
    rows = []
    for corner, x_part, y_part in (
        (r3, xs[:half], ys[:half]),
        (r2, xs[half:], ys[:half]),
        (r0, xs[:half], ys[half:]),
        (r1, xs[half:], ys[half:]),
    ):
        rows.append(_quadrant_alpha(x_part, y_part, field.box, corner, field.softness))
    return [bytes(left) + bytes(right) for left, right in zip(rows[0], rows[1])] + [
        bytes(left) + bytes(right) for left, right in zip(rows[2], rows[3])
    ]


def _build_pixels(width, height, blur_radius, border_radius):
    """RGBA bytes of the shadow texture; symmetric radii mirror one quadrant.

    Same values as _alpha_byte() per texel, without its per-pixel Python call
    chain: 2500 samples for a symmetric 100x100 texture instead of 10000
    interpreted calls (a cold screen build used to spend ~106 ms per texture).
    """
    field = _field(width, height, blur_radius, border_radius)
    res = _RESOLUTION
    half = res // 2
    xs = [(col + 0.5) / res * width - field.half[0] for col in range(res)]
    ys = [(row + 0.5) / res * height - field.half[1] for row in range(res)]
    if field.symmetric:
        rows = _symmetric_rows(xs, ys, half, field)
    else:
        rows = _asymmetric_rows(xs, ys, half, field)
    texel = _TEXEL
    return b"".join(b"".join(texel[alpha] for alpha in row) for row in rows)


def _build_texture(width, height, blur_radius, border_radius):
    pixels = _build_pixels(width, height, blur_radius, border_radius)
    texture = Texture.create(size=(_RESOLUTION, _RESOLUTION), colorfmt="rgba")
    texture.blit_buffer(pixels, colorfmt="rgba", bufferfmt="ubyte")
    return texture


def _quantize(value):
    return round(float(value) * 2.0) / 2.0


def get_shadow_texture(adjusted_size, blur_radius, border_radius):
    """Return the cached shadow texture for this geometry (built on first use)."""
    width = _quantize(adjusted_size[0])
    height = _quantize(adjusted_size[1])
    radius = tuple(round(component, 2) for component in border_radius)
    key = (width, height, round(float(blur_radius), 2), radius)
    texture = _TEXTURE_CACHE.get(key)
    if texture is not None:
        _TEXTURE_CACHE.move_to_end(key)
        return texture
    texture = _build_texture(width, height, float(blur_radius), radius)
    _TEXTURE_CACHE[key] = texture
    if len(_TEXTURE_CACHE) > _CACHE_LIMIT:
        _TEXTURE_CACHE.popitem(last=False)
    return texture


class ShadowTexture(InstructionGroup):
    """Visual drop-in for BoxShadow (inset=False) drawn from a cached CPU texture.

    Kivy's Builder assigns canvas-instruction properties with plain setattr(), so the
    kv-facing values go through __setattr__ instead of Kivy Property dispatch (Kivy
    properties on an Instruction subclass hang on first assignment).
    """

    def __init__(self, **kwargs):
        super().__init__()
        object.__setattr__(
            self,
            "_values",
            {
                "pos": (0.0, 0.0),
                "size": (100.0, 100.0),
                "offset": (0.0, 0.0),
                "blur_radius": 15.0,
                "spread_radius": (0.0, 0.0),
                "border_radius": (0.0, 0.0, 0.0, 0.0),
            },
        )
        # noadd=True: constructing inside a `with canvas:` block would otherwise add
        # this Rectangle to the enclosing canvas as well as to this group.
        rect = Rectangle(noadd=True, pos=(0, 0), size=(0, 0))
        object.__setattr__(self, "_rect", rect)
        self.add(rect)
        for key, value in kwargs.items():
            setattr(self, key, value)
        if not kwargs:
            self._sync()

    def __setattr__(self, name, value):
        if name in _PROPERTY_NAMES and "_values" in self.__dict__:
            self.__dict__["_values"][name] = value
            self._sync()
        else:
            object.__setattr__(self, name, value)

    def __getattr__(self, name):
        values = self.__dict__.get("_values")
        if values is not None and name in values:
            return values[name]
        raise AttributeError(name)

    def _adjusted_geometry(self):
        values = self.__dict__["_values"]
        blur = float(values["blur_radius"])
        spread_x, spread_y = (float(v) for v in values["spread_radius"])
        offset_x, offset_y = (float(v) for v in values["offset"])
        width = float(values["size"][0])
        height = float(values["size"][1])
        x = float(values["pos"][0]) - (blur * 1.5 + spread_x - offset_x)
        y = float(values["pos"][1]) - (blur * 1.5 + spread_y - offset_y)
        if width > 0.0 and height > 0.0:
            width += blur * 3.0 + spread_x * 2.0
            height += blur * 3.0 + spread_y * 2.0
        return x, y, max(0.0, width), max(0.0, height)

    def _sync(self):
        values = self.__dict__["_values"]
        rect = self.__dict__["_rect"]
        x, y, width, height = self._adjusted_geometry()
        if width <= 0.0 or height <= 0.0:
            rect.pos = (0.0, 0.0)
            rect.size = (0.0, 0.0)
            rect.texture = None
            return
        texture = get_shadow_texture(
            (width, height),
            values["blur_radius"],
            _four_radii(values["border_radius"]),
        )
        if rect.texture is not texture:
            rect.texture = texture
        rect.pos = (x, y)
        rect.size = (width, height)


Factory.register("ShadowTexture", cls=ShadowTexture)
