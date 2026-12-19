"""Two synchronously updated scalar fields on a closed square grid."""
from math import isfinite


def adjacent(side):
    if type(side) is not int or side < 2:
        raise ValueError("need a square of side >= 2")
    return tuple(tuple(y * side + x for y, x in ((r-1, c), (r+1, c), (r, c-1), (r, c+1))
                       if 0 <= y < side and 0 <= x < side)
                 for r in range(side) for c in range(side))


class Fields:
    def __init__(self, side, *, dx, dt, diffusion, decay):
        self.neighbours = adjacent(side)
        if (not all(map(isfinite, (dx, dt, diffusion, decay))) or dx <= 0 or dt <= 0
                or diffusion < 0 or decay < 0):
            raise ValueError("invalid field parameters")
        self.q = diffusion * dt / (dx * dx)
        self.dt = dt
        if 4 * self.q + decay * dt > 1:
            raise ValueError("unstable field step")
        self.keep = tuple(1 - decay * dt - len(ns) * self.q for ns in self.neighbours)
        self.x, self.y, self._next_x, self._next_y = ([0.0] * side**2 for _ in range(4))

    def advance(self, emit_x, emit_y):
        if len(emit_x) != len(self.x) or len(emit_y) != len(self.y):
            raise ValueError("need one source per site per field")
        x, y = self.x, self.y
        u, v = self._next_x, self._next_y
        q, dt = self.q, self.dt
        for i, ns in enumerate(self.neighbours):
            a = b = 0.0
            for j in ns:
                a += x[j]
                b += y[j]
            w = self.keep[i]
            u[i] = w * x[i] + q * a + dt * emit_x[i]
            v[i] = w * y[i] + q * b + dt * emit_y[i]
        self.x, self._next_x = u, x
        self.y, self._next_y = v, y
