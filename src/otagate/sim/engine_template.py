"""Numba-jitted simulation engine template.

This template is concatenated with firmware/aeb/controller.py to create
a release-specific engine module compiled by Numba.
"""

# The following template string wraps controller functions with njit(cache=True)
# in the generated module scope, and defines the simulate function.

ENGINE_TEMPLATE_CODE = '''
import numpy as np
from numba import njit

# Wrap pure controller functions with njit(cache=True) in module scope
range_measure = njit(cache=True)(range_measure)
filter_rate = njit(cache=True)(filter_rate)
track_after_dropout = njit(cache=True)(track_after_dropout)
track_valid = njit(cache=True)(track_valid)
closing_basis = njit(cache=True)(closing_basis)
required_decel = njit(cache=True)(required_decel)
base_trigger = njit(cache=True)(base_trigger)
adjust_trigger = njit(cache=True)(adjust_trigger)
speed_gate = njit(cache=True)(speed_gate)
in_path = njit(cache=True)(in_path)
release_early = njit(cache=True)(release_early)
brake_command = njit(cache=True)(brake_command)

@njit(cache=True)
def simulate(x, role, seed):
    """Run simulation with the compiled controller or as coasting reference.

    Parameters
    ----------
    x : np.ndarray
        8-dimensional scenario vector: [v0, gap0, vl_frac, a_lead, mu, lat, sigma, p_drop]
    role : int
        0 = active controller, -1 = AEB disabled (coasting reference)
    seed : int
        RNG noise seed for sensor noise and dropout

    Returns
    -------
    tuple
        (min_gap, collided, impact, peak, m_trig, m_gate, m_lat)
    """
    np.random.seed(seed)
    dt = 0.02
    v0 = x[0] / 3.6
    gap = x[1]
    vl = x[2] * v0
    al = x[3]
    mu = x[4]
    lat = x[5]
    sig = x[6]
    pdrop = x[7]

    overlap = abs(lat) < 1.8
    ve = v0

    # Decision margins initialized to sentinel high values
    m_trig = 1e3
    m_gate = 1e3
    m_lat = abs(lat - LAT_TH)

    gap_est = gap
    vc_f = v0 - vl
    hold = 0
    track = True
    brake_on = False

    nd = int(DELAY_STEPS)
    buf = np.zeros(nd)
    decel = 0.0
    peak = 0.0
    min_gap = 1e3 if not overlap else gap
    collided = 0
    impact = 0.0
    nsteps = 600

    for k in range(nsteps):
        t = k * dt

        # Sensor update at 25 Hz (every 2nd step)
        if k % 2 == 0:
            if np.random.random() < pdrop:
                hold += 1
                track = track_after_dropout(track)
            else:
                g = gap + sig * np.random.randn()
                g = range_measure(g)
                r = (ve - vl) + 3.0 * sig * np.random.randn()
                gap_est = g
                vc_f = filter_rate(vc_f, r)
                hold = 0
                track = True
        else:
            gap_est -= vc_f * dt

        if not track_valid(hold, dt):
            track = False

        # Controller decision
        cmd = 0.0
        if role != -1:
            inpath = in_path(lat)
            gate = speed_gate(ve)

            if vc_f > 0.5:
                basis = closing_basis(ve, vc_f)
                a_req = required_decel(basis, gap_est)
            else:
                a_req = 0.0

            trig = base_trigger(mu)

            # Record baseline decision margins before any situational trigger adjustment
            if (not brake_on) and gate and inpath and track and (vc_f > 0.5):
                m_trig = min(m_trig, abs(a_req - trig) / trig)
            if not brake_on:
                m_gate = min(m_gate, abs(ve - GATE_LO), abs(ve - GATE_HI))

            # Apply candidate trigger adjustment
            trig = adjust_trigger(trig, mu, ve, vc_f)

            if gate and inpath and track and (a_req > trig):
                brake_on = True

            if brake_on:
                if (ve < 0.1) or (vc_f <= 0.0):
                    brake_on = False
                brake_on = release_early(brake_on, a_req)
                if not track:
                    brake_on = False

            if brake_on:
                cmd = brake_command(mu)

        # Actuator: transport delay buffer + jerk limit
        out = buf[0]
        for j in range(nd - 1):
            buf[j] = buf[j + 1]
        buf[nd - 1] = cmd

        step = JERK * dt
        decel += min(max(out - decel, -step), step)
        decel = min(decel, mu * 9.81)
        peak = max(peak, decel)

        # Plant dynamics
        ve = max(0.0, ve - decel * dt)
        if t >= 1.0:
            vl = max(0.0, vl - al * dt)
        gap += (vl - ve) * dt

        if overlap:
            if gap < min_gap:
                min_gap = gap
            if gap <= 0.0:
                collided = 1
                impact = ve - vl
                if impact < 0.0:
                    impact = 0.0
                break
        else:
            if gap < -10.0:
                break

        if ve <= 0.0 and vl <= 0.0 and t > 2.0:
            break

    return min_gap, collided, impact, peak, m_trig, m_gate, m_lat

@njit(cache=True)
def simulate_trace(x, role, seed):
    """Run simulation recording step-by-step state arrays."""
    np.random.seed(seed)
    dt = 0.02
    v0 = x[0] / 3.6
    gap = x[1]
    vl = x[2] * v0
    al = x[3]
    mu = x[4]
    lat = x[5]
    sig = x[6]
    pdrop = x[7]

    overlap = abs(lat) < 1.8
    ve = v0

    m_trig = 1e3
    m_gate = 1e3
    m_lat = abs(lat - LAT_TH)

    gap_est = gap
    vc_f = v0 - vl
    hold = 0
    track = True
    brake_on = False

    nd = int(DELAY_STEPS)
    buf = np.zeros(nd)
    decel = 0.0
    peak = 0.0
    min_gap = 1e3 if not overlap else gap
    collided = 0
    impact = 0.0
    nsteps = 600

    ego_x = 0.0
    lead_x = gap

    t_arr = np.zeros(nsteps, dtype=np.float64)
    ego_x_arr = np.zeros(nsteps, dtype=np.float64)
    lead_x_arr = np.zeros(nsteps, dtype=np.float64)
    ego_v_arr = np.zeros(nsteps, dtype=np.float64)
    lead_v_arr = np.zeros(nsteps, dtype=np.float64)
    gap_arr = np.zeros(nsteps, dtype=np.float64)
    cmd_arr = np.zeros(nsteps, dtype=np.float64)
    decel_arr = np.zeros(nsteps, dtype=np.float64)
    brake_arr = np.zeros(nsteps, dtype=np.bool_)
    areq_arr = np.zeros(nsteps, dtype=np.float64)
    track_arr = np.zeros(nsteps, dtype=np.bool_)
    n = 0

    for k in range(nsteps):
        t = k * dt

        # Sensor update at 25 Hz (every 2nd step)
        if k % 2 == 0:
            if np.random.random() < pdrop:
                hold += 1
                track = track_after_dropout(track)
            else:
                g = gap + sig * np.random.randn()
                g = range_measure(g)
                r = (ve - vl) + 3.0 * sig * np.random.randn()
                gap_est = g
                vc_f = filter_rate(vc_f, r)
                hold = 0
                track = True
        else:
            gap_est -= vc_f * dt

        if not track_valid(hold, dt):
            track = False

        # Controller decision
        cmd = 0.0
        a_req = 0.0
        if role != -1:
            inpath = in_path(lat)
            gate = speed_gate(ve)

            if vc_f > 0.5:
                basis = closing_basis(ve, vc_f)
                a_req = required_decel(basis, gap_est)
            else:
                a_req = 0.0

            trig = base_trigger(mu)

            if (not brake_on) and gate and inpath and track and (vc_f > 0.5):
                m_trig = min(m_trig, abs(a_req - trig) / trig)
            if not brake_on:
                m_gate = min(m_gate, abs(ve - GATE_LO), abs(ve - GATE_HI))

            trig = adjust_trigger(trig, mu, ve, vc_f)

            if gate and inpath and track and (a_req > trig):
                brake_on = True

            if brake_on:
                if (ve < 0.1) or (vc_f <= 0.0):
                    brake_on = False
                brake_on = release_early(brake_on, a_req)
                if not track:
                    brake_on = False

            if brake_on:
                cmd = brake_command(mu)

        # Actuator: transport delay buffer + jerk limit
        out = buf[0]
        for j in range(nd - 1):
            buf[j] = buf[j + 1]
        buf[nd - 1] = cmd

        step = JERK * dt
        decel += min(max(out - decel, -step), step)
        decel = min(decel, mu * 9.81)
        peak = max(peak, decel)

        # Plant dynamics
        ve = max(0.0, ve - decel * dt)
        if t >= 1.0:
            vl = max(0.0, vl - al * dt)
        gap += (vl - ve) * dt
        ego_x += ve * dt
        lead_x += vl * dt

        t_arr[k] = t
        ego_x_arr[k] = ego_x
        lead_x_arr[k] = lead_x
        ego_v_arr[k] = ve
        lead_v_arr[k] = vl
        gap_arr[k] = gap
        cmd_arr[k] = cmd
        decel_arr[k] = decel
        brake_arr[k] = brake_on
        areq_arr[k] = a_req
        track_arr[k] = track
        n = k + 1

        if overlap:
            if gap < min_gap:
                min_gap = gap
            if gap <= 0.0:
                collided = 1
                impact = ve - vl
                if impact < 0.0:
                    impact = 0.0
                break
        else:
            if gap < -10.0:
                break

        if ve <= 0.0 and vl <= 0.0 and t > 2.0:
            break

    return (
        t_arr[:n],
        ego_x_arr[:n],
        lead_x_arr[:n],
        ego_v_arr[:n],
        lead_v_arr[:n],
        gap_arr[:n],
        cmd_arr[:n],
        decel_arr[:n],
        brake_arr[:n],
        areq_arr[:n],
        track_arr[:n],
        min_gap,
        float(collided),
        impact,
        peak,
    )
'''
