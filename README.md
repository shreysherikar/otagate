# OTA safety gate: runnable proof of concept

A kinematic AEB simulator (not CARLA) with a differential oracle (candidate vs previous release, plus a no-AEB coasting run),
12 hand-made faults, 26 automatically generated held-out faults, and several ways of spending a fixed run budget.

    pip install numpy scipy scikit-learn numba joblib pandas matplotlib
    python build_corpus.py          # corpus.npz: 6,000 baseline scenarios with decision margins
    python demo.py --release 0      # unchanged release -> GO
    python demo.py --release 11     # low-grip trigger regression -> NO-GO + ev_11.json
    python figs.py                  # counterexample plot from ev_11.json
    python automut.py               # screens the 26 generated faults
    python experiment.py && python analyze.py     # method comparison, CIs (about 2 minutes)
    python cover_report.py; python corpus_sensitivity.py; python stream.py   # coverage, corpus size, release stream

## What is measured
- Detection of 38 faults per method at equal run budgets, 40 repeats, bootstrap CIs over faults.
- Controls: wrong-diff (told the wrong function changed), near-miss-only, random, surrogate-guided search, fixed suite.
- Coverage per verdict: operating-domain cells, near-collision share, reach of changed code, false-activation checks.
- Release stream: tiered budgets vs fixed budgets.

## Honest findings
- Near-miss replay drives the gain. The wrong-diff control matches the real diff, so the diff sets the *budget*, not the scenario choice.
- Surrogate-guided search showed no gain over random at 8 inputs and 150 runs.
- False-activation (REQ-AEB-02) checks are thin (24% of runs). MC/DC is not measured.
- Simulator, baseline and hand-made faults are ours, so results show the method behaves sensibly; they do not certify a production ECU.
