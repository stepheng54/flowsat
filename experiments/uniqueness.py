"""Uniqueness rate and generation cost: python -m experiments.uniqueness --out results.csv

Generates puzzles per size and style, solves each, blocks the solution and solves again (eager,
pysat). A puzzle is unique if the second query is UNSAT, and unknown if either query timed out.
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from experiments.bench import machine_info, run
from experiments.make_sets import STYLES
from flowsat.generate import generate

SIZES = (5, 6, 7, 8, 10, 12, 15, 20)
FIELDS = "size style seed colors outcome gen_s build_s solve_s unique_s".split()
OUTCOMES = {"unsat": "unique", "sat": "multiple"}


# one puzzle, as a csv row
def check(size: int, style: str, seed: int, timeout_s: float) -> dict[str, Any]:
    t0 = time.perf_counter()
    puzzle, _ = generate(size, size, seed, STYLES[style])
    gen_s = time.perf_counter() - t0
    first, second = run(puzzle, "uniqueness", "eager", "pysat", 0, timeout_s)
    # generated puzzles have a solution by construction
    if first["status"] == "unsat" or False in (first["valid"], second.get("valid")):
        raise RuntimeError(f"wrong solver answer on {puzzle.name} {style}")
    return {
        "size": size,
        "style": style,
        "seed": seed,
        "colors": puzzle.num_colors,
        "outcome": OUTCOMES.get(second["status"], "unknown"),
        "gen_s": round(gen_s, 4),
        "build_s": first["build_s"],
        "solve_s": first["solve_s"],
        "unique_s": second.get("solve_s", ""),
    }


# one row per size and style, an unknown puzzle is a reject for the rate and the cost
def summarize(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        groups[int(r["size"]), r["style"]].append(r)
    out = []
    for (size, style), rs in sorted(groups.items()):
        count = {o: sum(r["outcome"] == o for r in rs) for o in ("unique", "multiple", "unknown")}
        cost = sum(
            float(r[key] or 0) for r in rs for key in ("gen_s", "build_s", "solve_s", "unique_s")
        )
        out.append(
            {
                "size": size,
                "style": style,
                "puzzles": len(rs),
                **count,
                "rate": round(count["unique"] / len(rs), 3),
                "median_colors": statistics.median(int(r["colors"]) for r in rs),
                "median_gen_s": round(statistics.median(float(r["gen_s"]) for r in rs), 4),
                "s_per_unique": round(cost / count["unique"], 3) if count["unique"] else "",
            }
        )
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sizes", nargs="+", type=int, default=list(SIZES))
    ap.add_argument("--count", type=int, default=50)
    # rerun chosen puzzles, e.g. the unknown ones with a longer --timeout
    ap.add_argument("--styles", nargs="+", choices=sorted(STYLES), default=list(STYLES))
    ap.add_argument("--seeds", nargs="+", type=int, help="instead of 0 to count - 1")
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)

    if args.out.exists():
        raise SystemExit(f"{args.out} already exists, use a new --out")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    seeds = args.seeds if args.seeds is not None else list(range(args.count))
    meta = {"timeout_s": args.timeout, "styles": args.styles, "seeds": seeds, **machine_info()}
    meta_path = args.out.with_suffix(".meta.json")
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    rows = []
    with args.out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        for size in args.sizes:
            for style in args.styles:
                for seed in seeds:
                    rows.append(check(size, style, seed, args.timeout))
                    writer.writerow(rows[-1])
                    f.flush()
                print(summarize(rows[-len(seeds) :])[0], flush=True)


if __name__ == "__main__":
    main()
