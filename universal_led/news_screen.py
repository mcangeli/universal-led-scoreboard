"""Compact 64x32 headline card with word-safe two-row paging."""
from dataclasses import dataclass
from math import ceil
from bisect import bisect_right
from .display import Framebuffer
from .mlb_classic import small
from .mlb_previous_play import sanitize_play, wrap_play


def headline_page(headline, offset=0):
    lines = wrap_play(headline, width=16)
    if len(lines) <= 2:
        return (lines + [''])[:2]
    index = max(0, int(offset)) // 16 % (len(lines) - 1)
    return lines[index:index + 2]


@dataclass(frozen=True)
class NewsHeadlineScreen:
    headline: str
    source: str = 'NEWS'
    offset: int = 0
    horizontal: bool = False
    repeat: bool = True

    @staticmethod
    def ticker_text(headline):
        return ' '.join(sanitize_play(headline).split()) or 'NO HEADLINE'

    @classmethod
    def ticker_seconds(cls, headline, speed):
        width = len(cls.ticker_text(headline)) * 4 - 1
        return ceil((width - 63) / (4 * speed)) if width > 64 else 0

    def render(self):
        frame = Framebuffer(64, 32)
        accent = (239, 195, 95)
        ink = (235, 235, 225)
        label = sanitize_play(self.source)[:15]
        small(frame, label or 'NEWS', 1, 1, accent)
        for x in range(64):
            frame.pixel(x, 8, (85, 100, 115))
        if self.horizontal:
            headline = self.ticker_text(self.headline)
            width = len(headline) * 4 - 1
            if width <= 64:
                small(frame, headline, (64 - width) // 2, 17, ink)
            else:
                cycle = width + 13  # three extra character spaces plus normal glyph spacing
                offset = max(0, int(self.offset))
                x = 1 - (offset % cycle if self.repeat else offset)
                small(frame, headline, x, 17, ink)
                if self.repeat and x + cycle < 64:
                    small(frame, headline, x + cycle, 17, ink)
            return frame
        first, second = headline_page(self.headline, self.offset)
        small(frame, first, 0, 13, ink)
        small(frame, second, 0, 22, ink)
        return frame


def headline_pass_seconds(text, speed, horizontal):
    """One readable pass; give a stationary headline three seconds."""
    if horizontal:
        width = len(NewsHeadlineScreen.ticker_text(text)) * 4 - 1
        if width <= 64:
            return 3
        # Advance at the normal wrap point or after the tail has had time
        # to be read, whichever comes first. Never replay the beginning.
        return min((width + 13) / (4 * speed),
                   1 + NewsHeadlineScreen.ticker_seconds(text, speed))
    pages = len(wrap_play(text, width=16)) - 1
    return 3 if pages <= 1 else 16 * pages / speed


class HeadlineSequence:
    """Frozen per-appearance feed order and timing, indexed by slot elapsed."""
    def __init__(self, items, speed, horizontal):
        self.items = tuple(items)
        self.speed = speed
        self.horizontal = horizontal
        ends = []
        total = 0
        for item in self.items:
            total += headline_pass_seconds(item.text, speed, horizontal)
            ends.append(total)
        self.ends = tuple(ends)

    def at(self, elapsed):
        position = max(0, elapsed) % self.ends[-1]
        index = bisect_right(self.ends, position)
        start = self.ends[index - 1] if index else 0
        offset = int((position - start) * self.speed * (4 if self.horizontal else 1))
        return self.items[index], offset
