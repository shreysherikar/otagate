# OTA safety gate: runnable proof of concept

Kinematic AEB simulator (not CARLA) with 12 seeded regressions, a differential oracle, and four ways of spending a fixed run budget.

    pip install numpy scipy scikit-learn numba joblib pandas matplotlib
    python build_corpus.py                 # builds corpus.npz (6,000 baseline scenarios)
    python demo.py --release 0             # unchanged release -> GO
    python demo.py --release 11            # rare-branch regression -> NO-GO + evidence.json
    python experiment.py && python analyze.py   # reproduces the validation slides (about 1 minute)
    python figs.py                         # counterexample plot (needs ev_11.json from demo)

Limits: simplified AEB model, 12 hand-seeded faults, 40 repeats. Results show the method behaves sensibly; they do not certify a production ECU.
