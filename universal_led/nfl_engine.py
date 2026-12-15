"""NFL cached-feed to 64x32 frame adapter."""
import time
from .nfl_runtime import select_games
from .game_interruptions import InterruptionPolicy, filter_interrupted_games
from .score_change_observer import ScoreChangeObserver
from .nfl_screen import NFLScreen

from .score_freshness import display_games

class ConfiguredNFLRenderer:
    league_label = 'NFL'
    _select_games = staticmethod(select_games)

    def __init__(self, feed, *, favorite_teams=None, mode="fallback",
                 rotation_seconds=12, clock=time.monotonic, scoring_alerts=None):
        self.feed = feed
        self.score_observer = ScoreChangeObserver(scoring_alerts, 'nfl', 'NFL', 'SCORE')
        self.interruption_policy = InterruptionPolicy()
        self.external_live_games = False
        self.clock = clock
        self.timezone_name = "America/New_York"
        self.time_format = "12h"
        self.configure(favorite_teams=favorite_teams, mode=mode,
                       rotation_seconds=rotation_seconds)

    def configure(self, *, favorite_teams=None, mode="fallback", rotation_seconds=12):
        if mode not in ("favorite", "fallback", "all"):
            raise ValueError("Invalid NFL rotation mode")
        if type(rotation_seconds) not in (int, float) or not 1 <= rotation_seconds <= 3600:
            raise ValueError("Invalid NFL rotation duration")
        self.favorite_teams = self._normalize_favorites(list(favorite_teams or []))
        self.mode = mode
        self.rotation_seconds = rotation_seconds
        self.started = self.clock()

    @staticmethod
    def _normalize_favorites(teams):
        if any(not isinstance(t, str) or not 2 <= len(t) <= 3 or not t.isalpha() for t in teams):
            raise ValueError("Invalid NFL favorite team")
        return [t.upper() for t in teams]

    def _eligible_games(self, *, pool=None, games=None):
        if games is None:
            games = display_games(self.feed)
        if pool is not None:
            games = [game for game in games if (game.status == 'live') == pool]
        selected = self._select_games(games, self.favorite_teams, self.mode)
        return filter_interrupted_games(selected, has_live_games=self.external_live_games,
                                        policy=self.interruption_policy)

    def rotation_games(self):
        games = tuple(display_games(self.feed))
        return self._eligible_games(pool=True, games=games) + self._eligible_games(pool=False, games=games)

    def has_games(self):
        return bool(self._eligible_games())

    def has_live_games(self):
        """Check every eligible cached game, not just the currently selected one."""
        return any(game.status == "live" for game in
                   self._eligible_games())

    def game(self):
        games = self._eligible_games()
        if not games:
            return None
        live = [g for g in games if g.status == "live"]
        if live:
            games = live
        return games[int(max(0, self.clock() - self.started) // self.rotation_seconds) % len(games)]

    def frame(self):
        return self.frame_for_game(self.game())

    def frame_for_game(self, game):
        return NFLScreen(game, timezone_name=self.timezone_name,
                         time_format=self.time_format, league_label=self.league_label).render()
