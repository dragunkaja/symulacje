
import csv
import json
from pathlib import Path
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]

with open(ROOT / "results/alpha_des/summary.json", encoding="utf-8") as f:
    summary = json.load(f)

reference_path = ROOT / "calibration/results/processed/calibration_hourly_reference.csv"

with open(reference_path, newline="", encoding="utf-8") as f:
    reference = {
        row["sensor"]: row
        for row in csv.DictReader(f)
        if row["year"] == "2025"
        and row["month"] == "10"
        and row["day_type"] == "weekday"
        and row["hour"] == "8"
    }

sensors = [
    ("kotlarska", "Kotlarska"),
    ("grzegorzecka", "Grzegórzecka")
]

x = range(len(sensors))
width = 0.24

fig, ax = plt.subplots(figsize=(9, 5))

observed = [float(reference[name]["avg"]) for _, name in sensors]
minimum = [float(reference[name]["min"]) for _, name in sensors]
maximum = [float(reference[name]["max"]) for _, name in sensors]

x = list(range(len(sensors)))
width = 0.24
fig, ax = plt.subplots(figsize=(9, 5.2))

observed_x = [i - width for i in x]

# Średnia liczba przejazdów z pomiarów
bars = ax.bar(observed_x, observed, width, label="Pomiar: średnia (X 2025)")
ax.bar_label(bars, padding=3)

# Zakres min–max z pomiarów
if any(lo > hi for lo, hi in zip(minimum, maximum)):
    raise ValueError("Nieprawidłowe dane: min jest większe od max.")

range_mid = [(lo + hi) / 2 for lo, hi in zip(minimum, maximum)]
range_half = [(hi - lo) / 2 for lo, hi in zip(minimum, maximum)]

ax.errorbar(
    observed_x,
    range_mid,
    yerr=range_half,
    fmt="none",
    ecolor="black",
    capsize=4,
    label="Zakres min–max",
    zorder=5,
)

ax.bar_label(bars, padding=3)

strategies = [
    ("shortest", "Najkrótsza trasa", 0),
    ("infrastructure_preferred", "Preferencja infrastruktury", 1)
]

for key, label, offset in strategies:
    values = [
        summary["strategies"][key]["sensor_crossings_in_window"][sensor]
        for sensor, _ in sensors
    ]

    bars = ax.bar(
        [i + offset * width for i in x],
        values,
        width,
        label=label
    )
    ax.bar_label(bars, padding=3)

ax.set_xticks(list(x), [name for _, name in sensors])
ax.set_ylabel("Liczba przejazdów w godzinie 08:00–09:00")
ax.set_title("Wyniki symulacji a średnie dane z liczników")
ax.set_ylim(bottom=0)
ax.legend()

fig.text(
    0.01, 0.01,
    "Pomiar: październik 2025, dni robocze, godz. 8. "
    "Symulacja: syntetyczny popyt, prowizoryczne mapowanie "
    "liczników i założenie o obu kierunkach.",
    fontsize=8
)

fig.tight_layout(rect=(0, 0.09, 1, 1))

output = ROOT / "results/alpha_des/milestone_counts.png"
output.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(output, dpi=180)
plt.close(fig)

print(f"Zapisano: {output}")
