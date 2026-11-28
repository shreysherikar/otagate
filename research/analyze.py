import json, numpy as np, pandas as pd
from aebsim import MUTANTS
AUTO = [m for m in json.load(open("automut_screen.json")) if m["screen_rate"] >= 0.0002]
df = pd.DataFrame(json.load(open("results.json"))); df["first"] = df["first"].fillna(np.inf)
HAND = list(range(1, 13)); AUTOIDS = [101 + i for i in range(len(AUTO))]
HARD_H = [1, 2, 9, 11]; RARE_A = [101 + i for i, m in enumerate(AUTO) if m["screen_rate"] < 0.01]
sets = {"hand_all": HAND, "hand_rare": HARD_H, "auto_all": AUTOIDS, "auto_rare": RARE_A}
methods = ["ours", "boundary", "ours_wrongdiff", "ours_1500", "random", "search", "suite"]
rng = np.random.default_rng(1)
out = {}
for sname, ids in sets.items():
    for N in (10, 25, 50, 100, 150, 500):
        g = df[df.mut.isin(ids)].assign(hit=lambda d: d["first"] <= N).groupby(["method", "mut"]).hit.mean().unstack(0)
        for m in methods:
            if m not in g: continue
            per = g[m].values
            bs = [rng.choice(per, len(per)).mean() for _ in range(1000)]     # bootstrap over faults
            out[(sname, N, m)] = (per.mean(), *np.percentile(bs, [2.5, 97.5]))
rows = [dict(set=k[0], N=k[1], method=k[2], rate=v[0], lo=v[1], hi=v[2]) for k, v in out.items()]
res = pd.DataFrame(rows); res.to_csv("summary.csv", index=False)
for sname in sets:
    print("==", sname, f"({len(sets[sname])} faults)")
    for N in (25, 50, 100, 500):
        print(f" N={N:3d} ", "  ".join(f"{m}={out[(sname,N,m)][0]:.2f}" for m in methods if (sname, N, m) in out))
print("median runs to first catch (all faults, never=inf):")
for m in methods: print(" ", m, np.median(df[df.method == m]["first"]))
df.to_pickle("df.pkl")
