"""Builds the baseline regression corpus: scenarios (with noise seeds), the baseline's collision margin, and how close
the baseline came to flipping each decision (trigger, speed gate, lateral gate, sensor stress).
In a real pipeline this is simply the stored output of earlier releases."""
import numpy as np, sys
from aebsim import *
n = int(sys.argv[1]) if len(sys.argv) > 1 else 6000
rng = np.random.default_rng(777)
X = LO + (HI - LO) * rng.random((n, 8)); S = np.arange(n) + 5_000_000
M = np.zeros((n, 5)); fag = np.zeros(n); safe = np.zeros(n)
for i in range(n):
    M[i] = baseline_margins(X[i], int(S[i]))
    fag[i] = evaluate2(X[i], 0, int(S[i]))[4]
    c = sim(X[i], -1, int(S[i])); safe[i] = float(c[1] == 0 and (c[0] > 5.0 or abs(X[i][5]) >= 1.8))
np.savez("corpus.npz", X=X, S=S, rg=M[:, 0], m_trig=M[:, 1], m_gate=M[:, 2], m_lat=M[:, 3], stress=M[:, 4], fag=fag, safe=safe)
rg = M[:, 0]
near = ((rg >= 0) & (rg < 1.5)) | ((rg < 0) & (rg > -2.0))
print(f"corpus={n}  near-collision-boundary={near.sum()} ({near.mean():.1%})  baseline collides={np.mean(rg<0):.1%}")
