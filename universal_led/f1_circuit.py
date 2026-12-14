"""Offline circuit outlines derived from bacinger/f1-circuits (see license)."""
import json
from functools import lru_cache
from math import cos, radians, hypot, isfinite
from pathlib import Path


@lru_cache(maxsize=1)
def circuits():
    return tuple(json.loads(Path(__file__).with_name('f1_circuits.json').read_text()))


def circuit_map(latitude, longitude):
    if not isinstance(latitude, (float, int)) or not isinstance(longitude, (float, int)):
        return None
    if not isfinite(latitude) or not isfinite(longitude):
        return None
    def distance(item):
        return 111 * hypot(item['latitude']-latitude,
                           (item['longitude']-longitude)*cos(radians(latitude)))
    try:
        closest = min(circuits(), key=distance, default=None)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    # Never display an unrelated circuit for a missing/mismatched venue.
    return closest if closest and distance(closest) < 3 else None
