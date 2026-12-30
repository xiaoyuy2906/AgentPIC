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
    # Rounds 1 to 5 had one start each; in round 6 the difference was within the luck of the start.
    assert decisions.pop("round-7") == {"one_sided_explorer": "keep"}
    assert {d for r in decisions.values() for d in r.values()} == {"undecided"}


def test_a_strategy_is_used_only_where_a_round_proved_it():
    from agentpic.strategies import FEW_SIMULATIONS, suited

    round_7 = json.loads((ROOT / "docs/data/strategy-rounds/round-7.json").read_text())
    assert round_7["max_simulations"] == FEW_SIMULATIONS
    assert suited(FEW_SIMULATIONS).__name__ == "one_sided_explorer"
    assert suited(FEW_SIMULATIONS + 1).__name__ == round_7["baseline"]


def test_every_strategy_runs_from_the_same_moved_starts(tmp_path, monkeypatch):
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
    assert len(ran) == 2 * len(c.SEEDS)
    starts = {
        s: [t["start_db"] for t in trials if t["strategy"] == s]
        for s in ("cobyla", "random_points")
    }
    assert starts["cobyla"] == starts["random_points"]
    assert len(set(starts["cobyla"])) == len(c.SEEDS)
    assert starts["cobyla"][0] == bowl(GOAL["start"])["loss_db"]
    assert len(log.read_text().splitlines()) == 30 * len(ran)
    # A round can fix its own budget and use starts that no earlier round has seen.
    ran.clear()
    fresh = c.compete(tmp_path, ["cobyla"], 1, log, seeds=(4, 5), simulations=7)
    assert [(t["seed"], t["simulations"]) for t in fresh] == [(4, 7), (5, 7)]
    assert not {t["start_db"] for t in fresh} & set(starts["cobyla"])
