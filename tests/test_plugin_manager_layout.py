"""Plugin Manager sections reflect distinct plugin sources and lifecycle states."""
import unittest
import json
import shutil
import tempfile
from pathlib import Path
from unittest.mock import Mock
from universal_led.configurator import HTML, make_handler
from universal_led.official_plugin_catalog import read_official_catalog


class PluginManagerLayoutTests(unittest.TestCase):
    def test_distinct_sections(self):
        for heading in ('Installed plugins', 'Available plugins', 'Bundled examples', 'Install from GitHub'):
            self.assertIn(heading, HTML)
        self.assertIn('id="plugin-available"', HTML)
        self.assertIn('Refresh catalog', HTML)
        self.assertLess(HTML.index('<h3>Install from GitHub</h3>'), HTML.index('<h3>Available plugins</h3>'))
        self.assertIn('id="plugin-bundled-state"', HTML)
        self.assertIn('bundledInstall.hidden=helloInstalled', HTML)
        self.assertNotIn('Plugin management preview only.', HTML)
        self.assertNotIn('Enabling does not yet add a plugin to live rotation.', HTML)

    def test_custom_review_offers_update_for_installed_identity(self):
        review = HTML.split('async function reviewGithubPlugin(expectedId=null){', 1)[1].split('async function removePlugin', 1)[0]
        self.assertIn('find(plugin=>plugin.id===result.id)', review)
        self.assertIn('previousSource:installed.source', review)
        self.assertLess(review.index("plugin-github-update').hidden=false"),
                        review.index('reviewedGithubPlugin=result'))
        self.assertIn("&&!plugin.source.includes('/tree/')", HTML)

    def test_full_width_grouped_settings_editor(self):
        self.assertLess(HTML.index('id="plugin-settings-editor"'), HTML.index('<h3>Installed plugins</h3>'))
        for marker in ('plugin-settings-grid', 'plugin-settings-group', "spec.group||'Plugin options'",
                       "legend.textContent=group", 'Last displayed:', 'Not currently eligible'):
            self.assertIn(marker, HTML)
        self.assertIn("control.setAttribute('aria-describedby'", HTML)
        self.assertIn("JSON.stringify({id:pluginId,values})", HTML)
        self.assertIn("grid-template-columns:minmax(0,1fr)", HTML)

    def test_settings_api_groups_saved_values_and_rotation_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            package = base / 'plugins' / 'swimming-fish'
            shutil.copytree(Path(__file__).parent / 'fixtures' / 'native-plugin', package)
            registry = base / 'plugins.json'
            registry.write_text(json.dumps({'swimming-fish': {
                'id': 'swimming-fish', 'version': '0.1.0', 'source': 'https://github.com/example/fish',
                'commit': 'a' * 40, 'enabled': True}}))
            settings = base / 'plugin-settings'
            settings.mkdir()
            (settings / 'swimming-fish.json').write_text(json.dumps({'display_seconds': 27, 'appearance_every_pages': 3}))
            key = 'plugin:swimming-fish'
            handler = make_handler(base, 'csrf', plugin_root=package.parent, plugin_registry=registry,
                                   rotation_status=lambda: {'eligible_sources': [key], 'current_source': 'clock',
                                                            'priority': 'normal', 'last_displayed_at': {key: 123}})
            http = object.__new__(handler)
            http.authenticated = lambda: True
            http.send_json = Mock()
            http.path = '/api/plugins/settings?id=swimming-fish'
            http.do_GET()
            code, data = http.send_json.call_args.args
            self.assertEqual(code, 200)
            self.assertTrue(data['enabled'])
            self.assertEqual(data['fields']['display_seconds']['group'], 'Display & rotation')
            self.assertEqual(data['values']['appearance_every_pages'], 3)
            self.assertEqual(data['values']['display_seconds'], 27)
            self.assertEqual(data['rotation'], {'eligible': True, 'current': False, 'priority': 'normal',
                                                'last_displayed_at': 123, 'error': None})

    def test_official_catalog_includes_toml_plugins(self):
        catalog = {item['id']:item for item in read_official_catalog()}
        self.assertEqual(catalog['swimming-fish']['version'], '0.2.0')
        self.assertEqual(catalog['disney-wait-times']['version'], '0.3.1')
        self.assertEqual(catalog['daily-calendar']['version'], '0.2.2')
        self.assertNotIn('hello-world', catalog)


if __name__ == '__main__':
    unittest.main()
