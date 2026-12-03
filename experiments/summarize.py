"""Medians and timeout counts from a benchmark csv: python -m experiments.summarize results.csv"""

from __future__ import annotations

import csv
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any


def _style(puzzle: str) -> str:
    return next((s for s in ("sparse", "dense") if f"_{s}_" in puzzle), "other")


# one row per size, style, query, strategy and backend, timeouts count as infinitely slow
def summarize(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    groups: dict[tuple, list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        key = (int(r["rows"]), _style(r["puzzle"]), r["query"], r["strategy"], r["backend"])
        groups[key].append(r)
    out = []
    for key, rs in sorted(groups.items()):
        ran = [r for r in rs if r["status"] != "skipped"]
        times = [float("inf") if r["status"] == "unknown" else float(r["solve_s"]) for r in ran]
        size, style, query, strategy, backend = key
        out.append(
            {
                "size": size,
                "style": style,
                "query": query,
                "strategy": strategy,
                "backend": backend,
                "runs": len(ran),
                "timeouts": sum(r["status"] == "unknown" for r in ran),
                "skipped": len(rs) - len(ran),
                "median_s": statistics.median(times) if times else "",
                "max_iterations": max((int(r["iterations"]) for r in ran), default=""),
                "total_cuts": sum(int(r["cuts"]) for r in ran),
                "invalid": sum(r["valid"] == "False" for r in ran),
            }
        )
    return out


def main() -> None:
    with Path(sys.argv[1]).open(newline="", encoding="utf-8") as f:
        summary = summarize(list(csv.DictReader(f)))
    if not summary:
        raise SystemExit("no rows in that file")
    writer = csv.DictWriter(sys.stdout, list(summary[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(summary)


if __name__ == "__main__":
    main()
