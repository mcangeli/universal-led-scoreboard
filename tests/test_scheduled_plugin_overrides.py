from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock
import unittest
from universal_led.native_plugin_runtime import NativePluginSlot
from universal_led.display import Framebuffer
import test_unified_multisport_rotation as fixtures


def stamp(day, hour=12):
    return datetime(2026, 12, day, hour, tzinfo=timezone.utc).timestamp()


class SchedulePolicyTests(unittest.TestCase):
    def test_timezone_boundaries_and_preview(self):
        slot = NativePluginSlot('santa-tracker', '/nonexistent', timezone='America/New_York')
        slot.settings = dict(active_month=12, active_start_day=1, active_end_day=25,
                             seasonal_enabled=True, override_enabled=True, override_day=24)
        self.assertEqual(slot.scheduling(stamp(24, 4)), (True, False))
        self.assertEqual(slot.scheduling(stamp(24, 5)), (True, True))
        self.assertEqual(slot.scheduling(stamp(25, 5)), (True, False))
        self.assertEqual(slot.scheduling(stamp(26)), (False, False))
        slot.settings['provider'] = 'simulation'
        self.assertEqual(slot.scheduling(stamp(26)), (True, False))
        slot.settings['override_enabled'] = False
        self.assertEqual(slot.scheduling(stamp(24)), (True, False))

    def test_ordinary_plugin_never_overrides(self):
        slot = NativePluginSlot('fish', '/nonexistent')
        self.assertEqual(slot.scheduling(stamp(24)), (True, False))


class OverrideIntegrationTests(unittest.TestCase):
    def setUp(self):
        # Reuse the production board fixture without inheriting its tests.
        fixture = fixtures.UnifiedMultisportTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.f = fixture
        self.f.mlb_games.entries = [fixtures.baseball(1, 'live')]
        self.f.wall = stamp(24)

    def slot(self, name='santa'):
        return SimpleNamespace(plugin_id=name, display_seconds=4, appearance_every_pages=1,
                               scheduling=lambda wall: (wall <= stamp(25), wall == stamp(24)),
                               frame=Mock(return_value=Framebuffer()))

    def test_takeover_and_automatic_return(self):
        santa = self.slot()
        self.f.board.set_bullpen_slots([santa])
        self.assertEqual(self.f.render(0), 'plugin:santa')
        self.assertEqual(self.f.board.rotation_diagnostics()['priority'], 'plugin_override')
        self.f.wall = stamp(25)
        self.assertTrue(self.f.render(1).startswith('game:'))
        self.assertEqual(self.f.board.rotation_diagnostics()['priority'], 'live')

    def test_override_preempts_scoring_alert(self):
        self.f.alerts.observe('mlb', 'MLB', '1', ())
        event = fixtures.ScoreEvent('mlb', 'MLB', '1', 'run', 'ATL', 'RUN')
        self.f.alerts.observe('mlb', 'MLB', '1', (event,), favorite_teams=('ATL',))
        self.assertEqual(self.f.render(0), 'alert:mlb')
        self.f.board.set_bullpen_slots([self.slot()])
        self.assertEqual(self.f.render(1), 'plugin:santa')
        self.assertEqual(self.f.board.rotation_diagnostics()['priority'], 'plugin_override')

    def test_failure_and_disable_restore_live(self):
        santa = self.slot()
        santa.frame.side_effect = RuntimeError('bad plugin')
        self.f.board.set_bullpen_slots([santa])
        self.assertEqual(self.f.board.rotation_diagnostics()['priority'], 'normal')
        self.f.render(0)
        self.assertEqual(self.f.board.rotation_diagnostics()['priority'], 'live')
        santa.frame.side_effect = None
        self.f.board.set_bullpen_slots([])
        self.f.render(1)
        self.assertEqual(self.f.board.rotation_diagnostics()['priority'], 'live')

    def test_multiple_overrides_rotate(self):
        self.f.board.set_bullpen_slots([self.slot('one'), self.slot('two')])
        self.assertEqual(self.f.render(0), 'plugin:one')
        self.assertEqual(self.f.render(4), 'plugin:two')

    def test_pre_christmas_plugin_with_three_page_spacing_remains_eligible(self):
        self.f.mlb_games.entries = [fixtures.baseball(1), fixtures.baseball(2), fixtures.baseball(3)]
        self.f.wall = stamp(7)
        santa = self.slot()
        santa.appearance_every_pages = 3
        self.f.board.set_bullpen_slots([santa])
        sources = [self.f.render(t) for t in range(60)]
        self.assertIn('plugin:santa', sources)
        self.assertIn('plugin:santa', self.f.board.rotation_diagnostics()['eligible_sources'])
        self.assertGreaterEqual(sources.count('plugin:santa'), santa.display_seconds)

    def test_default_wait_with_favorite_sport_serves_all_plugins_promptly(self):
        self.f.mlb_games.entries = [fixtures.baseball(1), fixtures.baseball(2), fixtures.baseball(3)]
        self.f.nhl_games.entries = [fixtures.hockey(4)]
        self.f.news.entries = [fixtures.TickerItem('AP', 'Headline', source_id='rss:ap')]
        self.f.wall = stamp(7)
        self.f.board.configure_rotation(('mlb', 'nhl'), preferred='mlb', maximum_wait=300)
        slots = [self.slot(name) for name in ('santa', 'fish', 'calendar')]
        for slot in slots:
            slot.appearance_every_pages = 3
        self.f.board.set_bullpen_slots(slots)
        seen = [self.f.render(t) for t in range(60)]
        self.assertTrue({'plugin:santa', 'plugin:fish', 'plugin:calendar'} <= set(seen))
        self.assertIn('game:nhl:nhl:4', seen)
        self.assertIn('rss:ap', seen)
        self.assertEqual(self.f.board.rotation_diagnostics()['never_displayed'], [])

    def test_pre_christmas_spacing_does_not_starve_plugin_with_only_news(self):
        self.f.mlb_games.entries = []
        self.f.wall = stamp(7)
        self.f.news.entries = [fixtures.TickerItem('AP', 'Headline', source_id='rss:ap')]
        santa = self.slot()
        santa.appearance_every_pages = 3
        self.f.board.set_bullpen_slots([santa])
        sources = [self.f.render(t) for t in range(60)]
        self.assertIn('plugin:santa', sources)
        self.assertIn('rss:ap', sources)

    def test_dormant_not_in_idle_rotation(self):
        self.f.mlb_games.entries = []
        self.f.wall = stamp(26)
        self.f.board.set_bullpen_slots([self.slot()])
        self.f.render(0)
        self.assertNotIn('plugin:santa', self.f.board.rotation_diagnostics()['eligible_sources'])
