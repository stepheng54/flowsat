import pytest

from flowsat.bruteforce import solve_all
from flowsat.encodings.lazy import cycle_cuts, solve_lazy, stray_cycles
from flowsat.encodings.local import encode_local
from flowsat.solvers import BACKENDS, enumerate_colorings
from flowsat.validate import validate
from tests.instances import ALL, APP_LARGE, SOLVABLE, STRAY, STRAY_4X4

NAMES = sorted(BACKENDS)


@pytest.mark.parametrize("ex", SOLVABLE, ids=lambda e: e.name)
def test_no_stray_cycles_in_solutions(ex):
    assert stray_cycles(ex.puzzle, ex.coloring(ex.solution)) == []


def test_finds_the_4x4_stray_cycle():
    ex = STRAY_4X4
    a = ex.puzzle.labels.index("A")
    assert stray_cycles(ex.puzzle, ex.coloring(ex.stray_model)) == [
        (a, frozenset({(0, 0), (0, 1), (1, 0), (1, 1)}))
    ]


@pytest.mark.parametrize("ex", STRAY, ids=lambda e: e.name)
def test_cuts_reject_the_stray_model(ex):
    enc = encode_local(ex.puzzle)
    model = ex.coloring(ex.stray_model)
    true_vars = enc.assignment(model)
    cuts = [cut for _c, cells in stray_cycles(ex.puzzle, model) for cut in cycle_cuts(enc, cells)]
    assert cuts
    assert not all(any((lit > 0) == (abs(lit) in true_vars) for lit in cut) for cut in cuts)


# every cut from every invalid local model must keep all real solutions
@pytest.mark.parametrize("ex", ALL, ids=lambda e: e.name)
def test_cuts_are_sound(ex):
    enc = encode_local(ex.puzzle)
    models, _ = enumerate_colorings(enc, limit=5000)
    solutions = [enc.assignment(s) for s in solve_all(ex.puzzle)]
    for model in models:
        for _color, cells in stray_cycles(ex.puzzle, model):
            for cut in cycle_cuts(enc, cells):
                for sol in solutions:
                    assert any((lit > 0) == (abs(lit) in sol) for lit in cut)


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("ex", SOLVABLE + APP_LARGE, ids=lambda e: e.name)
def test_lazy_returns_valid_solution(ex, name):
    result = solve_lazy(ex.puzzle, backend=name)
    assert result.status == "sat"
    verdict = validate(ex.puzzle, result.coloring)
    assert verdict, verdict.reason
    assert result.iterations == len(result.solve_times) >= 1


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("ex", STRAY, ids=lambda e: e.name)
def test_lazy_proves_stray_instances_unsat(ex, name):
    result = solve_lazy(ex.puzzle, backend=name)
    assert result.status == "unsat"
    assert result.coloring is None
    assert result.iterations >= 2
    assert result.cuts > 0
