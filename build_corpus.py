"""Builds the baseline regression corpus: scenarios (with their noise seeds) and the baseline's collision margin.
In a real pipeline this file is simply the stored results of earlier releases."""
import numpy as np, sys
from aebsim import *
n = int(sys.argv[1]) if len(sys.argv) > 1 else 6000
rng = np.random.default_rng(777)
X = LO + (HI - LO) * rng.random((n, 8)); S = np.arange(n) + 5_000_000
rg = np.zeros(n); fag = np.zeros(n)
for i in range(n):
    _, _, r, _, fa, _ = evaluate2(X[i], 0, int(S[i])); rg[i] = r; fag[i] = fa
np.savez("corpus.npz", X=X, S=S, rg=rg, fag=fag)
near = ((rg >= 0) & (rg < 1.5)) | ((rg < 0) & (rg > -2.0))
print(f"corpus={n}  near-boundary={near.sum()} ({near.mean():.1%})  baseline collides={np.mean(rg<0):.1%}")
