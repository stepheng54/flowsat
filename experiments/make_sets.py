"""Writes the seeded benchmark puzzles: python -m experiments.make_sets [--sets followup]"""

from __future__ import annotations

import argparse
from pathlib import Path

from flowsat.generate import GenConfig, generate
from flowsat.puzzle import save_puzzle

DATA = Path(__file__).resolve().parent.parent / "data"
STYLES = {"sparse": GenConfig(mix=0.5), "dense": GenConfig(mix=3.0)}
# sizes and seeds per set, followup adds more puzzles where the main run started timing out
SETS = {
    "small": ((5, 7, 10), range(3)),
    "medium": ((15, 20), range(3)),
    "large": ((25, 30, 40), range(3)),
    "followup": ((20, 22, 25), range(3, 13)),
}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sets", nargs="+", choices=list(SETS), default=list(SETS))
    args = ap.parse_args(argv)
    for group in args.sets:
        sizes, seeds = SETS[group]
        (DATA / group).mkdir(parents=True, exist_ok=True)
        for n in sizes:
            for style, cfg in STYLES.items():
                for seed in seeds:
                    name = f"gen_{n}x{n}_{style}_s{seed}"
                    puzzle, _ = generate(n, n, seed, cfg, name)
                    save_puzzle(DATA / group / f"{name}.json", puzzle)
                    print(name, puzzle.num_colors, "colors")


if __name__ == "__main__":
    main()
