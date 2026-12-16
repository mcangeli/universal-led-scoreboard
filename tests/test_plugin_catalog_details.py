"""Catalog browsing stays offline, read-only, and advisory."""
import base64
import json
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import zlib

from universal_led.configurator import HTML, make_handler
from universal_led.official_plugin_catalog import read_official_catalog
from universal_led.plugin_catalog_details import describe_catalog, read_details, stable_version


class PluginCatalogDetailTests(unittest.TestCase):
    def setUp(self):
        self.entries = read_official_catalog()
        self.fish = self.entries[0]
        self.details = read_details()

    def installed(self, version, **extra):
        return dict(id=self.fish["id"], version=version, source=self.fish["source"], **extra)

    def test_all_snapshot_previews_are_actual_rgb_frame_dimensions_and_nonuniform(self):
        entries = describe_catalog(self.entries, [])
        for entry in entries:
            with self.subTest(plugin=entry["id"]):
                self.assertNotEqual(entry["category"], "Other")
                self.assertEqual(entry["catalog_api_version"], 1)
                self.assertEqual(entry["preview"]["version"], entry["version"])
                data = base64.b64decode(entry["preview"]["png"], validate=True)
                self.assertEqual(struct.unpack(">II", data[16:24]), (64, 32))
                # Generated RGB PNGs use a single unfiltered IDAT stream.
                length = struct.unpack(">I", data[33:37])[0]
                self.assertEqual(data[37:41], b"IDAT")
                pixels = zlib.decompress(data[41:41 + length])
                self.assertEqual(len(pixels), 32 * (1 + 64 * 3))
                self.assertGreater(len(set(pixels)), 2)

    def test_only_stable_version_ordering_is_advertised(self):
        for value, expected in [("0.9.10", (0, 9, 10)), ("1.0.0-rc.1", None), ("1.0.0+build", None),
                                ("invalid", None), (None, None)]:
            self.assertEqual(stable_version(value), expected)
        for version, expected in [("0.1.9", "update-listed"), ("0.2.0", "installed"),
                                  ("0.10.0", "installed"), ("0.1.0-rc.1", "installed")]:
            entry = describe_catalog([self.fish], [self.installed(version)])[0]
            self.assertEqual(entry["catalog_state"], expected)
            self.assertTrue(entry["installed"])
            self.assertEqual(entry["installed_version"], version)

    def test_different_source_error_and_legacy_repository_root(self):
        installed = self.installed("0.1.0")
        installed["source"] = "https://github.com/other/fish"
        self.assertEqual(describe_catalog([self.fish], [installed])[0]["catalog_state"], "different-source")
        installed["source"] = self.fish["source"].split("/tree/")[0]
        self.assertEqual(describe_catalog([self.fish], [installed])[0]["catalog_state"], "update-listed")
        installed["error"] = "missing"
        self.assertEqual(describe_catalog([self.fish], [installed])[0]["catalog_state"], "installed-error")

    def test_unknown_changed_source_and_newer_catalog_version_are_not_verified(self):
        for entry in [dict(self.fish, id="new-plugin"),
                      dict(self.fish, source="https://github.com/another/repo/tree/main/plugins/swimming-fish")]:
            result = describe_catalog([entry], [])[0]
            self.assertEqual(result["category"], "Other")
            self.assertIsNone(result["preview"])
            self.assertIsNone(result["catalog_api_version"])
        newer = describe_catalog([dict(self.fish, version="0.3.0")], [])[0]
        self.assertIsNone(newer["catalog_api_version"])
        self.assertEqual(newer["preview"]["version"], self.fish["version"])

    def test_bad_local_metadata_does_not_break_catalog(self):
        for info in [None, {"category": [], "png": "garbage", "version": "0.2.0", "label": "Sample"}]:
            result = describe_catalog([{k:v for k,v in self.fish.items() if k != "presentation"}], [], details={self.fish["id"]: info})[0]
            self.assertIsNone(result["preview"])
            self.assertEqual(result["category"], "Other")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "details.json"
            path.write_text("{invalid")
            self.assertEqual(read_details(path), {})

    def test_inventory_route_exposes_advisory_metadata_without_running_plugin(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            handler = make_handler(base, "csrf", plugin_root=base / "plugins", plugin_registry=base / "registry.json")
            http = object.__new__(handler)
            http.authenticated = lambda: True
            http.send_json = Mock()
            http.path = "/api/plugins/inventory"
            with patch("universal_led.official_plugin_catalog.dynamic_official_catalog",
                       return_value=(self.entries, "bundled-fallback")) as catalog:
                http.do_GET()
            code, data = http.send_json.call_args.args
            self.assertEqual(code, 200)
            self.assertEqual(data["catalog_source"], "bundled-fallback")
            self.assertEqual(data["official"][0]["catalog_state"], "available")
            self.assertTrue(data["official"][0]["preview"]["png"])
            catalog.assert_called_once_with(refresh=False)

    def test_catalog_filter_in_real_dashboard_script(self):
        script = HTML.split("let pluginCatalogEntries=null", 1)[1].split("async function loadPluginInventory", 1)[0]
        data = describe_catalog(self.entries, [self.installed("0.1.0")])
        harness = f"""
const assert=require('node:assert/strict');
const catalog={json.dumps(data)};
let pluginCatalogEntries=null{script}
assert.equal(filterPluginCatalog(catalog,'FLIGHT tracker','', 'all')[0].id,'flight-tracker');
assert.equal(filterPluginCatalog(catalog,'','Entertainment','available')[0].id,'disney-wait-times');
assert.equal(filterPluginCatalog(catalog,'','', 'available').length,6);
assert.equal(filterPluginCatalog(catalog,'','', 'installed').length,1);
assert.equal(filterPluginCatalog(catalog,'','', 'update-listed')[0].id,'swimming-fish');
assert.equal(filterPluginCatalog(catalog,'no matching result','','all').length,0);
assert.match(catalogStateLabel(catalog[0]),/Newer catalog version listed/);
"""
        result = subprocess.run(["node", "-"], input=harness, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
