"""Local, read-only catalog presentation metadata and advisory update status.

Preview images are static synthetic frames from a reviewed official plugin
checkout. Catalog browsing never imports plugin packages or loads remote images.
"""
from __future__ import annotations

import base64
import binascii
import json
import re
import struct
from pathlib import Path

from .plugin_manifest import PLUGIN_API_VERSION

DETAILS = Path(__file__).resolve().parents[1] / "config" / "official-plugin-details.json"
OFFICIAL_REPO = "https://github.com/mcangeli/uls-plugins"
CATEGORIES = frozenset({"Animation", "Entertainment", "Productivity", "Seasonal", "Sports", "Travel"})
STABLE_VERSION = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")


def stable_version(value):
    # Do not guess at ordering of prerelease/build strings or arbitrary metadata.
    if not isinstance(value, str) or len(value) > 48:
        return None
    match = STABLE_VERSION.fullmatch(value)
    return tuple(map(int, match.groups())) if match else None


def read_details(path=DETAILS):
    try:
        path = Path(path)
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("plugins"), dict):
            return {}
        return data["plugins"]
    except (OSError, ValueError):
        return {}


def preview_metadata(entry, details):
    # Don't associate an arbitrary remote source with the owner's preview.
    if entry["source"] != f"{OFFICIAL_REPO}/tree/main/plugins/{entry['id']}":
        return {"category": "Other", "preview": None, "catalog_api_version": None}
    info = details.get(entry["id"])
    if not isinstance(info, dict):
        return {"category": "Other", "preview": None, "catalog_api_version": None}
    category = info.get("category")
    result = {"category": category if isinstance(category, str) and category in CATEGORIES else "Other",
              "preview": None, "catalog_api_version": None}
    version = info.get("version")
    api = info.get("api_version")
    if version == entry["version"] and type(api) is int and api > 0:
        result["catalog_api_version"] = api
    # An older screenshot is useful if its original version is disclosed.
    label, encoded = info.get("label"), info.get("png")
    if not isinstance(version, str) or len(version) > 48 or not isinstance(label, str) or len(label) > 120:
        return result
    if not isinstance(encoded, str) or len(encoded) > 12000:
        return result
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) < 33 or raw[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" or struct.unpack(">II", raw[16:24]) != (64, 32):
            return result
    except (ValueError, binascii.Error):
        return result
    result["preview"] = {"png": encoded, "version": version, "label": label}
    return result


def describe_catalog(entries, installed, *, details=None):
    """Join local inventory to catalog without installing, polling or comparing commits."""
    if details is None:
        details = read_details()
    by_id = {item["id"]: item for item in installed}
    output = []
    for entry in entries:
        item = by_id.get(entry["id"])
        result = dict(entry, installed=item is not None, installed_version=item["version"] if item else None,
                      catalog_state="available", core_plugin_api_version=PLUGIN_API_VERSION)
        result.update(preview_metadata(entry, details))
        if item:
            if item.get("error"):
                result["catalog_state"] = "installed-error"
            elif item.get("source") not in (entry["source"], entry["source"].split("/tree/", 1)[0]):
                result["catalog_state"] = "different-source"
            else:
                local, remote = stable_version(item["version"]), stable_version(entry["version"])
                result["catalog_state"] = "update-listed" if local is not None and remote is not None and remote > local else "installed"
        output.append(result)
    return output
