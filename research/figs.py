import json, numpy as np, matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from aebsim import *
plt.rcParams.update({"font.family": "Carlito", "font.size": 11, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": "#6B7280", "axes.labelcolor": "#14213D", "xtick.color": "#374151", "ytick.color": "#374151"})
BLUE, RED, GREY = "#2437D6", "#D64545", "#9CA3AF"
ev = json.load(open("ev_11.json")); sc = ev["counterexamples"][0]
x = np.array([sc["scenario"][n] for n in NAMES]); seed = sc["seed"]
b = sim_trace(x, 0, seed); c = sim_trace(x, 11, seed)
print("baseline", sim(x, 0, seed)); print("candidate", sim(x, 11, seed))
dt = 0.02
fig, ax = plt.subplots(2, 1, figsize=(6.4, 4.1), sharex=True, gridspec_kw={"height_ratios": [1.15, 1]})
tb = np.arange(len(b[0])) * dt; tc = np.arange(len(c[0])) * dt
ax[0].plot(tb, b[1], color=BLUE, lw=2.2, label="Baseline release"); ax[0].plot(tc, c[1], color=RED, lw=2.2, label="Candidate (regression)")
ax[0].axhline(0, color="#111827", lw=1); ax[0].set_ylabel("Gap to lead vehicle (m)")
ax[0].annotate("Candidate hits at 12 km/h", xy=(tc[-1], c[1][-1]), xytext=(0.3, 3.0), color=RED, fontsize=10.5,
               arrowprops=dict(arrowstyle="->", color=RED))
ax[0].legend(frameon=False, loc="upper right", fontsize=10)
ax[1].plot(tb, b[0] * 3.6, color=BLUE, lw=2.2); ax[1].plot(tc, c[0] * 3.6, color=RED, lw=2.2)
ax[1].plot(tb, b[3] * 3.6, color=GREY, lw=1.6, ls="--"); ax[1].text(0.05, b[3][0] * 3.6 + 3, "lead vehicle speed", color="#6B7280", fontsize=10)
ax[1].set_ylabel("Ego speed (km/h)"); ax[1].set_xlabel("Time (s)")
fig.tight_layout(); fig.savefig("fig/counterexample.png", dpi=220); print("ok")
