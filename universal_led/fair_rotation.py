"""Fair idle scheduling, independent of frame refresh frequency."""
import time
from dataclasses import dataclass

DEFAULT_MAXIMUM_WAIT = 300


def validate_maximum_wait(value):
    if type(value) is not int or not 1 <= value <= 86400:
        raise ValueError('Maximum content wait must be a whole number from 1 to 86400 seconds')
    return value


@dataclass(frozen=True)
class Slot:
    key: str
    seconds: float


class FairRotation:
    def __init__(self, maximum_wait=DEFAULT_MAXIMUM_WAIT, *, wall_clock=time.time):
        self.maximum_wait = validate_maximum_wait(maximum_wait)
        self.wall_clock = wall_clock
        self.last_shown = {}
        self.last_displayed_at = {}
        self.eligible_since = {}
        self.active = None
        self.started = None
        self._slots = {}
        self._confirmed = False
        self._duration = None
        self._paused_at = None
        self.turn = 0

    def sync(self, slots, now):
        self._slots = {slot.key: slot for slot in slots if slot.seconds > 0}
        keys = self._slots.keys()
        for key in self.eligible_since.keys() - keys:
            self.eligible_since.pop(key)
            self.last_shown.pop(key, None)
            self.last_displayed_at.pop(key, None)
        for key in keys:
            self.eligible_since.setdefault(key, now)

    def finish_due(self, now):
        if self.active is None or self.elapsed(now) < self._duration:
            return None
        completed = self.active if self._confirmed else None
        self.interrupt()
        return completed

    def select(self, slots, now, *, preferred=None, deferred=(), unavailable=()):
        self.sync(slots, now)
        return self.select_current(now, preferred=preferred, deferred=deferred,
                                   unavailable=unavailable)

    def select_current(self, now, *, preferred=None, deferred=(), unavailable=()):
        """Select from the eligibility snapshot collected for this frame."""
        slots = self._slots
        if self.active not in slots or self.active in unavailable:
            self.interrupt()
        self.resume(now)
        self.finish_due(now)
        if self.active is not None:
            return self.active
        if unavailable:
            slots = {key: slot for key, slot in slots.items() if key not in unavailable}
        if not slots:
            return None

        def deadline(key):
            return self.last_shown.get(key, self.eligible_since[key]) + self.maximum_wait

        ordered = sorted(slots, key=lambda key: (
            deadline(key), key in self.last_shown, key != preferred))
        chosen = ordered[0]
        # Favorite sources break ties (including the first turn) but must
        # never repeatedly jump over older sources simply because the wait
        # budget has spare time. Only spacing preferences may defer a slot,
        # and only when the remaining sweep can still meet the deadlines.
        if sum(slot.seconds for slot in slots.values()) < self.maximum_wait:
            candidate = chosen
            if candidate in deferred:
                candidate = next((key for key in ordered if key not in deferred), chosen)
            start = now + slots[candidate].seconds
            for key in ordered:
                if key == candidate:
                    continue
                if start >= deadline(key):
                    break
                start += slots[key].seconds
            else:
                chosen = candidate
        self.turn += 1
        self.active = chosen
        self.started = now
        self._duration = slots[chosen].seconds
        return chosen

    @property
    def confirmed(self):
        return self._confirmed

    def elapsed(self, now):
        end = now if self._paused_at is None else self._paused_at
        return max(0, end - self.started) if self.started is not None else 0

    def rendered(self, now):
        if self.active is not None and not self._confirmed:
            self.started = now
            self.last_shown[self.active] = now
            self.last_displayed_at[self.active] = self.wall_clock()
            self._confirmed = True

    def pause(self, now):
        if self.active is not None and self._paused_at is None:
            self.finish_due(now)
            if self.active is not None:
                self._paused_at = now

    def resume(self, now):
        if self._paused_at is not None:
            self.started += now - self._paused_at
            self._paused_at = None

    def interrupt(self):
        self.active = None
        self.started = None
        self._confirmed = False
        self._paused_at = None

    def diagnostics(self, slots, now):
        slots = {slot.key: slot.seconds for slot in slots if slot.seconds > 0}
        budget = sum(slots.values())
        return {
            'maximum_wait_seconds': self.maximum_wait,
            'minimum_cycle_seconds': budget,
            'capacity_exceeded': budget > self.maximum_wait,
            'active': self.active,
            'eligible_sources': list(slots),
            'slot_seconds': slots,
            'last_displayed_at': {key: self.last_displayed_at[key] for key in slots
                                  if key in self.last_displayed_at},
            'never_displayed': [key for key in slots if key not in self.last_displayed_at],
            'overdue': [key for key in slots
                        if now - self.last_shown.get(key, self.eligible_since.get(key, now))
                        >= self.maximum_wait],
        }
