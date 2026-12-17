
from pathlib import Path

import pandas as pd
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]

DATA_PATH = (
    ROOT / "calibration/results/processed/od_share_calibration.csv"
)

OUTPUT_PATH = ROOT / "prezentacja/assets/od_calibration.png"

data = pd.read_csv(DATA_PATH)
data = data.sort_values("od_share")

observed = data["observed_Kotlarska_share"].iloc[0]

best = data.loc[data["share_absolute_error"].idxmin()]

fig, ax = plt.subplots(figsize=(8, 4.5))

# Udział Kotlarskiej uzyskany w symulacji
ax.plot(
    data["od_share"] * 100,
    data["simulated_Kotlarska_share"] * 100,
    marker="o",
    label="Wynik symulacji",
)

# Udział obserwowany w pomiarach
ax.axhline(
    observed * 100,
    linestyle="--",
    label="Udział w pomiarach",
)

# Wybrana konfiguracja
ax.scatter(
    best["od_share"] * 100,
    best["simulated_Kotlarska_share"] * 100,
    s=100,
    zorder=5,
    label=f"Wybrany udział OD: {best['od_share']:.0%}",
)

ax.set_xlabel("Udział pierwszej grupy OD [%]")
ax.set_ylabel("Udział Kotlarskiej w symulacji [%]")
ax.set_title("Kalibracja zagregowanego udziału OD")

ax.grid(alpha=0.25)
ax.legend()
fig.tight_layout()

OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(OUTPUT_PATH, dpi=180)
plt.close(fig)

print(f"Zapisano wykres: {OUTPUT_PATH}")
