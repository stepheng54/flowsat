import csv
import json

import pytest

from experiments.bench import FIELDS, STRATEGIES, main, run
from experiments.summarize import summarize
from flowsat.generate import generate
from flowsat.puzzle import save_puzzle
from flowsat.solvers import BACKENDS
from tests.instances import STRAY_4X4


@pytest.mark.parametrize("backend", sorted(BACKENDS))
@pytest.mark.parametrize("strategy", sorted(STRATEGIES))
def test_run_solves_then_checks_uniqueness(strategy, backend):
    puzzle, _ = generate(5, 5, 0)
    first, second = run(puzzle, "small", strategy, backend, 0, 30.0)
    assert (first["status"], first["valid"]) == ("sat", True)
    assert second["status"] == "unsat"
    assert set(first) == set(FIELDS)


@pytest.mark.parametrize("strategy", sorted(STRATEGIES))
def test_unsolvable_puzzle_skips_uniqueness(strategy):
    first, second = run(STRAY_4X4.puzzle, "small", strategy, "pysat", 0, 30.0)
    assert first["status"] == "unsat"
    assert second["status"] == "skipped"


def test_main_writes_resumes_and_records_versions(tmp_path):
    (tmp_path / "small").mkdir()
    puzzle, _ = generate(5, 5, 1, name="gen_5x5_dense_s1")
    save_puzzle(tmp_path / "small" / "gen_5x5_dense_s1.json", puzzle)
    out = tmp_path / "out.csv"
    args = ["--sets", "small", "--reps", "1", "--data", str(tmp_path), "--out", str(out)]
    main(args)
    before = out.read_text(encoding="utf-8")
    main(args)
    assert out.read_text(encoding="utf-8") == before
    with out.open(newline="", encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == 8
    meta = json.loads(out.with_suffix(".meta.json").read_text(encoding="utf-8"))
    assert meta["timeout_s"] == 60.0 and "z3" in meta["versions"]
    with pytest.raises(SystemExit):
        main([*args, "--timeout", "5"])


def _row(status, solve_s):
    return {
        "rows": "5",
        "puzzle": "gen_5x5_sparse_s0",
        "query": "solve",
        "strategy": "lazy",
        "backend": "z3",
        "status": status,
        "solve_s": solve_s,
        "iterations": "1",
        "cuts": "0",
        "valid": "",
    }


def test_summary_counts_timeouts_as_slowest():
    (s,) = summarize([_row("sat", "1.0"), _row("unknown", "60.0"), _row("unknown", "60.0")])
    assert (s["runs"], s["timeouts"], s["median_s"]) == (3, 2, float("inf"))
