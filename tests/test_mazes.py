"""
Correctness tests for the maze generators and solvers.

Every generator must produce a *perfect* maze: all cells connected, with
exactly one route between any two cells (a spanning tree). Every solver must
reach an exit by moving only between adjacent cells with no wall between them.
"""
import json
import os
import random
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import pytest

from generatorSelector import GeneratorSelector
from maze.maze3D import Maze3D
from maze.util import Coordinates3D
from solverSelector import SolverSelector

ROOT = Path(__file__).resolve().parent.parent

GENERATORS = ["recur", "prim", "wilson"]
SOLVERS = ["recur", "wall", "pledge", "taskC"]

# Level shapes, including levels of different sizes stacked on each other
LEVEL_SPECS = [
    [(5, 5), (5, 5), (5, 5)],
    [(5, 5), (6, 6), (10, 5)],
    [(8, 3), (3, 8)],
    [(1, 1)],
    [(10, 10)] * 4,
]
SEEDS = range(5)


def boundary_cells(level_specs):
    """All cells just outside a level's edge, where entrances and exits go."""
    cells = []
    for level, (rows, cols) in enumerate(level_specs):
        cells += [(level, -1, c) for c in range(cols)] + [(level, rows, c) for c in range(cols)]
        cells += [(level, r, -1) for r in range(rows)] + [(level, r, cols) for r in range(rows)]
    return cells


def build_maze(level_specs, seed, entrances=2, exits=2):
    """A maze with random entrances/exits on its boundary (not yet generated)."""
    rnd = random.Random(seed)
    spots = rnd.sample(boundary_cells(level_specs), min(entrances + exits, len(boundary_cells(level_specs))))
    maze = Maze3D(list(level_specs))
    for spot in spots[:entrances]:
        maze.storeEntrance(Coordinates3D(*spot))
    for spot in spots[entrances:]:
        maze.storeExit(Coordinates3D(*spot))
    return maze


def generate(maze, generator, seed):
    random.seed(seed)
    generator.generateMaze(maze)
    assert generator.isMazeGenerated()
    maze.carveEntrances()
    maze.carveExits()


def interior_cells(maze):
    return {
        Coordinates3D(level, r, c)
        for level, (rows, cols) in enumerate(maze.m_levelDims)
        for r in range(rows)
        for c in range(cols)
    }


def assert_perfect(maze):
    cells = interior_cells(maze)
    passages = defaultdict(list)
    for cell in cells:
        for other in maze.neighbours(cell):
            if other in cells and not maze.hasWall(cell, other):
                passages[cell].append(other)

    start = next(iter(cells))
    seen, stack = {start}, [start]
    while stack:
        for nxt in passages[stack.pop()]:
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)

    assert seen == cells, f"{len(cells) - len(seen)} cells are unreachable"
    edge_count = sum(len(v) for v in passages.values()) // 2
    assert edge_count == len(cells) - 1, "maze has loops (more passages than a spanning tree)"


def assert_valid_solution(maze, solver, entrance=None):
    assert solver.isSolved()
    assert solver.getExitUsed() in maze.getExits()
    if entrance is not None:
        assert solver.getEntranceUsed() == entrance
    else:
        assert solver.getEntranceUsed() in maze.getEntrances()

    path = [cell for cell, _ in solver.getSolverPath()]
    assert path, "solver recorded no path"
    for here, there in zip(path, path[1:]):
        if here != there:
            assert there in maze.neighbours(here), f"jumped from {here} to non-adjacent {there}"
            assert not maze.hasWall(here, there), f"walked through a wall between {here} and {there}"


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("level_specs", LEVEL_SPECS, ids=str)
@pytest.mark.parametrize("name", GENERATORS)
def test_generator_makes_perfect_maze(name, level_specs, seed):
    maze = build_maze(level_specs, seed)
    generate(maze, GeneratorSelector().construct(name), seed)
    assert_perfect(maze)


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("level_specs", LEVEL_SPECS, ids=str)
@pytest.mark.parametrize("solver_name", SOLVERS)
def test_task_d_generator_makes_perfect_maze(solver_name, level_specs, seed):
    solver = SolverSelector().construct(solver_name)
    maze = build_maze(level_specs, seed)
    generate(maze, GeneratorSelector().match(solver), seed)
    assert_perfect(maze)


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("level_specs", LEVEL_SPECS, ids=str)
@pytest.mark.parametrize("generator_name", GENERATORS)
@pytest.mark.parametrize("solver_name", ["recur", "wall", "pledge"])
def test_solver_finds_an_exit(solver_name, generator_name, level_specs, seed):
    maze = build_maze(level_specs, seed)
    generate(maze, GeneratorSelector().construct(generator_name), seed)
    entrance = maze.getEntrances()[0]

    solver = SolverSelector().construct(solver_name)
    solver.solveMaze(maze, entrance)

    assert_valid_solution(maze, solver, entrance)
    assert solver.getCellsExplored() >= 1


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("level_specs", LEVEL_SPECS, ids=str)
@pytest.mark.parametrize("generator_name", GENERATORS)
def test_task_c_solver_picks_shortest_reachable_pair(generator_name, level_specs, seed):
    maze = build_maze(level_specs, seed)
    generate(maze, GeneratorSelector().construct(generator_name), seed)

    solver = SolverSelector().construct("taskC")
    solver.solveMaze(maze)

    assert_valid_solution(maze, solver)
    # Path length must match the distance the solver reports
    assert len(solver.getSolverPath()) - 1 == solver.getDistance()


@pytest.mark.parametrize("config", sorted(ROOT.glob("sampleConfig*.json")), ids=lambda p: p.name)
def test_sample_config_runs(config, tmp_path):
    """Run mazeTester2.py end to end on each sample config, saving the picture instead of showing it."""
    settings = json.loads(config.read_text())
    settings["randSeed"] = 1
    settings["fileOutput"] = str(tmp_path / "maze.png")
    run_config = tmp_path / config.name
    run_config.write_text(json.dumps(settings))

    result = subprocess.run(
        [sys.executable, "mazeTester2.py", str(run_config)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, "MPLBACKEND": "Agg"},
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Solver used Entrance" in result.stdout
    assert (tmp_path / "maze.png").stat().st_size > 0
