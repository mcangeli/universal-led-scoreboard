"""Atomic PPM frame handoff between unprivileged renderer and matrix worker."""
from __future__ import annotations
import os
from pathlib import Path
import tempfile
import re
from .display import Framebuffer
from .display_layout import CanvasSize, LEGACY_SIZE, MAX_PIXELS

def write_frame(path: str | Path, frame: Framebuffer) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".frame-", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(frame.ppm())
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o644)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)

def read_frame(path: str | Path, *, expected_size=LEGACY_SIZE) -> Framebuffer:
    """Read an exact P6 RGB frame, bounded before allocation.

    Default callers (including physical output) still require 64x32.
    Explicit logical readers may pass a CanvasSize or None for bounded sizes.
    """
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_PIXELS * 3 + 64)
        if stream.read(1):
            raise ValueError("RGB frame exceeds size limit")
    match = re.match(rb"P6\n([1-9][0-9]{0,2}) ([1-9][0-9]{0,2})\n255\n", raw)
    if not match:
        raise ValueError("Invalid RGB frame header")
    size = CanvasSize(int(match[1]), int(match[2]))
    if expected_size is not None and size != expected_size:
        raise ValueError(f"RGB frame must be {expected_size.key}")
    data = memoryview(raw)[match.end():]
    if len(data) != size.width * size.height * 3:
        raise ValueError("Invalid RGB frame length")
    frame = Framebuffer(size.width, size.height)
    for y in range(size.height):
        for x in range(size.width):
            i = (y * size.width + x) * 3
            frame.pixels[y][x] = tuple(data[i:i+3])
    return frame
