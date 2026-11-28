"""Runnable demo: gate one candidate AEB release against the baseline.

    python build_corpus.py                           # once: builds corpus.npz
    python demo.py --release 0                       # unchanged release           -> GO
    python demo.py --release 11                      # rare-branch regression      -> NO-GO + evidence.json
    python demo.py --release 11 --full               # keep going to the end of the budget and report coverage

Pipeline: diff -> impact graph -> risk score -> tier & budget -> scenario selection (baseline near-misses that reach the changed
code, plus fresh samples) -> candidate-vs-baseline runs -> differential oracle -> GO / NO-GO + evidence + coverage."""
import argparse, json, numpy as np
from aebsim import *
from selection import *
from stream import GRAPH, CRIT, score as risk_score, budget as tier_budget

TIER_NAME = {20: "Tier 0 (minutes)", 100: "Tier 1 (hours)", 500: "Tier 2 (hours to days)"}
def cell_id(x):
    b = lambda v, lo, hi, n: min(int((v - lo) / (hi - lo) * n), n - 1)
    return (b(x[0], 15, 60, 4), b(x[1], 15, 80, 4), b(x[2], 0, 1.1, 4), b(x[4], 0.4, 1.0, 3), b(x[5], 0, 3.2, 3))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--release", type=int, default=11, help="0 = unchanged; 1..12 = seeded regression id")
    ap.add_argument("--budget", type=int, default=None); ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--full", action="store_true", help="do not stop at the first counterexample"); ap.add_argument("--out", default="evidence.json")
    a = ap.parse_args(); rng = np.random.default_rng(a.seed)
    if a.release == 0: label, func, score, budget = "no functional change (refactor / HMI text)", None, 0.0, 20
    else:
        label, func = MUTANTS[a.release]; score = risk_score(func); budget = tier_budget(func)
    budget = a.budget or budget
    print(f"OTA diff        : {label}\nchanged function: {func}")
    if func: print("impact graph    : " + "; ".join(f"{r} (distance {d})" for r, d in GRAPH[func].items()))
    print(f"risk score      : {score:.1f}  ->  {TIER_NAME[tier_budget(func) if func else 20]}, budget {budget} scenario runs")
    D = dict(np.load("corpus.npz")); CX, CS = D["X"], D["S"]
    kind = REACH_KIND[func] if func else 3
    pool = [j for j in rng.permutation(collision_boundary(D)) if reached(CX[j], int(CS[j]), kind)]
    fpool = list(rng.permutation(false_activation_pool(D)))
    fails, cells, n_run, div, n_req1, n_req2, near = [], set(), 0, 0, 0, 0, 0
    for k in range(budget):
        sl = slot(k)
        if sl == "fa" and fpool: jj = fpool.pop(); x, s = CX[jj], int(CS[jj]); src = "false-activation probe"
        elif sl == "nm" and pool: jj = pool.pop(); x, s = CX[jj], int(CS[jj]); src = "baseline near-miss replay"; near += 1
        else:
            while True:
                x = LO + (HI - LO) * rng.random(8); s = int(a.seed * 99991 + k)
                if reached(x, s, kind): break
            src = "fresh sample (reaches changed code)"
        viol, rc, rg, fac, fag, d = evaluate2(x, a.release, s)
        n_run += 1; div += d; cells.add(cell_id(x))
        n_req1 += abs(x[5]) < 1.8                                   # REQ-AEB-01 applicable: a collision is physically possible
        _c = sim(x, -1, s); n_req2 += int(_c[1] == 0 and (_c[0] > 5.0 or abs(x[5]) >= 1.8))   # REQ-AEB-02 applicable: coasting stays clear
        if viol:
            fails.append(dict(run=n_run, source=src, seed=s, scenario=dict(zip(NAMES, [round(float(v), 3) for v in x]))))
            if not a.full: break
    verdict = "NO-GO" if fails else "GO"
    cov = dict(runs=n_run, near_miss_replays=near, behaviour_differed_from_baseline=int(div), req01_checked=int(n_req1), req02_checked=int(n_req2),
               operating_domain_cells=f"{len(cells)} of 576")
    print(f"runs executed   : {n_run}\nverdict         : {verdict}")
    print("coverage        : " + ", ".join(f"{k}={v}" for k, v in cov.items()))
    print("                  (MC/DC is not measured in this prototype)")
    if fails:
        print(f"counterexample  : run #{fails[0]['run']} from {fails[0]['source']}\n                  " + ", ".join(f"{k}={v}" for k, v in fails[0]["scenario"].items()))
    else: print("note            : GO means 'no regression found within this budget', not proof of absence.")
    json.dump(dict(release=a.release, diff=label, function=func, risk_score=score, budget=budget, verdict=verdict, coverage=cov, counterexamples=fails),
              open(a.out, "w"), indent=2); print(f"evidence written: {a.out}")
if __name__ == "__main__": main()
