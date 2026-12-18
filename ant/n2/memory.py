"""Section 9. One outcome, five fields, and a bounded store for all four policies."""
from array import array
import sys
from typing import NamedTuple

from ant.legacy.core import check_bits

FIELDS = 5
QUOTA = 25
SIZE = QUOTA * FIELDS
POLICIES = ("L-G", "P-G", "L-L", "P-L")
# Scalar state lives inside a fixed-size array as well.
LOCAL, PER_OWNER, ISSUED, TICKS, POSITIVE, SERIAL, CANCELLED = range(7)


class Answer(NamedTuple):
    probability: float
    mean_vote: float
    per_mask: float
    votes: int
    distinct: int


def zeros(length):
    return array("I", [0]) * length


class FieldMemory:
    """All persistent data, including the queue and the lookup keys, have fixed capacity."""
    __slots__ = ("visible", "state", "masks", "keys", "owners", "ids", "counts", "hits",
                 "pending", "cursor", "evictions", "groups", "sums", "voters")

    def __init__(self, visible, policy):
        if policy not in POLICIES or len(visible) != FIELDS:
            raise ValueError("expected five fields and a known memory policy")
        for bits in visible:
            check_bits(bits, 16)
            if not bits:
                raise ValueError("empty field")
        self.visible = array("I", visible)
        self.state = zeros(7)
        self.state[LOCAL] = int(policy[0] == "L")
        self.state[PER_OWNER] = int(policy[-1] == "L")
        self.cursor = zeros(FIELDS)
        self.evictions = zeros(FIELDS)
        self.masks = zeros(SIZE)
        self.keys = zeros(SIZE)
        self.owners = zeros(SIZE)
        self.ids = zeros(SIZE)
        self.counts = zeros(SIZE)
        self.hits = zeros(SIZE)
        self.pending = zeros(SIZE)
        self.groups = zeros(SIZE)
        self.sums = array("d", [0]) * SIZE
        self.voters = zeros(SIZE)

    def state_bytes(self):
        return sys.getsizeof(self) + sum(sys.getsizeof(getattr(self, k)) for k in self.__slots__)

    def _accept(self, owner, bits):
        key = bits | (owner << 16) if self.state[PER_OWNER] else bits
        if key in self.keys:
            return
        if self.state[LOCAL]:
            slot = QUOTA * owner + self.cursor[owner]
            self.cursor[owner] = (self.cursor[owner] + 1) % QUOTA
        else:
            slot = self.cursor[0]
            self.cursor[0] = (slot + 1) % SIZE
        if self.ids[slot]:
            self.evictions[self.owners[slot]] += 1
            self.state[CANCELLED] += bool(self.pending[slot])
        self.state[SERIAL] += 1
        self.pending[slot] = self.ids[slot] = self.state[SERIAL]
        self.keys[slot], self.masks[slot], self.owners[slot] = key, bits, owner
        self.counts[slot] = self.hits[slot] = 0

    def forecast(self, code, proposals):
        if self.state[ISSUED]:
            raise RuntimeError("unresolved forecast")
        check_bits(code, 16)
        proposals = tuple(proposals)
        if len(proposals) > 2:
            raise ValueError("at most two proposals per observation")
        for owner, bits in proposals:
            if (not 0 <= owner < FIELDS or not 1 <= bits.bit_count() <= 4
                    or bits & code & self.visible[owner] != bits):
                raise ValueError("proposal must be active and visible to the owner")
        base = (self.state[POSITIVE] + 1) / (self.state[TICKS] + 2)
        probability, best, winner = base, -1.0, 0
        total = 0.0
        votes = distinct = 0
        grouped = self.state[PER_OWNER]
        for slot, bits in enumerate(self.masks):
            if not bits or code & bits != bits:
                continue
            uid = self.ids[slot]
            self.pending[slot] = uid
            n = self.counts[slot]
            if n < 8:
                continue
            p = (self.hits[slot] + 1) / (n + 2)
            score = n / (n + 16) * (p - base) ** 2
            if score > best or (score == best and uid < winner):
                probability, best, winner = p, score, uid
            total += p
            votes += 1
            if grouped:
                for i in range(distinct):
                    if self.groups[i] == bits:
                        self.sums[i] += p
                        self.voters[i] += 1
                        break
                else:
                    self.groups[distinct] = bits
                    self.sums[distinct] = p
                    self.voters[distinct] = 1
                    distinct += 1
        mean = total / votes if votes else base
        unique = mean
        if not grouped:
            distinct = votes
        elif distinct and distinct != votes:
            unique = sum(self.sums[i] / self.voters[i] for i in range(distinct)) / distinct
        answer = Answer(probability, mean, unique, votes, distinct)
        for owner, bits in proposals:
            self._accept(owner, bits)
        self.state[ISSUED] = 1
        return answer

    def observe(self, outcome):
        if not self.state[ISSUED]:
            raise RuntimeError("no pending forecast")
        check_bits(outcome, 1)
        for slot, uid in enumerate(self.pending):
            if uid:
                if self.ids[slot] != uid:
                    raise RuntimeError("stale identifier in update queue")
                self.counts[slot] += 1
                self.hits[slot] += outcome
                self.pending[slot] = 0
        self.state[TICKS] += 1
        self.state[POSITIVE] += outcome
        self.state[ISSUED] = 0
