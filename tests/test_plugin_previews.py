"""Plugin-owned preview publication, cache and untrusted asset boundaries."""
import base64
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib
from urllib.error import HTTPError
from io import BytesIO

from universal_led.official_plugin_catalog import read_official_catalog, dynamic_official_catalog
from universal_led.plugin_catalog_details import describe_catalog
from universal_led.plugin_manifest import parse_manifest
from universal_led.plugin_preview import installed_presentation, valid_png, presentation


def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


class PluginPreviewTests(unittest.TestCase):
    def setUp(self):
        self.countdown = next(e for e in read_official_catalog() if e["id"] == "countdowns")
        self.info = self.countdown["presentation"]
        self.image = base64.b64decode(self.info["png"])

    def test_real_countdown_preview_is_available_offline(self):
        entry = describe_catalog([self.countdown], [], details={})[0]
        self.assertEqual(entry["category"], "Productivity")
        self.assertEqual(entry["preview"]["version"], "0.1.0")
        self.assertTrue(valid_png(self.image))
        self.assertNotIn("presentation", entry)

    def test_new_plugin_preview_needs_no_core_snapshot(self):
        new = dict(self.countdown, id="new-clock", name="New clock",
                   source="https://github.com/mcangeli/uls-plugins/tree/main/plugins/new-clock")
        payload = json.dumps({"schema_version": 2, "plugins": [new]}).encode()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "catalog.json"
            entries, source = dynamic_official_catalog(cache_path=path, fetch=lambda: payload)
            self.assertEqual(source, "remote")
            self.assertTrue(describe_catalog(entries, [], details={})[0]["preview"])
            with patch("universal_led.official_plugin_catalog.urlopen", side_effect=AssertionError("fresh cache should not fetch")):
                self.assertEqual(dynamic_official_catalog(cache_path=path)[1], "cache")
            entries, source = dynamic_official_catalog(cache_path=path, refresh=True, fetch=lambda: (_ for _ in ()).throw(OSError("offline")))
            self.assertEqual(source, "stale-cache")
            self.assertTrue(describe_catalog(entries, [], details={})[0]["preview"])

    def test_older_plugin_catalog_is_supported_if_v2_is_unpublished(self):
        legacy = {k:v for k,v in self.countdown.items() if k != "presentation"}
        raw = json.dumps({"schema_version": 1, "plugins": [legacy]}).encode()
        with tempfile.TemporaryDirectory() as tmp:
            with patch("universal_led.official_plugin_catalog.urlopen",
                       side_effect=[HTTPError("https://example.invalid", 404, "Not found", {}, None), BytesIO(raw)]) as fetch:
                entries, origin = dynamic_official_catalog(cache_path=Path(tmp) / "cache.json")
            self.assertEqual(origin, "remote")
            self.assertEqual(entries, (legacy,))
            self.assertTrue(fetch.call_args_list[0].args[0].full_url.endswith("/catalog-v2.json"))
            self.assertTrue(fetch.call_args_list[1].args[0].full_url.endswith("/catalog.json"))

    def test_malformed_metadata_does_not_break_plugin_discovery(self):
        for invalid in [dict(self.info, png="not base64"), dict(self.info, version="99.0.0"),
                        dict(self.info, category=[]), dict(self.info, label="<" * 121),
                        dict(self.info, png="A" * 12001)]:
            with self.subTest(invalid=list(invalid)):
                entry = dict(self.countdown, presentation=invalid)
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "catalog.json"
                    path.write_text(json.dumps({"schema_version": 2, "plugins": [entry]}))
                    valid = read_official_catalog(path)[0]
                    self.assertEqual(valid["id"], "countdowns")
                    self.assertNotIn("presentation", valid)
                    self.assertIsNone(describe_catalog([valid], [], details={})[0]["preview"])

    def test_bounded_png_validation(self):
        header = self.image[:33]
        bad = [self.image[:-1], self.image + b"extra", b"GIF89a",
               self.image[:40] + bytes([self.image[40] ^ 1]) + self.image[41:],
               header + chunk(b"IDAT", zlib.compress(b"\0" * 100000)) + chunk(b"IEND", b""),
               header + chunk(b"tEXt", b"unexpected") + self.image[33:],
               header + chunk(b"IDAT", zlib.compress(b"\xff" * 6176)) + chunk(b"IEND", b"")]
        for png in bad:
            self.assertFalse(valid_png(png))
            self.assertIsNone(presentation(dict(self.info, png=base64.b64encode(png).decode())))

    def test_third_party_local_preview_and_symlink_stale_guards(self):
        manifest = parse_manifest({"id": "other", "name": "Other", "version": "0.1.0",
                                   "api_version": 1, "capabilities": ["screen"], "entry_point": "other:Screen"})
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            meta = folder / "preview.json"
            png = folder / "preview.png"
            self.assertIsNone(installed_presentation(folder, manifest))
            info = {k:self.info[k] for k in ("category", "version", "label")}
            meta.write_text(json.dumps(info))
            png.write_bytes(self.image)
            self.assertEqual(installed_presentation(folder, manifest), self.info)
            meta.write_text(json.dumps(dict(info, version="0.2.0")))
            self.assertIsNone(installed_presentation(folder, manifest))
            meta.write_text(json.dumps(info))
            png.rename(folder / "external.png")
            png.symlink_to(folder / "external.png")
            self.assertIsNone(installed_presentation(folder, manifest))

    def test_catalog_image_is_not_associated_with_unrelated_source(self):
        entry = dict(self.countdown, source="https://github.com/example/other/tree/main/plugins/countdowns")
        self.assertIsNone(describe_catalog([entry], [], details={})[0]["preview"])
