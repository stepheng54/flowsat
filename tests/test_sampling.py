from pathlib import Path

import pytest

from experiments.sampling import key, score, seeded_samples, tiled, uniformity, write_cnf, wsl_path
from flowsat.encodings.eager import encode_eager
from flowsat.solvers import enumerate_colorings


# copies do not interact, so m copies have 2^m solutions
@pytest.mark.parametrize("m", [1, 2, 3])
def test_tiled_puzzle_has_two_to_the_m_solutions(m):
    found, done = enumerate_colorings(encode_eager(tiled(m)), backend="pysat", timeout_s=None)
    assert done and len({key(c) for c in found}) == 2**m


def test_uniformity_separates_even_from_skewed_counts():
    assert uniformity([50, 52, 48, 50], seed=0)[1] > 0.5
    assert uniformity([90, 10, 50, 50], seed=0)[1] < 0.001


def test_score_counts_every_solution_and_flags_invalid_samples():
    puzzle = tiled(1)
    found, _ = enumerate_colorings(encode_eager(puzzle), backend="pysat", timeout_s=None)
    broken = [row[:] for row in found[0]]
    r, c = next(cell for cell in puzzle.cells() if cell not in puzzle.endpoint_owner)
    broken[r][c] = (broken[r][c] + 1) % puzzle.num_colors
    s = score(puzzle, {key(c) for c in found}, [found[0], found[0], broken], seed=0)
    assert (s["samples"], s["invalid"], s["distinct"], s["max_min_ratio"]) == (3, 1, 1, "inf")


def test_seeded_samples_are_valid_solutions():
    enc = encode_eager(tiled(1))
    found, _ = enumerate_colorings(enc, backend="pysat", timeout_s=None)
    assert {key(c) for c in seeded_samples(enc, 3, 0)} <= {key(c) for c in found}


def test_cnf_file_names_the_color_vars_as_sampling_set(tmp_path):
    enc = encode_eager(tiled(1))
    write_cnf(enc, tmp_path / "t.cnf")
    first, second = (tmp_path / "t.cnf").read_text(encoding="utf-8").splitlines()[:2]
    assert first.split()[2:] == [*map(str, range(1, enc.local.num_color_vars + 1)), "0"]
    assert second == f"p cnf {enc.cnf.num_vars} {enc.cnf.num_clauses}"


def test_wsl_path():
    assert wsl_path(Path("C:/Users/x/data/a b.cnf")) == "/mnt/c/Users/x/data/a b.cnf"
