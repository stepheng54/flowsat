import csv

import pytest

from experiments.make_sets import STYLES
from experiments.uniqueness import check, main, summarize
from flowsat.bruteforce import count_solutions
from flowsat.generate import generate


# the outcome must match counting every solution by brute force
@pytest.mark.parametrize("style", sorted(STYLES))
@pytest.mark.parametrize("seed", range(5))
def test_outcome_matches_brute_force(style, seed):
    puzzle, _ = generate(5, 5, seed, STYLES[style])
    expected = "unique" if count_solutions(puzzle) == 1 else "multiple"
    assert check(5, style, seed, 30.0)["outcome"] == expected


# a generated puzzle with a second valid solution
def test_puzzle_with_several_solutions():
    assert check(8, "dense", 32, 30.0)["outcome"] == "multiple"


def _row(outcome, gen_s):
    return {
        "size": "5",
        "style": "dense",
        "colors": "4",
        "outcome": outcome,
        "gen_s": gen_s,
        "build_s": "0",
        "solve_s": "0",
        "unique_s": "",
    }


def test_summary_charges_rejected_puzzles_to_the_unique_ones():
    rows = [("unique", "1"), ("unique", "1"), ("multiple", "1"), ("unknown", "3")]
    (s,) = summarize([_row(*r) for r in rows])
    assert (s["unique"], s["multiple"], s["unknown"]) == (2, 1, 1)
    assert (s["rate"], s["s_per_unique"]) == (0.5, 3.0)


def test_main_writes_rows_and_refuses_to_overwrite(tmp_path):
    args = ["--sizes", "5", "--count", "2", "--out", str(tmp_path / "u.csv")]
    main(args)
    with (tmp_path / "u.csv").open(newline="", encoding="utf-8") as f:
        assert [(r["style"], r["seed"]) for r in csv.DictReader(f)] == [
            (style, str(seed)) for style in STYLES for seed in range(2)
        ]
    assert (tmp_path / "u.meta.json").exists()
    with pytest.raises(SystemExit):
        main(args)


def test_main_reruns_chosen_seeds(tmp_path):
    out = tmp_path / "u.csv"
    main(["--sizes", "5", "--styles", "sparse", "--seeds", "3", "7", "--out", str(out)])
    with out.open(newline="", encoding="utf-8") as f:
        assert [(r["style"], r["seed"]) for r in csv.DictReader(f)] == [("sparse", "3"), ("sparse", "7")]
