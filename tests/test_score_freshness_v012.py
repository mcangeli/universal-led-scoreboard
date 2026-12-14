"""Provider outage and silent-stall regressions with no network or wall sleeps."""
import unittest
from datetime import date
from unittest.mock import Mock, patch

from universal_led.mlb_classic import BaseballGame
from universal_led.mlb_data import MLBFeed
from universal_led.mlb_runtime import BackgroundMLBFeed
from universal_led.nba_feed import NBAFeed
from universal_led.nhl_feed import NHLFeed
from universal_led.nfl_feed import NFLFeed
from universal_led.soccer_data import SoccerFeed
from universal_led.wnba_feed import WNBAFeed

DAY = date(2026, 12, 14)


class ScoreFreshnessTests(unittest.TestCase):
    def exercise(self, factory, parser):
        now = [100.]
        fetch = Mock(return_value={})
        feed = factory(fetcher=fetch, clock=lambda: now[0], refresh_seconds=60)
        with patch(parser, return_value=["live-result"]):
            self.assertEqual(feed.display_games(), [])
            self.assertEqual(feed.refresh(DAY), ["live-result"])
            self.assertEqual(feed.display_games(), ["live-result"])
            fetch.side_effect = TimeoutError("offline")
            now[0] = 161
            self.assertEqual(feed.refresh(DAY), ["live-result"])
            self.assertEqual(feed.display_games(), ["live-result"])
            now[0] = 280
            self.assertEqual(feed.display_games(), ["live-result"])
            now[0] = 281
            self.assertEqual(feed.display_games(), [])
            self.assertEqual(feed.games(), ["live-result"])
            self.assertEqual(feed.status()["state"], "error")
            self.assertTrue(feed.status()["snapshot_expired"])
            self.assertEqual(fetch.call_count, 2, "display must not fetch")
            fetch.side_effect = None
            self.assertEqual(feed.refresh(DAY), ["live-result"])
            self.assertEqual(feed.display_games(), ["live-result"])
            self.assertFalse(feed.status()["snapshot_expired"])
            now[0] += 181
            self.assertEqual(feed.status()["state"], "stale")
            self.assertEqual(feed.display_games(), [])

    def test_nba(self):
        self.exercise(NBAFeed, "universal_led.nba_feed.parse_scoreboard")

    def test_wnba(self):
        self.exercise(WNBAFeed, "universal_led.nba_feed.parse_scoreboard")

    def test_nhl(self):
        self.exercise(NHLFeed, "universal_led.nhl_feed.parse_scoreboard")

    def test_nfl(self):
        self.exercise(NFLFeed, "universal_led.nfl_feed.parse_scoreboard")

    def test_soccer_all_divisions(self):
        for league in ("MLS", "NWSL", "EPL", "CHAMPIONSHIP", "LEAGUE_ONE", "LEAGUE_TWO"):
            with self.subTest(league=league):
                self.exercise(lambda **kw: SoccerFeed(league, **kw), "universal_led.soccer_data.parse_scoreboard")

    def test_mlb_authoritative_schedule_controls_freshness(self):
        now = [100.]
        fetch = Mock(return_value={})
        raw = MLBFeed(fetch=fetch, clock=lambda: now[0], refresh_seconds=60)
        details = Mock(return_value={})
        callback = Mock()
        worker = BackgroundMLBFeed(raw, fetch_live=details, on_games=callback)
        game = BaseballGame(away="ATL", home="NYM", status="live", game_pk=1)
        with patch("universal_led.mlb_data.parse_schedule", return_value=[game]):
            worker.refresh_once()
            self.assertEqual(len(worker.display_games()), 1)
            first_success = worker.status()["last_success"]
            now[0] = 120
            worker.refresh_once()  # rate-limited schedule must not refresh its age
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(worker.status()["last_success"], first_success)
            now[0] = 161
            fetch.side_effect = TimeoutError("offline")
            worker.refresh_once()
            self.assertEqual(details.call_count, 2)
            self.assertEqual(callback.call_count, 2)
            self.assertEqual(len(worker.display_games()), 1)
            now[0] = 281
            self.assertEqual(worker.display_games(), [])
            self.assertEqual(len(worker.games()), 1)
            self.assertTrue(worker.status()["snapshot_expired"])
            fetch.side_effect = None
            worker.refresh_once()
            self.assertEqual(len(worker.display_games()), 1)
            self.assertFalse(worker.status()["snapshot_expired"])
            now[0] += 181
            self.assertEqual(worker.status()["state"], "stale")
            self.assertEqual(worker.display_games(), [])

    def test_mlb_dead_worker_can_restart(self):
        raw = Mock()
        worker = BackgroundMLBFeed(raw)
        dead = Mock()
        dead.is_alive.return_value = False
        worker._thread = dead
        worker._run = Mock()
        worker.start()
        worker._thread.join(timeout=2)
        self.assertIsNot(worker._thread, dead)
        worker._run.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
