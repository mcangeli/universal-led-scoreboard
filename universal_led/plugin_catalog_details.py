"""Local, read-only catalog presentation metadata and advisory update status.

Catalog presentation comes from cached static plugin assets or legacy bundled
metadata. Browsing never imports plugin packages or loads external images.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .plugin_manifest import PLUGIN_API_VERSION
from .plugin_preview import presentation

DETAILS = Path(__file__).resolve().parents[1] / "config" / "official-plugin-details.json"
OFFICIAL_REPO = "https://github.com/mcangeli/uls-plugins"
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
    info = presentation(entry.get("presentation"))
    if info is None or info["version"] != entry["version"]:
        info = presentation(details.get(entry["id"]))
    if info is None:
        return {"category": "Other", "preview": None, "catalog_api_version": None}
    return {"category": info["category"],
            "catalog_api_version": info["api_version"] if info["version"] == entry["version"] else None,
            "preview": {key: info[key] for key in ("png", "version", "label")}}


def describe_catalog(entries, installed, *, details=None):
    """Join local inventory to catalog without installing, polling or comparing commits."""
    if details is None:
        details = read_details()
    by_id = {item["id"]: item for item in installed}
    output = []
    for entry in entries:
        item = by_id.get(entry["id"])
        result = dict({k: v for k, v in entry.items() if k != "presentation"}, installed=item is not None, installed_version=item["version"] if item else None,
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
