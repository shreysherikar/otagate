"""Minimal longitudinal AEB simulator + seeded-regression (mutant) switch.
Not CARLA: a kinematic stand-in so the test-generation logic can be measured."""
import numpy as np
from numba import njit

# ODD dimensions: v0 km/h, gap0 m, lead-speed fraction, lead decel, mu, lateral offset, range noise, dropout prob
NAMES = ["v0", "gap0", "vl_frac", "a_lead", "mu", "lat", "sigma", "p_drop"]
LO = np.array([15.0, 15.0, 0.0, 0.0, 0.4, 0.0, 0.0, 0.0])
HI = np.array([60.0, 80.0, 1.1, 8.0, 1.0, 3.2, 0.4, 0.3])

# mutant id -> (label, changed function in the "diff")
MUTANTS = {
    1: ("Trigger threshold too late (4.0 -> 6.5 m/s2)", "ttc_trigger"),
    2: ("Required-decel uses ego speed, not closing speed", "ttc_trigger"),
    3: ("Speed gate upper bound 60 -> 50 km/h", "speed_gate"),
    4: ("Speed gate lower bound unit slip (10 m/s, not km/h)", "speed_gate"),
    5: ("Brake demand 9.0 -> 3.5 m/s2", "brake_actuation"),
    6: ("Rate filter too sluggish (alpha 0.35 -> 0.04)", "sensor_filter"),
    7: ("Lateral in-path limit 1.5 -> 2.6 m", "lateral_gate"),
    8: ("Brake released early (hysteresis bug)", "brake_actuation"),
    9: ("Range quantised to 2 m", "sensor_filter"),
    10: ("Track dropped on any missed update", "track_mgmt"),
    11: ("Low-grip, high-speed trigger floor (rare branch)", "ttc_trigger"),
    12: ("Speed gate upper bound 60 -> 56 km/h", "speed_gate"),
}
FUNC_DIMS = {  # ODD dimensions each changed function reads (from the impact graph)
    "ttc_trigger": [0, 1, 2, 3, 4],
    "speed_gate": [0, 1, 2],
    "brake_actuation": [0, 1, 2, 3, 4],
    "sensor_filter": [0, 1, 2, 6, 7],
    "lateral_gate": [0, 1, 2, 5],
    "track_mgmt": [0, 1, 7, 6],
}

@njit(cache=True)
def sim(x, mut, seed):
    """mut: 0 golden, 1..12 mutant, -1 AEB disabled (coasting). Returns min_gap, collided, impact_speed, peak_decel."""
    np.random.seed(seed)
    dt = 0.02
    v0 = x[0] / 3.6; gap = x[1]; vl = x[2] * v0; al = x[3]; mu = x[4]; lat = x[5]
    sig = x[6]; pdrop = x[7]
    overlap = abs(lat) < 1.8
    ve = v0
    # controller constants (golden)
    a_trig = 4.0; a_brake = 9.0; alpha = 0.35; lat_th = 1.5
    gate_lo = 10.0 / 3.6; gate_hi = 60.0 / 3.6
    if mut == 1: a_trig = 6.5
    if mut == 3: gate_hi = 50.0 / 3.6
    if mut == 4: gate_lo = 10.0
    if mut == 5: a_brake = 3.5
    if mut == 6: alpha = 0.04
    if mut == 7: lat_th = 2.6
    if mut == 12: gate_hi = 56.0 / 3.6
    gap_est = gap; vc_f = v0 - vl
    hold = 0; track = True
    brake_on = False
    nd = 7
    buf = np.zeros(nd)
    decel = 0.0; peak = 0.0
    min_gap = 1e3 if not overlap else gap
    collided = 0; impact = 0.0
    nsteps = 600
    for k in range(nsteps):
        t = k * dt
        # sensor update at 25 Hz
        if k % 2 == 0:
            if np.random.random() < pdrop:
                hold += 1
                if mut == 10: track = False
            else:
                g = gap + sig * np.random.randn()
                if mut == 9: g = np.round(g / 2.0) * 2.0
                r = (ve - vl) + 3.0 * sig * np.random.randn()
                gap_est = g; vc_f = alpha * r + (1 - alpha) * vc_f
                hold = 0; track = True
        else:
            gap_est -= vc_f * dt
        if hold * 2 * dt > 0.3: track = False
        # decision
        cmd = 0.0
        if mut != -1:
            inpath = abs(lat) < lat_th
            gate = (ve >= gate_lo) and (ve <= gate_hi)
            if vc_f > 0.5:
                base = ve if mut == 2 else vc_f
                a_req = base * base / (2.0 * max(gap_est - 1.0, 0.5))
            else:
                a_req = 0.0
            trig = min(a_trig, 0.5 * mu * 9.81)
            if mut == 11 and mu < 0.5 and ve > 45.0 / 3.6 and vc_f > 10.0:
                trig = max(trig, 3.0)
            if gate and inpath and track and a_req > trig:
                brake_on = True
            if brake_on:
                if ve < 0.1 or vc_f <= 0.0: brake_on = False
                if mut == 8 and a_req < 2.0: brake_on = False
                if not track: brake_on = False
            if brake_on: cmd = min(a_brake, mu * 9.81)
        # actuator: 0.15 s transport delay + jerk limit
        out = buf[0]
        for j in range(nd - 1): buf[j] = buf[j + 1]
        buf[nd - 1] = cmd
        step = 40.0 * dt
        decel += min(max(out - decel, -step), step)
        decel = min(decel, mu * 9.81)
        peak = max(peak, decel)
        # plant
        ve = max(0.0, ve - decel * dt)
        if t >= 1.0: vl = max(0.0, vl - al * dt)
        gap += (vl - ve) * dt
        if overlap:
            if gap < min_gap: min_gap = gap
            if gap <= 0.0:
                collided = 1; impact = ve - vl
                if impact < 0.0: impact = 0.0
                break
        else:
            if gap < -10.0: break
        if ve <= 0.0 and vl <= 0.0 and t > 2.0: break
    return min_gap, collided, impact, peak

@njit(cache=True)
def evaluate2(x, mut, seed):
    """Same oracle, but also returns components for the search objective:
    viol, rc, rg (collision robustness: min gap, or -impact), fa_c, fa_g, diverged."""
    g_gap, g_col, g_imp, g_peak = sim(x, 0, seed)
    c_gap, c_col, c_imp, c_peak = sim(x, mut, seed)
    n_gap, n_col, n_imp, n_peak = sim(x, -1, seed)
    overlap = abs(x[5]) < 1.8
    viol1 = 0
    rg = 30.0; rc = 30.0
    if overlap:
        rg = g_gap if g_col == 0 else -g_imp
        rc = c_gap if c_col == 0 else -c_imp
        if c_col == 1 and (g_col == 0 or c_imp > g_imp + 1.0): viol1 = 1
    safe_coast = (n_col == 0) and (n_gap > 5.0 or not overlap)
    fa_c = c_peak if safe_coast else 0.0
    fa_g = g_peak if safe_coast else 0.0
    viol2 = 1 if (fa_c > 2.0 and fa_g <= 2.0) else 0
    div = 1 if (abs(c_peak - g_peak) > 1e-6 or abs(c_gap - g_gap) > 1e-6) else 0
    return (1 if (viol1 or viol2) else 0), rc, rg, fa_c, fa_g, div


@njit(cache=True)
def sim_trace(x, mut, seed):
    """mut: 0 golden, 1..12 mutant, -1 AEB disabled (coasting). Returns min_gap, collided, impact_speed, peak_decel."""
    np.random.seed(seed)
    dt = 0.02
    v0 = x[0] / 3.6; gap = x[1]; vl = x[2] * v0; al = x[3]; mu = x[4]; lat = x[5]
    sig = x[6]; pdrop = x[7]
    overlap = abs(lat) < 1.8
    ve = v0
    # controller constants (golden)
    a_trig = 4.0; a_brake = 9.0; alpha = 0.35; lat_th = 1.5
    gate_lo = 10.0 / 3.6; gate_hi = 60.0 / 3.6
    if mut == 1: a_trig = 6.5
    if mut == 3: gate_hi = 50.0 / 3.6
    if mut == 4: gate_lo = 10.0
    if mut == 5: a_brake = 3.5
    if mut == 6: alpha = 0.04
    if mut == 7: lat_th = 2.6
    if mut == 12: gate_hi = 56.0 / 3.6
    gap_est = gap; vc_f = v0 - vl
    hold = 0; track = True
    brake_on = False
    nd = 7
    buf = np.zeros(nd)
    decel = 0.0; peak = 0.0
    min_gap = 1e3 if not overlap else gap
    collided = 0; impact = 0.0
    nsteps = 600
    TV = np.zeros(nsteps); TG = np.zeros(nsteps); TD = np.zeros(nsteps); TL = np.zeros(nsteps); n = 0
    for k in range(nsteps):
        t = k * dt
        # sensor update at 25 Hz
        if k % 2 == 0:
            if np.random.random() < pdrop:
                hold += 1
                if mut == 10: track = False
            else:
                g = gap + sig * np.random.randn()
                if mut == 9: g = np.round(g / 2.0) * 2.0
                r = (ve - vl) + 3.0 * sig * np.random.randn()
                gap_est = g; vc_f = alpha * r + (1 - alpha) * vc_f
                hold = 0; track = True
        else:
            gap_est -= vc_f * dt
        if hold * 2 * dt > 0.3: track = False
        # decision
        cmd = 0.0
        if mut != -1:
            inpath = abs(lat) < lat_th
            gate = (ve >= gate_lo) and (ve <= gate_hi)
            if vc_f > 0.5:
                base = ve if mut == 2 else vc_f
                a_req = base * base / (2.0 * max(gap_est - 1.0, 0.5))
            else:
                a_req = 0.0
            trig = min(a_trig, 0.5 * mu * 9.81)
            if mut == 11 and mu < 0.5 and ve > 45.0 / 3.6 and vc_f > 10.0:
                trig = max(trig, 3.0)
            if gate and inpath and track and a_req > trig:
                brake_on = True
            if brake_on:
                if ve < 0.1 or vc_f <= 0.0: brake_on = False
                if mut == 8 and a_req < 2.0: brake_on = False
                if not track: brake_on = False
            if brake_on: cmd = min(a_brake, mu * 9.81)
        # actuator: 0.15 s transport delay + jerk limit
        out = buf[0]
        for j in range(nd - 1): buf[j] = buf[j + 1]
        buf[nd - 1] = cmd
        step = 40.0 * dt
        decel += min(max(out - decel, -step), step)
        decel = min(decel, mu * 9.81)
        peak = max(peak, decel)
        # plant
        ve = max(0.0, ve - decel * dt)
        if t >= 1.0: vl = max(0.0, vl - al * dt)
        gap += (vl - ve) * dt
        TV[k] = ve; TG[k] = gap; TD[k] = decel; TL[k] = vl; n = k + 1
        if overlap:
            if gap < min_gap: min_gap = gap
            if gap <= 0.0:
                collided = 1; impact = ve - vl
                if impact < 0.0: impact = 0.0
                break
        else:
            if gap < -10.0: break
        if ve <= 0.0 and vl <= 0.0 and t > 2.0: break
    return TV[:n], TG[:n], TD[:n], TL[:n]


