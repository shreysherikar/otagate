"""Fixed hand-written regression suite catalogue."""

import numpy as np


def build_catalogue() -> np.ndarray:
    """Build fixed catalogue of R152-style test cases followed by a coarse parameter grid."""
    cases: list[list[float]] = []

    def add(*args: float) -> None:
        cases.append(list(args))

    # Stationary target (speeds follow UN R152 test points)
    for v in (20, 42, 60):
        add(float(v), 60.0, 0.0, 0.0, 1.0, 0.0, 0.05, 0.0)

    # Lead vehicle at 20 km/h
    for v in (30, 60):
        add(float(v), 60.0, 20.0 / float(v), 0.0, 1.0, 0.0, 0.05, 0.0)

    for v in (20, 30, 40, 50, 60):
        for f in (0.0, 0.5, 0.8):
            for g in (30, 60):
                for mu in (1.0, 0.7):
                    add(float(v), float(g), float(f), 0.0, float(mu), 0.0, 0.1, 0.0)

    # Braking lead
    for a in (3, 6):
        for v in (30, 45, 60):
            for mu in (1.0, 0.7):
                add(float(v), 40.0, 0.7, float(a), float(mu), 0.0, 0.1, 0.0)

    # Object in adjacent lane
    for lat in (2.5, 3.2):
        for v in (30, 50, 60):
            for f in (0.0, 0.5):
                add(float(v), 40.0, float(f), 0.0, 1.0, float(lat), 0.1, 0.0)

    # Noisy / dropping sensor
    for v in (30, 50, 60):
        add(float(v), 50.0, 0.0, 0.0, 1.0, 0.0, 0.3, 0.2)

    return np.array(cases, dtype=np.float64)


CATALOGUE: np.ndarray = build_catalogue()
