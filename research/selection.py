"""Diff-aware scenario selection from the stored baseline corpus."""
import numpy as np
FUNCS = ["ttc_trigger", "speed_gate", "lateral_gate", "sensor_filter", "track_mgmt", "brake_actuation"]
def collision_boundary(D):
    rg = D["rg"]; return np.where(((rg >= 0) & (rg < 1.5)) | ((rg < 0) & (rg > -2.0)))[0]
def fragile(D, func, q=0.10):
    """Scenarios where the baseline's decision made by `func` was closest to flipping."""
    if func == "ttc_trigger":
        v = D["m_trig"]; ok = v < 999; thr = np.quantile(v[ok], q); return np.where(ok & (v <= thr))[0]
    if func == "speed_gate": v = D["m_gate"]; return np.where(v <= np.quantile(v, q))[0]
    if func == "lateral_gate": v = D["m_lat"]; return np.where(v <= np.quantile(v, q))[0]
    if func in ("sensor_filter", "track_mgmt"): v = D["stress"]; return np.where(v >= np.quantile(v, 1 - q))[0]
    return collision_boundary(D)       # brake_actuation: collision margin
def diff_pool(D, func, mode="union"):
    f = fragile(D, func); b = collision_boundary(D)
    if mode == "func": return f
    if mode == "union": return np.unique(np.concatenate([f, b]))
    if mode == "thin":                    # fragile decision AND thin collision margin, fallback to fragile
        t = np.where(D["rg"] < 8.0)[0]; both = np.intersect1d(f, t); return both if len(both) >= 60 else f
    raise ValueError(mode)
def wrong_func(func):
    return FUNCS[(FUNCS.index(func) + 1) % len(FUNCS)]

REACH_KIND = {"ttc_trigger": 0, "brake_actuation": 1, "track_mgmt": 2, "speed_gate": 3, "lateral_gate": 3, "sensor_filter": 3}

def false_activation_pool(D, q=0.25):
    """Scenarios where coasting would have been safe (so any hard braking is a false activation) and the baseline's trigger decision was
    closest to flipping: the places where an update is most likely to start braking when it should not."""
    safe = D["safe"] > 0.5; v = D["m_trig"]; ok = safe & (v < 999)
    if ok.sum() < 20: return np.where(safe)[0]
    return np.where(ok & (v <= np.quantile(v[ok], q)))[0]
def slot(k):
    """Schedule of 10 runs: 7 near-miss replays (REQ-01), 2 false-activation probes (REQ-02), 1 fresh sample."""
    r = k % 10
    return "fresh" if r == 9 else ("fa" if r in (3, 6) else "nm")
