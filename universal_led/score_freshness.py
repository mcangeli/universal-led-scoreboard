"""Expiry for cached team-sport scoreboards; never fetch from the render loop."""


def snapshot_expired(last_success, now, refresh_seconds):
    """Match existing silent-stall detection: three polls, minimum three minutes."""
    return last_success is not None and now - last_success > max(3 * refresh_seconds, 180)


def display_games(feed):
    """Read only display-eligible games; legacy/test feeds retain their contract."""
    eligible = getattr(feed, "display_games", None)
    return eligible() if callable(eligible) else feed.games()
