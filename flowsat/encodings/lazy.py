"""Lazy (DFJ-style) cycle elimination: the local encoding plus cuts added in a CEGAR loop.

A stray component of a local model has every cell at degree 2, so it induces a cycle. No valid
solution can make that cell set one color, which gives one cut clause per color.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from flowsat.encodings.local import LocalEncoding, encode_local
from flowsat.puzzle import Cell, Coloring, Puzzle
from flowsat.solvers import Backend, make_backend


# same-colored components that contain neither endpoint of their color
def stray_cycles(puzzle: Puzzle, coloring: Coloring) -> list[tuple[int, frozenset[Cell]]]:
    seen: set[Cell] = set()
    found: list[tuple[int, frozenset[Cell]]] = []
    for start in puzzle.cells():
        if start in seen:
            continue
        color = coloring[start[0]][start[1]]
        component = {start}
        stack = [start]
        while stack:
            cell = stack.pop()
            for nb in puzzle.neighbors(cell):
                if nb not in component and coloring[nb[0]][nb[1]] == color:
                    component.add(nb)
                    stack.append(nb)
        seen |= component
        if not component & set(puzzle.endpoints[color]):
            found.append((color, frozenset(component)))
    return found


# for each color, not every cell of the cycle has that color
def cycle_cuts(enc: LocalEncoding, cells: frozenset[Cell]) -> list[list[int]]:
    ordered = sorted(cells)
    return [[-enc.var(cell, color) for cell in ordered] for color in range(enc.puzzle.num_colors)]


@dataclass
class LazyResult:
    status: str
    coloring: Coloring | None
    iterations: int  # solver calls
    cuts: int  # cut clauses added
    time_s: float
    solve_times: list[float] = field(default_factory=list)


# CEGAR loop: solve, cut every stray cycle in the model, repeat until none are left
# time_s and the timeout cover the loop only, not building the formula
def run_cegar(enc: LocalEncoding, solver: Backend, timeout_s: float | None = 60.0) -> LazyResult:
    t0 = time.perf_counter()
    out = LazyResult("unknown", None, 0, 0, 0.0)
    while True:
        remaining = None if timeout_s is None else timeout_s - (time.perf_counter() - t0)
        if remaining is not None and remaining <= 0:
            break
        result = solver.solve(remaining)
        out.iterations += 1
        out.solve_times.append(result.time_s)
        if result.true_vars is None:
            out.status = result.status
            break
        coloring = enc.decode(result.true_vars)
        cycles = stray_cycles(enc.puzzle, coloring)
        if not cycles:
            out.status, out.coloring = "sat", coloring
            break
        for _color, cells in cycles:
            for cut in cycle_cuts(enc, cells):
                solver.add_clause(cut)
                out.cuts += 1
    out.time_s = time.perf_counter() - t0
    return out


def solve_lazy(
    puzzle: Puzzle, *, backend: str = "z3", seed: int = 0, timeout_s: float | None = 60.0
) -> LazyResult:
    enc = encode_local(puzzle)
    solver = make_backend(backend, enc.cnf, seed=seed, timeout_s=timeout_s)
    return run_cegar(enc, solver, timeout_s)
