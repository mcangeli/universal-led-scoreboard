"""Exercise the production board with deterministic time and cached fixtures."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from io import BytesIO
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest
from unittest.mock import Mock, patch

from universal_led.config_store import save_config
from universal_led.configurator import make_handler
from universal_led.english_rotation import EnglishFootballRenderer
from universal_led.game_interruptions import InterruptionPolicy
from universal_led.nba_data import BasketballGame
from universal_led.nba_engine import ConfiguredNBARenderer
from universal_led.nfl_data import FootballGame
from universal_led.nfl_engine import ConfiguredNFLRenderer
from universal_led.soccer import SoccerMatch
from universal_led.soccer_engine import ConfiguredSoccerRenderer
from universal_led.wnba_engine import ConfiguredWNBARenderer
from universal_led.display import Framebuffer
from universal_led.mlb_classic import BaseballGame
from universal_led.multisport_runtime import MultiSportRenderer
from universal_led.news_background import _cache_headlines
from universal_led.news_screen import NewsHeadlineScreen, headline_pass_seconds
from universal_led.nhl_data import HockeyGame
from universal_led.nhl_engine import ConfiguredNHLRenderer
from universal_led.runtime_settings import ConfiguredMLBRenderer
from universal_led.scoring_alert_eligibility import scoring_event_eligible
from universal_led.scoring_alerts import ScoreEvent, ScoringAlerts
from universal_led.season_countdown_settings import DEFAULT
from universal_led.sport_settings import DEFAULT_SETTINGS, load_settings, save_settings
from universal_led.standings import Standing, order_standings
from universal_led.standings_rotation import StandingsRotation
from universal_led.ticker import TickerItem
from universal_led.time_weather_settings import DEFAULT_TIME_WEATHER, save_time_weather
from universal_led.weather_feed import WeatherSnapshot


class Cache:
    def __init__(self, entries=()):
        self.entries = list(entries)

    def games(self):
        return tuple(self.entries)

    items = rows = games


def baseball(identity, status='pregame', away='ATL'):
    return BaseballGame(away=away, home='NYM', status=status, game_pk=identity)


def hockey(identity, status='pregame'):
    return HockeyGame(identity, None, 'BOS', 'NYR', 'Bruins', 'Rangers', 1, 2, status)


def plugin(name, *, seconds=4, frame=None):
    return SimpleNamespace(plugin_id=name, display_seconds=seconds,
                           appearance_every_pages=1,
                           frame=Mock(return_value=Framebuffer() if frame is None else frame))


class UnifiedMultisportTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.time = 0
        self.wall = 1_800_000_000
        self.mlb_games = Cache()
        self.nhl_games = Cache()
        self.news = Cache()
        self.options = deepcopy(DEFAULT_SETTINGS)
        self.options['mlb'].update(mode='all', rotation_seconds=6)
        self.options['nhl'].update(mode='all', rotation_seconds=5)
        self.options['sports']['nhl']['enabled'] = True
        self.options['news'].update(headline_seconds=3, scroll_chars_per_second=7)
        self.weather = Mock(snapshot=Mock(return_value=None))
        self.mlb = ConfiguredMLBRenderer(self.directory, self.mlb_games, weather=self.weather)
        self.mlb.apply(self.options)
        self.nhl = ConfiguredNHLRenderer(self.nhl_games, mode='all', rotation_seconds=5)
        self.standings = StandingsRotation({
            'EPL': Cache(Standing('EPL', 'EPL', f'T{i}', 1, 1, 0, rank=i)
                         for i in range(1, 7)),
            'MLS': Cache([Standing('MLS', 'East', 'CHI', 1, 1, 0, rank=1)]),
        }, enabled=False, page_seconds=8, clock=self.clock)
        self.alerts = ScoringAlerts(enabled=True, scope='favorites', seconds=4)
        self.alerts.set_eligibility(lambda event: scoring_event_eligible(event, self.options))
        self.board = MultiSportRenderer(
            self.mlb, self.nhl, news=self.news, settings_getter=lambda: self.options,
            standings_rotation=self.standings, scoring_alerts=self.alerts,
            clock=self.clock, wall_clock=lambda: self.wall, maximum_wait=20)
        self.board.configure_rotation(('mlb', 'nhl'), interval=6)

    def clock(self):
        return self.time

    def render(self, when):
        self.time = when
        frame = self.board.frame()
        self.assertIsInstance(frame, Framebuffer)
        self.assertEqual((frame.width, frame.height), (64, 32))
        return self.board.rotation_diagnostics()['current_source']

    def test_horizontal_headline_extends_capacity_and_resumes_at_the_same_pixel(self):
        title = 'A LONG HEADLINE WITH ENOUGH WORDS FOR THE TICKER TO SCROLL'
        self.news.entries = [TickerItem('AP', title, source_id='rss:ap')]
        self.options['news'].update(headline_mode='horizontal', scroll_chars_per_second=3)
        self.assertEqual(self.render(0), 'rss:ap')
        status = self.board.rotation_diagnostics()
        seconds = 1 + NewsHeadlineScreen.ticker_seconds(title, 3)
        self.assertEqual(status['slot_seconds'], {'rss:ap': seconds})
        self.assertEqual(status['minimum_cycle_seconds'], seconds)
        self.assertEqual(self.render(2), 'rss:ap')
        at_two_seconds = self.board.published_frame().ppm()
        self.mlb_games.entries = [baseball(1, 'live')]
        self.render(2)
        self.mlb_games.entries.clear()
        self.assertEqual(self.render(20), 'rss:ap')
        self.assertEqual(self.board.published_frame().ppm(), at_two_seconds)
        self.assertNotEqual(self.board.published_frame().ppm(),
                            NewsHeadlineScreen(title, 'AP', horizontal=True).render().ppm())

    def test_horizontal_headlines_advance_within_slot_then_continue_next_turn(self):
        first = TickerItem('AP', 'THE BRAVES WIN ANOTHER GAME', source_id='rss:ap')
        second = replace(first, text='NEXT HEADLINE WITH MORE WORDS')
        third = replace(first, text='A THIRD HEADLINE TO SHOW ON THE BOARD')
        self.news.entries = [first, second, third]
        self.options['news'].update(headline_mode='horizontal', headline_seconds=12,
                                    scroll_chars_per_second=3)
        self.assertEqual(self.render(0), 'rss:ap')
        self.assertEqual(self.board.published_frame().ppm(),
                         NewsHeadlineScreen(first.text, 'AP', horizontal=True, repeat=False).render().ppm())
        self.assertEqual(self.render(3), 'rss:ap')
        self.assertEqual(self.board._headline.text, first.text)
        self.assertEqual(self.render(5), 'rss:ap')
        self.assertEqual(self.board._headline.text, second.text)
        self.assertEqual(self.board.published_frame().ppm(),
                         NewsHeadlineScreen(second.text, 'AP', horizontal=True, repeat=False).render().ppm())
        self.assertEqual(self.render(11), 'rss:ap')
        self.assertEqual(self.board._headline.text, third.text)
        self.assertEqual(self.board.rotation_diagnostics()['slot_seconds']['rss:ap'], 12)
        self.assertEqual(self.render(12), 'rss:ap')
        self.assertEqual(self.board._headline.text, first.text)

    def test_sports_and_custom_news_have_independent_positions_and_fixed_slots(self):
        self.options['news'].update(headline_mode='horizontal', headline_seconds=7,
                                    scroll_chars_per_second=3)
        sports = [TickerItem('Same', text, source_id='sports-news:mlb')
                  for text in ('SPORT ONE', 'SPORT TWO', 'SPORT THREE', 'SPORT FOUR')]
        custom = [TickerItem('Same', text, source_id='rss:custom')
                  for text in ('NEWS ONE', 'NEWS TWO', 'NEWS THREE', 'NEWS FOUR')]
        self.news.entries = sports + custom
        for now, key, item in [(0, 'sports-news:mlb', sports[0]),
                               (3, 'sports-news:mlb', sports[1]),
                               (6, 'sports-news:mlb', sports[2]),
                               (7, 'rss:custom', custom[0]),
                               (10, 'rss:custom', custom[1]),
                               (13, 'rss:custom', custom[2]),
                               (14, 'sports-news:mlb', sports[3]),
                               (17, 'sports-news:mlb', sports[0]),
                               (21, 'rss:custom', custom[3])]:
            self.assertEqual(self.render(now), key)
            self.assertEqual(self.board._headline, item)
        self.assertEqual(self.board.rotation_diagnostics()['minimum_cycle_seconds'], 14)

    def test_news_snapshot_survives_refresh_and_live_interruption_after_advancing(self):
        first = TickerItem('MLB', 'SHORT HEADLINE', source_id='sports-news:mlb')
        second = replace(first, text='A MUCH LONGER HEADLINE THAT SCROLLS ACROSS THE MATRIX')
        third = replace(first, text='THIRD HEADLINE')
        self.news.entries = [first, second, third]
        self.options['news'].update(headline_mode='horizontal', headline_seconds=10,
                                    scroll_chars_per_second=3)
        self.render(0)
        self.render(4)
        self.assertEqual(self.board._headline, second)
        before = self.board.published_frame().ppm()
        self.news.entries = [third, first]
        self.mlb_games.entries = [baseball(1, 'live')]
        self.assertEqual(self.render(4), 'game:mlb:mlb:1')
        self.mlb_games.entries.clear()
        self.assertEqual(self.render(30), 'sports-news:mlb')
        self.assertEqual(self.board.published_frame().ppm(), before)
        self.assertEqual(self.board._headline, second)
        self.assertEqual(self.board.rotation_diagnostics()['slot_seconds']['sports-news:mlb'], 10)
        self.render(36)
        self.assertEqual(self.board._headline, third)

    def test_failed_new_headline_publication_does_not_advance_feed_cursor(self):
        first = TickerItem('AP', 'FIRST HEADLINE', source_id='rss:ap')
        second = replace(first, text='SECOND HEADLINE')
        self.news.entries = [first, second]
        self.options['news'].update(headline_mode='horizontal', headline_seconds=4)
        self.render(0)
        self.time = 3
        with self.assertRaises(OSError):
            self.board.frame(publish=Mock(side_effect=OSError('disk full')))
        self.assertEqual(self.board._news_cursors['rss:ap'], first.text)
        self.render(4)
        self.assertEqual(self.board._headline, second)

    def test_paged_headline_advances_after_all_pages_and_wraps(self):
        first = TickerItem('AP', 'THE ATLANTA BRAVES WIN ANOTHER IMPORTANT BASEBALL GAME', source_id='rss:ap')
        second = replace(first, text='SHORT HEADLINE')
        self.news.entries = [first, second]
        self.options['news'].update(headline_mode='paged', headline_seconds=30,
                                    scroll_chars_per_second=8)
        boundary = headline_pass_seconds(first.text, 8, False)
        self.render(0)
        self.render(boundary - 0.1)
        self.assertEqual(self.board._headline, first)
        self.render(boundary)
        self.assertEqual(self.board._headline, second)
        self.render(boundary + 3)
        self.assertEqual(self.board._headline, first)

    def test_every_source_uses_the_production_path_even_over_capacity(self):
        self.mlb_games.entries = [baseball(1), baseball(2, 'final')]
        self.nhl_games.entries = [hockey(3)]
        self.news.entries = [TickerItem('Same name', f'Headline {i}', source_id='sports-news:same')
                             for i in range(30)] + [
            TickerItem('Same name', 'Custom one', source_id='rss:one'),
            TickerItem('Another feed', 'Custom two', source_id='rss:two'),
        ]
        self.weather.snapshot.return_value = WeatherSnapshot(
            'Atlanta', 70, 74, 62, 0, '2027-01-01')
        save_time_weather(self.directory, DEFAULT_TIME_WEATHER | {'weather_enabled': True})
        save_config(self.directory, 'season_countdown', DEFAULT | {
            'enabled': True, 'season': '2099', 'opening_at': '2099-03-01T13:00:00-05:00',
        })
        self.standings.configure(enabled=True, page_seconds=8)
        fish, calendar = plugin('fish'), plugin('calendar', seconds=7)
        self.board.set_bullpen_slots((fish, calendar))

        durations = {
            'game:mlb:mlb:1': 6, 'game:mlb:mlb:2': 6, 'game:nhl:nhl:3': 5,
            'standings:EPL:EPL': 8, 'standings:MLS:East': 8,
            'clock': 6, 'weather': 6, 'countdown': 6,
            'sports-news:same': 3, 'rss:one': 3, 'rss:two': 3,
            'plugin:fish': 4, 'plugin:calendar': 7,
        }
        seen = {}
        for now in range(sum(durations.values())):
            key = self.render(now)
            seen[key] = seen.get(key, 0) + 1
        self.assertEqual(seen, durations)
        status = self.board.rotation_diagnostics()
        self.assertTrue(status['capacity_exceeded'])
        self.assertCountEqual(status['eligible_sources'], durations)
        self.assertEqual(status['minimum_cycle_seconds'], sum(durations.values()))
        self.assertEqual(status['never_displayed'], [])
        self.assertGreaterEqual(fish.frame.call_count, 1)
        self.assertGreaterEqual(calendar.frame.call_count, 1)

    def test_news_uses_its_own_duration_scroll_and_stable_headline(self):
        first = TickerItem('Feed', 'First headline', source_id='rss:feed')
        second = replace(first, text='Second headline')
        self.news.entries = [first, second]
        with patch('universal_led.multisport_runtime.NewsHeadlineScreen') as screen:
            screen.return_value.render.return_value = Framebuffer()
            self.assertEqual(self.render(0), 'rss:feed')
            self.news.entries.reverse()
            self.assertEqual(self.render(2), 'rss:feed')
            self.assertEqual(screen.call_args.args[0], first.text)
            self.assertEqual(screen.call_args.kwargs, {'offset': 14})
            self.assertEqual(self.render(3), 'rss:feed')
            self.assertEqual(screen.call_args.args[0], second.text)
            self.assertEqual(screen.call_args.kwargs, {'offset': 0})

    def test_standings_paginate_from_slot_start_with_other_content(self):
        self.mlb_games.entries = [baseball(1)]
        self.standings.configure(enabled=True, page_seconds=8, selected_leagues=['EPL'])
        self.board.configure_rotation(('mlb', 'nhl'), maximum_wait=14)
        with patch('universal_led.standings_rotation.render_standings',
                   return_value=Framebuffer()) as draw:
            self.assertEqual(self.render(0), 'game:mlb:mlb:1')
            self.assertEqual(self.render(6), 'standings:EPL:EPL')
            self.assertEqual(draw.call_args.kwargs['offset'], 0)
            self.assertEqual(self.render(9), 'standings:EPL:EPL')
            self.assertEqual(draw.call_args.kwargs['offset'], 0)
            self.assertEqual(self.render(10), 'standings:EPL:EPL')
            self.assertEqual(draw.call_args.kwargs['offset'], 3)
            self.assertEqual(self.render(14), 'game:mlb:mlb:1')

    def test_favorite_sport_wins_within_budget_without_starving_new_sources(self):
        self.mlb_games.entries = [baseball(1)]
        self.nhl_games.entries = [hockey(2)]
        self.board.configure_rotation(('mlb', 'nhl'), preferred='nhl', maximum_wait=20)
        self.assertEqual(self.render(0), 'game:nhl:nhl:2')
        self.assertEqual(self.render(5), 'game:mlb:mlb:1')
        self.news.entries = [TickerItem('Late feed', 'Headline')]
        seen = [self.render(now) for now in range(6, 30)]
        self.assertIn('game:mlb:mlb:1', seen[:14])
        self.assertIn('news:late feed', seen)
        self.news.entries = []
        self.render(30)
        self.assertNotIn('news:late feed', self.board.rotation_diagnostics()['eligible_sources'])

    def test_refresh_and_reconfiguration_preserve_a_single_active_game(self):
        self.board.configure_rotation(('mlb', 'nhl'), maximum_wait=11)
        self.mlb_games.entries = [baseball(1), baseball(1)]
        self.nhl_games.entries = [hockey(2)]
        self.assertEqual(self.render(0), 'game:mlb:mlb:1')
        for now in range(1, 6):
            self.mlb_games.entries = [replace(baseball(1), away_runs=now)]
            self.board.configure_rotation(('mlb', 'nhl'), maximum_wait=11)
            self.assertEqual(self.render(now), 'game:mlb:mlb:1')
            self.assertEqual(self.board.game().away_runs, now)
        self.assertEqual(self.render(6), 'game:nhl:nhl:2')
        self.assertEqual(self.board.rotation_diagnostics()['minimum_cycle_seconds'], 11)

    def test_live_games_rotate_across_and_within_sports_then_resume_idle(self):
        self.news.entries = [TickerItem('Feed', 'Idle headline')]
        self.assertEqual(self.render(0), 'news:feed')
        self.mlb_games.entries = [baseball(1, 'live'), baseball(2, 'live')]
        self.nhl_games.entries = [hockey(3, 'live')]
        self.assertEqual(self.render(1), 'game:mlb:mlb:1')
        self.assertEqual(self.render(7), 'game:mlb:mlb:2')
        self.assertEqual(self.render(13), 'game:nhl:nhl:3')
        self.assertEqual(self.render(18), 'game:mlb:mlb:1')
        self.assertEqual(self.render(21), 'game:mlb:mlb:1')
        status = self.board.rotation_diagnostics()
        self.assertEqual(status['interruption'], 'live')
        self.assertEqual(status['live_sports'], ['mlb', 'nhl'])
        self.assertEqual(status['overdue'], ['news:feed'])
        self.assertFalse(status['capacity_exceeded'])
        self.mlb_games.entries = []
        self.nhl_games.entries = []
        self.assertEqual(self.render(22), 'news:feed')
        self.assertIsNone(self.board.rotation_diagnostics()['interruption'])

    def test_finals_wait_for_live_to_end_and_survive_cache_expiry(self):
        self.mlb_games.entries = [baseball(1, 'live'), baseball(2, 'live')]
        self.nhl_games.entries = [hockey(3, 'live')]
        self.render(0)
        self.mlb_games.entries = [baseball(1, 'final'), baseball(2, 'final')]
        self.assertEqual(self.render(1), 'game:nhl:nhl:3')
        self.assertCountEqual(self.board.rotation_diagnostics()['pending_finals'],
                              ('game:mlb:mlb:1', 'game:mlb:mlb:2'))
        self.mlb_games.entries = []
        self.nhl_games.entries = []
        self.assertEqual(self.render(2), 'game:mlb:mlb:1')
        self.assertEqual(self.render(7), 'game:mlb:mlb:1')
        self.assertEqual(self.render(8), 'game:mlb:mlb:2')
        self.assertEqual(self.render(14), 'splash')
        self.assertEqual(self.board.rotation_diagnostics()['pending_finals'], [])

    def test_alert_preempts_idle_and_resumes_scroll_with_remaining_time(self):
        self.news.entries = [TickerItem('Feed', 'Idle headline')]
        self.render(0)
        other = ScoreEvent('mlb', 'MLB', '1', 'away', 'NYM', 'RUN')
        favorite = replace(other, event_id='home', team_id='ATL')
        self.alerts.observe('mlb', 'MLB', '1', ())
        self.assertEqual(self.alerts.observe('mlb', 'MLB', '1', (other, favorite),
                                            favorite_teams=('ATL',)), (favorite,))
        self.assertEqual(self.render(1), 'alert:mlb')
        self.assertEqual(self.board.rotation_diagnostics()['interruption'], 'scoring_alert')
        self.assertEqual(self.render(4), 'alert:mlb')
        with patch('universal_led.multisport_runtime.NewsHeadlineScreen') as screen:
            screen.return_value.render.return_value = Framebuffer()
            self.assertEqual(self.render(5), 'news:feed')
            self.assertEqual(screen.call_args.kwargs['offset'], 7)
        self.assertEqual(self.board.rotation_diagnostics()['last_displayed_at']['news:feed'], self.wall)

    def test_favorite_scope_rechecks_queued_events_against_saved_settings(self):
        self.options['scoring_alerts']['scope'] = 'favorites'
        favorite = ScoreEvent('mlb', 'MLB', '1', 'run', 'ATL', 'RUN')
        self.alerts.observe('mlb', 'MLB', '1', ())
        self.alerts.observe('mlb', 'MLB', '1', (favorite,), favorite_teams=('ATL',))
        self.options['mlb']['favorite_teams'] = ['BOS']
        self.assertEqual(self.render(0), 'splash')

    def test_expired_nhl_live_snapshot_releases_idle_rotation_and_recovers(self):
        from datetime import date
        from universal_led.nhl_feed import NHLFeed
        from universal_led.nhl_runtime import BackgroundNHLFeed
        day = date(2026, 12, 14)
        fetch = Mock(return_value={})
        feed = NHLFeed(fetcher=fetch, clock=self.clock, refresh_seconds=60)
        self.nhl.feed = BackgroundNHLFeed(feed)
        working = plugin('working')
        self.board.set_bullpen_slots((working,))
        with patch('universal_led.nhl_feed.parse_scoreboard', return_value=[hockey(1, 'live')]):
            feed.refresh(day)
            self.assertTrue(self.render(0).startswith('game:nhl:'))
            self.time = 61
            fetch.side_effect = TimeoutError('offline')
            feed.refresh(day)
            self.assertTrue(self.render(180).startswith('game:nhl:'))
            self.assertEqual(self.render(181), 'plugin:working')
            self.assertEqual(self.board.rotation_diagnostics()['live_sports'], [])
            self.assertEqual(len(feed.games()), 1)
            self.assertEqual(fetch.call_count, 2)
            fetch.side_effect = None
            feed.refresh(day)
            self.assertTrue(self.render(182).startswith('game:nhl:'))
            self.assertEqual(self.board.rotation_diagnostics()['live_sports'], ['nhl'])

    def test_invalid_plugin_duration_does_not_interrupt_live_game(self):
        broken = plugin('broken')
        broken.display_seconds = 'bad'
        self.board.set_bullpen_slots((broken,))
        self.mlb_games.entries = [baseball(1, 'live')]
        self.assertTrue(self.render(0).startswith('game:mlb:'))
        self.assertEqual(self.board.rotation_diagnostics()['provider_errors'], {'plugin:broken': 'ValueError'})
        self.assertEqual(self.board.rotation_diagnostics()['priority'], 'live')

    def test_broken_plugin_schedule_is_quarantined_without_blocking_other_content(self):
        broken, working = plugin('broken'), plugin('working')
        broken.scheduling = Mock(side_effect=RuntimeError('private provider error'))
        self.board.set_bullpen_slots((broken, working))
        self.assertEqual(self.render(0), 'plugin:working')
        self.assertEqual(self.board.rotation_diagnostics()['provider_errors'], {'plugin:broken': 'RuntimeError'})
        self.render(1)
        self.assertEqual(broken.scheduling.call_count, 1)
        self.render(5)
        self.render(10)
        self.assertEqual(broken.scheduling.call_count, 3)
        self.assertEqual(self.board.bullpen_health()[0]['status'], 'quarantined')
        broken.scheduling.side_effect = None
        broken.scheduling.return_value = (True, False)
        self.render(309)
        self.assertEqual(broken.scheduling.call_count, 3)
        for when in (310, 314, 318, 322, 326):
            self.render(when)
        self.assertEqual(self.board.bullpen_health()[0]['status'], 'healthy')

    def test_failed_provider_does_not_claim_display_or_block_other_plugins(self):
        broken, working = plugin('broken'), plugin('working')
        broken.frame.side_effect = RuntimeError('private plugin details')
        self.board.set_bullpen_slots((broken, working))
        self.assertEqual(self.render(0), 'plugin:working')
        status = self.board.rotation_diagnostics()
        self.assertEqual(status['never_displayed'], ['plugin:broken'])
        self.assertEqual(status['provider_errors'], {'plugin:broken': 'RuntimeError'})
        self.assertNotIn('plugin:broken', status['last_displayed_at'])
        self.render(5)
        self.render(10)
        self.assertEqual(self.board.bullpen_health()[0]['status'], 'quarantined')
        self.board.set_bullpen_slots((working, broken))
        self.assertEqual(self.board.bullpen_health()[1]['status'], 'quarantined')
        broken.frame.side_effect = None
        self.assertEqual(self.render(311), 'plugin:broken')
        self.assertEqual(self.board.bullpen_health()[1]['status'], 'healthy')

    def test_missing_weather_and_broken_news_do_not_block_clock(self):
        save_time_weather(self.directory, DEFAULT_TIME_WEATHER | {'weather_enabled': True})
        self.news.items = Mock(side_effect=OSError('provider failed'))
        self.weather.snapshot.side_effect = OSError('no weather snapshot')
        self.assertEqual(self.render(0), 'clock')
        status = self.board.rotation_diagnostics()
        self.assertEqual(status['eligible_sources'], ['clock'])
        self.assertEqual(status['provider_errors'], {'news': 'OSError', 'weather': 'OSError'})

    def test_publish_failure_and_browser_reads_do_not_confirm_or_repeat_slot(self):
        self.news.entries = [TickerItem('Feed', 'Headline')]
        published = self.board.published_frame()
        with self.assertRaises(OSError):
            self.board.frame(publish=Mock(side_effect=OSError('disk full')))
        self.assertIs(self.board.published_frame(), published)
        self.assertEqual(self.board.rotation_diagnostics()['last_displayed_at'], {})
        self.assertEqual(self.board.rotation_diagnostics()['never_displayed'], ['news:feed'])
        self.time = 2
        self.wall += 2
        publish = Mock()
        frame = self.board.frame(publish=publish)
        self.assertIs(self.board.published_frame(), frame)
        self.assertIs(self.board.published_frame(), frame)
        publish.assert_called_once_with(frame)
        self.assertEqual(self.board.rotation_diagnostics()['last_displayed_at'],
                         {'news:feed': self.wall})
        self.render(4)
        self.assertEqual(self.board.rotation_diagnostics()['last_displayed_at'],
                         {'news:feed': self.wall})

    def test_maximum_wait_defaults_validates_and_persists(self):
        old = deepcopy(DEFAULT_SETTINGS)
        del old['maximum_content_wait_seconds']
        (self.directory / 'settings.json').write_text(json.dumps(old), encoding='utf-8')
        self.assertEqual(load_settings(self.directory)['maximum_content_wait_seconds'], 300)
        self.assertEqual(save_settings(self.directory, old | {'maximum_content_wait_seconds': 75})
                         ['maximum_content_wait_seconds'], 75)
        self.assertEqual(load_settings(self.directory)['maximum_content_wait_seconds'], 75)
        for bad in (0, -1, 86401, True, 20.5, '300', None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                save_settings(self.directory, old | {'maximum_content_wait_seconds': bad})
        self.assertEqual(load_settings(self.directory)['maximum_content_wait_seconds'], 75)

    def test_configurator_applies_persisted_wait_and_serves_diagnostics(self):
        def apply(saved):
            self.board.configure_rotation(('mlb', 'nhl'),
                                          maximum_wait=saved['maximum_content_wait_seconds'])

        handler = make_handler(self.directory, 'csrf', settings_callback=apply,
                               rotation_status=self.board.rotation_diagnostics)
        http = object.__new__(handler)
        http.authenticated = lambda: True
        http.send_json = Mock()
        http.path = '/api/settings'
        for value, expected in ((45, 200), (0, 400)):
            payload = json.dumps(self.options | {'maximum_content_wait_seconds': value}).encode()
            http.headers = {'Content-Length': str(len(payload)), 'Content-Type': 'application/json',
                            'X-Configurator-Token': 'csrf'}
            http.rfile = BytesIO(payload)
            http.do_POST()
            self.assertEqual(http.send_json.call_args.args[0], expected)
        self.assertEqual(load_settings(self.directory)['maximum_content_wait_seconds'], 45)
        http.path = '/api/rotation-status'
        http.do_GET()
        code, status = http.send_json.call_args.args
        self.assertEqual(code, 200)
        self.assertEqual(status['maximum_wait_seconds'], 45)

    def test_all_other_sport_adapters_render_exact_games(self):
        def soccer(league):
            return SoccerMatch('shared', league, 'ARS', 'NYR', 0, 0, 'pre')

        game = BasketballGame('1', None, 'ATL', 'NYK', 'Atlanta', 'New York', 0, 0, 'pregame')
        nba = ConfiguredNBARenderer(Cache([game]), mode='all')
        wnba = ConfiguredWNBARenderer(Cache([game]), mode='all', league='WNBA')
        football = FootballGame('1', None, 'ATL', 'NYG', 'Atlanta', 'New York', 0, 0, 'pregame')
        nfl = ConfiguredNFLRenderer(Cache([football]), mode='all')
        mls = ConfiguredSoccerRenderer(Cache([soccer('MLS')]), league='MLS')
        nwsl = ConfiguredSoccerRenderer(Cache([soccer('NWSL')]), league='NWSL')
        leagues = ('EPL', 'CHAMPIONSHIP', 'LEAGUE_ONE', 'LEAGUE_TWO')
        english = EnglishFootballRenderer({league: Cache([soccer(league)]) for league in leagues})
        self.board = MultiSportRenderer(
            self.mlb, self.nhl, nba_renderer=nba, wnba_renderer=wnba, nfl_renderer=nfl,
            mls_renderer=mls, nwsl_renderer=nwsl, english_renderer=english, clock=self.clock,
            maximum_wait=20)
        self.board.configure_rotation(('nba', 'wnba', 'nfl', 'mls', 'nwsl', 'english'),
                                      interval=3, preferred='english')
        seen = {self.render(now) for now in range(0, 27, 3)}
        self.assertEqual(seen, {
            'game:nba:nba:1', 'game:wnba:wnba:1', 'game:nfl:nfl:1',
            'game:mls:MLS:shared', 'game:nwsl:NWSL:shared',
            *(f'game:english:{league}:shared' for league in leagues),
        })

    def test_favorite_game_and_interrupted_status_policies_are_applied(self):
        self.options['mlb']['mode'] = 'favorite'
        self.options['mlb']['favorite_teams'] = ['ATL']
        self.options['game_interruptions'].update(postponed='hide', delayed='always')
        self.mlb.apply(self.options)
        self.mlb_games.entries = [baseball(1), baseball(2, 'live', away='LAD'),
                                  baseball(3, 'postponed'), baseball(4, 'delayed')]
        self.nhl.interruption_policy = InterruptionPolicy(suspended='hide')
        self.nhl_games.entries = [hockey(5, 'suspended'), hockey(6, 'rescheduled')]
        self.assertEqual(self.render(0), 'game:mlb:mlb:1')
        self.assertCountEqual(self.board.rotation_diagnostics()['eligible_sources'],
                              ['game:mlb:mlb:1', 'game:mlb:mlb:4', 'game:nhl:nhl:6'])
        self.nhl_games.entries += [hockey(7, 'live')]
        self.assertEqual(self.render(1), 'game:nhl:nhl:7')

    def test_bad_standings_cache_does_not_hide_other_leagues(self):
        self.standings.caches['EPL'].rows = Mock(side_effect=ValueError('bad cache'))
        self.standings.configure(enabled=True, page_seconds=8)
        self.assertEqual(self.render(0), 'standings:MLS:East')
        self.assertEqual(self.board.rotation_diagnostics()['provider_errors'],
                         {'standings:EPL': 'ValueError'})

    def test_headline_cache_preserves_small_and_same_named_sources(self):
        custom = [TickerItem('MLB', 'Same headline')]
        automatic = [TickerItem('MLB', 'Same headline')] + [
            TickerItem('MLB', f'Headline {i}', priority=1) for i in range(210)]
        automatic.append(TickerItem('EFL', 'One headline'))
        headlines = _cache_headlines(custom, automatic)
        self.assertEqual(sum(item.source_id == 'rss:mlb' for item in headlines), 1)
        self.assertEqual(sum(item.source_id == 'sports-news:mlb' for item in headlines), 30)
        self.assertEqual(sum(item.source_id == 'sports-news:efl' for item in headlines), 1)

    def test_sport_feed_snapshot_is_read_once_per_frame(self):
        self.mlb_games.games = Mock(side_effect=[(baseball(1, 'live'),),
                                                 (baseball(1, 'final'),)])
        self.assertEqual(self.render(0), 'game:mlb:mlb:1')
        self.assertEqual(self.mlb_games.games.call_count, 1)
        self.assertEqual(self.board.rotation_diagnostics()['eligible_sources'], [])
        self.assertEqual(self.render(1), 'game:mlb:mlb:1')
        self.assertEqual(self.board.game().status, 'final')
        self.assertEqual(self.board.rotation_diagnostics()['live_sources'], [])

    def test_standings_reuse_pages_until_cached_rows_change(self):
        self.standings.configure(enabled=True, page_seconds=8, selected_leagues=['EPL'])
        cache = self.standings.caches['EPL']
        with patch('universal_led.standings_rotation.order_standings',
                   wraps=order_standings) as order:
            self.assertEqual(self.render(0), 'standings:EPL:EPL')
            self.render(1)
            self.render(2)
            self.assertEqual(order.call_count, 1)
            cache.entries[0] = replace(cache.entries[0], rank=7)
            self.render(3)
            self.assertEqual(order.call_count, 2)
            pages = self.standings.rotation_pages()[('EPL', 'EPL')]
            self.assertEqual(pages[0][1][-1].team_id, 'T1')
