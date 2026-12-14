"""Offline tests modeled on observed ESPN scoreboard response structure."""
from copy import deepcopy
from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import Mock

from universal_led.configurator import HTML
from universal_led.f1_data import Session, RacePage, DriverRow
from universal_led.f1_espn import ESPNF1, espn_page
from universal_led.f1_runtime import F1Runtime
from universal_led.sport_settings import DEFAULT_SETTINGS, validate_settings

START = datetime(2027, 3, 14, 14, tzinfo=timezone.utc).timestamp()
SESSION = Session('race', 'Test GP', 'Test Circuit', 'RACE', 'race', START, 2027, 1)


def competition(label='Race', start=START, state='in'):
    return {
        'type': {'abbreviation': label},
        'startDate': datetime.fromtimestamp(start, timezone.utc).isoformat(),
        'status': {'type': {'state': state, 'completed': state == 'post',
                            'name': 'STATUS_FINAL' if state == 'post' else 'STATUS_IN_PROGRESS'}},
        'competitors': [
            {'order': 2, 'athlete': {'shortName': 'R. Two'}, 'statistics': []},
            {'order': 1, 'athlete': {'shortName': 'M. One'}, 'statistics': []},
        ],
    }


def data(*competitions):
    return {'events': [{'competitions': list(competitions)}]}


class ESPNTests(TestCase):
    def test_match_individual_session_and_never_invent_unavailable_data(self):
        page = espn_page(data(competition('Qual', START, 'post'), competition()), SESSION)
        self.assertEqual((page.status, page.source, page.subtitle), ('live', 'ESPN', 'ESPN F1 LIVE'))
        self.assertEqual([(r.position, r.code, r.detail) for r in page.rows],
                         [(1, 'ONE', ''), (2, 'TWO', '')])
        self.assertFalse(page.tyre)
        self.assertIsNone(page.map_data)

    def test_only_confirmed_matching_session_state(self):
        self.assertIsNone(espn_page(data(competition(state='pre')), SESSION))
        self.assertIsNone(espn_page(data(competition('Qual')), SESSION))
        self.assertIsNone(espn_page(data(competition(start=START-3600)), SESSION))
        self.assertIsNone(espn_page(data(competition(), competition()), SESSION))
        final = espn_page(data(competition(state='post')), SESSION)
        self.assertEqual(final.status, 'final')
        incomplete = competition()
        incomplete['status']['type']['completed'] = True
        self.assertIsNone(espn_page(data(incomplete), SESSION))

    def test_missing_or_invalid_order_is_not_live(self):
        for values in ((0, 1), (1, 1), (1, 3)):
            payload = competition()
            for row, order in zip(payload['competitors'], values):
                row['order'] = order
            self.assertIsNone(espn_page(data(payload), SESSION))

    def test_sprint_abbreviations_observed_in_miami(self):
        for label, kind, abbr in [('SPRINT QUAL', 'qualifying', 'SS'), ('SPRINT', 'sprint', 'SR')]:
            s = Session('s', 'GP', 'Circuit', label, kind, START, 2027, 1)
            self.assertIsNotNone(espn_page(data(competition(abbr)), s))
            self.assertIsNone(espn_page(data(competition('Race')), s))

    def test_provider_date_and_no_alerts(self):
        fetch = Mock(return_value=data(competition()))
        page, signal = ESPNF1(fetch).refresh(SESSION, include_map=True)
        self.assertIsNone(signal)
        self.assertIsNone(page.map_data)
        self.assertTrue(fetch.call_args.args[0].endswith('?dates=20270314'))

    def test_settings_migration_and_dashboard_controls(self):
        settings = deepcopy(DEFAULT_SETTINGS)
        settings['f1'].pop('espn_fallback')
        self.assertFalse(validate_settings(settings)['f1']['espn_fallback'])
        settings['f1']['espn_fallback'] = 'false'
        with self.assertRaises(ValueError):
            validate_settings(settings)
        self.assertIn('id="f1-espn_fallback"', HTML)
        self.assertIn('id="f1-live-source"', HTML)


class ESPNRuntimeTests(TestCase):
    def setUp(self):
        self.options = deepcopy(DEFAULT_SETTINGS)
        self.options['sports']['f1']['enabled'] = True
        self.options['f1']['espn_fallback'] = True
        self.now = START
        self.calendar = Mock()
        self.calendar.calendar.return_value = (SESSION,)
        self.calendar.tables.return_value = (), (), None
        self.openf1 = Mock()
        self.openf1.available.return_value = False
        self.espn = Mock()
        self.page = espn_page(data(competition()), SESSION)
        self.espn.refresh.return_value = self.page, None
        self.runtime = F1Runtime(lambda:self.options, calendar=self.calendar,
                                 live=self.openf1, espn=self.espn, clock=lambda:self.now)

    def test_credential_free_fallback_and_delay_and_opt_out(self):
        self.options['f1']['broadcast_delay'] = 30
        self.runtime.refresh_once()
        self.espn.refresh.assert_called_once_with(SESSION, include_map=False)
        self.openf1.refresh.assert_not_called()
        self.assertFalse(self.runtime.has_live_games())
        self.now += 30
        self.assertTrue(self.runtime.has_live_games())
        self.assertEqual(self.runtime.status()['live_source'], 'ESPN')
        self.assertIn('no car locations', self.runtime.status()['map_status'])
        self.assertEqual(len(self.runtime.rotation_games()), 1)
        self.options['f1']['espn_fallback'] = False
        self.assertFalse(self.runtime.has_live_games())

    def test_openf1_has_priority_then_espn_on_failure(self):
        live = RacePage('race', 'live', 'GP', 'F1 LAP 2', (DriverRow(1, 'AAA', 'LEAD'),))
        self.openf1.available.return_value = True
        self.openf1.refresh.return_value = live, None
        self.runtime.refresh_once()
        self.espn.refresh.assert_not_called()
        self.assertEqual(self.runtime.status()['live_source'], 'OpenF1')
        self.now += 15
        self.openf1.refresh.side_effect = OSError('private details')
        self.runtime.refresh_once()
        self.assertEqual(self.runtime.status()['live_source'], 'ESPN')
        self.assertIsNone(self.runtime.status()['error'])

    def test_simulation_does_not_poll_espn(self):
        self.options['f1']['replay'] = True
        self.runtime.refresh_once()
        self.espn.refresh.assert_not_called()
        self.assertEqual(self.runtime.status()['live_source'], 'DEMO')

    def test_failed_poll_expires_cached_page_and_final_releases_live(self):
        self.runtime.refresh_once()
        self.assertTrue(self.runtime.has_live_games())
        self.now += 15
        self.espn.refresh.side_effect = OSError('private details')
        self.runtime.refresh_once()
        self.assertTrue(self.runtime.has_live_games())
        self.assertEqual(self.runtime.status()['error'], 'ESPN: OSError')
        self.now += 91
        self.assertFalse(self.runtime.has_live_games())
        self.espn.refresh.side_effect = None
        self.espn.refresh.return_value = espn_page(data(competition(state='post')), SESSION), None
        self.runtime.refresh_once()
        self.assertFalse(self.runtime.has_live_games())
        self.assertEqual(self.runtime.game().status, 'final')
