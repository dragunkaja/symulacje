"""Generate plots from the saved OD calibration and route comparison CSVs."""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

RESULTS = Path(__file__).resolve().parent
SENSORS = ("Kotlarska", "Grzegórzecka")
PERIODS = {"2025-10": "Październik · dopasowanie", "2025-11": "Listopad · walidacja"}
OBSERVED_COLOR = "#374151"
BASELINE_COLOR = "#ad531c"
CALIBRATED_COLOR = "#087e79"


def save(fig, path):
    fig.savefig(path, dpi=170, facecolor="white")
    plt.close(fig)
    print(path)


def plot_grid(grid, out):
    surface = grid.pivot(index="od_share", columns="agents", values="MAE")
    best = grid.sort_values(["MAE", "RMSE"]).iloc[0]

    fig, ax = plt.subplots(figsize=(9, 5), layout="constrained")
    mesh = ax.pcolormesh(
        surface.columns, 100 * surface.index, surface, cmap="viridis_r", shading="auto"
    )
    fig.colorbar(mesh, ax=ax, label="MAE [przejazdy/h]")
    ax.scatter(best.agents, 100 * best.od_share, marker="*", s=230,
               facecolor="white", edgecolor="black", linewidth=1.2,
               label=f"Minimum: {best.agents:.0f} podróży, {best.od_share:.0%} udziału, MAE {best.MAE:.1f}")
    ax.legend(loc="upper left")
    ax.set(
        title="Dobór parametrów OD na danych z października",
        xlabel="Liczba symulowanych podróży w godzinie",
        ylabel="Udział grupy OD związanej z Kotlarską [%]",
    )
    save(fig, out / "01_siatka_parametrow.png")


def plot_counts(report, category, variants, title, path):
    fig, axes = plt.subplots(
        1, len(PERIODS), figsize=(10, 4.8), sharey=True, layout="constrained"
    )
    positions = np.arange(len(SENSORS))
    width = 0.24

    for ax, (period, label) in zip(axes, PERIODS.items()):
        rows = report.loc[report["period"] == period].set_index(category)
        observed = rows.loc[variants[0][0], [f"observed_{sensor}" for sensor in SENSORS]]
        observed_bars = ax.bar(
            positions - width, observed, width, color=OBSERVED_COLOR, label="Pomiar"
        )
        ax.bar_label(observed_bars, fmt="%g", padding=3)
        scores = []
        for offset, (key, name, color) in enumerate(variants):
            bars = ax.bar(positions + offset * width, rows.loc[key, list(SENSORS)],
                          width, color=color, label=name)
            ax.bar_label(bars, fmt="%g", padding=3)
            scores.append(f"{name} {rows.loc[key, 'WAPE_pct']:.1f}%")

        ax.set_title(label + "\nWAPE · " + " / ".join(scores), fontsize=10)
        ax.set_xticks(positions, SENSORS)
        ax.set_axisbelow(True)
        ax.grid(axis="y", alpha=0.25)

    axes[0].set_ylabel("Średnie przejazdy w godzinie 8:00–9:00")
    axes[0].set_ylim(0, axes[0].get_ylim()[1] * 1.14)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside lower center", ncols=3, frameon=False)
    fig.suptitle(title, fontweight="bold")
    save(fig, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=RESULTS / "processed",
                        help="Directory with the three calibration CSVs.")
    parser.add_argument("--output-dir", type=Path, default=RESULTS / "figures",
                        help="Directory for generated PNGs.")
    args = parser.parse_args()
    grid = pd.read_csv(args.input_dir / "od_calibration_grid.csv")
    evaluation = pd.read_csv(args.input_dir / "od_calibration_evaluation.csv")
    strategies = pd.read_csv(args.input_dir / "od_strategy_comparison.csv")
    args.output_dir.mkdir(parents=True, exist_ok=True)

    plot_grid(grid, args.output_dir)
    plot_counts(
        evaluation, "scenario",
        (("uniform_od", "Bazowy OD", BASELINE_COLOR),
         ("calibrated_od", "Skalibrowany OD", CALIBRATED_COLOR)),
        "Pomiary i symulacja przed i po kalibracji OD",
        args.output_dir / "02_dopasowanie_i_walidacja.png",
    )
    plot_counts(
        strategies, "strategy",
        (("shortest", "Najkrótsza", CALIBRATED_COLOR),
         ("bike_preferred_osm", "Preferencja OSM", BASELINE_COLOR)),
        "Strategie tras dla tego samego skalibrowanego popytu",
        args.output_dir / "03_porownanie_tras.png",
    )


if __name__ == "__main__":
    main()
