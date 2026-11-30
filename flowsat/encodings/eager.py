"""Eager (MTZ-style) cycle elimination: the local encoding plus order variables.

Each cell gets a binary order value o[v]. The first endpoint of each color is its source, with
o = 0. Every other cell picks a same-colored neighbor as its parent, with o[v] = o[parent] + 1.
Order strictly drops along parent links, so every cell reaches its color's source and stray
cycles cannot exist. On a valid solution o is the exact distance from the source, which makes
the model unique for each coloring.
"""

from __future__ import annotations

from dataclasses import dataclass

from flowsat.encodings.cnf import CNF
from flowsat.encodings.local import LocalEncoding, encode_local
from flowsat.puzzle import Cell, Coloring, Puzzle
from flowsat.solvers import SolveResult, make_backend


@dataclass
class EagerEncoding:
    puzzle: Puzzle
    cnf: CNF
    local: LocalEncoding
    bits: int
    order: dict[Cell, list[int]]  # o[v], least significant bit first
    inc: dict[Cell, list[int]]  # literals for o[v] + 1
    carry: dict[Cell, dict[int, int]]  # carry[v][j] = low j bits of o[v] are all 1, j >= 2
    parent: dict[tuple[Cell, Cell], int]  # (v, u) means u is v's parent

    def decode(self, true_vars: frozenset[int]) -> Coloring:
        return self.local.decode(true_vars)

    # blocking the color vars is enough, the order vars follow from the coloring
    def blocking_clause(self, coloring: Coloring) -> list[int]:
        return self.local.blocking_clause(coloring)

    # full model for a valid coloring, so tests can check the clauses without a solver
    def assignment(self, coloring: Coloring) -> set[int]:
        dist, pred = _path_order(self.puzzle, coloring)
        true_vars = {
            self.local.var((r, c), color)
            for r, row in enumerate(coloring)
            for c, color in enumerate(row)
        }
        for cell, d in dist.items():
            true_vars |= {v for i, v in enumerate(self.order[cell]) if d >> i & 1}
            if cell in self.inc:
                # bit 0 of inc is the literal -o[0], it needs no variable
                true_vars |= {v for i, v in enumerate(self.inc[cell]) if i and (d + 1) >> i & 1}
                # low j bits of d are all 1 exactly when 2^j divides d + 1
                true_vars |= {v for j, v in self.carry[cell].items() if (d + 1) % (1 << j) == 0}
        true_vars |= {var for (v, u), var in self.parent.items() if pred.get(v) == u}
        return true_vars

    def satisfied_by(self, coloring: Coloring) -> bool:
        return self.cnf.is_satisfied_by(self.assignment(coloring))


# distance from the source and predecessor of every cell, for a valid coloring
def _path_order(puzzle: Puzzle, coloring: Coloring) -> tuple[dict[Cell, int], dict[Cell, Cell]]:
    dist: dict[Cell, int] = {}
    pred: dict[Cell, Cell] = {}
    for color, (source, sink) in enumerate(puzzle.endpoints):
        prev, cell = None, source
        dist[cell] = 0
        while cell != sink:
            nxt = [
                nb
                for nb in puzzle.neighbors(cell)
                if nb != prev and coloring[nb[0]][nb[1]] == color
            ]
            if len(nxt) != 1 or nxt[0] in dist:
                raise ValueError(f"color {color} is not a simple path")
            prev, cell = cell, nxt[0]
            dist[cell], pred[cell] = dist[prev] + 1, prev
    if len(dist) != puzzle.num_cells:
        raise ValueError("some cells are not on any path")
    return dist, pred


def encode_eager(puzzle: Puzzle) -> EagerEncoding:
    local = encode_local(puzzle)
    cnf = local.cnf
    k = puzzle.num_colors
    owner = puzzle.endpoint_owner
    sources = {src for src, _ in puzzle.endpoints}
    sinks = {dst for _, dst in puzzle.endpoints}
    # largest order is num_cells - 1, and o + 1 must fit without overflow
    bits = puzzle.num_cells.bit_length()

    order = {cell: cnf.new_vars(bits) for cell in puzzle.cells()}
    for src in sources:
        for b in order[src]:
            cnf.add_clause([-b])

    # a sink never has a child, so it needs no incrementer
    inc: dict[Cell, list[int]] = {}
    carry: dict[Cell, dict[int, int]] = {}
    for cell in puzzle.cells():
        if cell in sinks:
            continue
        inc[cell], carry[cell] = _add_incrementer(cnf, order[cell])

    parent: dict[tuple[Cell, Cell], int] = {}
    for v in puzzle.cells():
        if v in sources:
            continue
        options = []
        for u in puzzle.neighbors(v):
            if u in sinks:
                continue
            if v in owner and u in owner and owner[u] != owner[v]:
                continue
            p = cnf.new_var()
            parent[(v, u)] = p
            options.append(p)
            for color in range(k):
                cnf.add_clause([-p, -local.var(v, color), local.var(u, color)])
            for ov, iu in zip(order[v], inc[u]):
                cnf.add_clause([-p, -ov, iu])
                cnf.add_clause([-p, ov, -iu])
        cnf.add_clause(options)

    return EagerEncoding(puzzle, cnf, local, bits, order, inc, carry, parent)


# ripple-carry o + 1, overflow forbidden; returns inc literals and carry vars
def _add_incrementer(cnf: CNF, o: list[int]) -> tuple[list[int], dict[int, int]]:
    inc = [-o[0]]
    carries: dict[int, int] = {}
    c = o[0]  # carry into bit 1
    for j in range(1, len(o)):
        s = cnf.new_var()
        # s <-> o[j] xor c
        cnf.add_clause([-s, o[j], c])
        cnf.add_clause([-s, -o[j], -c])
        cnf.add_clause([s, -o[j], c])
        cnf.add_clause([s, o[j], -c])
        inc.append(s)
        nc = cnf.new_var()
        # nc <-> o[j] and c
        cnf.add_clause([-nc, o[j]])
        cnf.add_clause([-nc, c])
        cnf.add_clause([nc, -o[j], -c])
        carries[j + 1] = nc
        c = nc
    cnf.add_clause([-c])
    return inc, carries


# solve the eager encoding once, any model is a valid solution
def solve_eager(
    puzzle: Puzzle, *, backend: str = "z3", seed: int = 0, timeout_s: float | None = 60.0
) -> tuple[Coloring | None, SolveResult]:
    enc = encode_eager(puzzle)
    result = make_backend(backend, enc.cnf, seed=seed, timeout_s=timeout_s).solve()
    coloring = enc.decode(result.true_vars) if result.true_vars is not None else None
    return coloring, result
