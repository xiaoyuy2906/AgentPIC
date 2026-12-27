"""Plot the recorded frequency responses of the modulators to docs/images/.

uv run --group em python scripts/frequency_figure.py
"""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
DESIGNS = (
    ("mzm", "LN, 10 mm", "#2a6fb0"),
    ("mzm_low_voltage", "LN, 15 mm", "#7fb0dc"),
    ("mzm_ltoi", "LT, 10 mm", "#b5472f"),
    ("mzm_ltoi_100g", "LT, 8.5 mm, searched", "#2f8f5b"),
    ("mzm_ltoi_fast", "LT, 5 mm", "#e09a85"),
)


def main() -> None:
    figure, ax = plt.subplots(figsize=(8, 4.6), dpi=160)
    for name, label, color in DESIGNS:
        data = json.loads((ROOT / f"docs/data/{name}.frequency.json").read_text())
        bandwidth = data["bandwidth_3db_ghz"]["with_pads_50_ohm"]
        ax.plot(
            data["frequency_ghz"],
            data["modulation_db"]["with_pads_50_ohm"],
            color=color,
            lw=2,
            label=f"{label}: {bandwidth:.0f} GHz",
        )
    ax.axhline(-3, color="#666666", lw=0.9, ls="--")
    ax.text(159, -2.85, "−3 dB", color="#444444", ha="right", fontsize=9)
    ax.set(xlim=(0, 160), ylim=(-9, 1), xlabel="Frequency (GHz)")
    ax.set_ylabel("Electro-optic response (dB)")
    ax.set_title("Simulated modulators with pads and tapers, 50 Ω source and load", fontsize=11)
    ax.grid(color="#e4e4e4", lw=0.7)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(title="3 dB bandwidth", frameon=False, loc="lower center", bbox_to_anchor=(0.6, 0))
    figure.savefig(ROOT / "docs/images/mzm-frequency-response.png", bbox_inches="tight")


if __name__ == "__main__":
    main()
