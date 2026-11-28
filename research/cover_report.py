"""Coverage of the selected scenarios (no candidate runs needed): operating-domain cells, near-collision share, changed-code reach."""
import numpy as np
from aebsim import *
from selection import *
D = dict(np.load("corpus.npz")); CX, CS = D["X"], D["S"]
def cells(X):
    b = lambda v, lo, hi, n: np.minimum(((v - lo) / (hi - lo) * n).astype(int), n - 1)
    return set(zip(b(X[:, 0], 15, 60, 4), b(X[:, 1], 15, 80, 4), b(X[:, 2], 0, 1.1, 4), b(X[:, 4], 0.4, 1.0, 3), b(X[:, 5], 0, 3.2, 3)))
TOTAL = 4 * 4 * 4 * 3 * 3
def select(method, func, seed, N=100):
    rng = np.random.default_rng(seed); kind = REACH_KIND[func]
    if method == "random": return [denorm(rng.random(8)) for _ in range(N)], [None] * N
    pool = [j for j in rng.permutation(collision_boundary(D)) if reached(CX[j], int(CS[j]), kind)]
    fpool = list(rng.permutation(false_activation_pool(D))); xs, ss = [], []
    for k in range(N):
        sl = slot(k)
        if sl == "fa" and fpool: j = fpool.pop(); xs.append(CX[j]); ss.append(int(CS[j]))
        elif sl == "nm" and pool: j = pool.pop(); xs.append(CX[j]); ss.append(int(CS[j]))
        else:
            while True:
                x = denorm(rng.random(8)); s = int(seed * 100003 + k)
                if reached(x, s, kind): break
            xs.append(x); ss.append(s)
    return xs, ss
def denorm(u): return LO + (HI - LO) * np.clip(u, 0, 1)
if __name__ == "__main__":
    for method in ("random", "ours"):
        cov, near, reach, req2 = [], [], [], []
        for func in FUNCS:
            for seed in range(20):
                xs, ss = select(method, func, seed)
                cov.append(len(cells(np.array(xs))) / TOTAL)
                rgs = np.array([baseline_margins(x, s if s is not None else seed * 31 + i)[0] for i, (x, s) in enumerate(zip(xs, ss))])
                near.append(np.mean(((rgs >= 0) & (rgs < 1.5)) | ((rgs < 0) & (rgs > -2.0))))
                req2.append(np.mean([(lambda r: r[1] == 0 and (r[0] > 5.0 or abs(x[5]) >= 1.8))(sim(x, -1, s if s is not None else seed * 31 + i)) for i, (x, s) in enumerate(zip(xs, ss))]))
                reach.append(np.mean([reached(x, s if s is not None else seed * 31 + i, REACH_KIND[func]) for i, (x, s) in enumerate(zip(xs, ss))]))
        print(f"{method:7s} operating-domain cells covered {np.mean(cov):.1%} | near-collision scenarios {np.mean(near):.1%} | reach changed code {np.mean(reach):.1%} | false-activation checks {np.mean(req2):.1%}")
