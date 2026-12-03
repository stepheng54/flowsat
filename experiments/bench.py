"""Lazy vs. eager benchmark: python -m experiments.bench --sets small --out results.csv

Each run solves a puzzle, then blocks that solution and solves again (the uniqueness query).
One CSV row per query. Rerunning with the same --out skips finished runs.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import subprocess
import time
from pathlib import Path
from typing import Any

from flowsat.encodings.eager import encode_eager
from flowsat.encodings.lazy import run_cegar
from flowsat.encodings.local import encode_local
from flowsat.puzzle import Coloring, Puzzle, load_puzzle
from flowsat.solvers import BACKENDS, Backend, SolveResult, make_backend, solver_versions
from flowsat.validate import validate

ROOT = Path(__file__).resolve().parent.parent
STRATEGIES = {"lazy": encode_local, "eager": encode_eager}
FIELDS = (
    "puzzle set rows cols colors strategy backend rep query status valid build_s solve_s "
    "iterations cuts num_vars num_clauses conflicts decisions"
).split()


# backend wrapper that totals conflicts and decisions over the calls in one query
class _Counted:
    def __init__(self, inner: Backend) -> None:
        self.inner = inner
        self.name = inner.name
        self.reset()

    def reset(self) -> None:
        self.totals: dict[str, float] = {"conflicts": 0, "decisions": 0}

    def add_clause(self, clause: list[int]) -> None:
        self.inner.add_clause(clause)

    # z3 prefixes the stat names when its sat core did the work
    def solve(self, timeout_s: float | None = None) -> SolveResult:
        result = self.inner.solve(timeout_s)
        for key in self.totals:
            self.totals[key] += result.stats.get(key, result.stats.get(f"sat {key}", 0))
        return result


# both queries of one run, as csv rows
def run(
    puzzle: Puzzle, group: str, strategy: str, backend: str, rep: int, timeout_s: float
) -> list[dict[str, Any]]:
    t0 = time.perf_counter()
    enc = STRATEGIES[strategy](puzzle)
    solver = _Counted(make_backend(backend, enc.cnf, seed=rep, timeout_s=timeout_s))
    build_s = time.perf_counter() - t0
    base = {
        "puzzle": puzzle.name,
        "set": group,
        "rows": puzzle.rows,
        "cols": puzzle.cols,
        "colors": puzzle.num_colors,
        "strategy": strategy,
        "backend": backend,
        "rep": rep,
        "build_s": round(build_s, 4),
        "num_vars": enc.cnf.num_vars,
        "num_clauses": enc.cnf.num_clauses,
    }

    def query(name: str) -> tuple[dict[str, Any], Coloring | None]:
        solver.reset()
        t = time.perf_counter()
        if strategy == "lazy":
            lazy = run_cegar(enc, solver, timeout_s)
            status, coloring = lazy.status, lazy.coloring
            iterations, cuts = lazy.iterations, lazy.cuts
        else:
            result = solver.solve(timeout_s)
            status, iterations, cuts = result.status, 1, 0
            coloring = enc.decode(result.true_vars) if result.true_vars is not None else None
        elapsed = time.perf_counter() - t
        row = {
            **base,
            "query": name,
            "status": status,
            "valid": "" if coloring is None else bool(validate(puzzle, coloring)),
            "solve_s": round(elapsed, 4),
            "iterations": iterations,
            "cuts": cuts,
            **solver.totals,
        }
        return row, coloring

    first, coloring = query("solve")
    if coloring is None:
        return [first, {**base, "query": "unique", "status": "skipped"}]
    solver.add_clause(enc.blocking_clause(coloring))
    second, _ = query("unique")
    return [first, second]


def machine_info() -> dict[str, Any]:
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    return {
        "versions": solver_versions(),
        "python": platform.python_version(),
        "os": platform.platform(),
        "cpu": platform.processor(),
        "cores": os.cpu_count(),
        "commit": head.stdout.strip(),
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sets", nargs="+", default=["small", "medium", "large"])
    ap.add_argument("--pattern", default="gen_*.json")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--data", type=Path, default=ROOT / "data")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    meta_path = args.out.with_suffix(".meta.json")
    meta = {"timeout_s": args.timeout, **machine_info()}
    done: set[tuple[str, ...]] = set()
    if args.out.exists():
        if json.loads(meta_path.read_text(encoding="utf-8")) != meta:
            raise SystemExit(f"{args.out} was made with other settings or code, use a new --out")
        with args.out.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["query"] == "unique":
                    done.add((r["puzzle"], r["strategy"], r["backend"], r["rep"]))
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    with args.out.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, FIELDS, restval="")
        if f.tell() == 0:
            writer.writeheader()
        for group in args.sets:
            for path in sorted((args.data / group).glob(args.pattern)):
                puzzle, _ = load_puzzle(path)
                for rep in range(args.reps):
                    for strategy in STRATEGIES:
                        for backend in BACKENDS:
                            if (puzzle.name, strategy, backend, str(rep)) in done:
                                continue
                            rows = run(puzzle, group, strategy, backend, rep, args.timeout)
                            writer.writerows(rows)
                            f.flush()
                            outcome = " ".join(f"{r['query']}={r['status']}" for r in rows)
                            print(puzzle.name, strategy, backend, rep, outcome, flush=True)


if __name__ == "__main__":
    main()
