import pytest
from pysat.examples.genhard import PHP

from flowsat.bruteforce import solve_all
from flowsat.encodings.cnf import CNF
from flowsat.encodings.eager import encode_eager
from flowsat.encodings.local import encode_local
from flowsat.generate import generate
from flowsat.solvers import BACKENDS, enumerate_colorings, make_backend, solve_local
from flowsat.validate import validate
from tests.instances import ALL, STRAY

NAMES = sorted(BACKENDS)


def _cnf(clauses, num_vars):
    cnf = CNF()
    cnf.new_vars(num_vars)
    for clause in clauses:
        cnf.add_clause(clause)
    return cnf


@pytest.mark.parametrize("name", NAMES)
def test_sat_model_satisfies_cnf(name):
    cnf = _cnf([[1, 2], [-1, 3], [-2, -3], [-3]], 3)
    result = make_backend(name, cnf).solve()
    assert result.status == "sat"
    assert cnf.is_satisfied_by(result.true_vars)
    assert result.true_vars == {2}


@pytest.mark.parametrize("name", NAMES)
def test_incremental_clauses(name):
    backend = make_backend(name, _cnf([[1, 2]], 2))
    assert backend.solve().status == "sat"
    backend.add_clause([-1])
    assert backend.solve().true_vars == {2}
    backend.add_clause([-2])
    assert backend.solve().status == "unsat"


@pytest.mark.parametrize("name", NAMES)
def test_empty_clause_is_unsat(name):
    backend = make_backend(name, _cnf([], 1))
    backend.add_clause([])
    assert backend.solve().status == "unsat"


def test_unknown_backend():
    with pytest.raises(ValueError):
        make_backend("nope", CNF())


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("ex", STRAY, ids=lambda e: e.name)
def test_local_returns_stray_cycle(ex, name):
    coloring, result = solve_local(ex.puzzle, backend=name)
    assert result.status == "sat"
    assert "stray cycle" in validate(ex.puzzle, coloring).reason


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("ex", ALL, ids=lambda e: e.name)
def test_backends_enumerate_same_local_models(ex, name):
    models, exhausted = enumerate_colorings(encode_local(ex.puzzle), backend=name, limit=5000)
    assert exhausted
    valid = [m for m in models if validate(ex.puzzle, m)]
    assert sorted(valid) == sorted(solve_all(ex.puzzle))


@pytest.mark.parametrize("name", NAMES)
def test_timeout_gives_unknown(name):
    php = PHP(11)
    result = make_backend(name, _cnf(php.clauses, php.nv), timeout_s=0.3).solve()
    assert result.status == "unknown"
    assert result.true_vars is None
    assert result.time_s < 5


# re-solving a refuted formula is nearly free, unless old conflicts are counted again
@pytest.mark.parametrize("name", NAMES)
def test_stats_are_per_call(name):
    php = PHP(6)
    backend = make_backend(name, _cnf(php.clauses, php.nv))
    runs = [backend.solve().stats for _ in range(3)]
    assert runs[2].get("conflicts", 0) <= 1


# same puzzle and seed must do the same work, whatever ran earlier in the process
@pytest.mark.parametrize("name", NAMES)
def test_results_do_not_depend_on_earlier_solves(name):
    cnf = encode_eager(generate(10, 10, 0)[0]).cnf
    first = make_backend(name, cnf).solve()
    make_backend(name, encode_local(generate(8, 8, 1)[0]).cnf).solve()
    second = make_backend(name, cnf).solve()
    assert first.true_vars == second.true_vars
    for key in ("conflicts", "sat conflicts", "decisions", "sat decisions"):
        assert first.stats.get(key) == second.stats.get(key)
