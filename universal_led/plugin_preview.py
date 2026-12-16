"""Bounded, inert 64x32 PNG presentation data; never imports plugin code."""
from __future__ import annotations

import base64
import binascii
import json
import struct
import zlib
from pathlib import Path

CATEGORIES = frozenset({"Animation", "Entertainment", "Productivity", "Seasonal", "Sports", "Travel", "Other"})
MAX_PNG_BYTES = 9000
MAX_METADATA_BYTES = 2048


def valid_png(raw):
    """Accept only noninterlaced 8-bit RGB PNGs with bounded decoded pixels.

    No animation, external references, ancillary metadata or trailing streams.
    """
    if not isinstance(raw, bytes) or len(raw) > MAX_PNG_BYTES or not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return False
    cursor, first, image = 8, True, bytearray()
    try:
        while cursor + 12 <= len(raw):
            length = struct.unpack_from(">I", raw, cursor)[0]
            end = cursor + 12 + length
            if end > len(raw):
                return False
            tag = raw[cursor+4:cursor+8]
            data = raw[cursor+8:end-4]
            if zlib.crc32(tag + data) != struct.unpack_from(">I", raw, end-4)[0]:
                return False
            if first:
                if tag != b"IHDR" or data != struct.pack(">IIBBBBB", 64, 32, 8, 2, 0, 0, 0):
                    return False
                first = False
            elif tag == b"IDAT":
                image.extend(data)
            elif tag == b"IEND" and length == 0 and end == len(raw) and image:
                decoder = zlib.decompressobj()
                pixels = decoder.decompress(image, 6177)
                return (len(pixels) == 6176 and decoder.eof and not decoder.unused_data
                        and not decoder.unconsumed_tail and all(pixels[i] <= 4 for i in range(0, 6176, 193)))
            else:
                return False
            cursor = end
    except (ValueError, struct.error, zlib.error):
        return False
    return False


def presentation(info):
    """Return normalized optional metadata or None, ignoring malformed assets."""
    if not isinstance(info, dict):
        return None
    category, version, api, label, encoded = (info.get(key) for key in ("category", "version", "api_version", "label", "png"))
    if (not isinstance(category, str) or category not in CATEGORIES
            or not isinstance(version, str) or not version or len(version) > 48
            or type(api) is not int or not 0 < api <= 100
            or not isinstance(label, str) or not label.strip() or len(label) > 120
            or not isinstance(encoded, str) or len(encoded) > 12000):
        return None
    try:
        if not valid_png(base64.b64decode(encoded, validate=True)):
            return None
    except (ValueError, binascii.Error):
        return None
    return {"category": category, "version": version, "api_version": api, "label": label, "png": encoded}


def installed_presentation(folder, manifest):
    """Use the exact reviewed local package, not another plugin's catalog image."""
    folder = Path(folder)
    meta, image = folder / "preview.json", folder / "preview.png"
    try:
        if folder.is_symlink() or not folder.is_dir():
            return None
        if any(p.is_symlink() or not p.is_file() or p.stat().st_size > limit
               for p, limit in ((meta, MAX_METADATA_BYTES), (image, MAX_PNG_BYTES))):
            return None
        with meta.open("rb") as stream:
            info = json.loads(stream.read(MAX_METADATA_BYTES + 1))
        if not isinstance(info, dict) or set(info) != {"category", "version", "label"} or info["version"] != manifest.version:
            return None
        with image.open("rb") as stream:
            png = base64.b64encode(stream.read(MAX_PNG_BYTES + 1)).decode("ascii")
        return presentation(dict(info, api_version=manifest.api_version, png=png))
    except (OSError, ValueError, TypeError):
        return None
