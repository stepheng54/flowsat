"""How far a puzzle falls to forced deductions, as a proxy for "perfect play".

Two levels, both on the eager CNF:
- propagation: unit propagation only, the moves the rules force directly
- probing: also try each remaining color for a cell, and rule it out if propagation then hits a
  contradiction, repeated until nothing changes (one-step lookahead)

A puzzle a person clears with one move per color should be fully forced at a low level.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pysat.solvers import Solver as PySATSolver

from flowsat.encodings.eager import encode_eager
from flowsat.puzzle import Cell, Puzzle
from flowsat.solvers import DEFAULT_PYSAT_SOLVER


@dataclass
class Deduction:
    free_cells: int  # cells that are not endpoints
    by_propagation: int  # free cells whose color propagation alone fixes
    by_probing: int  # free cells fixed once probing is added
    probe_rounds: int  # passes over the board, the last one changes nothing
    probes: int
    contradiction: bool  # deduction alone proved the puzzle unsolvable
    known: dict[Cell, int] = field(default_factory=dict)  # free cells fixed at the end

    @property
    def propagation_frac(self) -> float:
        return self.by_propagation / self.free_cells if self.free_cells else 1.0

    @property
    def probing_frac(self) -> float:
        return self.by_probing / self.free_cells if self.free_cells else 1.0


# units go in as assumptions, since pysat's propagate does not report root-level facts
def deduce(puzzle: Puzzle, *, probe: bool = True) -> Deduction:
    enc = encode_eager(puzzle)
    units = [c[0] for c in enc.cnf.clauses if len(c) == 1]
    solver = PySATSolver(
        name=DEFAULT_PYSAT_SOLVER, bootstrap_with=[c for c in enc.cnf.clauses if len(c) != 1]
    )
    owner = puzzle.endpoint_owner
    free = [cell for cell in puzzle.cells() if cell not in owner]
    k = puzzle.num_colors
    facts: set[int] = set(units)

    def propagate(extra: list[int]) -> bool:
        ok, lits = solver.propagate(assumptions=[*facts, *extra])
        if ok:
            facts.update(lits)
        return bool(ok)

    def known() -> dict[Cell, int]:
        return {
            cell: c for cell in free for c in range(k) if enc.local.var(cell, c) in facts
        }

    try:
        if not propagate([]):
            return Deduction(len(free), 0, 0, 0, 0, True)
        by_propagation = len(known())
        rounds = probes = 0
        changed = probe
        while changed:
            changed = False
            rounds += 1
            for cell in free:
                for c in range(k):
                    x = enc.local.var(cell, c)
                    if x in facts or -x in facts:
                        continue
                    probes += 1
                    ok, _ = solver.propagate(assumptions=[*facts, x])
                    if ok:
                        continue
                    facts.add(-x)
                    changed = True
                    if not propagate([]):
                        return Deduction(len(free), by_propagation, 0, rounds, probes, True)
        found = known()
        return Deduction(len(free), by_propagation, len(found), rounds, probes, False, found)
    finally:
        solver.delete()
