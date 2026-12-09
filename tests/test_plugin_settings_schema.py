import unittest
from pathlib import Path
from universal_led.plugin_settings_schema import (
    load_settings_schema, settings_field_group, validate_settings_schema, validated_settings)
from universal_led.plugin_manifest import ManifestError


class PluginSettingsSchemaTests(unittest.TestCase):
    def test_swimming_fish_schema_and_defaults(self):
        package = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "native-plugin"
        fields = load_settings_schema(package)
        self.assertEqual(validated_settings(fields, {})["display_seconds"], 12)
        self.assertEqual(validated_settings(fields, {"display_seconds": 30})["display_seconds"], 30)

    def test_groups_are_optional_presentation_metadata(self):
        raw = {"fields": {"display_seconds": {"type": "integer", "default": 12, "min": 1, "max": 60},
                          "custom": {"type": "boolean", "default": True, "group": "Animation"}}}
        fields = validate_settings_schema(raw)
        self.assertEqual(settings_field_group('display_seconds', fields['display_seconds']), 'Display & rotation')
        self.assertEqual(settings_field_group('custom', fields['custom']), 'Animation')
        self.assertEqual(validated_settings(fields, {}), {'display_seconds': 12, 'custom': True})
        for value in ['', ' ', 7, 'x' * 81]:
            raw['fields']['custom']['group'] = value
            with self.subTest(value=value), self.assertRaises(ManifestError):
                validate_settings_schema(raw)

    def test_existing_santa_fields_group_without_schema_changes(self):
        expected = {'display_seconds': 'Display & rotation', 'appearance_every_pages': 'Display & rotation',
                    'active_month': 'Schedule & priority', 'override_day': 'Schedule & priority',
                    'provider': 'Data source', 'norad_url': 'Data source',
                    'simulation_hour': 'Simulation', 'show_countdown': 'Screens to display',
                    'home_zip': 'Home location', 'distance_unit': 'Home location',
                    'fish_color': 'Plugin options'}
        for key, group in expected.items():
            self.assertEqual(settings_field_group(key, {}), group)

    def test_dynamic_multi_choice_preserves_legacy_value(self):
        import json
        import tempfile
        from universal_led.plugin_settings_schema import cached_catalog_options
        raw = {"fields": {
            "display_seconds": {"type": "integer", "default": 12, "min": 1, "max": 60},
            "park": {"type": "string", "default": "Magic Kingdom",
                     "multi_choices": ["Magic Kingdom", "EPCOT"]}}}
        fields = validate_settings_schema(raw)
        self.assertEqual(validated_settings(fields, {"park": "EPCOT"})["park"], "EPCOT")
        self.assertEqual(validated_settings(fields, {"park": "EPCOT,other-id"})["park"], "EPCOT,other-id")
        with self.assertRaises(ManifestError):
            validated_settings(fields, {"park": ""})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cache.json"
            path.write_text(json.dumps({"settings_choices": {"park": [
                {"value": "other-id", "label": "New park"},
                {"value": "not,valid", "label": "Bad"},
                {"value": 123, "label": "Bad"}]}}))
            self.assertEqual(cached_catalog_options(path, fields),
                             {"park": [{"value": "other-id", "label": "New park"}]})

    def test_duration_cannot_be_omitted(self):
        with self.assertRaises(ManifestError):
            validate_settings_schema({"fields": {"speed": {"type": "number", "default": 1}}})

    def test_rejects_out_of_range_duration(self):
        fields = load_settings_schema(Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "native-plugin")
        with self.assertRaises(ManifestError):
            validated_settings(fields, {"display_seconds": 1000})

    def test_rejects_unknown_setting(self):
        fields = load_settings_schema(Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "native-plugin")
        with self.assertRaises(ManifestError):
            validated_settings(fields, {"unknown": True})


if __name__ == "__main__":
    unittest.main()
