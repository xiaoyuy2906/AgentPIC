"""Strategies compete under one budget and one scorer they cannot reach."""

import ast
import json
from pathlib import Path

import numpy as np
import pytest

from agentpic.optimize_shape import search
from agentpic.strategies import STRATEGIES

ROOT = Path(__file__).parents[1]
GOAL = {
    "parameters": {k: [0, 2] for k in "abcdef"},
    "start": {k: 1.5 for k in "abcdef"},
    "max_evaluations": 30,
}


def bowl(values):
    return {"loss_db": sum((v - 0.6) ** 2 for v in values.values())}


@pytest.mark.parametrize("name", STRATEGIES)
def test_a_strategy_starts_at_the_start_and_cannot_exceed_the_budget(name):
    def check(values):
        return {"problems": ["too wide"] if values["a"] > 1.8 else [], "shape": values}

    runs = [search(GOAL, check, bowl, strategy=STRATEGIES[name], seed=3) for _ in range(2)]
    best, journal = runs[0]
    scores = [row["loss_db"] for row in journal if "loss_db" in row]
    assert runs[0] == runs[1]
    assert {k: journal[0][k] for k in GOAL["start"]} == GOAL["start"]
    assert len(scores) <= GOAL["max_evaluations"]
    assert bowl(best)["loss_db"] == min(scores) <= scores[0]


def test_strategies_import_nothing_that_scores():
    tree = ast.parse((ROOT / "src/agentpic/strategies.py").read_text())
    modules = {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    modules |= {
        a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names
    }
    assert modules <= {"__future__", "collections", "numpy", "scipy"}


def test_held_out_tasks_are_not_practice_tasks():
    def tasks(folder):
        goals = [json.loads(f.read_text()) for f in (ROOT / "goals" / folder).glob("*.json")]
        return [json.dumps([g["stack"], g["wavelengths_um"], g["region_um"]]) for g in goals]

    assert tasks("practice") and tasks("held-out")
    assert not set(tasks("practice")) & set(tasks("held-out"))


def test_scores_are_repeatable_for_equal_points():
    seen = []
    search(GOAL, lambda v: {"problems": [], "shape": v}, lambda v: seen.append(v) or bowl(v))
    assert len({tuple(v.values()) for v in seen}) == len(seen)
    assert np.isfinite([sum(v.values()) for v in seen]).all()


def test_recorded_rounds_are_judged_again_by_the_core():
    from agentpic.optimize_line import core

    files = sorted((ROOT / "docs/data/strategy-rounds").glob("round-*.json"))
    assert files
    decisions = {
        f.stem: {v["strategy"]: v["decision"] for v in core("strategy-verdict", f)} for f in files
    }
    assert decisions["round-5"] == {"one_sided_strides": "reject"}
    assert decisions["round-4"] == {"one_sided_descent": "reject"}
    assert decisions["round-3"] == {"surrogate": "reject"}
    assert decisions["round-2"] == {"cobyla": "reject", "cobyla_wide": "reject"}
    assert decisions["round-1"] == {"random_points": "reject", "spread_then_cobyqa": "reject"}


def test_only_strategies_that_draw_are_simulated_again(tmp_path, monkeypatch):
    from agentpic import compare_strategies as c

    class Pool:
        def __init__(self, workers): ...
        def __enter__(self):
            return self

        def __exit__(self, *_): ...
        def map(self, f, jobs):
            return [f(j) for j in jobs]

    ran = []

    def simulator(goal, layers):
        ran.append(goal["name"])
        return bowl

    monkeypatch.setattr(c, "ProcessPoolExecutor", Pool)
    monkeypatch.setattr(c, "core", lambda command, file: {**GOAL, "name": "bowl"})
    monkeypatch.setattr(c, "checker", lambda goal, file: lambda v: {"problems": [], "shape": v})
    monkeypatch.setattr(c, "Simulator", simulator)
    monkeypatch.setattr(c, "fingerprint", lambda goal: "0" * 16)
    (tmp_path / "bowl.json").write_text("{}")
    log = tmp_path / "round.journal.jsonl"
    trials = c.compete(tmp_path, ["cobyla", "random_points"], 1, log)
    assert len(ran) == 3
    assert sorted((t["strategy"], t["seed"]) for t in trials) == [
        (s, i) for s in ("cobyla", "random_points") for i in (0, 1)
    ]
    assert len(log.read_text().splitlines()) == 90
