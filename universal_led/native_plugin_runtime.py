"""Subprocess-only execution of enabled native screen plugins.

A timeout bounds rendering; never import plugin code into the web process.
This is process isolation, not a security sandbox for hostile Python.
"""
from __future__ import annotations
import json
import subprocess
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from .display import Framebuffer
from .plugin_manifest import load_plugin_manifest
from .plugin_registry import read_registry

SESSION = str(time.time_ns())
MAX_FRAME = 64 * 32 * 3


def enabled_screen_ids(root, registry):
    records = read_registry(registry)
    result = []
    for plugin_id, record in sorted(records.items()):
        package = Path(root) / plugin_id
        if not record["enabled"] or package.is_symlink() or not package.is_dir():
            continue
        try:
            manifest = load_plugin_manifest(package)
            if manifest.plugin_id == plugin_id and "screen" in manifest.capabilities:
                result.append(plugin_id)
        except (OSError, ValueError):
            continue
    return tuple(result)


class NativePluginSlot:
    def __init__(self, plugin_id, root="/var/lib/uls/plugins", timeout=1.5, timezone="UTC"):
        self.plugin_id = plugin_id
        self.root = Path(root)
        self.timeout = timeout
        self.timezone = timezone
        self.settings = {}
        self.display_seconds = 12
        self.appearance_every_pages = 10 if plugin_id == 'daily-calendar' else 1
        from .plugin_settings_store import read_plugin_settings
        try:
            settings = read_plugin_settings(self.root / self.plugin_id,
                                            self.root.parent / 'plugin-settings', self.plugin_id)
            self.settings = settings
            self.display_seconds = settings['display_seconds']
            self.appearance_every_pages = settings['appearance_every_pages']
        except (OSError, ValueError, KeyError):
            pass

    @property
    def signature(self):
        return (self.plugin_id, self.timezone, json.dumps(self.settings, sort_keys=True))

    def scheduling(self, wall_time):
        """Host-owned, opt-in calendar policy. Legacy plugins are always eligible."""
        settings = self.settings
        try:
            today = datetime.fromtimestamp(wall_time, ZoneInfo(self.timezone))
            month = settings.get('active_month')
            start = settings.get('active_start_day')
            end = settings.get('active_end_day')
            valid = (type(month) is int and 1 <= month <= 12 and
                     type(start) is int and type(end) is int and 1 <= start <= end <= 31)
            if not valid:
                return True, False
            in_window = today.month == month and start <= today.day <= end
            eligible = settings.get('seasonal_enabled') is not True or in_window
            if settings.get('provider') == 'simulation':
                eligible = True  # explicit preview mode, never an out-of-season takeover
            override = (in_window and settings.get('override_enabled') is True
                        and type(settings.get('override_day')) is int
                        and today.day == settings['override_day'])
            return eligible, override
        except (ValueError, OSError, KeyError, OverflowError):
            return True, False

    def _context(self, *, elapsed=None, appearance=None):
        return json.dumps({'timezone': self.timezone,
                           'cache_path': str(self.root.parent / 'plugin-cache' / (self.plugin_id + '.json')),
                           'elapsed': elapsed, 'appearance': appearance})

    def refresh(self):
        """Run an opt-in provider refresh outside the frame publisher."""
        completed = subprocess.run(
            [sys.executable, "-m", "universal_led.native_plugin_worker",
             str(self.root), self.plugin_id, json.dumps(self.settings), self._context(), '--refresh'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, check=True)
        return completed.returncode

    def scheduled_frame(self, elapsed, turn):
        return self.frame(elapsed=elapsed, appearance=SESSION + ":" + str(turn))

    def frame(self, *, live_games=False, selected=True, now=None, elapsed=None, appearance=None):
        if live_games or not selected:
            return None
        from .plugin_settings_store import read_plugin_settings
        try:
            settings = read_plugin_settings(self.root / self.plugin_id,
                                            self.root.parent / 'plugin-settings', self.plugin_id)
        except (OSError, ValueError):
            settings = {}
        self.display_seconds = settings.get('display_seconds', 12)
        self.appearance_every_pages = settings.get('appearance_every_pages', self.appearance_every_pages)
        completed = subprocess.run(
            [sys.executable, "-m", "universal_led.native_plugin_worker",
             str(self.root), self.plugin_id, json.dumps(settings), self._context(elapsed=elapsed, appearance=appearance)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=self.timeout, check=True)
        raw = completed.stdout
        if len(raw) != MAX_FRAME:
            raise ValueError("plugin must return exactly 64x32 RGB pixels")
        frame = Framebuffer(64, 32)
        for y in range(32):
            offset = y * 64 * 3
            frame.pixels[y] = [tuple(raw[offset + x*3:offset + x*3 + 3]) for x in range(64)]
        return frame


def enabled_screen_slots(root, registry, timezone="UTC"):
    return tuple(NativePluginSlot(plugin_id, root, timezone=timezone) for plugin_id in enabled_screen_ids(root, registry))


def refresh_enabled_plugins(root, registry, stop, timezone_getter, *, clock=time.monotonic, wall_clock=time.time):
    """Independent bounded poller; one refresh per due plugin, no frame-thread I/O."""
    deadlines = {}
    while not stop.is_set():
        try:
            slots = enabled_screen_slots(root, registry, timezone_getter())
            active = set()
            for slot in slots:
                interval = slot.settings.get('background_refresh_seconds')
                if type(interval) is not int or not 30 <= interval <= 86400 or not slot.scheduling(wall_clock())[0]:
                    continue
                key = slot.signature
                active.add(key)
                if clock() >= deadlines.get(key, 0):
                    deadlines[key] = clock() + interval
                    try:
                        slot.refresh()
                    except (OSError, subprocess.SubprocessError, ValueError):
                        pass  # plugin retains its last valid cached snapshot
                if stop.is_set():
                    return
            deadlines = {key: value for key, value in deadlines.items() if key in active}
        except (OSError, ValueError, KeyError):
            pass
        stop.wait(5)

