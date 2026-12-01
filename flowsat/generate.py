"""Random puzzle generation.

1. A random Hamiltonian path: start from a boustrophedon snake and apply backbite moves.
2. Cut it into flows at the fewest points that make every flow an induced path.
3. Relax: random moves that keep the solution valid (shift a cell from one flow's end to an
   adjacent flow's end, merge two flows that meet end to end, split a long flow).
4. The puzzle is the flow endpoints; the coloring is a known solution.
"""

from __future__ import annotations

import random
import string
from dataclasses import dataclass

from flowsat.encodings.eager import encode_eager
from flowsat.puzzle import Cell, Coloring, Puzzle
from flowsat.solvers import make_backend

Path = list[Cell]

LABELS = string.ascii_uppercase + string.ascii_lowercase + string.digits


@dataclass(frozen=True)
class GenConfig:
    mix: float = 3.0  # backbite moves per cell
    relax: float = 150.0  # relax steps per cell
    min_len: int = 3  # shortest flow, in cells
    num_colors: int | None = None  # target, None lets the relax step merge freely


def _neighbors(rows: int, cols: int, cell: Cell) -> list[Cell]:
    r, c = cell
    out = [(r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)]
    return [(a, b) for a, b in out if 0 <= a < rows and 0 <= b < cols]


# boustrophedon path, along rows or columns
def snake(rows: int, cols: int, by_cols: bool = False) -> Path:
    if by_cols:
        return [(r if c % 2 == 0 else rows - 1 - r, c) for c in range(cols) for r in range(rows)]
    return [(r, c if r % 2 == 0 else cols - 1 - c) for r in range(rows) for c in range(cols)]


# backbite: join one end to a grid neighbor and reverse the part after that neighbor
def random_hamiltonian_path(rows: int, cols: int, rng: random.Random, moves: int) -> Path:
    path = snake(rows, cols, by_cols=rng.random() < 0.5)
    if len(path) < 3:
        return path
    pos = {cell: i for i, cell in enumerate(path)}
    n = len(path)
    for _ in range(moves):
        if rng.random() < 0.5:
            path.reverse()
            pos = {cell: n - 1 - i for cell, i in pos.items()}
        end = path[-1]
        options = [u for u in _neighbors(rows, cols, end) if pos[u] != n - 2]
        if not options:
            continue
        i = pos[rng.choice(options)]
        path[i + 1 :] = path[i + 1 :][::-1]
        for j in range(i + 1, n):
            pos[path[j]] = j
    return path


# fewest cuts so no flow touches itself: every chord (i, j) needs a cut between i and j
def split_induced(path: Path, rows: int, cols: int) -> list[Path]:
    pos = {cell: i for i, cell in enumerate(path)}
    chords = sorted(
        {
            (pos[v], pos[u])
            for v in path
            for u in _neighbors(rows, cols, v)
            if pos[u] > pos[v] + 1
        },
        key=lambda ch: ch[1],
    )
    cuts: list[int] = []  # a cut at t splits between t and t + 1
    for i, j in chords:
        if not cuts or cuts[-1] < i:
            cuts.append(j - 1)
    flows, start = [], 0
    for t in cuts:
        flows.append(path[start : t + 1])
        start = t + 1
    flows.append(path[start:])
    return flows


class _Flows:
    def __init__(self, flows: list[Path], rows: int, cols: int) -> None:
        self.rows, self.cols = rows, cols
        self.flows: dict[int, Path] = {i: list(f) for i, f in enumerate(flows)}
        self.owner = {cell: i for i, f in self.flows.items() for cell in f}

    def nbrs(self, cell: Cell) -> list[Cell]:
        return _neighbors(self.rows, self.cols, cell)

    def touches_only_at(self, cells: Path, flow: int, a: Cell, b: Cell) -> bool:
        return all(
            self.owner[w] != flow or (v == b and w == a) for v in cells for w in self.nbrs(v)
        )

    # one relax move from a random flow end a into the neighboring flow end b
    def step(self, rng: random.Random, min_len: int, target: int | None) -> None:
        i = rng.choice(list(self.flows))
        flow = self.flows[i]
        at_tail = rng.random() < 0.5
        a = flow[-1] if at_tail else flow[0]
        b = rng.choice(self.nbrs(a))
        j = self.owner[b]
        other = self.flows[j]
        if j == i or b not in (other[0], other[-1]):
            return
        if target is None or len(self.flows) > target:
            if self.touches_only_at(other, i, a, b):
                self._merge(i, j, at_tail, b)
                return
        if len(other) <= min_len or not self.touches_only_at([b], i, a, b):
            return
        other.remove(b)
        if at_tail:
            flow.append(b)
        else:
            flow.insert(0, b)
        self.owner[b] = i

    def _merge(self, i: int, j: int, at_tail: bool, b: Cell) -> None:
        other = self.flows.pop(j)
        if other[0] != b:
            other.reverse()
        flow = self.flows[i]
        self.flows[i] = flow + other if at_tail else other[::-1] + flow
        for cell in other:
            self.owner[cell] = i

    # cut a random long flow in two, both halves stay induced
    def split(self, rng: random.Random, min_len: int) -> bool:
        long = [i for i, f in self.flows.items() if len(f) >= 2 * min_len]
        if not long:
            return False
        i = rng.choice(long)
        flow = self.flows[i]
        t = rng.randint(min_len, len(flow) - min_len)
        new = max(self.flows) + 1
        self.flows[i], self.flows[new] = flow[:t], flow[t:]
        for cell in flow[t:]:
            self.owner[cell] = new
        return True


# random solved grid as a list of flows
def random_flows(
    rows: int, cols: int, rng: random.Random, cfg: GenConfig = GenConfig()
) -> list[Path]:
    n = rows * cols
    # relaxing rarely leaves a flow shorter than min_len, then start over
    while True:
        path = random_hamiltonian_path(rows, cols, rng, int(cfg.mix * n))
        state = _Flows(split_induced(path, rows, cols), rows, cols)
        for _ in range(int(cfg.relax * n)):
            state.step(rng, cfg.min_len, cfg.num_colors)
        if cfg.num_colors is not None:
            while len(state.flows) < cfg.num_colors and state.split(rng, cfg.min_len):
                pass
        flows = list(state.flows.values())
        if all(len(f) >= max(cfg.min_len, 2) for f in flows):
            return flows


# puzzle and its known solution, colors numbered by first endpoint in row-major order
def puzzle_from_flows(
    flows: list[Path], rows: int, cols: int, name: str = ""
) -> tuple[Puzzle, Coloring]:
    ends = [tuple(sorted((f[0], f[-1]))) for f in flows]
    order = sorted(range(len(flows)), key=lambda i: ends[i][0])
    labels = [LABELS[i] if i < len(LABELS) else f"c{i}" for i in range(len(flows))]
    puzzle = Puzzle(rows, cols, tuple(ends[i] for i in order), tuple(labels), name)
    coloring = [[-1] * cols for _ in range(rows)]
    for color, i in enumerate(order):
        for r, c in flows[i]:
            coloring[r][c] = color
    return puzzle, coloring


def generate(
    rows: int, cols: int, seed: int, cfg: GenConfig = GenConfig(), name: str = ""
) -> tuple[Puzzle, Coloring]:
    rng = random.Random(seed)
    flows = random_flows(rows, cols, rng, cfg)
    return puzzle_from_flows(flows, rows, cols, name or f"gen_{rows}x{cols}_s{seed}")


# solve, block, solve again: unique iff the second call is UNSAT, None on timeout
def is_unique(
    puzzle: Puzzle, *, backend: str = "pysat", timeout_s: float | None = 60.0
) -> bool | None:
    enc = encode_eager(puzzle)
    solver = make_backend(backend, enc.cnf, timeout_s=timeout_s)
    first = solver.solve()
    if first.true_vars is None:
        return False if first.status == "unsat" else None
    solver.add_clause(enc.blocking_clause(enc.decode(first.true_vars)))
    second = solver.solve()
    return {"unsat": True, "sat": False}.get(second.status)


# rejection sampling: next seeds until a uniquely solvable puzzle comes out
def generate_unique(
    rows: int,
    cols: int,
    seed: int,
    cfg: GenConfig = GenConfig(),
    *,
    max_tries: int = 1000,
    backend: str = "pysat",
    timeout_s: float | None = 60.0,
) -> tuple[Puzzle, Coloring, int]:
    for attempt in range(max_tries):
        puzzle, solution = generate(rows, cols, seed + attempt, cfg)
        if is_unique(puzzle, backend=backend, timeout_s=timeout_s):
            return puzzle, solution, attempt + 1
    raise RuntimeError(f"no unique {rows}x{cols} puzzle in {max_tries} tries")
