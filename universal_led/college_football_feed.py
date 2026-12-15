"""FBS score snapshots using ESPN school IDs for favorite matching."""
from dataclasses import dataclass, fields
from datetime import date
import time

from .college_football_teams import FBS_TEAM_IDS
from .nfl_data import FootballGame, parse_game
from .nfl_feed import NFLFeed, fetch_scoreboard

API_BASE = "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard"


@dataclass(frozen=True)
class CollegeFootballGame(FootballGame):
    away_id: str = ""
    home_id: str = ""
    bowl_name: str = ""


def fetch_scores(day: date, *, timeout=5.0):
    if not isinstance(day, date):
        raise TypeError("day must be a date")
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not 0 < timeout <= 30:
        raise ValueError("Invalid timeout")
    return fetch_scoreboard(f"{API_BASE}?dates={day:%Y%m%d}&groups=80&limit=100", timeout=timeout)


def parse_scoreboard(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
        raise ValueError("Invalid college football scoreboard payload")

    games = []
    for event in payload["events"]:
        score = parse_game(event, abbreviation_length=4)
        competition = event["competitions"][0]
        teams = {team.get("homeAway"): team for team in competition["competitors"]
                 if isinstance(team, dict)}
        away_id = str(teams["away"].get("id") or (teams["away"].get("team") or {}).get("id") or "")
        home_id = str(teams["home"].get("id") or (teams["home"].get("team") or {}).get("id") or "")
        if away_id not in FBS_TEAM_IDS and home_id not in FBS_TEAM_IDS:
            continue
        notes = competition.get("notes") or []
        bowl_name = next((note["headline"] for note in notes
                          if isinstance(note, dict) and note.get("type") == "event"
                          and isinstance(note.get("headline"), str)), "")
        games.append(CollegeFootballGame(
            **{field.name: getattr(score, field.name) for field in fields(FootballGame)},
            away_id=away_id,
            home_id=home_id,
            bowl_name=bowl_name,
        ))
    return games


def select_games(games, favorites, mode):
    """Apply the NFL's three selection modes using school IDs."""
    games = list(games)
    if mode == "all":
        return games
    favorites = set(favorites)
    matches = [game for game in games if favorites.intersection((game.away_id, game.home_id))]
    if mode == "fallback" and not matches:
        return games
    return matches


class CollegeFootballFeed(NFLFeed):
    def __init__(self, *, fetcher=fetch_scores, refresh_seconds=60, clock=time.monotonic):
        super().__init__(fetcher=fetcher, refresh_seconds=refresh_seconds,
                         clock=clock, parser=parse_scoreboard)
