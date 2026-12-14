"""Original 64×32 F1 screen layouts; pure framebuffer rendering."""
from datetime import datetime
from zoneinfo import ZoneInfo
from .display import Framebuffer
from .mlb_classic import small
from .mlb_previous_play import sanitize_play
from .f1_map import car_position

WHITE = (230, 232, 235)
RED = (235, 75, 65)
CYAN = (80, 200, 220)
YELLOW = (248, 205, 58)
GREEN = (60, 220, 110)


def text(frame, value, y, color=WHITE, *, x=None, limit=16):
    value = sanitize_play(str(value))[:limit]
    if x is None:
        x = max(0, (64 - (4 * len(value) - 1)) // 2)
    small(frame, value, x, y, color)


def line(frame, a, b, color):
    x, y = a
    endx, endy = b
    dx, dy = abs(endx-x), -abs(endy-y)
    sx, sy = (1 if x<endx else -1), (1 if y<endy else -1)
    error = dx+dy
    while True:
        frame.pixel(x,y,color)
        if (x,y)==(endx,endy):
            return
        twice = 2*error
        if twice >= dy:
            error += dy
            x += sx
        if twice <= dx:
            error += dx
            y += sy


def render_live_map(page, target, favorites):
    frame = Framebuffer()
    title = ('DEMO OVAL' if page.league == 'NASCAR' else 'DEMO MIAMI') if page.demo else page.league + ' LIVE TRACK'
    text(frame, title, 0, YELLOW if page.demo else GREEN)
    for a,b in zip(page.track,page.track[1:]):
        line(frame,a,b,(50,102,125))
    visible = [(car.driver, point) for car in page.map_data.cars
               if (point := car_position(car.samples, target)) is not None]
    # Lower-ranked cars are drawn first; the leader/favorites win collisions.
    visible.sort(key=lambda item: item[0].position, reverse=True)
    leader = None
    for row,(x,y) in visible:
        if row.position == 1:
            leader = row.code
        favored = row.code.upper() in favorites or row.team.upper() in favorites
        if favored or row.position == 1:
            for dx,dy in ((0,-1),(1,0),(0,1),(-1,0)):
                if 8 <= y+dy <= 26 and 0 <= x+dx < 64:
                    frame.pixel(x+dx,y+dy,YELLOW if favored else WHITE)
        frame.pixel(x,y,row.color)
    footer = f'P1 {leader}  {len(visible)} CARS' if leader else f'{len(visible)} CARS'
    text(frame, footer if visible else 'LOCATION WAIT', 27, WHITE)
    return frame


def render_page(page, elapsed=0, *, now=0, map_time=None, timezone='UTC', favorites=(), page_seconds=5):
    if page.map_view and page.map_data:
        return render_live_map(page, now if map_time is None else map_time, favorites)
    frame = Framebuffer()
    accent = GREEN if page.status == 'live' else RED
    if page.demo:
        accent = YELLOW
    header = ('DEMO ' if page.demo else '') + page.subtitle
    text(frame, header or page.league, 0, accent)
    for x in range(64):
        frame.pixel(x, 6, (55, 70, 85))
    if page.track:
        # Header and footer remain separate from the outline. No simulated car positions.
        frame = Framebuffer()
        text(frame, page.title, 0, RED)
        for a,b in zip(page.track,page.track[1:]):
            line(frame,a,b,CYAN)
        if page.length_m:
            text(frame, f'{page.length_m/1000:.2f} KM', 27, WHITE)
    elif page.rows:
        offset = 4 * (int(max(0, elapsed) // page_seconds) % ((len(page.rows) + 3) // 4))
        for i, row in enumerate(page.rows[offset:offset+4]):
            y = 8 + i * 6
            text(frame, str(row.position), y, WHITE, x=0, limit=2)
            favored = row.code.upper() in favorites or row.team.upper() in favorites
            if favored:
                frame.pixel(8, y+2, YELLOW)
            text(frame, row.code, y, row.color, x=10, limit=5 if page.tyre else 6)
            detail = sanitize_play(str(row.detail))[:6 if page.tyre else 7]
            end = 59 if page.tyre else 64
            text(frame, detail, y, WHITE, x=max(34, end-4*len(detail)), limit=7)
            if page.tyre and row.tyre:
                text(frame, row.tyre, y, YELLOW, x=60, limit=1)
    elif page.starts is not None:
        start = datetime.fromtimestamp(page.starts, ZoneInfo(timezone))
        remaining = max(0, int(page.starts - now))
        days, seconds = divmod(remaining, 86400)
        hours, seconds = divmod(seconds, 3600)
        minutes = seconds // 60
        text(frame, page.title, 9, WHITE)
        text(frame, start.strftime('%a %H:%M'), 17, CYAN)
        text(frame, f'{days}D {hours:02}H {minutes:02}M', 25, YELLOW)
    else:
        text(frame, page.title, 11, WHITE)
        text(frame, page.subtitle, 22, CYAN)
    return frame


def render_alert(title, detail, *, demo=False, league='F1'):
    frame = Framebuffer()
    text(frame, 'DEMO '+league if demo else league+' RACE CONTROL', 1, YELLOW)
    text(frame, title, 12, RED if title == 'RED FLAG' else YELLOW)
    text(frame, detail, 24, WHITE)
    return frame
