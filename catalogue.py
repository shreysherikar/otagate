"""Fixed hand-written regression suite (R152-style cases first, then a coarse grid) used as the 'full regression' baseline."""
import numpy as np
def build():
    S = []
    add = lambda *a: S.append(list(a))
    for v in (20, 42, 60): add(v, 60, 0.0, 0, 1.0, 0, 0.05, 0.0)      # stationary target (speeds follow UN R152 test points)
    for v in (30, 60): add(v, 60, 20 / v, 0, 1.0, 0, 0.05, 0.0)        # lead vehicle at 20 km/h
    for v in (20, 30, 40, 50, 60):
        for f in (0.0, 0.5, 0.8):
            for g in (30, 60):
                for mu in (1.0, 0.7): add(v, g, f, 0, mu, 0, 0.1, 0.0)
    for a in (3, 6):
        for v in (30, 45, 60):
            for mu in (1.0, 0.7): add(v, 40, 0.7, a, mu, 0, 0.1, 0.0)  # braking lead
    for lat in (2.5, 3.2):
        for v in (30, 50, 60):
            for f in (0.0, 0.5): add(v, 40, f, 0, 1.0, lat, 0.1, 0.0)  # object in adjacent lane
    for v in (30, 50, 60): add(v, 50, 0.0, 0, 1.0, 0, 0.3, 0.2)        # noisy / dropping sensor
    return np.array(S, float)
CAT = build()
