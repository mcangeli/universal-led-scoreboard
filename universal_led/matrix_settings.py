"""Validated physical matrix settings; defaults match the deployed Pi 3 service.

This module intentionally does not manage systemd or write privileged paths.
"""
from __future__ import annotations

import json
from pathlib import Path
from .brightness_schedule import DEFAULT_SCHEDULE, validate_schedule

DEFAULTS = {
    "enabled": True,
    "mapping": "adafruit-hat",
    "brightness": 40,
    "gpio_slowdown": 4,
    "interval": 0.2,
    "brightness_schedule": DEFAULT_SCHEDULE.copy(),
}
ALLOWED_MAPPINGS = ("regular", "adafruit-hat", "adafruit-hat-pwm", "compute-module")


def validate_matrix_settings(value):
    if not isinstance(value, dict):
        raise ValueError("Matrix settings must be an object")
    unknown = set(value) - set(DEFAULTS)
    if unknown:
        raise ValueError("Unknown matrix settings: " + ", ".join(sorted(unknown)))
    result = dict(DEFAULTS)
    result.update(value)
    if type(result["enabled"]) is not bool:
        raise ValueError("enabled must be a boolean")
    if result["mapping"] not in ALLOWED_MAPPINGS:
        raise ValueError("Unsupported hardware mapping")
    for name, minimum, maximum in (("brightness", 1, 100), ("gpio_slowdown", 0, 10)):
        number = result[name]
        if type(number) is not int or not minimum <= number <= maximum:
            raise ValueError(f"{name} must be an integer from {minimum} to {maximum}")
    interval = result["interval"]
    if type(interval) not in (int, float) or not 0.05 <= interval <= 10:
        raise ValueError("interval must be between 0.05 and 10 seconds")
    result["brightness_schedule"] = validate_schedule(result["brightness_schedule"], result["brightness"])
    return result


def load_matrix_settings(path):
    path = Path(path)
    if not path.exists():
        return validate_matrix_settings({})
    return validate_matrix_settings(json.loads(path.read_text(encoding="utf-8")))


def matrix_service_label(state, enabled):
    """Describe observed service state separately from saved user intent."""
    if not enabled and state == "inactive":
        return "Disabled by configuration"
    if not enabled and state == "active":
        return "Running; saved disable not yet applied"
    if enabled and state == "active":
        return "Running"
    if enabled and state in ("inactive", "failed"):
        return "Not running; check service or apply saved settings"
    return "Service state: " + state
