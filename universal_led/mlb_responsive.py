"""Native MLB color-preview templates; production rotation remains unchanged."""
from .display import Framebuffer
from .display_layout import LayoutContext, Region, LEGACY_SIZE
from .mlb_classic_v9 import start_label


def detail_rows(game):
    """Only show fields relevant to the current game state."""
    if game.status == "pregame":
        return [start_label(game.start_time), *(f"{team} {record}" for team, record in
                ((game.away, game.away_record), (game.home, game.home_record)) if record)]
    if game.status != "live":
        return [{"final": "FINAL", "delayed": "DELAYED", "postponed": "POSTPONED"}[game.status]]
    state = (game.inning_state or "").lower()
    if state in ("middle", "end"):
        return [f"{'MID' if state == 'middle' else 'END'} {game.inning}", "BREAK"]
    rows = [f"{'TOP' if game.inning_half == 'top' else 'BOT'} {game.inning}", f"OUTS {game.outs}"]
    if game.balls is not None and game.strikes is not None:
        rows[-1] = f"O{game.outs} B{game.balls} S{game.strikes}"
    occupied = " ".join(str(i+1) for i, on in enumerate(game.bases) if on)
    rows.append(f"ON {occupied}" if occupied else "NO RUNNERS")
    return rows


def render_mlb_preview(screen, size):
    """Preserve the compact game grid and reflow additional details natively."""
    compact = screen.render()
    if size == LEGACY_SIZE:
        return compact
    frame = Framebuffer(size.width, size.height)
    ctx = LayoutContext(size)
    g, colors = screen.game, screen.scoreboard_colors
    # Wide layouts have space for a second pane; tall layouts stack the panes.
    # The expanded profile also uses a dedicated full-width player detail row.
    core = Region(0, 0, 64, 32)
    panel = Region(64, 0, 64, 32) if size.width == 128 else Region(0, 32, 64, 32)
    for y, row in enumerate(compact.pixels):
        frame.pixels[core.y+y][core.x:core.right] = row[:]
    for i, line in enumerate(detail_rows(g)[:3]):
        ctx.text(frame, line, Region(panel.x+1, panel.y+i*10, panel.width-2, 9),
                 colors["accent"] if i == 0 else colors["text"])
    if size.width == 128 and size.height == 64:
        for x in range(size.width):
            frame.pixel(x, 32, colors["separator"])
        active = g.status == "live" and (g.inning_state or "").lower() not in ("middle", "end")
        rows = []
        if active:
            if g.batter:
                rows.append(f"BAT {g.batter}")
            if g.pitcher:
                rows.append(f"PIT {g.pitcher}")
            if g.pitch_count is not None:
                rows.append(f"PITCHES {g.pitch_count}")
        elif g.status == "pregame":
            rows = [f"{team} {name}" for team, name in
                    ((g.away, g.away_probable), (g.home, g.home_probable)) if name]
        for i, line in enumerate(rows[:3]):
            ctx.text(frame, line, Region(1, 34+i*10, 126, 9), colors["text"])
    return frame
