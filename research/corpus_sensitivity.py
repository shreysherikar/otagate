"""Does the result depend on which corpus we happened to build? 5 independent corpora x 2 sizes."""
import numpy as np, json, warnings
warnings.filterwarnings("ignore")
import experiment as E
from aebsim import *
from joblib import Parallel, delayed
def make(n, seed):
    rng = np.random.default_rng(seed); X = LO + (HI - LO) * rng.random((n, 8)); S = np.arange(n) + 9_000_000 + seed * 100000
    M = np.array([baseline_margins(X[i], int(S[i])) for i in range(n)])
    safe = np.array([float((lambda c: c[1] == 0 and (c[0] > 5.0 or abs(X[i][5]) >= 1.8))(sim(X[i], -1, int(S[i])))) for i in range(n)])
    return dict(X=X, S=S, rg=M[:, 0], m_trig=M[:, 1], m_gate=M[:, 2], m_lat=M[:, 3], stress=M[:, 4], safe=safe)
def one(n, cs, mid, seed):
    E.D = make(n, cs); E.CX, E.CS = E.D["X"], E.D["S"]
    return n, cs, mid, E.run("ours", mid, seed)["first"]
SIZES = (300, 600, 1000, 1500, 6000)
if __name__ == "__main__":
    ids = list(range(1, 13)) + [101 + i for i in range(len(E.AUTO))]
    rare = {1, 2, 9, 11} | {101 + i for i, m in enumerate(E.AUTO) if m["screen_rate"] < 0.01}
    out = {}
    for n in SIZES:
        for cs in range(5):
            E.D = make(n, cs); E.CX, E.CS = E.D["X"], E.D["S"]
            hits = {N: [] for N in (50, 100)}; hr = {N: [] for N in (50, 100)}
            for mid in ids:
                f = [E.run("ours", mid, 7000 + s)["first"] for s in range(10)]
                f = [np.inf if v is None else v for v in f]
                for N in (50, 100):
                    (hr if mid in rare else hits)[N].append(np.mean(np.array(f) <= N))
            allm = {N: (np.mean(hits[N] + hr[N]), np.mean(hr[N])) for N in (50, 100)}
            out[(n, cs)] = allm; print(n, cs, {N: tuple(round(x, 2) for x in v) for N, v in allm.items()}, flush=True)
    for n in SIZES:
        for N in (50, 100):
            a = np.array([out[(n, cs)][N] for cs in range(5)])
            print(f"corpus {n}, {N} runs: all faults {a[:,0].mean():.2f} (range {a[:,0].min():.2f}-{a[:,0].max():.2f}); rare {a[:,1].mean():.2f} (range {a[:,1].min():.2f}-{a[:,1].max():.2f})")
