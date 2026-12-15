import unittest
from datetime import date
from unittest.mock import patch

from universal_led.college_football_feed import CollegeFootballFeed, fetch_scores, select_games


def matchup(game_id, away, home):
    return {
        "id": game_id,
        "status": {"type": {"name": "STATUS_IN_PROGRESS"}, "period": 2, "displayClock": "4:25"},
        "competitions": [{
            "competitors": [
                {"id": team_id, "homeAway": side, "score": "7",
                 "team": {"id": team_id, "abbreviation": "ABC"}}
                for side, team_id in (("away", away), ("home", home))
            ],
            "notes": [{"type": "event", "headline": "Example Bowl"}],
        }],
    }


class CollegeFootballFeedTests(unittest.TestCase):
    def test_fetch_requests_full_fbs_day(self):
        with patch("universal_led.college_football_feed.fetch_scoreboard") as request:
            fetch_scores(date(2026, 11, 28))
        url, = request.call_args.args
        self.assertTrue(url.endswith("/college-football/scoreboard?dates=20261128&groups=80&limit=100"))

    def test_favorites_use_school_ids_even_when_abbreviations_collide(self):
        feed = CollegeFootballFeed(fetcher=lambda _: {
            "events": [matchup("1", "87", "900001"), matchup("2", "61", "68"),
                       matchup("3", "900002", "900003")],
        })
        first, second = feed.refresh(date(2026, 11, 28))
        self.assertEqual(first.home_id, "900001")
        self.assertEqual(first.bowl_name, "Example Bowl")
        self.assertEqual((first.status, first.period, first.clock), ("live", 2, "4:25"))
        self.assertEqual(select_games([first, second], ["87"], "favorite"), [first])
        self.assertEqual(select_games([first, second], ["87", "68"], "favorite"), [first, second])
        self.assertEqual(select_games([first, second], ["99"], "fallback"), [first, second])
        self.assertEqual(select_games([first, second], ["87"], "all"), [first, second])
