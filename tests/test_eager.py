import pytest

from flowsat.bruteforce import solve_all
from flowsat.encodings.eager import encode_eager, solve_eager
from flowsat.solvers import BACKENDS, enumerate_colorings, make_backend
from flowsat.validate import validate
from tests.instances import ALL, APP, APP_LARGE, SOLVABLE, STRAY, STRAY_4X4

NAMES = sorted(BACKENDS)


@pytest.mark.parametrize("ex", SOLVABLE + APP, ids=lambda e: e.name)
def test_known_solutions_satisfy_encoding(ex):
    assert encode_eager(ex.puzzle).satisfied_by(ex.coloring(ex.solution))


@pytest.mark.parametrize("ex", STRAY, ids=lambda e: e.name)
def test_stray_model_cannot_be_extended(ex):
    with pytest.raises(ValueError):
        encode_eager(ex.puzzle).assignment(ex.coloring(ex.stray_model))


@pytest.mark.parametrize("ex", ALL, ids=lambda e: e.name)
def test_models_are_exactly_the_solutions(ex):
    models, exhausted = enumerate_colorings(encode_eager(ex.puzzle), backend="pysat", limit=5000)
    assert exhausted
    assert all(validate(ex.puzzle, m) for m in models)
    assert sorted(models) == sorted(solve_all(ex.puzzle))


# blocking every variable, not just colors, still gives one model per solution
@pytest.mark.parametrize("ex", ALL, ids=lambda e: e.name)
def test_one_full_model_per_solution(ex):
    enc = encode_eager(ex.puzzle)
    solver = make_backend("pysat", enc.cnf)
    count = 0
    while (result := solver.solve()).status == "sat":
        count += 1
        assert count <= 5000
        true_vars = result.true_vars
        solver.add_clause([-v if v in true_vars else v for v in range(1, enc.cnf.num_vars + 1)])
    assert result.status == "unsat"
    assert count == len(solve_all(ex.puzzle))


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("ex", STRAY, ids=lambda e: e.name)
def test_stray_instances_are_unsat(ex, name):
    coloring, result = solve_eager(ex.puzzle, backend=name)
    assert result.status == "unsat"
    assert coloring is None


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("ex", SOLVABLE + APP_LARGE, ids=lambda e: e.name)
def test_eager_returns_valid_solution(ex, name):
    coloring, result = solve_eager(ex.puzzle, backend=name)
    assert result.status == "sat"
    verdict = validate(ex.puzzle, coloring)
    assert verdict, verdict.reason


def test_order_width():
    enc = encode_eager(STRAY_4X4.puzzle)
    assert enc.bits == 5  # 16 cells, so o + 1 <= 16 needs 5 bits
