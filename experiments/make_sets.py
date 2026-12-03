"""Writes the seeded benchmark puzzles: python -m experiments.make_sets"""

from __future__ import annotations

from pathlib import Path

from flowsat.generate import GenConfig, generate
from flowsat.puzzle import save_puzzle

DATA = Path(__file__).resolve().parent.parent / "data"
SIZES = {"small": (5, 7, 10), "medium": (15, 20), "large": (25, 30, 40)}
STYLES = {"sparse": GenConfig(mix=0.5), "dense": GenConfig(mix=3.0)}
SEEDS = range(3)


def main() -> None:
    for group, sizes in SIZES.items():
        (DATA / group).mkdir(parents=True, exist_ok=True)
        for n in sizes:
            for style, cfg in STYLES.items():
                for seed in SEEDS:
                    name = f"gen_{n}x{n}_{style}_s{seed}"
                    puzzle, _ = generate(n, n, seed, cfg, name)
                    save_puzzle(DATA / group / f"{name}.json", puzzle)
                    print(name, puzzle.num_colors, "colors")


if __name__ == "__main__":
    main()
