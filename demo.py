"""Runnable demo: gate one candidate AEB release against the baseline.

    python demo.py --release 11 --budget 50          # a release with a rare-branch regression
    python demo.py --release 0                       # an unchanged release (should pass)
    python build_corpus.py                           # run once first: builds corpus.npz

Pipeline: diff -> impact graph -> risk score -> tier & budget -> boundary-first scenario selection
          -> candidate-vs-baseline runs -> differential oracle -> GO / NO-GO + evidence."""
import argparse, json, os, numpy as np
from aebsim import *

CRIT = {"REQ-AEB-01 collision mitigation": 5, "REQ-AEB-02 no false activation": 4}   # team assumption; replace with HARA output
IMPACT = {  # changed function -> {requirement: graph distance}
    "ttc_trigger":     {"REQ-AEB-01 collision mitigation": 1, "REQ-AEB-02 no false activation": 1},
    "speed_gate":      {"REQ-AEB-01 collision mitigation": 1, "REQ-AEB-02 no false activation": 2},
    "brake_actuation": {"REQ-AEB-01 collision mitigation": 1},
    "sensor_filter":   {"REQ-AEB-01 collision mitigation": 2, "REQ-AEB-02 no false activation": 2},
    "lateral_gate":    {"REQ-AEB-02 no false activation": 1, "REQ-AEB-01 collision mitigation": 2},
    "track_mgmt":      {"REQ-AEB-02 no false activation": 1, "REQ-AEB-01 collision mitigation": 2},
}
TIERS = [(3.0, "Tier 0 (minutes)", 20), (7.0, "Tier 1 (hours)", 100), (1e9, "Tier 2 (days)", 500)]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--release", type=int, default=11, help="0 = unchanged; 1..12 = seeded regression id")
    ap.add_argument("--budget", type=int, default=None, help="override scenario-run budget")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default="evidence.json")
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed)
    if a.release == 0:
        label, func = "no functional change (refactor / HMI text)", None
        score, tier, budget = 0.0, "Tier 0 (minutes)", 20
    else:
        label, func = MUTANTS[a.release]
        score = sum(CRIT[r] / d for r, d in IMPACT[func].items())
        tier, budget = next((n, b) for lim, n, b in TIERS if score < lim)
    budget = a.budget or budget
    print(f"OTA diff        : {label}")
    print(f"changed function: {func}")
    if func: print("impact graph    : " + "; ".join(f"{r} (distance {d})" for r, d in IMPACT[func].items()))
    print(f"risk score      : {score:.1f}  ->  {tier}, budget {budget} scenario runs")
    D = np.load("corpus.npz"); CX, CS, CRG = D["X"], D["S"], D["rg"]
    pool = list(rng.permutation(np.where(((CRG >= 0) & (CRG < 1.5)) | ((CRG < 0) & (CRG > -2.0)))[0]))
    fails = []; n_run = 0; diverged = 0
    for k in range(budget):
        if k % 10 in (3, 6, 9) or not pool:
            x = LO + (HI - LO) * rng.random(8); s = int(a.seed * 99991 + k); src = "fresh ODD sample"
        else:
            j = pool.pop(); x, s = CX[j], int(CS[j]); src = "corpus boundary replay"
        viol, rc, rg, fac, fag, div = evaluate2(x, a.release, s)
        n_run += 1; diverged += div
        if viol:
            fails.append(dict(run=n_run, source=src, seed=s, scenario=dict(zip(NAMES, [round(float(v), 3) for v in x]))))
            break   # first counterexample is enough for a NO-GO; remove to collect more
    verdict = "NO-GO" if fails else "GO"
    print(f"runs executed   : {n_run}   (behaviour differed from baseline in {diverged})")
    print(f"verdict         : {verdict}")
    if fails:
        print("counterexample  : run #%d from %s" % (fails[0]["run"], fails[0]["source"]))
        print("                  " + ", ".join(f"{k}={v}" for k, v in fails[0]["scenario"].items()))
    else:
        print("note            : GO means 'no regression found within this budget', not proof of absence.")
    json.dump(dict(release=a.release, diff=label, function=func, risk_score=score, tier=tier, budget=budget,
                   runs=n_run, verdict=verdict, counterexamples=fails), open(a.out, "w"), indent=2)
    print(f"evidence written: {a.out}")
if __name__ == "__main__": main()
