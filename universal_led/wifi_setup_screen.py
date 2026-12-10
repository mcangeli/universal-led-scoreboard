"""Case-sensitive, paged 64x32 setup screens and safe diagnostic previews."""
from .display import FONT, Framebuffer
from .mlb_classic import small

# Five-bit rows, including ascenders and descenders. Never uppercase secrets.
_EXTRA = {
    'a': (0,0,14,1,15,17,15), 'b': (16,16,30,17,17,17,30),
    'c': (0,0,14,16,16,17,14), 'd': (1,1,15,17,17,17,15),
    'e': (0,0,14,17,31,16,14), 'f': (6,9,8,28,8,8,8),
    'g': (0,0,15,17,15,1,14), 'h': (16,16,30,17,17,17,17),
    'i': (4,0,12,4,4,4,14), 'j': (2,0,6,2,2,18,12),
    'k': (16,16,18,20,24,20,18), 'l': (12,4,4,4,4,4,14),
    'm': (0,0,26,21,21,21,17), 'n': (0,0,30,17,17,17,17),
    'o': (0,0,14,17,17,17,14), 'p': (0,0,30,17,30,16,16),
    'q': (0,0,15,17,15,1,1), 'r': (0,0,22,25,16,16,16),
    's': (0,0,15,16,14,1,30), 't': (8,8,28,8,8,9,6),
    'u': (0,0,17,17,17,19,13), 'v': (0,0,17,17,17,10,4),
    'w': (0,0,17,17,21,21,10), 'x': (0,0,17,10,4,10,17),
    'y': (0,0,17,17,15,1,14), 'z': (0,0,31,2,4,8,31),
    '!': (4,4,4,4,4,0,4), '"': (10,10,10,0,0,0,0),
    '#': (10,10,31,10,31,10,10), '$': (4,15,20,14,5,30,4),
    '%': (24,25,2,4,8,19,3), '&': (12,18,20,8,21,18,13),
    '(': (2,4,8,8,8,4,2), ')': (8,4,2,2,2,4,8),
    '*': (0,21,14,31,14,21,0), '+': (0,4,4,31,4,4,0),
    ',': (0,0,0,0,0,4,8), '-': (0,0,0,31,0,0,0),
    '.': (0,0,0,0,0,0,4), '/': (1,1,2,4,8,16,16),
    ';': (0,4,0,0,4,4,8), '<': (1,2,4,8,4,2,1),
    '=': (0,0,31,0,31,0,0), '>': (16,8,4,2,4,8,16),
    '?': (14,17,1,2,4,0,4), '@': (14,17,23,21,23,16,14),
    '[': (14,8,8,8,8,8,14), '\\': (16,16,8,4,2,1,1),
    ']': (14,2,2,2,2,2,14), '^': (4,10,17,0,0,0,0),
    '_': (0,0,0,0,0,0,31), '`': (8,4,0,0,0,0,0),
    '{': (3,4,4,8,4,4,3), '|': (4,4,4,4,4,4,4),
    '}': (24,4,4,2,4,4,24), '~': (0,0,9,22,0,0,0),
    # A visible open-box marks an actual space, including trailing spaces.
    ' ': (0,0,0,0,17,17,31),
}
GOLD = (239,195,95)
WHITE = (235,235,225)
CYAN = (80,210,245)
PAGE_SECONDS = 5


def _credential(frame, value, y):
    x = (64 - (6 * len(value) - 1)) // 2
    for index, char in enumerate(value):
        rows = _EXTRA.get(char)
        if rows is None:
            rows = tuple(int(row, 2) for row in FONT[char])
        for yy, bits in enumerate(rows):
            for xx in range(5):
                if bits & (16 >> xx):
                    frame.pixel(x+6*index+xx, y+yy, CYAN)


def _label(frame, value, y, color=WHITE):
    small(frame, value, (64 - (4*len(value)-1))//2, y, color)


def pages(status):
    """Every character appears exactly once per cycle, in numbered order."""
    result = [('CONNECT TO WIFI', status.ssid[i:i+10], status.ssid[i+10:i+20])
              for i in range(0, len(status.ssid), 20)]
    if status.password:
        result.extend(('WIFI PASSWORD', status.password[i:i+10], status.password[i+10:i+20])
                      for i in range(0, len(status.password), 20))
    else:
        result.append(('WIFI PASSWORD', '', ''))
    result.append(('OPEN BROWSER', status.address, '8080'))
    return result


def render_setup(status, elapsed, *, password_hidden=False):
    screens = pages(status)
    index = int(max(0, elapsed) // PAGE_SECONDS) % len(screens)
    label, first, second = screens[index]
    frame = Framebuffer()
    _label(frame, label, 1, GOLD)
    if label == 'OPEN BROWSER':
        endpoint = first + ':' + second
        if len(endpoint) <= 15:
            _label(frame, endpoint, 12, CYAN)
        else:
            _label(frame, first, 10, CYAN)
            _label(frame, 'PORT ' + second, 18, CYAN)
    elif not first:
        _label(frame, 'HIDDEN' if password_hidden else 'UNAVAILABLE', 12, CYAN)
    else:
        _credential(frame, first, 9)
        if second:
            _credential(frame, second, 18)
    _label(frame, f'{index+1}-{len(screens)}', 26)
    return frame


class SetupDisplay:
    """Local matrix-only override; force a normal-frame redraw on exit."""
    def __init__(self):
        self.identity = None
        self.started = 0
        self.page = None

    def update(self, status, now):
        if status is None:
            was_active = self.identity is not None
            self.identity = self.page = None
            return None, was_active
        identity = (status.ssid, status.password, status.address)
        if identity != self.identity:
            self.identity, self.started, self.page = identity, now, None
        elapsed = now - self.started
        page = int(elapsed // PAGE_SECONDS) % len(pages(status))
        if page == self.page:
            return None, False
        self.page = page
        return render_setup(status, elapsed), False

    @property
    def active(self):
        return self.identity is not None


def preview_payload(*, active=False):
    """Render exact LED pixels, never read the physical password snapshot."""
    from .wifi_setup_status import SetupStatus, probe
    from .web_preview import frame_payload

    if active:
        status = probe(include_password=False)
        if status is None:
            return {'mode': 'active', 'available': False, 'pages': []}
        # Defense in depth: even if probing were changed later, do not render
        # any real PSK in an HTTP payload.
        status = SetupStatus(status.ssid, '', status.address, status.observed_at)
    else:
        status = SetupStatus('ULS-Demo-Setup', 'Sample-Only_AbC12345-Test4567', '10.42.0.1', 0)
    return {
        'mode': 'active' if active else 'demo',
        'available': True,
        'page_seconds': PAGE_SECONDS,
        'pages': [
            {'label': label, 'frame': frame_payload(render_setup(
                status, index * PAGE_SECONDS, password_hidden=active))}
            for index, (label, _, _) in enumerate(pages(status))
        ],
    }
