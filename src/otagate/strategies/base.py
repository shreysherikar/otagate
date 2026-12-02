"""Incremental test scenario generation strategies for safety regression testing."""

from typing import Protocol

import numpy as np

from otagate.corpus.corpus import (
    HI,
    LO,
    REACH_KIND,
    Corpus,
    denorm,
    reached,
)
from otagate.sim.build import Engine
from otagate.sim.oracle import Judgement
from otagate.sim.scenario import Scenario
from otagate.strategies.catalogue import CATALOGUE

# Function to relevant dimensions mapping (for SearchStrategy)
FUNC_DIMS: dict[str, list[int]] = {
    "ttc_trigger": [0, 1, 2, 3, 4],
    "speed_gate": [0, 1, 2],
    "brake_actuation": [0, 1, 2, 3, 4],
    "sensor_filter": [0, 1, 2, 6, 7],
    "lateral_gate": [0, 1, 2, 5],
    "track_mgmt": [0, 1, 7, 6],
}


class Strategy(Protocol):
    """Incremental scenario proposal protocol."""

    name: str

    def propose(self) -> tuple[Scenario, int, str]:
        """Propose next (Scenario, noise_seed, source_label)."""
        ...

    def observe(self, judgement: Judgement) -> None:
        """Observe judgement outcome for feedback."""
        ...

    def exhausted(self) -> bool:
        """Whether strategy has exhausted its candidate pool or budget."""
        ...


class RandomStrategy:
    """Proposes uniformly distributed random scenarios over the ODD."""

    name = "random"

    def __init__(self, seed: int, mid: int, budget: int = 500):
        self.seed = seed
        self.mid = mid
        self.budget = budget
        self.rng = np.random.default_rng(seed * 1000 + mid)
        self.count = 0

    def propose(self) -> tuple[Scenario, int, str]:
        i = self.count
        u = self.rng.random(8)
        x = denorm(u)
        s = int(self.seed * 100003 + i * 7919 + self.mid)
        self.count += 1
        return Scenario.from_array(x), s, "random"

    def observe(self, judgement: Judgement) -> None:
        pass

    def exhausted(self) -> bool:
        return self.count >= self.budget


class SuiteStrategy:
    """Replays the fixed UN R152-style catalogue."""

    name = "suite"

    def __init__(self, budget: int = 500):
        self.catalogue = CATALOGUE
        self.budget = min(budget, len(self.catalogue))
        self.index = 0

    def propose(self) -> tuple[Scenario, int, str]:
        x = self.catalogue[self.index]
        s = 12345 + self.index
        self.index += 1
        return Scenario.from_array(x), s, "catalogue"

    def observe(self, judgement: Judgement) -> None:
        pass

    def exhausted(self) -> bool:
        return self.index >= self.budget


def schedule_slot(k: int) -> str:
    """Schedule across each 10-run block: 7 near-miss replays, 2 false-activation probes, 1 fresh."""
    r = k % 10
    if r == 9:
        return "fresh"
    if r in (3, 6):
        return "fa"
    return "nm"


class BoundaryStrategy:
    """Replays near-miss scenarios from corpus with boundary schedule."""

    name = "boundary"

    def __init__(self, corpus: Corpus, seed: int, mid: int, budget: int = 500):
        self.corpus = corpus
        self.seed = seed
        self.mid = mid
        self.budget = budget
        self.rng = np.random.default_rng(seed * 1000 + mid)
        self.count = 0

        # Legacy order:
        # pool = [j for j in rng.permutation(collision_boundary(Dz)) if reached(CX[j], int(CS[j]), 3)]
        # fpool = list(rng.permutation(false_activation_pool(Dz)))
        near_indices = self.corpus.collision_boundary()
        self.pool = [j for j in self.rng.permutation(near_indices)]
        fa_indices = self.corpus.false_activation_pool(q=0.25)
        self.fpool = list(self.rng.permutation(fa_indices))

    def propose(self) -> tuple[Scenario, int, str]:
        k = self.count
        sl = "fresh" if (k % 10 in (3, 6, 9)) else "nm"

        if sl == "fa" and self.fpool:
            idx = int(self.fpool.pop())
            sc_obj, s = self.corpus.get_scenario(idx)
            label = "false_activation"
        elif sl == "nm" and self.pool:
            idx = int(self.pool.pop())
            sc_obj, s = self.corpus.get_scenario(idx)
            label = "near_miss"
        else:
            u = self.rng.random(8)
            x = denorm(u)
            s = int(self.seed * 100003 + k * 7919 + self.mid)
            sc_obj = Scenario.from_array(x)
            label = "fresh"

        self.count += 1
        return sc_obj, s, label

    def observe(self, judgement: Judgement) -> None:
        pass

    def exhausted(self) -> bool:
        return self.count >= self.budget


class OursStrategy:
    """Prioritised scenario selection combining near-miss, false-activation, and reach-filtered fresh."""

    name = "ours"

    def __init__(
        self,
        corpus: Corpus,
        changed_block: str | None,
        seed: int,
        mid: int,
        budget: int = 500,
        corpus_limit: int | None = None,
        engine_baseline: Engine | None = None,
    ):
        self.corpus = corpus
        self.changed_block = changed_block
        self.seed = seed
        self.mid = mid
        self.budget = budget
        self.engine_baseline = engine_baseline
        self.rng = np.random.default_rng(seed * 1000 + mid)
        self.count = 0

        # Subsample corpus if corpus_limit is set (e.g. 1500)
        if corpus_limit is not None and corpus_limit < len(corpus):
            self.working_corpus = Corpus(
                X=corpus.X[:corpus_limit],
                S=corpus.S[:corpus_limit],
                rg=corpus.rg[:corpus_limit],
                m_trig=corpus.m_trig[:corpus_limit],
                m_gate=corpus.m_gate[:corpus_limit],
                m_lat=corpus.m_lat[:corpus_limit],
                stress=corpus.stress[:corpus_limit],
                fag=corpus.fag[:corpus_limit],
                safe=corpus.safe[:corpus_limit],
            )
        else:
            self.working_corpus = corpus

        self.kind = 3 if changed_block is None else REACH_KIND.get(changed_block, 3)

        near_indices = self.working_corpus.collision_boundary()
        # Filter near-miss pool by reach filter
        valid_near = [
            j
            for j in self.rng.permutation(near_indices)
            if reached(
                self.working_corpus.X[j],
                int(self.working_corpus.S[j]),
                self.kind,
                self.engine_baseline,
            )
        ]
        self.pool = valid_near

        fa_indices = self.working_corpus.false_activation_pool(q=0.25)
        self.fpool = list(self.rng.permutation(fa_indices))

    def propose(self) -> tuple[Scenario, int, str]:
        k = self.count
        sl = schedule_slot(k)

        if sl == "fa" and self.fpool:
            idx = int(self.fpool.pop())
            sc_obj, s = self.working_corpus.get_scenario(idx)
            label = "false_activation"
        elif sl == "nm" and self.pool:
            idx = int(self.pool.pop())
            sc_obj, s = self.working_corpus.get_scenario(idx)
            label = "near_miss"
        else:
            # Fresh sample rejected until passing reach filter
            while True:
                u = self.rng.random(8)
                x = denorm(u)
                s = int(self.seed * 100003 + k * 7919 + self.mid)
                if reached(x, s, self.kind, self.engine_baseline):
                    break
            sc_obj = Scenario.from_array(x)
            label = "fresh"

        self.count += 1
        return sc_obj, s, label

    def observe(self, judgement: Judgement) -> None:
        pass

    def exhausted(self) -> bool:
        return self.count >= self.budget


class SearchStrategy:
    """Active learning search with Sobol initialization and GP surrogate."""

    name = "search"

    def __init__(self, changed_block: str, seed: int, mid: int, budget: int = 150):
        self.changed_block = changed_block
        self.seed = seed
        self.mid = mid
        self.budget = budget
        self.rng = np.random.default_rng(seed * 1000 + mid)
        self.rel = FUNC_DIMS.get(changed_block, [0, 1, 2, 3, 4])

        self.history_X: list[np.ndarray] = []
        self.history_F: list[float] = []
        self.pending_queue: list[np.ndarray] = []
        self.count = 0

        # Initial Sobol design (20 points)
        from scipy.stats import qmc

        sobol = qmc.Sobol(d=len(self.rel), scramble=True, seed=int(seed * 31 + mid))
        sob_points = sobol.random(32)[:20]
        for k in range(20):
            u = self.rng.random(8)
            u[self.rel] = sob_points[k]
            self.pending_queue.append(denorm(u))

    def propose(self) -> tuple[Scenario, int, str]:
        if not self.pending_queue and self.count < self.budget:
            self._refill_queue()

        if self.pending_queue:
            x = self.pending_queue.pop(0)
        else:
            x = denorm(self.rng.random(8))

        s = int(self.seed * 100003 + self.count * 7919 + self.mid)
        self.count += 1
        self.history_X.append(x)
        return Scenario.from_array(x), s, "search"

    def observe(self, judgement: Judgement) -> None:
        # Compute surrogate failure-margin metric F matching legacy exactly:
        # min(rc if rg >= 0 else (rc - rg) + 1.0, (2.0 - fac) if fag <= 2.0 else 20.0)
        g = judgement.baseline
        c = judgement.candidate
        n = judgement.coast

        # Check overlap from current proposed scenario
        last_x = self.history_X[-1]
        overlap = abs(last_x[5]) < 1.8

        rg = 30.0
        rc = 30.0
        if overlap:
            rg = g.min_gap if not g.collided else -g.impact
            rc = c.min_gap if not c.collided else -c.impact

        safe_coast = (not n.collided) and (n.min_gap > 5.0 or not overlap)
        fac = c.peak_decel if safe_coast else 0.0
        fag = g.peak_decel if safe_coast else 0.0

        term1 = rc if rg >= 0.0 else (rc - rg) + 1.0
        term2 = (2.0 - fac) if fag <= 2.0 else 20.0
        f_val = float(min(term1, term2))
        self.history_F.append(f_val)

    def _refill_queue(self) -> None:
        from sklearn.gaussian_process import GaussianProcessRegressor
        from sklearn.gaussian_process.kernels import ConstantKernel as C
        from sklearn.gaussian_process.kernels import Matern, WhiteKernel

        U = (np.array(self.history_X) - LO) / (HI - LO)
        y = np.clip(np.array(self.history_F), -20.0, 20.0)

        kernel = C(1.0) * Matern(0.3, (0.05, 2.0), nu=2.5) + WhiteKernel(0.1, (1e-4, 1.0))
        gp = GaussianProcessRegressor(
            kernel=kernel,
            normalize_y=True,
            random_state=int(self.seed),
        )
        gp.fit(U, y)

        elite = U[np.argsort(y)[:5]]
        sc = np.full(8, 0.04)
        sc[self.rel] = 0.12

        cand = np.vstack(
            [
                np.clip(
                    elite[self.rng.integers(0, 5, 200)] + self.rng.normal(0, 1, (200, 8)) * sc,
                    0.0,
                    1.0,
                ),
                self.rng.random((200, 8)),
            ]
        )

        order = np.argsort(gp.predict(cand))
        nb = min(5, self.budget - len(self.history_X))
        nrand = round(nb * 0.4)
        picked: list[int] = []

        for j in order:
            if len(picked) >= nb - nrand:
                break
            if all(np.abs(cand[j] - cand[p]).max() > 0.02 for p in picked):
                picked.append(int(j))

        for j in picked:
            self.pending_queue.append(denorm(cand[j]))
        for _ in range(nrand):
            self.pending_queue.append(denorm(self.rng.random(8)))

    def exhausted(self) -> bool:
        return self.count >= self.budget
