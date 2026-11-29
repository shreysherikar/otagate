"""Autonomous Emergency Braking (AEB) Controller Logic.

This module implements the baseline AEB control logic in Numba-compatible Python.
All functions and constants belong to specific functional blocks documented in
config/blocks.yaml.
"""

# block: ttc_trigger
A_TRIG = 4.0
MU_K = 0.5
OFFSET = 1.0

# block: brake_actuation
A_BRAKE = 9.0
DELAY_STEPS = 7
JERK = 40.0

# block: sensor_filter
ALPHA = 0.35

# block: lateral_gate
LAT_TH = 1.5

# block: speed_gate
GATE_LO = 10.0 / 3.6
GATE_HI = 60.0 / 3.6

# block: track_mgmt
HOLD_MAX = 0.3


# block: sensor_filter
def range_measure(g):
    return g


def filter_rate(vc_f, r):
    return ALPHA * r + (1.0 - ALPHA) * vc_f


# block: track_mgmt
def track_after_dropout(track):
    return track


def track_valid(hold_steps, dt):
    return not (hold_steps * 2 * dt > HOLD_MAX)


# block: ttc_trigger
def closing_basis(ve, vc_f):
    return vc_f


def required_decel(basis, gap_est):
    return basis * basis / (2.0 * max(gap_est - OFFSET, 0.5))


def base_trigger(mu):
    return min(A_TRIG, MU_K * mu * 9.81)


def adjust_trigger(trig, mu, ve, vc_f):
    if mu < 0.5 and ve > 45.0 / 3.6 and vc_f > 10.0:
        return max(trig, 3.0)
    return trig


# block: speed_gate
def speed_gate(ve):
    return (ve >= GATE_LO) and (ve <= GATE_HI)


# block: lateral_gate
def in_path(lat):
    return abs(lat) < LAT_TH


# block: brake_actuation
def release_early(brake_on, a_req):
    return brake_on


def brake_command(mu):
    return min(A_BRAKE, mu * 9.81)
