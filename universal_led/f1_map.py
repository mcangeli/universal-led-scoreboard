"""Small immutable track/position snapshots. Telemetry is never fetched by a renderer."""
from bisect import bisect_right
from dataclasses import dataclass
from math import atan2, cos, hypot, isfinite, pi, sin
from .f1_data import timestamp, number
from .f1_circuit import circuit_map

# Buffer multiple *observed* samples for smooth motion; no prediction.
MAP_PLAYBACK_DELAY = 20
MAP_SAMPLE_WINDOW = 36
MAX_SAMPLE_GAP = 2.0
MAX_HOLD = 3.0


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def location_samples(rows, start, end):
    """Return bounded, ordered tracks, dropping malformed or out-of-window samples."""
    result = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        driver = number(row.get('driver_number'))
        t = timestamp(row.get('date'))
        x, y = row.get('x'), row.get('y')
        if driver <= 0 or t is None or not start <= t <= end or not finite(x) or not finite(y):
            continue
        # Guard against malformed provider coordinates and nonsensical outliers.
        if max(abs(x), abs(y)) > 1e8:
            continue
        result.setdefault(driver, {})[t] = (t, float(x), float(y))
    return {driver: tuple(samples[t] for t in sorted(samples)) for driver, samples in result.items()}


@dataclass(frozen=True)
class Geometry:
    path: tuple
    center_x: float
    center_y: float
    scale: float
    angle: float = 0.0

    def project(self, x, y):
        c,s = cos(self.angle), sin(self.angle)
        rx,ry = c*x+s*y, -s*x+c*y
        px = 31.5 + (rx - self.center_x) * self.scale
        py = 17 - (ry - self.center_y) * self.scale
        # Do not force outliers onto the edge of the panel.
        if not (1 <= px <= 62 and 8 <= py <= 26):
            return None
        return px, py


def geometry_from_lap(samples, duration):
    """Fit the trace of a single completed, approximately closed, continuous lap."""
    if len(samples) < 30 or not finite(duration) or not 35 <= duration <= 240:
        return None
    if samples[-1][0] - samples[0][0] < duration * 0.85:
        return None
    xs = [s[1] for s in samples]
    ys = [s[2] for s in samples]
    w, h = max(xs)-min(xs), max(ys)-min(ys)
    diagonal = hypot(w, h)
    if min(w, h) <= 0 or diagonal < 1 or min(w, h)/diagonal < 0.04:
        return None
    if hypot(xs[-1]-xs[0], ys[-1]-ys[0]) > diagonal*0.12:
        return None
    if any(b[0]-a[0] > 6 or hypot(b[1]-a[1], b[2]-a[2]) > diagonal*0.20
           for a,b in zip(samples, samples[1:])):
        return None
    # Fit uniformly; leave space for header, footer and position markers.
    # The board is wide and OpenF1 does not guarantee a north-up frame.
    # Try the original axes and the principal axis, choosing the best fit.
    mx,my = sum(xs)/len(xs), sum(ys)/len(ys)
    vx,vy = sum((x-mx)**2 for x in xs), sum((y-my)**2 for y in ys)
    cov = sum((x-mx)*(y-my) for x,y in zip(xs,ys))
    angle = 0.5*atan2(2*cov,vx-vy)
    candidates = []
    for theta in (0,pi/2,angle):
        c,s = cos(theta),sin(theta)
        rx = [c*x+s*y for x,y in zip(xs,ys)]
        ry = [-s*x+c*y for x,y in zip(xs,ys)]
        width,height = max(rx)-min(rx),max(ry)-min(ry)
        if width>0 and height>0:
            candidates.append(Geometry((),(min(rx)+max(rx))/2,(min(ry)+max(ry))/2,
                                       min(57/width,16/height),theta))
    if not candidates:
        return None
    geometry = max(candidates,key=lambda g:g.scale)
    pixels = []
    for _, x, y in samples:
        p = geometry.project(x,y)
        if p is None:
            return None
        point = (round(p[0]), round(p[1]))
        if not pixels or pixels[-1] != point:
            pixels.append(point)
    if len(set(pixels)) < 15:
        return None
    if pixels[-1] != pixels[0]:
        pixels.append(pixels[0])
    return Geometry(tuple(pixels), geometry.center_x, geometry.center_y, geometry.scale, geometry.angle)


@dataclass(frozen=True)
class CarTrace:
    driver: object
    samples: tuple  # (UTC seconds, projected x, projected y)


@dataclass(frozen=True)
class MapData:
    path: tuple
    cars: tuple


def map_snapshot(geometry, locations, drivers):
    cars = []
    for driver in drivers:
        samples = []
        for t,x,y in locations.get(driver.driver_number, ()):
            point = geometry.project(x,y)
            if point is not None:
                samples.append((t, *point))
        if samples:
            cars.append(CarTrace(driver, tuple(samples)))
    return MapData(geometry.path, tuple(cars))


def car_position(samples, target):
    """Interpolate only between nearby observations, hold briefly, never extrapolate."""
    if not samples:
        return None
    i = bisect_right(samples, (target, float('inf'), float('inf'))) - 1
    if i < 0:
        return None
    t,x,y = samples[i]
    if i+1 < len(samples):
        nt,nx,ny = samples[i+1]
        if 0 < nt-t <= MAX_SAMPLE_GAP:
            f = (target-t)/(nt-t)
            return round(x+(nx-x)*f), round(y+(ny-y)*f)
    return (round(x), round(y)) if target-t <= MAX_HOLD else None


def point_along(path, fraction):
    lengths = tuple(hypot(b[0]-a[0], b[1]-a[1]) for a,b in zip(path,path[1:]))
    remaining = (fraction % 1.0)*sum(lengths)
    for a,b,length in zip(path,path[1:],lengths):
        if length and remaining <= length:
            f = remaining/length
            return a[0]+(b[0]-a[0])*f, a[1]+(b[1]-a[1])*f
        remaining -= length
    return path[0]


def demo_snapshot(drivers, now, started):
    """Synthetic animation, never used in the actual provider path."""
    track = circuit_map(25.95764, -80.23775)  # Miami, bundled offline outline.
    if not track:
        return None
    path = tuple(tuple(p) for p in track['path'])
    if len(path) < 2:
        return None
    t = max(0, now-started) % 180
    # Slow behind the safety car, pause during the red flag, then resume.
    progress = min(t,40) + min(max(t-40,0),10)*0.32 + min(max(t-50,0),20) + max(t-80,0)
    cars = tuple(CarTrace(row, ((now, *point_along(path, progress/16-(row.position-1)*0.075)),))
                 for row in drivers)
    return MapData(path, cars)
