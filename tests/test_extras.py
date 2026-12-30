import pytest

from agentpic.extras import require


def test_a_missing_solver_names_the_command_that_installs_it():
    require("json")
    with pytest.raises(SystemExit, match="uv sync --group em"):
        require("json", "no_such_solver")
