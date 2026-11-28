"""A stream of 100 releases (60 with no functional change, 40 carrying one of the 38 faults): total scenario runs vs faults caught."""
import json, numpy as np, pandas as pd
from selection import REACH_KIND
CRIT = {"R1": 5, "R2": 4}
GRAPH = {"ttc_trigger": {"R1": 1, "R2": 1}, "speed_gate": {"R1": 1, "R2": 2}, "brake_actuation": {"R1": 1}, "sensor_filter": {"R1": 2, "R2": 2},
         "lateral_gate": {"R2": 1, "R1": 2}, "track_mgmt": {"R2": 1, "R1": 2}}
def score(func): return sum(CRIT[r] / d for r, d in GRAPH[func].items())
def budget(func): sc = score(func); return 20 if sc < 3 else (100 if sc < 7 else 500)
if __name__ == "__main__":
    import experiment as E
    df = pd.read_pickle("df.pkl"); o = df[df.method == "ours"]
    ids = list(range(1, 13)) + [101 + i for i in range(len(E.AUTO))]
    func = {m: E.spec(m)[1] for m in ids}
    first = {m: o[o.mut == m]["first"].values for m in ids}
    rng = np.random.default_rng(11); res = {k: [] for k in ("fixed 20", "fixed 100", "fixed 500", "tiered", "tiered, 10% diffs mislabelled benign")}
    for _ in range(2000):
        fm = rng.choice(ids, 40); fs = [rng.choice(first[m]) for m in fm]; tot = {k: 0 for k in res}; hit = {k: 0 for k in res}
        for k, B in (("fixed 20", 20), ("fixed 100", 100), ("fixed 500", 500)):
            tot[k] += 60 * B
            for f in fs: tot[k] += min(f, B); hit[k] += f <= B
        tot["tiered"] += 60 * 20; tot["tiered, 10% diffs mislabelled benign"] += 60 * 20
        for m, f in zip(fm, fs):
            B = budget(func[m]); tot["tiered"] += min(f, B); hit["tiered"] += f <= B
            B2 = 20 if rng.random() < 0.10 else B; tot["tiered, 10% diffs mislabelled benign"] += min(f, B2); hit["tiered, 10% diffs mislabelled benign"] += f <= B2
        for k in res: res[k].append((tot[k], hit[k] / 40))
    for k, v in res.items():
        a = np.array(v); print(f"{k:42s} total runs {a[:,0].mean():8.0f}   faults caught {a[:,1].mean():.1%}")
    print({f: (round(score(f), 1), budget(f)) for f in GRAPH})
