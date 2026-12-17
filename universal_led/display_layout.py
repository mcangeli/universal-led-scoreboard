"""Bounded logical display sizes and shared pixel-grid layout primitives.

Physical panel geometry and plugin API v1 are intentionally separate.
This module is pure layout math: it never reads settings or starts hardware.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType

MAX_WIDTH = 256
MAX_HEIGHT = 128
MAX_PIXELS = MAX_WIDTH * MAX_HEIGHT


@dataclass(frozen=True)
class CanvasSize:
    width: int
    height: int

    def __post_init__(self):
        if (type(self.width) is not int or type(self.height) is not int
                or not 1 <= self.width <= MAX_WIDTH or not 1 <= self.height <= MAX_HEIGHT
                or self.width * self.height > MAX_PIXELS):
            raise ValueError("Invalid framebuffer dimensions")

    @property
    def key(self):
        return f"{self.width}x{self.height}"


LEGACY_SIZE = CanvasSize(64, 32)
EMULATOR_PROFILES = MappingProxyType({
    size.key: size for size in (LEGACY_SIZE, CanvasSize(128, 32), CanvasSize(64, 64), CanvasSize(128, 64))
})


def emulator_size(key):
    """Select only explicitly supported emulator profiles (not arbitrary allocations)."""
    if not isinstance(key, str) or key not in EMULATOR_PROFILES:
        raise ValueError("Unsupported emulator resolution")
    return EMULATOR_PROFILES[key]


@dataclass(frozen=True)
class Region:
    x: int
    y: int
    width: int
    height: int

    def __post_init__(self):
        if any(type(v) is not int for v in (self.x, self.y, self.width, self.height)) or min(
                self.x, self.y, self.width, self.height) < 0:
            raise ValueError("Invalid layout region")

    @property
    def right(self):
        return self.x + self.width

    @property
    def bottom(self):
        return self.y + self.height

    def anchor(self, width, height, *, horizontal="left", vertical="top"):
        if (type(width) is not int or type(height) is not int
                or not 0 <= width <= self.width or not 0 <= height <= self.height):
            raise ValueError("Content exceeds layout region")
        h = {"left": 0, "center": (self.width-width)//2, "right": self.width-width}
        v = {"top": 0, "center": (self.height-height)//2, "bottom": self.height-height}
        if horizontal not in h or vertical not in v:
            raise ValueError("Invalid alignment")
        return self.x+h[horizontal], self.y+v[vertical]

    def contains(self, other):
        return (self.x <= other.x and self.y <= other.y
                and other.right <= self.right and other.bottom <= self.bottom)


@dataclass(frozen=True)
class LayoutContext:
    size: CanvasSize

    @property
    def canvas(self):
        return Region(0, 0, self.size.width, self.size.height)

    def text(self, frame, value, region, color, *, scale=1, horizontal="left", vertical="center"):
        """Measure and clip 5x7 glyphs to a named region before aligned drawing.

        Returns the displayed string for deterministic layout tests. Unsupported
        glyphs are replaced with spaces; an empty/no-fit region stays blank.
        """
        from .display import FONT
        if (frame.width, frame.height) != (self.size.width, self.size.height) or not self.canvas.contains(region):
            raise ValueError("Layout region outside framebuffer")
        if type(scale) is not int or scale < 1:
            raise ValueError("Invalid text scale")
        if region.height < 7 * scale:
            return ""
        limit = (region.width + scale) // (6 * scale)
        text = "".join(c if c in FONT else " " for c in str(value).upper().replace("’", "'").replace("‘", "'"))[:limit]
        if text:
            width = text_width(text, scale)
            x, y = region.anchor(width, 7*scale, horizontal=horizontal, vertical=vertical)
            frame.text(text, x, y, color, scale)
        return text


def text_width(value, scale=1):
    if type(scale) is not int or scale < 1:
        raise ValueError("Invalid text scale")
    return max(0, len(value)*6-1)*scale


def fit_frame(frame, size):
    """Fit a legacy or native frame without distortion or cropping.

    Only whole-pixel upscaling is allowed. Never mutate the source frame;
    equal dimensions return it unchanged. Layout status describes the fallback.
    """
    from .display import Framebuffer
    source = CanvasSize(frame.width, frame.height)
    if source == size:
        return frame, "native"
    scale = min(size.width // source.width, size.height // source.height)
    if scale < 1:
        raise ValueError("Source frame cannot fit without clipping")
    target = Framebuffer(size.width, size.height)
    x, y = Region(0, 0, size.width, size.height).anchor(
        source.width * scale, source.height * scale, horizontal="center", vertical="center")
    for row_index, row in enumerate(frame.pixels):
        expanded = [pixel for pixel in row for _ in range(scale)]
        for offset in range(scale):
            target.pixels[y + row_index*scale + offset][x:x+len(expanded)] = expanded
    return target, "integer-scaled" if scale > 1 else "centered"
