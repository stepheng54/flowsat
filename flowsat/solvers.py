"""Solver backends"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Protocol, Sequence

import pysat
import z3
from pysat.solvers import Solver as PySATSolver

from flowsat.encodings.cnf import CNF
from flowsat.encodings.local import encode_local
from flowsat.puzzle import Coloring, Puzzle

# cadical in pysat has no interruptible solve, so timeouts would not work
DEFAULT_PYSAT_SOLVER = "glucose42"
# incremental sat engine, the default solver switches engines after the first call
Z3_LOGIC = "QF_FD"
Z3_NO_TIMEOUT_MS = 2**32 - 1


@dataclass
class SolveResult:
    status: str  # "sat", "unsat" or "unknown"
    true_vars: frozenset[int] | None
    time_s: float
    stats: dict[str, float] = field(default_factory=dict)


def solver_versions() -> dict[str, str]:
    return {
        "z3": z3.get_version_string(),
        "z3-logic": Z3_LOGIC,
        "python-sat": pysat.__version__,
        "pysat-solver": DEFAULT_PYSAT_SOLVER,
    }


class Backend(Protocol):
    name: str

    def add_clause(self, clause: Sequence[int]) -> None: ...

    def solve(self, timeout_s: float | None = None) -> SolveResult: ...


class Z3Backend:
    name = "z3"

    # clauses go in as one SMT-LIB string, building them through the python api is ~20x slower
    # own context, in a shared one the result depends on what was solved before
    def __init__(self, cnf: CNF, *, seed: int = 0, timeout_s: float | None = 60.0) -> None:
        z3.set_param("sat.random_seed", seed)
        z3.set_param("smt.random_seed", seed)
        self._solver = z3.SolverFor(Z3_LOGIC, ctx=z3.Context())
        self._timeout_s = timeout_s
        self._num_vars = 0
        self._prev_stats: dict[str, float] = {}
        self._load(cnf.clauses, cnf.num_vars)

    def _load(self, clauses: Sequence[Sequence[int]], num_vars: int) -> None:
        parts = [f"(declare-const x{i} Bool)" for i in range(self._num_vars + 1, num_vars + 1)]
        self._num_vars = max(self._num_vars, num_vars)
        parts.extend(f"(assert {_smt_clause(clause)})" for clause in clauses)
        if parts:
            self._solver.from_string("\n".join(parts))

    def add_clause(self, clause: Sequence[int]) -> None:
        self._load([clause], max((abs(lit) for lit in clause), default=0))

    # timeout_s, if given, overrides the constructor's timeout for this call
    def solve(self, timeout_s: float | None = None) -> SolveResult:
        limit = self._timeout_s if timeout_s is None else timeout_s
        ms = Z3_NO_TIMEOUT_MS if limit is None else max(1, int(limit * 1000))
        self._solver.set("timeout", ms)
        t0 = time.perf_counter()
        result = self._solver.check()
        elapsed = time.perf_counter() - t0
        stats = self._solve_stats()
        true_vars: frozenset[int] | None = None
        if result == z3.sat:
            model = self._solver.model()
            true_vars = frozenset(
                int(d.name()[1:]) for d in model.decls() if z3.is_true(model[d])
            )
        return SolveResult(status=str(result), true_vars=true_vars, time_s=elapsed, stats=stats)

    # z3 counters can carry over between calls, report the difference for this call
    def _solve_stats(self) -> dict[str, float]:
        st = self._solver.statistics()
        stats = {key: st.get_key_value(key) for key in st.keys()}
        for key, total in list(stats.items()):
            if key.endswith(("conflicts", "decisions")):
                prev = self._prev_stats.get(key, 0)
                self._prev_stats[key] = total
                stats[key] = total - prev if total >= prev else total
        return stats


def _smt_clause(clause: Sequence[int]) -> str:
    lits = [f"x{lit}" if lit > 0 else f"(not x{-lit})" for lit in clause]
    if not lits:
        return "false"
    return lits[0] if len(lits) == 1 else f"(or {' '.join(lits)})"


class PySATBackend:
    name = "pysat"

    # seed is accepted for a uniform interface, the pysat solvers used here are deterministic
    def __init__(
        self,
        cnf: CNF,
        *,
        seed: int = 0,
        timeout_s: float | None = 60.0,
        solver: str = DEFAULT_PYSAT_SOLVER,
    ) -> None:
        self.seed = seed
        self.solver_name = solver
        self._timeout_s = timeout_s
        self._num_vars = cnf.num_vars
        self._solver = PySATSolver(name=solver, bootstrap_with=cnf.clauses)
        self._prev_stats: dict[str, float] = {}

    def add_clause(self, clause: Sequence[int]) -> None:
        clause = list(clause)
        if clause:
            self._num_vars = max(self._num_vars, max(abs(lit) for lit in clause))
        self._solver.add_clause(clause)

    def solve(self, timeout_s: float | None = None) -> SolveResult:
        limit = self._timeout_s if timeout_s is None else timeout_s
        timer = None
        if limit is not None:
            timer = threading.Timer(max(limit, 0.0), self._solver.interrupt)
            timer.start()
        t0 = time.perf_counter()
        try:
            answer = self._solver.solve_limited(expect_interrupt=limit is not None)
        finally:
            elapsed = time.perf_counter() - t0
            if timer is not None:
                timer.cancel()
            self._solver.clear_interrupt()
        stats = self._solve_stats()
        if answer is None:
            return SolveResult("unknown", None, elapsed, stats)
        if not answer:
            return SolveResult("unsat", None, elapsed, stats)
        model = self._solver.get_model() or []
        true_vars = frozenset(lit for lit in model if 0 < lit <= self._num_vars)
        return SolveResult("sat", true_vars, elapsed, stats)

    # accum_stats is cumulative, report the difference for this call
    def _solve_stats(self) -> dict[str, float]:
        total = dict(self._solver.accum_stats() or {})
        stats = {k: v - self._prev_stats.get(k, 0) for k, v in total.items()}
        self._prev_stats = total
        return stats

    def __del__(self) -> None:
        solver = getattr(self, "_solver", None)
        if solver is not None:
            solver.delete()


BACKENDS = {"z3": Z3Backend, "pysat": PySATBackend}


def make_backend(
    name: str, cnf: CNF, *, seed: int = 0, timeout_s: float | None = 60.0
) -> Backend:
    try:
        cls = BACKENDS[name]
    except KeyError:
        raise ValueError(f"unknown backend {name!r}, expected one of {sorted(BACKENDS)}") from None
    return cls(cnf, seed=seed, timeout_s=timeout_s)


# solve local encoding once, result may contain stray cycles
def solve_local(
    puzzle: Puzzle, *, backend: str = "z3", seed: int = 0, timeout_s: float | None = 60.0
) -> tuple[Coloring | None, SolveResult]:
    enc = encode_local(puzzle)
    result = make_backend(backend, enc.cnf, seed=seed, timeout_s=timeout_s).solve()
    coloring = enc.decode(result.true_vars) if result.true_vars is not None else None
    return coloring, result


class _Enumerable(Protocol):
    cnf: CNF

    def decode(self, true_vars: frozenset[int]) -> Coloring: ...

    def blocking_clause(self, coloring: Coloring) -> list[int]: ...


# models by solve-and-block, boolean is true if enumeration finished (hit UNSAT)
def enumerate_colorings(
    enc: _Enumerable,
    *,
    backend: str = "z3",
    limit: int = 10_000,
    seed: int = 0,
    timeout_s: float | None = 60.0,
) -> tuple[list[Coloring], bool]:
    solver = make_backend(backend, enc.cnf, seed=seed, timeout_s=timeout_s)
    colorings: list[Coloring] = []
    while len(colorings) < limit:
        result = solver.solve()
        if result.status == "unsat":
            return colorings, True
        if result.true_vars is None:
            raise RuntimeError(f"solver returned {result.status} during enumeration")
        coloring = enc.decode(result.true_vars)
        colorings.append(coloring)
        solver.add_clause(enc.blocking_clause(coloring))
    return colorings, False
