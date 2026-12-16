#!/usr/bin/env python3
"""Maintainer-only offline generator from a reviewed checkout of uls-plugins.
Never invoke this from the configurator or on an unreviewed repository.
All data below is synthetic; no provider calls or user configuration are used.
"""
import argparse
import base64
from datetime import datetime, timedelta, timezone
import importlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from unittest.mock import patch
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
from universal_led.plugin_manifest import load_plugin_manifest


def png(frame):
    assert (frame.width, frame.height) == (64, 32)
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    scanlines = b"".join(b"\0" + bytes(c for rgb in row for c in rgb) for row in frame.pixels)
    return base64.b64encode(b"\x89PNG\r\n\x1a\n" +
        chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 32, 8, 2, 0, 0, 0)) +
        chunk(b"IDAT", zlib.compress(scanlines, 9)) + chunk(b"IEND", b"")).decode("ascii")


def generate(repo):
    commit = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    if subprocess.check_output(["git", "-C", str(repo), "status", "--porcelain"], text=True).strip():
        raise SystemExit("Use a clean, reviewed plugin checkout")
    catalog = json.loads((repo / "catalog.json").read_text())
    plugins = {}
    for entry in catalog["plugins"]:
        folder = repo / "plugins" / entry["id"]
        manifest = load_plugin_manifest(folder)
        assert manifest.version == entry["version"]
        sys.path.insert(0, str(folder))
        plugins[entry["id"]] = manifest
    def module(name):
        return importlib.import_module(name)
    details = {}
    def add(plugin_id, category, label, frame):
        manifest = plugins[plugin_id]
        details[plugin_id] = {"category": category, "version": manifest.version,
                              "api_version": manifest.api_version, "label": label,
                              "png": png(frame)}

    # Block conventional socket/HTTP and child launches during rendering.
    # This is a test guard, not a sandbox: use only the owner's reviewed code.
    with tempfile.TemporaryDirectory() as tmp, patch("socket.socket", side_effect=AssertionError("network forbidden")), patch("subprocess.Popen", side_effect=AssertionError("child launch forbidden")):
        temp = Path(tmp)
        fish = module("swimming_fish")
        add("swimming-fish", "Animation", "Example animation frame", fish.SwimmingFishScreen(clock=lambda: 8.6).render())

        park = module("disney_wait_times")
        cache = temp / "park.json"
        park.save_cache(cache, {"catalog": park.BASE_CATALOG, "parks": {"EPCOT": {
            "fetched": 100, "rows": [["SOARIN", 45]]}}})
        screen = park.DisneyWaitTimesScreen(clock=lambda: 100)
        screen.configure({"park": "EPCOT"})
        screen.configure_runtime({"cache_path": str(cache), "appearance": "sample", "elapsed": 0})
        add("disney-wait-times", "Entertainment", "Sample attraction wait", screen.render())

        cal = module("daily_calendar")
        now = datetime(2026, 12, 14, 10, tzinfo=timezone.utc).timestamp()
        screen = cal.DailyCalendarScreen()
        screen.configure({"feed_url": "https://example.invalid/calendar.ics", "timezone": "UTC"})
        with patch.dict(os.environ, {"ULS_CALENDAR_CACHE_DIR": tmp}), patch.object(cal.time, "time", return_value=now):
            cal.cache_path(screen.feed_url).write_text(json.dumps({"fetched": now, "events": [
                {"title": "TEAM CALL", "start": now + 3600, "end": now + 5400, "all_day": False}]}))
            add("daily-calendar", "Productivity", "Sample calendar event", screen.render())

        santa = module("santa_tracker")
        add("santa-tracker", "Seasonal", "Sample Christmas countdown",
            santa.SantaTrackerScreen().render(datetime(2026, 12, 14, 12, tzinfo=timezone.utc)))

        mlb = module("mlb_lockout_timer")
        add("mlb-lockout-timer", "Sports", "Sample elapsed time",
            mlb.MLBLockoutTimerScreen(lambda: mlb.LOCKOUT_START + timedelta(days=12, hours=2, minutes=35)).render())

        countdown = module("countdowns")
        screen = countdown.CountdownsScreen()
        screen.configure({"countdowns": "VACATION @ 2027-01-25 16:00"})
        screen.configure_runtime({"timezone": "UTC"})
        now = datetime(2026, 12, 14, 10, tzinfo=timezone.utc).timestamp()
        with patch.object(countdown.time, "time", return_value=now):
            add("countdowns", "Productivity", "Sample event countdown", screen.render())

        flight = module("flight_tracker")
        now = datetime(2026, 12, 14, 10, tzinfo=timezone.utc).timestamp()
        center = (33.64, -84.43)
        # Fictional aircraft IDs and positions; not live traffic.
        rows = flight.parse_aircraft({"ac": [
            {"hex": f"aabbc{i}", "flight": f"TST{i}23", "lat": lat, "lon": lon, "alt_baro": 31000,
             "gs": 415, "track": 80, "seen": 1, "seen_pos": 1}
            for i, (lat, lon) in enumerate([(33.69, -84.38), (33.75, -84.50), (33.53, -84.35)])],
            "now": int(now * 1000), "msg": "No error"}, now)
        add("flight-tracker", "Travel", "Sample radar (fictional aircraft)",
            flight.draw_radar(rows, rows[0], center, 15, now, 60))

    snapshot = {"schema_version": 1, "source": "https://github.com/mcangeli/uls-plugins", "plugins": catalog["plugins"]}
    return snapshot, {"source_commit": commit, "plugins": details}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviewed_checkout", type=Path)
    parser.add_argument("--render-examples", action="store_true",
                        help="Regenerate known synthetic samples into the plugin checkout (maintainers only)")
    args = parser.parse_args()
    repo = args.reviewed_checkout.resolve()
    if args.render_examples:
        _, details = generate(repo)
        for plugin_id, info in details["plugins"].items():
            folder = repo / "plugins" / plugin_id
            (folder / "preview.png").write_bytes(base64.b64decode(info["png"]))
            (folder / "preview.json").write_text(json.dumps({key: info[key] for key in ("category", "version", "label")}, indent=2) + "\n")
        print("Regenerated known examples. Rebuild catalog-v2.json in the plugin checkout.")
    else:
        # Copy the published cache as an optional release-time offline fallback.
        # No plugin imports are needed for the normal snapshot workflow.
        from universal_led.official_plugin_catalog import read_official_catalog
        catalog = repo / "catalog-v2.json"
        entries = read_official_catalog(catalog)
        if any("presentation" not in entry for entry in entries):
            raise SystemExit("Published catalog contains an invalid or missing preview")
        (ROOT / "config" / "official-plugins.json").write_bytes(catalog.read_bytes())
