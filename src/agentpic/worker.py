"""One JSON request/response per process. No engineering compiler or workflow logic."""

import contextlib
import json
import platform
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from agentpic.ir import (
    EngineeringIR,
    LayoutResult,
    PhysicsConfiguration,
    ResolvedTuningVariable,
    SimulationResult,
    TuningResult,
)


def dispatch(request: dict[str, Any]) -> dict[str, Any] | list[dict[str, Any]]:
    operation = request["operation"]
    if operation == "versions":
        packages = {
            name: version(name)
            for name in (
                "sax",
                "gdsfactory",
                "jax",
                "jaxlib",
                "klayout",
                "numpy",
                "pydantic",
                "scipy",
            )
        }
        with contextlib.suppress(PackageNotFoundError):
            packages["fdtdx"] = version("fdtdx")
        return {
            **packages,
            "python": platform.python_version(),
            "python_executable": sys.executable,
        }
    if operation in {"fem", "eme"}:
        raise NotImplementedError(f"{operation} is reserved, not implemented")
    if operation == "characterize_cross_section":
        from agentpic.characterize import characterize

        return characterize(request["pdk"], request["cross_section"])
    if operation in {"mode_planar_te", "reference_planar_te"}:
        from agentpic.backends.planar_modes import solve

        configuration = PhysicsConfiguration.model_validate_json(
            json.dumps(request["configuration"]), strict=True
        )
        return solve(configuration, reference=operation == "reference_planar_te").model_dump(
            mode="json"
        )
    if operation == "shape_layout":
        from agentpic.backends.shape_layout import shape_layout

        return shape_layout(
            request["goal"], request["strips"], request["outline_um"], request["directory"]
        )
    ir = EngineeringIR.model_validate_json(json.dumps(request["ir"]), strict=True)
    if operation == "optimize":
        from agentpic.backends.tuning import optimize

        variables = [
            ResolvedTuningVariable.model_validate(v, strict=True) for v in request["variables"]
        ]
        return optimize(ir, variables).model_dump(mode="json")
    if operation == "simulate":
        from agentpic.backends.circuit import simulate

        return SimulationResult.model_validate(simulate(ir)).model_dump(mode="json")
    if operation == "virtual_chip":
        from agentpic.virtual_chip import measure

        return measure(
            ir, request["chip"], request["input_port"], request["channels"], request["limits"]
        )
    if operation == "line_chip":
        from agentpic.line_chip import measure as measure_line

        return measure_line(ir, **request["chip"])
    if operation == "voltage_curves":
        from agentpic.backends.circuit import voltage_curves

        return voltage_curves(ir)
    if operation == "verify_voltage_curves":
        from agentpic.verification import verify_voltage_curves

        return [c.model_dump(mode="json") for c in verify_voltage_curves(ir, request["curves"])]
    if operation == "layout":
        from agentpic.backends.layout import build_layout
        from agentpic.backends.preview import write_preview

        directory = Path(request["directory"])
        directory.mkdir(parents=True, exist_ok=True)
        result = LayoutResult.model_validate(build_layout(ir, directory)).model_dump(mode="json")
        write_preview(directory, result)
        return result
    if operation == "verify_tuning":
        from agentpic.verification import verify_tuning

        tuning = TuningResult.model_validate(request["tuning"]).model_dump(mode="json")
        return [c.model_dump(mode="json") for c in verify_tuning(ir, tuning)]
    if operation == "verify_simulation":
        from agentpic.verification import verify_simulation

        simulation = SimulationResult.model_validate(request["simulation"]).model_dump(mode="json")
        return [c.model_dump(mode="json") for c in verify_simulation(ir, simulation)]
    if operation == "verify_geometry":
        from agentpic.verification import verify_geometry

        layout = LayoutResult.model_validate(request["layout"]).model_dump(mode="json")
        return [
            c.model_dump(mode="json")
            for c in verify_geometry(ir, layout, Path(request["directory"]) / "design.gds")
        ]
    raise ValueError(f"Unknown backend operation: {operation}")


def main() -> None:
    try:
        request = json.load(sys.stdin)
        # Backend logging must not corrupt the machine protocol on stdout.
        with contextlib.redirect_stdout(sys.stderr):
            result = dispatch(request)
        print(json.dumps({"ok": True, "result": result}, allow_nan=False))
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}))
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
