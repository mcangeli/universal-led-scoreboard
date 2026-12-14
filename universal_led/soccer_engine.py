"""Cached soccer feed adapter for the existing MultiSportRenderer contract."""
import time

from .soccer import SUPPORTED_LEAGUES
from .soccer_display import SoccerDisplayController
from .soccer_scoring_alerts import observe_soccer_match
from .soccer_pixels import render_soccer_screen
from .soccer_rotation import eligible_matches, prioritize_live, is_live
from .game_interruptions import InterruptionPolicy
from .soccer_pregame import with_cached_records


from .score_freshness import display_games

class ConfiguredSoccerRenderer:
    def __init__(self, feed, *, league, favorite_teams=(), mode="fallback",
                 rotation_seconds=12, goal_seconds=8, clock=time.monotonic, scoring_alerts=None, timezone='America/New_York', standings_cache=None):
        if league not in SUPPORTED_LEAGUES:
            raise ValueError("Unsupported soccer league")
        self.feed = feed
        self.standings_cache = standings_cache
        self.league = league
        self.clock = clock
        self.scoring_alerts = scoring_alerts
        self.interruption_policy = InterruptionPolicy()
        self.external_live_games = False
        self.display = SoccerDisplayController(goal_seconds, timezone=timezone)
        self.configure(favorite_teams=favorite_teams, mode=mode, rotation_seconds=rotation_seconds)

    def configure(self, *, favorite_teams=(), mode="fallback", rotation_seconds=12):
        if mode not in ("favorite", "fallback", "all"):
            raise ValueError("Invalid soccer rotation mode")
        if type(rotation_seconds) not in (int, float) or not 1 <= rotation_seconds <= 3600:
            raise ValueError("Invalid soccer rotation interval")
        self.favorite_teams = tuple(str(team).strip().upper() for team in favorite_teams)
        self.mode = mode
        self.rotation_seconds = rotation_seconds
        self.started = self.clock()

    def _cached_matches(self):
        rows = self.standings_cache.rows() if self.standings_cache is not None else ()
        return tuple(with_cached_records(game, rows) for game in display_games(self.feed)
                      if game.league == self.league)

    def _games(self, *, pool=None, games=None):
        if games is None:
            games = self._cached_matches()
        live_present = self.external_live_games or any(is_live(game) for game in games)
        if pool is not None:
            games = tuple(game for game in games if is_live(game) == pool)
        mode = "favorites" if self.mode == "favorite" else self.mode
        return eligible_matches(games, favorites=self.favorite_teams, mode=mode,
                                interruption_policy=self.interruption_policy,
                                has_live_games=live_present)

    def set_standings_cache(self, cache):
        """Use an already-refreshed standings snapshot; never fetch in frame()."""
        self.standings_cache = cache

    def rotation_games(self):
        games = self._cached_matches()
        return self._games(pool=True, games=games) + self._games(pool=False, games=games)

    def has_games(self):
        return bool(self._games())

    def has_live_games(self):
        return any(is_live(game) for game in self._games())

    def game(self):
        games = prioritize_live(self._games())
        if not games:
            return None
        slot = int(max(0, self.clock() - self.started) // self.rotation_seconds)
        return games[slot % len(games)]

    def frame(self):
        from .display import Framebuffer
        game = self.game()
        if game is None:
            return Framebuffer(64, 32)
        return self.frame_for_game(game)

    def frame_for_game(self, game):
        return render_soccer_screen(self.display.screen(game, self.clock()))

    def update(self, match):
        if match.league == self.league:
            self.display.update(match, announce=not (self.scoring_alerts is not None
                                                    and self.scoring_alerts.enabled))
            if self.scoring_alerts is not None:
                observe_soccer_match(self.scoring_alerts, match,
                                     favorite_teams=self.favorite_teams)
