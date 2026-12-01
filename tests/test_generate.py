import random

import pytest

from flowsat.bruteforce import count_solutions
from flowsat.generate import (
    GenConfig,
    generate,
    generate_unique,
    is_unique,
    puzzle_from_flows,
    random_hamiltonian_path,
    snake,
    split_induced,
)
from flowsat.validate import validate
from tests.instances import ALL

SIZES = [(1, 5), (2, 3), (3, 3), (4, 6), (5, 5), (8, 8), (12, 9)]


def _adjacent(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1


def _assert_hamiltonian(path, rows, cols):
    assert sorted(path) == [(r, c) for r in range(rows) for c in range(cols)]
    assert all(_adjacent(a, b) for a, b in zip(path, path[1:]))


@pytest.mark.parametrize("rows,cols", SIZES)
def test_snakes_are_hamiltonian(rows, cols):
    _assert_hamiltonian(snake(rows, cols), rows, cols)
    _assert_hamiltonian(snake(rows, cols, by_cols=True), rows, cols)


@pytest.mark.parametrize("rows,cols", SIZES)
def test_backbite_keeps_a_hamiltonian_path(rows, cols):
    rng = random.Random(0)
    _assert_hamiltonian(random_hamiltonian_path(rows, cols, rng, 500), rows, cols)


@pytest.mark.parametrize("seed", range(5))
def test_split_gives_induced_flows(seed):
    path = random_hamiltonian_path(9, 7, random.Random(seed), 300)
    flows = split_induced(path, 9, 7)
    assert [cell for f in flows for cell in f] == path
    for f in flows:
        pos = {cell: i for i, cell in enumerate(f)}
        for cell, i in pos.items():
            for other, j in pos.items():
                if _adjacent(cell, other):
                    assert abs(i - j) == 1


# adjacent rows of a snake touch everywhere, so the fewest cuts gives one flow per row
def test_split_snake_needs_one_flow_per_row():
    assert len(split_induced(snake(4, 5), 4, 5)) == 4


@pytest.mark.parametrize("rows,cols", [(3, 3), (4, 6), (5, 5), (8, 8), (12, 9), (20, 20)])
@pytest.mark.parametrize("seed", range(3))
def test_generated_solution_is_valid(rows, cols, seed):
    puzzle, solution = generate(rows, cols, seed)
    verdict = validate(puzzle, solution)
    assert verdict, verdict.reason
    assert (puzzle.rows, puzzle.cols) == (rows, cols)
    for color in range(puzzle.num_colors):
        assert sum(row.count(color) for row in solution) >= 3


def test_generation_is_seeded():
    assert generate(10, 10, 7) == generate(10, 10, 7)
    assert generate(10, 10, 7) != generate(10, 10, 8)


def test_target_colors_by_splitting():
    puzzle, solution = generate(8, 8, 0, GenConfig(num_colors=12))
    assert puzzle.num_colors == 12
    assert validate(puzzle, solution)


def test_colors_are_numbered_like_from_strings():
    puzzle, solution = generate(6, 6, 3)
    from_text = type(puzzle).from_strings(puzzle.to_strings())
    assert from_text.endpoints == puzzle.endpoints
    assert validate(from_text, solution)


def test_puzzle_from_flows_labels_many_colors():
    flows = [[(r, 0), (r, 1)] for r in range(70)]
    puzzle, _ = puzzle_from_flows(flows, 70, 2)
    assert puzzle.labels[0] == "A" and puzzle.labels[-1] == "c69"


@pytest.mark.parametrize("ex", ALL, ids=lambda e: e.name)
def test_is_unique_matches_brute_force_on_fixtures(ex):
    assert is_unique(ex.puzzle) == (count_solutions(ex.puzzle) == 1)


@pytest.mark.parametrize("seed", range(10))
def test_is_unique_matches_brute_force_on_generated(seed):
    puzzle, _ = generate(5, 5, seed)
    assert is_unique(puzzle) == (count_solutions(puzzle) == 1)


def test_generate_unique():
    puzzle, solution, tries = generate_unique(7, 7, 0)
    assert tries >= 1
    assert validate(puzzle, solution)
    assert is_unique(puzzle)
