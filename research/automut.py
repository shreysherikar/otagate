"""Automatically generated mutants: every controller constant scaled by fixed factors (no hand picking).
Mutants are screened with 20,000 random scenarios; those almost never failing are treated as equivalent and excluded."""
import numpy as np, json
from aebsim import *
FACTORS = {0: (0.5, 1.5, 2.0), 1: (0.4, 0.6, 0.8), 2: (0.2, 2.0), 3: (0.6, 1.4, 1.8), 4: (0.5, 2.0, 3.0), 5: (0.85, 0.92, 0.97),
           6: (0.6, 1.6), 7: (0.0, 3.0, 5.0), 8: (0.2, 3.0), 9: (2.0, 3.0), 10: (0.2, 0.5)}
NAMES_CP = ["trigger threshold", "brake demand", "filter alpha", "lateral limit", "gate low", "gate high", "grip factor", "gap offset", "track hold", "brake delay", "jerk limit"]
def all_mutants():
    out = []
    for k, fs in FACTORS.items():
        for f in fs:
            cp = DEFAULT_CP.copy(); cp[k] = round(cp[k] * f) if k == 9 else cp[k] * f
            out.append(dict(idx=k, factor=f, cp=cp.tolist(), func=CP_FUNC[k], label=f"{NAMES_CP[k]} x{f:g}"))
    return out
if __name__ == "__main__":
    rng = np.random.default_rng(2024); n = 20000
    X = LO + (HI - LO) * rng.random((n, 8)); res = []
    for m in all_mutants():
        cp = np.array(m["cp"]); k = sum(evaluate_cp(X[i], cp, i)[0] for i in range(n))
        m["screen_rate"] = k / n; res.append(m)
        print(f"{m['label']:28s} {m['func']:16s} {k/n:8.4%}")
    json.dump(res, open("automut_screen.json", "w"))
    keep = [m for m in res if m["screen_rate"] >= 0.0002]
    print("kept", len(keep), "of", len(res), "| rare (<1%):", sum(m["screen_rate"] < 0.01 for m in keep))
