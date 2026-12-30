"""The solvers of the optional `em` group."""

from importlib.util import find_spec


def require(*modules: str) -> None:
    """Stop with the command that helps, instead of a traceback from inside a solver."""
    missing = [m for m in modules if find_spec(m) is None]
    if missing:
        raise SystemExit(
            f"This needs {', '.join(missing)}. Install the solvers once with\n"
            "    uv sync --group em\nand start this command with `uv run --group em`."
        )
