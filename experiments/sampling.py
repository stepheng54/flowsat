"""Uniform sampling of valid solutions: python -m experiments.sampling --out results.csv

UniGen samples the eager CNF over the color variables. The eager encoding has one model per valid
solution, so uniform models mean uniform solutions. The baseline is one Z3 solve per random seed.

Test puzzles are m copies of one generated 2-solution puzzle side by side, so they have 2^m
solutions, which are enumerated exactly. UniGen runs inside WSL (no Windows build of pyunigen).
"""

from __future__ import annotations

import argparse
import csv
import json
import shlex
import subprocess
import time
from collections import Counter
from pathlib import Path, PureWindowsPath
from typing import Any

import numpy as np

from experiments.bench import machine_info
from experiments.make_sets import STYLES
from flowsat.encodings.eager import EagerEncoding, encode_eager
from flowsat.generate import generate
from flowsat.puzzle import Coloring, Puzzle
from flowsat.solvers import enumerate_colorings, make_backend
from flowsat.validate import validate

ROOT = Path(__file__).resolve().parent.parent
BASE = (8, 8, 32, "dense")  # size, seed and style of a generated puzzle with exactly 2 solutions
WSL_PYTHON = "~/unigen-env/bin/python"
FIELDS = (
    "copies solutions sampler seed samples invalid distinct chi2 p_value max_min_ratio "
    "unigen_count time_s"
).split()

Key = tuple[tuple[int, ...], ...]


# m copies of the base puzzle side by side, every copy with its own colors
def tiled(m: int) -> Puzzle:
    rows, cols, seed, style = BASE
    base, _ = generate(rows, cols, seed, STYLES[style])
    ends = [
        tuple((r, c + cols * i) for r, c in pair) for i in range(m) for pair in base.endpoints
    ]
    return Puzzle(rows, cols * m, tuple(ends), tuple(f"c{j}" for j in range(len(ends))), f"tiled_{m}")


def key(coloring: Coloring) -> Key:
    return tuple(map(tuple, coloring))


def wsl_path(path: Path) -> str:
    p = PureWindowsPath(path.resolve())
    return "/mnt/" + p.drive[0].lower() + "/" + "/".join(p.parts[1:])


# dimacs with the color vars as the sampling set
def write_cnf(enc: EagerEncoding, path: Path) -> None:
    ind = " ".join(map(str, range(1, enc.local.num_color_vars + 1)))
    path.write_text(f"c ind {ind} 0\n" + enc.cnf.to_dimacs(), encoding="utf-8")


def _wsl(cmd: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["wsl", "-d", "Ubuntu", "-e", "bash", "-lc", cmd], capture_output=True, text=True, check=True
    )


def unigen_version(python: str = WSL_PYTHON) -> str:
    return _wsl(f"{python} -c 'import pyunigen; print(pyunigen.__version__)'").stdout.strip()


# samples as colorings, plus unigen's own estimate of the solution count
def unigen_samples(
    enc: EagerEncoding, num: int, seed: int, work: Path, python: str = WSL_PYTHON
) -> tuple[list[Coloring], int, float]:
    cnf, out = work / f"{enc.puzzle.name}.cnf", work / f"{enc.puzzle.name}_s{seed}.json"
    write_cnf(enc, cnf)
    script = wsl_path(ROOT / "experiments" / "unigen_sample.py")
    args = " ".join(shlex.quote(a) for a in (script, wsl_path(cnf), wsl_path(out), str(num), str(seed)))
    _wsl(f"{python} {args}")
    res = json.loads(out.read_text(encoding="utf-8"))
    colorings = [enc.decode(frozenset(lit for lit in s if lit > 0)) for s in res["samples"]]
    return colorings, res["cells"] * 2 ** res["hashes"], res["time_s"]


# one fresh solver per seed, the solution it finds first
def seeded_samples(enc: EagerEncoding, num: int, seed: int, backend: str = "z3") -> list[Coloring]:
    out = []
    for s in range(seed * num, (seed + 1) * num):
        result = make_backend(backend, enc.cnf, seed=s).solve()
        if result.true_vars is None:
            raise RuntimeError(f"{backend} returned {result.status} on a solvable puzzle")
        out.append(enc.decode(result.true_vars))
    return out


# chi-square against uniform, p-value by simulating uniform draws (no scipy)
def uniformity(counts: list[int], seed: int, sims: int = 20_000) -> tuple[float, float]:
    k, n = len(counts), sum(counts)
    expected = n / k
    chi2 = float(sum((c - expected) ** 2 for c in counts) / expected)
    draws = np.random.default_rng(seed).multinomial(n, [1 / k] * k, size=sims)
    sim = ((draws - expected) ** 2).sum(axis=1) / expected
    return chi2, float((1 + np.sum(sim >= chi2)) / (sims + 1))


def score(
    puzzle: Puzzle, solutions: set[Key], samples: list[Coloring], seed: int
) -> dict[str, Any]:
    valid = [c for c in samples if validate(puzzle, c)]
    invalid = len(samples) - len(valid)
    hits = Counter(key(c) for c in valid)
    if set(hits) - solutions:
        raise RuntimeError("valid sample outside the enumerated solutions")
    counts = [hits[s] for s in solutions]
    chi2, p = uniformity(counts, seed)
    return {
        "samples": len(samples),
        "invalid": invalid,
        "distinct": len(hits),
        "chi2": round(chi2, 3),
        "p_value": round(p, 5),
        "max_min_ratio": round(max(counts) / min(counts), 3) if min(counts) else "inf",
    }


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--copies", nargs="+", type=int, default=[1, 2, 3, 4, 5, 6])
    ap.add_argument("--per-solution", type=int, default=20, help="unigen samples per solution")
    ap.add_argument("--baseline-per-solution", type=int, default=10)
    ap.add_argument("--baseline-max-copies", type=int, default=3, help="z3 is slow per sample")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--wsl-python", default=WSL_PYTHON)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    if args.out.exists():
        raise SystemExit(f"{args.out} already exists, use a new --out")
    work = args.out.parent / (args.out.stem + "_work")
    work.mkdir(parents=True, exist_ok=True)
    meta = {**vars(args), "out": str(args.out), "base": BASE, **machine_info()}
    meta["versions"]["pyunigen"] = unigen_version(args.wsl_python)
    args.out.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    with args.out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, FIELDS, restval="")
        writer.writeheader()
        for m in args.copies:
            puzzle = tiled(m)
            enc = encode_eager(puzzle)
            found, done = enumerate_colorings(enc, backend="pysat", limit=10_000, timeout_s=None)
            if not done:
                raise SystemExit(f"could not enumerate {puzzle.name}")
            solutions = {key(c) for c in found}
            base = {"copies": m, "solutions": len(solutions)}
            for rep in range(args.reps):
                num = args.per_solution * len(solutions)
                samples, estimate, t = unigen_samples(enc, num, rep + 1, work, args.wsl_python)
                row = {**base, "sampler": "unigen", "seed": rep + 1, "unigen_count": estimate}
                writer.writerow({**row, **score(puzzle, solutions, samples, rep), "time_s": round(t, 3)})
                if m <= args.baseline_max_copies:
                    num = args.baseline_per_solution * len(solutions)
                    t0 = time.perf_counter()
                    samples = seeded_samples(enc, num, rep)
                    t = time.perf_counter() - t0
                    row = {**base, "sampler": "z3-seeds", "seed": rep}
                    writer.writerow({**row, **score(puzzle, solutions, samples, rep), "time_s": round(t, 3)})
                f.flush()
                print(puzzle.name, len(solutions), "solutions, rep", rep, flush=True)


if __name__ == "__main__":
    main()
