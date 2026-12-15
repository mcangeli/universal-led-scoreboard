"""Connect college football settings and favorites to the real board scheduler."""
import unittest
from copy import deepcopy
from types import SimpleNamespace

from universal_led.college_football_engine import ConfiguredCollegeFootballRenderer
from universal_led.college_football_feed import CollegeFootballGame
from universal_led.configurator import HTML
from universal_led.multisport_runtime import MultiSportRenderer
from universal_led.sport_settings import DEFAULT_SETTINGS, validate_settings


def game(game_id, school_id, status):
    return CollegeFootballGame(game_id, None, 'UTSA', 'UNT', 'UTSA', 'North Texas',
                               14, 7, status, away_id=school_id, home_id='249')


class CollegeFootballIntegrationTests(unittest.TestCase):
    def test_existing_settings_default_to_disabled_and_picker_lists_school_ids(self):
        legacy = deepcopy(DEFAULT_SETTINGS)
        del legacy['sports']['cfb']
        del legacy['cfb']
        result = validate_settings(legacy)
        self.assertFalse(result['sports']['cfb']['enabled'])
        self.assertEqual(result['cfb']['favorite_teams'], [])
        self.assertIn('<summary>FBS Independents</summary>', HTML)
        self.assertIn('value="87"> Notre Dame Fighting Irish', HTML)

    def test_multiple_favorites_are_valid_as_the_only_enabled_sport(self):
        settings = deepcopy(DEFAULT_SETTINGS)
        settings['sports']['mlb']['enabled'] = False
        settings['sports']['cfb']['enabled'] = True
        settings['active_sport'] = 'cfb'
        settings['cfb']['favorite_teams'] = ['87', '61']
        self.assertEqual(validate_settings(settings)['cfb']['favorite_teams'], ['87', '61'])
        settings['cfb']['favorite_teams'].append('unknown')
        with self.assertRaisesRegex(ValueError, 'favorite schools'):
            validate_settings(settings)

    def test_scheduler_selects_favorite_live_and_final_games(self):
        fixtures = [game('1', '87', 'live'), game('2', '61', 'final'),
                    game('3', '68', 'live')]
        renderer = ConfiguredCollegeFootballRenderer(
            SimpleNamespace(games=lambda: fixtures), favorite_teams=['87', '61'],
            mode='favorite')
        settings = deepcopy(DEFAULT_SETTINGS)
        board = MultiSportRenderer(None, None, cfb_renderer=renderer,
                                   settings_getter=lambda: settings, maximum_wait=300)
        board.configure_rotation(['cfb'], preferred='cfb')
        idle, live = board._rotation_games(settings)
        self.assertEqual([entry.game.game_id for entry in idle.values()], ['2'])
        self.assertEqual([entry.game.game_id for entry in live.values()], ['1'])
        frame = renderer.frame_for_game(fixtures[0])
        self.assertEqual((frame.width, frame.height), (64, 32))
