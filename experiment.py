"""Equal-budget comparison of four ways to spend N scenario runs on a candidate release.
Each 'run' = candidate + baseline + no-AEB counterfactual on the same scenario and noise seed."""
import numpy as np, json, time, warnings
from scipy.stats import qmc
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import Matern, ConstantKernel as C, WhiteKernel
from joblib import Parallel, delayed
from aebsim import *
from catalogue import CAT
warnings.filterwarnings("ignore")
NMAX = 150; SEEDS = 40; SEED0 = 1000
def denorm(u): return LO + (HI - LO) * np.clip(u, 0, 1)
D = np.load("corpus.npz"); CX, CS, CRG = D["X"], D["S"], D["rg"]
def pool_for(size):
    idx = np.arange(size)
    rg = CRG[idx]
    return idx[((rg >= 0) & (rg < 1.5)) | ((rg < 0) & (rg > -2.0))]

def run(method, mut, seed, N=NMAX):
    rng = np.random.default_rng(seed * 1000 + mut)
    rel = FUNC_DIMS[MUTANTS[mut][1]]
    X = []; F = []; first = [np.inf]
    def ev(x, s=None):
        i = len(X)
        v, rc, rg, fac, fag, d = evaluate2(x, mut, int(seed * 100003 + i * 7919 + mut) if s is None else int(s))
        X.append(x); dA = np.clip(rc - rg, -20, 20)
        F.append(min(rc if rg >= 0 else (rc - rg) + 1.0, (2.0 - fac) if fag <= 2.0 else 20.0))
        if v and first[0] == np.inf: first[0] = i + 1
    if method == "suite":
        for i, x in enumerate(CAT[:N]): ev(x, 12345 + i)
    elif method == "random":
        for _ in range(N): ev(denorm(rng.random(8)))
    elif method.startswith("boundary"):
        size = int(method.split("_")[1]); pool = list(rng.permutation(pool_for(size)))
        for k in range(N):
            if k % 10 in (3, 6, 9) or not pool: ev(denorm(rng.random(8)))
            else:
                j = pool.pop(); ev(CX[j], CS[j])
            if first[0] < np.inf: break
    elif method == "search":
        sob = qmc.Sobol(d=len(rel), scramble=True, seed=int(seed * 31 + mut)).random(32)[:20]
        for k in range(20):
            u = rng.random(8); u[rel] = sob[k]; ev(denorm(u))
        while len(X) < N and first[0] == np.inf:
            U = (np.array(X) - LO) / (HI - LO); y = np.clip(np.array(F), -20, 20)
            gp = GaussianProcessRegressor(C(1.0) * Matern(0.3, (0.05, 2.0), nu=2.5) + WhiteKernel(0.1, (1e-4, 1.0)), normalize_y=True, random_state=int(seed)).fit(U, y)
            elite = U[np.argsort(y)[:5]]
            sc = np.full(8, 0.04); sc[rel] = 0.12
            cand = np.vstack([np.clip(elite[rng.integers(0, 5, 200)] + rng.normal(0, 1, (200, 8)) * sc, 0, 1), rng.random((200, 8))])
            m = gp.predict(cand); order = np.argsort(m)
            nb = min(5, N - len(X)); nrand = int(round(nb * 0.4)); picked = []
            for j in order:
                if len(picked) >= nb - nrand: break
                if all(np.abs(cand[j] - cand[p]).max() > 0.02 for p in picked): picked.append(j)
            for j in picked: ev(denorm(cand[j]))
            for _ in range(nrand): ev(denorm(rng.random(8)))
    return dict(method=method, mut=mut, seed=seed, first=None if first[0] == np.inf else int(first[0]))

if __name__ == "__main__":
    t = time.time()
    jobs = [(m, mu, SEED0 + s) for m in ("random", "search", "boundary_6000", "boundary_1500") for mu in MUTANTS for s in range(SEEDS)]
    jobs += [("suite", mu, 0) for mu in MUTANTS]
    res = Parallel(n_jobs=2)(delayed(run)(*j) for j in jobs)
    json.dump(res, open("results.json", "w")); print("done", time.time() - t)
