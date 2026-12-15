"""Cached college football scores rendered in the football layout."""
from .college_football_feed import select_games
from .college_football_teams import FBS_TEAM_IDS
from .nfl_engine import ConfiguredNFLRenderer


class ConfiguredCollegeFootballRenderer(ConfiguredNFLRenderer):
    league_label = 'CFB'
    _select_games = staticmethod(select_games)

    @staticmethod
    def _normalize_favorites(teams):
        if any(not isinstance(team, str) or team not in FBS_TEAM_IDS for team in teams):
            raise ValueError('Invalid college football favorite school')
        return teams
