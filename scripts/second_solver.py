"""Sit an ideal-chip exam again with guide data from a second solver.

    uv run python scripts/second_solver.py challenges/two_wavelengths/attempts/final-89509e9.json

The designs rest on FDTDX (time domain). Here the same designs, unchanged and with heaters off, meet
the effective index, group index and coupling per µm that meow (mode solver) gives for the same
drawn guide. The bends of the couplers and the shape of the dispersion still come from FDTDX.
"""

import json
import subprocess
import sys
from pathlib import Path

from agentpic.ir import EngineeringIR
from agentpic.virtual_chip import measure

ROOT = Path(__file__).resolve().parent.parent


def main(exam: Path) -> None:
    folder = exam.parent.parent
    minimum = json.loads((folder / "challenge.json").read_text())["minimum_power"]
    solved = json.loads((ROOT / "pdks/sin_demo_v1.strip.sensitivity.json").read_text())
    change = {k: solved["nominal"][k] - solved["pdk"][k] for k in solved["pdk"]}
    passed, rows = 0, json.loads(exam.read_text())["results"]
    for row in rows:
        channels = [
            {"wavelength_nm": w, "output_port": port}
            for w, port in zip(row["wavelength_nm"], ("out0", "out1"), strict=True)
        ]
        task = json.dumps({"input_port": "in0", "channels": channels})
        python = [sys.executable, str(folder / "policy.py")]
        design = subprocess.run(python, input=task, capture_output=True, text=True, check=True)
        file = ROOT / "runs/second_solver.json"
        file.write_text(design.stdout)
        command = ["node", "--import", "tsx", "core/src/cli.ts", "compile", str(file)]
        ir = EngineeringIR.model_validate_json(
            subprocess.check_output(command, cwd=ROOT), strict=True
        )
        chip = {"width_nm": 0, "thickness_nm": 0, "core_index": 0, "local_width_nm": 0, "seed": 0}
        limits = {"maximum_heater_mw": 1e-6, "maximum_heater_rise_k": 1e-6}
        found = measure(ir, chip, "in0", channels, limits, solver_change=change)["as_made"]
        passed += min(found) >= minimum
        print(row["wavelength_nm"], [round(p, 4) for p in found], flush=True)
    print(json.dumps({"solver_change": change, "passed": passed, "tasks": len(rows)}))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
