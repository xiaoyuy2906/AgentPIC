"""Pass rate of a policy on many random tasks and virtual chips: ten tasks leave much to luck.

    uv run --locked python challenges/ring_filter_made/pass_rate.py [POLICY] [CHIPS] [SEED]

Practice only. It judges the powers and the heater limits that `virtual_chip` keeps, but does not
draw the layouts; the exam does.
"""

import json
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from agentpic.ir import EngineeringIR
from agentpic.virtual_chip import measure

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CHALLENGE = json.loads((HERE / "challenge.json").read_text())


def try_one(job: tuple) -> tuple[int, float]:
    """Spacing of one random task, and the least power that arrives where it should."""
    policy, seed = job
    draw, errors = np.random.default_rng(seed), CHALLENGE["fabrication"]
    middle, spacing = (
        int(draw.integers(low, high + 1))
        for low, high in (CHALLENGE["wavelength_nm"], CHALLENGE["spacing_nm"])
    )
    half, (own, others) = CHALLENGE["passband_nm"] / 2, CHALLENGE["output_ports"]
    channels = [
        {"wavelength_nm": round(middle + offset, 6), "output_port": port}
        for offset, port in (
            *((o, own) for o in (0, -half, half)),
            *((o, others) for o in (-spacing, spacing)),
        )
    ]
    task = {"input_port": CHALLENGE["input_port"], "channels": channels}
    design = subprocess.run(
        [sys.executable, policy], input=json.dumps(task), capture_output=True, text=True, check=True
    )
    file = ROOT / f"runs/pass_rate_{seed}.json"
    file.write_text(design.stdout)
    command = ["node", "--import", "tsx", "core/src/cli.ts", "compile", str(file)]
    compiled = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
    file.unlink()
    ir = EngineeringIR.model_validate_json(compiled.stdout, strict=True)
    chip = {k: errors[k] * draw.normal() for k in ("width_nm", "thickness_nm", "core_index")}
    chip |= {"local_width_nm": errors["local_width_nm"], "seed": int(draw.integers(2**32))}
    limits = {
        "maximum_heater_mw": CHALLENGE["maximum_heater_mw"],
        "maximum_heater_rise_k": errors["maximum_heater_rise_k"],
    }
    return spacing, min(measure(ir, chip, task["input_port"], channels, limits)["calibrated"])


def main(policy: str = str(HERE / "policy.py"), chips: str = "200", seed: str = "0") -> None:
    first = int(seed) * 100000
    with ProcessPoolExecutor(5) as pool:
        jobs = [(policy, first + i) for i in range(int(chips))]
        found = list(pool.map(try_one, jobs))
    passed = [power >= CHALLENGE["minimum_power"] for _, power in found]
    for spacing in sorted({s for s, _ in found}):
        mine = [ok for (s, _), ok in zip(found, passed, strict=True) if s == spacing]
        print(f"neighbours {spacing} nm away: {sum(mine)} / {len(mine)}")
    print(f"{sum(passed)} / {len(passed)} chips pass")


if __name__ == "__main__":
    main(*sys.argv[1:])
