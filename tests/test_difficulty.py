import pytest

from flowsat.difficulty import deduce
from flowsat.generate import generate
from flowsat.puzzle import Puzzle
from tests.instances import APP, SOLVABLE, STRAY

GENERATED = [generate(n, n, s) for n in (5, 8, 10) for s in range(3)]


def _check_against(puzzle, solution):
    d = deduce(puzzle)
    assert not d.contradiction
    assert d.free_cells == puzzle.num_cells - 2 * puzzle.num_colors
    assert d.by_propagation <= d.by_probing == len(d.known)
    for (r, c), color in d.known.items():
        assert solution[r][c] == color


@pytest.mark.parametrize("ex", SOLVABLE + APP, ids=lambda e: e.name)
def test_deductions_match_known_solutions(ex):
    _check_against(ex.puzzle, ex.coloring(ex.solution))


@pytest.mark.parametrize("i", range(len(GENERATED)))
def test_deductions_match_generated_solutions(i):
    _check_against(*GENERATED[i])


# both have no solution, so deduction must never claim to have filled the board
@pytest.mark.parametrize("ex", STRAY, ids=lambda e: e.name)
def test_stray_instances_never_look_solved(ex):
    d = deduce(ex.puzzle)
    assert d.contradiction or d.probing_frac < 1


def test_propagation_only():
    puzzle, _ = GENERATED[3]
    d = deduce(puzzle, probe=False)
    assert d.probe_rounds == d.probes == 0
    assert d.by_probing == d.by_propagation


def test_lanes_are_forced():
    d = deduce(Puzzle.from_strings(["A.A", "B.B", "C.C"]))
    assert d.propagation_frac == 1.0
    assert d.probes == 0
