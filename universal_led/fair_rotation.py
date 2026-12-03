"""Fair idle scheduling, independent of frame refresh frequency."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Slot:
    key: str
    seconds: float


class FairRotation:
    def __init__(self, maximum_wait=300):
        self.maximum_wait = maximum_wait
        self.last_shown = {}
        self.eligible_since = {}
        self.active = None
        self.started = None
        self.completed = {}
        self._confirmed = False

    def select(self, slots, now, *, preferred=None):
        slots = {slot.key: slot for slot in slots if slot.seconds > 0}
        for key in tuple(self.eligible_since):
            if key not in slots:
                self.eligible_since.pop(key)
                self.last_shown.pop(key, None)
        for key in slots:
            self.eligible_since.setdefault(key, now)
        if self.active in slots and now - self.started < slots[self.active].seconds:
            return self.active
        if self.active is not None and self._confirmed:
            self.completed[self.active] = self.completed.get(self.active, 0) + 1
        self.active = None
        self._confirmed = False
        if not slots:
            return None
        def age(key):
            return now - self.last_shown.get(key, self.eligible_since[key])
        oldest = max(slots, key=age)
        # Reserve enough time for a full sweep before the deadline.
        budget = sum(slot.seconds for slot in slots.values())
        if preferred in slots and age(oldest) + budget < self.maximum_wait:
            selected = preferred
        else:
            selected = oldest
        self.active = selected
        self.started = now
        return selected

    def rendered(self, now):
        if self.active is not None and not self._confirmed:
            self.last_shown[self.active] = now
            self._confirmed = True

    def interrupt(self):
        self.active = None
        self.started = None
        self._confirmed = False

    def diagnostics(self, slots, now):
        slots = [slot for slot in slots if slot.seconds > 0]
        budget = sum(slot.seconds for slot in slots)
        return {
            'maximum_wait_seconds': self.maximum_wait,
            'minimum_cycle_seconds': budget,
            'capacity_exceeded': budget > self.maximum_wait,
            'active': self.active,
            'last_shown': dict(self.last_shown),
            'overdue': [slot.key for slot in slots
                        if now - self.last_shown.get(slot.key,
                            self.eligible_since.get(slot.key, now)) >= self.maximum_wait],
        }
