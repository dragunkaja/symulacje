"""Końcowy pipeline popytu, kalibracji OD i walidacji na wspólnym DES.

Scenariusze infrastrukturalne nie są tu uruchamiane. Dotychczasowe wyniki
scenariuszy pochodzą ze starszego silnika i pozostają wyłącznie historyczne.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import tempfile

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = ROOT / "src"
CALIBRATION_SRC = ROOT / "calibration" / "src"
sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(CALIBRATION_SRC))

os.environ.setdefault(
    "MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "symulacje-matplotlib")
)
import matplotlib.pyplot as plt

import calibrate_parameters as calibration
from demand_model import (
    HourlyBaseline,
    SeasonalDemandModel,
    build_demand_dataset,
    calculate_metrics,
)
from validate_input_data import validate_inputs


RESULTS_DIR = ROOT / "calibration" / "results" / "processed"
FIGURES_DIR = ROOT / "reports" / "figures"
REPORT_PATH = ROOT / "reports" / "final_report.md"
REFERENCE_PATH = RESULTS_DIR / "calibration_hourly_reference.csv"

TRAIN_YEARS = (2023, 2024)
TEST_YEAR = 2025
PRIMARY_DAY_TYPE = "weekday"
PRIMARY_HOUR = 8
CALIBRATION_AGENTS = 1000
OD_SHARES = [value / 1000 for value in range(400, 751, 25)]
CALIBRATION_SEEDS = list(range(42, 52))
VALIDATION_SEEDS = list(range(100, 130))
STRATEGY = "shortest"


def prepare_demand_results(dataset):
    train = dataset[dataset["year"].isin(TRAIN_YEARS)].copy()
    test = dataset[dataset["year"] == TEST_YEAR].copy()
    if train.empty or test.empty:
        raise ValueError("Niepoprawny podział czasowy danych popytu.")

    seasonal = SeasonalDemandModel().fit(train)
    baseline = HourlyBaseline().fit(train)
    test["seasonal_prediction"] = seasonal.predict(test)
    test["baseline_prediction"] = baseline.predict(test)

    metric_rows = []
    for subset_name, subset in (
        ("all_profiles", test),
        (
            "weekday_08",
            test[(test["day_type"] == PRIMARY_DAY_TYPE) & (test["hour"] == PRIMARY_HOUR)],
        ),
    ):
        for model_name, column in (
            ("seasonal", "seasonal_prediction"),
            ("hourly_baseline", "baseline_prediction"),
        ):
            metric_rows.append(
                {
                    "subset": subset_name,
                    "model": model_name,
                    **calculate_metrics(subset["observed_total"], subset[column]),
                }
            )
    return test, pd.DataFrame(metric_rows)


def calibrate_od_share(graph, sensors, groups, zone_by_node, training_data):
    primary = training_data[
        (training_data["day_type"] == PRIMARY_DAY_TYPE)
        & (training_data["hour"] == PRIMARY_HOUR)
    ]
    observed_share = float(
        primary["observed_Kotlarska"].sum() / primary["observed_total"].sum()
    )
    configurations = [(CALIBRATION_AGENTS, share) for share in OD_SHARES]
    print("\nKalibracja udziału OD na latach 2023-2024")
    runs = calibration.run_configurations(
        graph,
        sensors,
        groups,
        zone_by_node,
        configurations,
        CALIBRATION_SEEDS,
        STRATEGY,
    )

    rows = []
    for (_, share), selected_runs in zip(configurations, runs):
        kotlarska = np.mean([item["Kotlarska"] for item in selected_runs])
        grzegorzecka = np.mean([item["Grzegórzecka"] for item in selected_runs])
        simulated_total = kotlarska + grzegorzecka
        simulated_share = kotlarska / simulated_total if simulated_total else np.nan
        rates = [
            (item["Kotlarska"] + item["Grzegórzecka"]) / CALIBRATION_AGENTS
            for item in selected_runs
        ]
        rows.append(
            {
                "agents": CALIBRATION_AGENTS,
                "od_share": share,
                "observed_Kotlarska_share": observed_share,
                "simulated_Kotlarska_share": simulated_share,
                "share_absolute_error": abs(simulated_share - observed_share),
                "passages_per_agent": np.mean(rates),
                "passages_per_agent_std": np.std(rates, ddof=1),
            }
        )

    report = pd.DataFrame(rows).sort_values(
        ["share_absolute_error", "od_share"]
    ).reset_index(drop=True)
    best = report.iloc[0]
    return report, float(best["od_share"]), float(best["passages_per_agent"])


def run_final_validation(
    graph,
    sensors,
    groups,
    zone_by_node,
    demand_test,
    od_share,
    passages_per_agent,
    seeds,
):
    primary = demand_test[
        (demand_test["day_type"] == PRIMARY_DAY_TYPE)
        & (demand_test["hour"] == PRIMARY_HOUR)
    ].sort_values("month").copy()
    primary["predicted_agents"] = np.maximum(
        1, np.rint(primary["seasonal_prediction"] / passages_per_agent)
    ).astype(int)
    configurations = [
        (int(row.predicted_agents), od_share) for row in primary.itertuples(index=False)
    ]

    print("\nKońcowa walidacja na 2025 roku")
    runs = calibration.run_configurations(
        graph,
        sensors,
        groups,
        zone_by_node,
        configurations,
        seeds,
        STRATEGY,
    )

    rows = []
    for period, selected_runs in zip(primary.itertuples(index=False), runs):
        samples = {
            sensor: np.asarray([item[sensor] for item in selected_runs], dtype=float)
            for sensor in calibration.SENSORS
        }
        samples["Total"] = samples["Kotlarska"] + samples["Grzegórzecka"]
        observed_values = {
            "Kotlarska": float(period.observed_Kotlarska),
            "Grzegórzecka": float(period.observed_Grzegorzecka),
            "Total": float(period.observed_total),
        }
        for sensor, values in samples.items():
            predicted_mean = float(values.mean())
            observed = observed_values[sensor]
            rows.append(
                {
                    "year": int(period.year),
                    "month": int(period.month),
                    "day_type": period.day_type,
                    "hour": int(period.hour),
                    "sensor": sensor,
                    "observed": observed,
                    "demand_prediction": float(period.seasonal_prediction),
                    "predicted_agents": int(period.predicted_agents),
                    "predicted_mean": predicted_mean,
                    "predicted_std": float(values.std(ddof=1)) if len(values) > 1 else 0.0,
                    "predicted_p05": float(np.quantile(values, 0.05)),
                    "predicted_p95": float(np.quantile(values, 0.95)),
                    "error": predicted_mean - observed,
                    "absolute_error": abs(predicted_mean - observed),
                }
            )

    validation = pd.DataFrame(rows)
    metrics = pd.DataFrame(
        [
            {
                "sensor": sensor,
                **calculate_metrics(subset["observed"], subset["predicted_mean"]),
            }
            for sensor, subset in validation.groupby("sensor")
        ]
    )

    observed = validation[validation["sensor"].isin(calibration.SENSORS)].pivot(
        index="month", columns="sensor", values="observed"
    )
    predicted = validation[validation["sensor"].isin(calibration.SENSORS)].pivot(
        index="month", columns="sensor", values="predicted_mean"
    )
    shares = pd.DataFrame(
        [
            {
                "month": int(month),
                "observed_Kotlarska_share": observed.loc[month, "Kotlarska"]
                / observed.loc[month].sum(),
                "predicted_Kotlarska_share": predicted.loc[month, "Kotlarska"]
                / predicted.loc[month].sum(),
            }
            for month in observed.index
        ]
    )
    return validation, metrics, shares


def create_plots(demand_test, validation):
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    primary = demand_test[
        (demand_test["day_type"] == PRIMARY_DAY_TYPE)
        & (demand_test["hour"] == PRIMARY_HOUR)
    ].sort_values("month")

    fig, axis = plt.subplots(figsize=(9, 4.8))
    axis.plot(primary["month"], primary["observed_total"], marker="o", label="obserwacja")
    axis.plot(
        primary["month"], primary["seasonal_prediction"], marker="o", label="model sezonowy"
    )
    axis.plot(
        primary["month"],
        primary["baseline_prediction"],
        linestyle="--",
        label="baseline bez miesiąca",
    )
    axis.set(
        title="Całkowity popyt w 2025 r. — dni robocze, 8:00",
        xlabel="Miesiąc",
        ylabel="rowery/h",
    )
    axis.set_xticks(range(1, 13))
    axis.grid(alpha=0.25)
    axis.legend()
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "demand_validation_2025.png", dpi=180)
    plt.close(fig)

    fig, axes = plt.subplots(2, 1, figsize=(9, 7), sharex=True)
    for axis, sensor in zip(axes, calibration.SENSORS):
        subset = validation[validation["sensor"] == sensor].sort_values("month")
        axis.plot(subset["month"], subset["observed"], marker="o", label="obserwacja")
        axis.plot(
            subset["month"], subset["predicted_mean"], marker="o", label="symulacja DES"
        )
        axis.fill_between(
            subset["month"], subset["predicted_p05"], subset["predicted_p95"], alpha=0.2
        )
        axis.set_ylabel("rowery/h")
        axis.set_title(sensor)
        axis.grid(alpha=0.25)
    axes[-1].set_xlabel("Miesiąc 2025")
    axes[-1].set_xticks(range(1, 13))
    axes[0].legend()
    fig.suptitle("Walidacja końcowa — dni robocze, 8:00")
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "final_validation_2025.png", dpi=180)
    plt.close(fig)


def _markdown_metrics(dataframe, key_column):
    rows = [f"| {key_column} | MAE | RMSE | WAPE | bias |", "|---|---:|---:|---:|---:|"]
    for row in dataframe.itertuples(index=False):
        rows.append(
            f"| {getattr(row, key_column)} | {row.MAE:.2f} | {row.RMSE:.2f} | "
            f"{row.WAPE_pct:.2f}% | {row.bias:.2f} |"
        )
    return "\n".join(rows)


def write_report(
    quality_report,
    demand_metrics,
    validation_metrics,
    od_share,
    observed_share,
    passages_per_agent,
    validation_seed_count,
):
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    demand_weekday = demand_metrics[demand_metrics["subset"] == "weekday_08"].rename(
        columns={"model": "wariant"}
    )
    content = f"""# Raport końcowy — symulacja ruchu rowerowego

## Zakres i implementacja

Model popytu uczono na latach 2023–2024, a rok 2025 pozostawiono do walidacji
czasowej. Kalibracja i walidacja używają `src/simulator.py`, grafu wczytanego z
`bicycle_only=True` oraz `configs/sensor_map.csv`. Okno pomiarowe ma postać
`[08:00,09:00)`, a rozgrzewka trwa {calibration.WARM_UP_SECONDS // 60} minut.

## Jakość danych

- wykonane kontrole: {len(quality_report)};
- zaliczone: {(quality_report['status'] == 'PASS').sum()};
- niezaliczone: {(quality_report['status'] == 'FAIL').sum()}.

Wartości liczników są traktowane jako suma obu kierunków.

## Model całkowitego popytu

Model sezonowy jest średnią historyczną dla kombinacji miesiąc–typ dnia–godzina.
Baseline zna jedynie typ dnia i godzinę.

{_markdown_metrics(demand_weekday, 'wariant')}

## Kalibracja OD

- obserwowany udział Kotlarskiej w treningu: {observed_share:.3f};
- wybrany zagregowany udział grupy OD: {od_share:.3f};
- przejazdy przez liczniki na jednego agenta: {passages_per_agent:.4f}.

Pełna macierz 30 par OD ma rząd 2 i nie jest identyfikowalna przy dwóch
licznikach. Kalibrowany jest tylko jeden zagregowany udział grupy OD.

## Walidacja na 2025 roku

{_markdown_metrics(validation_metrics, 'sensor')}

Wykorzystano {validation_seed_count} realizacji dla każdego miesiąca. Parametry
nie były ponownie dopasowywane do 2025 roku.

## Scenariusze infrastrukturalne

Nie są uruchamiane w tym pipeline. Dotychczasowe pliki scenariuszy pochodzą ze
starszego silnika i są wynikami historycznymi. Wymagają osobnej migracji do DES.

## Ograniczenia

- dostępne są tylko dwa liczniki;
- brak niezależnej walidacji przestrzennej na trzecim liczniku;
- źródła i cele podróży są syntetyczne;
- model popytu nie wykorzystuje pogody;
- model nie zawiera korków, sygnalizacji ani interakcji między rowerzystami.
"""
    REPORT_PATH.write_text(content, encoding="utf-8")


def main(validation_seed_count=30):
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    print("Walidacja danych")
    quality = validate_inputs()
    quality.to_csv(RESULTS_DIR / "data_quality_report.csv", index=False)
    failed = quality[quality["status"] == "FAIL"]
    (RESULTS_DIR / "data_quality_summary.txt").write_text(
        "\n".join(
            [
                f"Kontrole: {len(quality)}",
                f"PASS: {(quality['status'] == 'PASS').sum()}",
                f"FAIL: {len(failed)}",
                "",
                "Założenie: wartości liczników są traktowane jako suma obu kierunków.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    if not failed.empty:
        raise RuntimeError("Dane wejściowe nie przeszły walidacji.")

    dataset = build_demand_dataset(pd.read_csv(REFERENCE_PATH))
    dataset.to_csv(RESULTS_DIR / "demand_dataset.csv", index=False)
    demand_test, demand_metrics = prepare_demand_results(dataset)
    demand_test.to_csv(RESULTS_DIR / "demand_model_validation.csv", index=False)
    demand_metrics.to_csv(RESULTS_DIR / "demand_model_metrics.csv", index=False)

    graph, sensors, _ = calibration.load_calibration_inputs()
    groups, zone_by_node = calibration.load_od_groups(graph)
    training = dataset[dataset["year"].isin(TRAIN_YEARS)]
    od_report, od_share, passages_per_agent = calibrate_od_share(
        graph, sensors, groups, zone_by_node, training
    )
    od_report.to_csv(RESULTS_DIR / "od_share_calibration.csv", index=False)
    sensitivity = od_report.rename(
        columns={
            "od_share": "parameter_value",
            "simulated_Kotlarska_share": "output_Kotlarska_share",
        }
    ).copy()
    sensitivity.insert(0, "parameter", "od_share")
    sensitivity.to_csv(RESULTS_DIR / "sensitivity_analysis.csv", index=False)

    selected_seeds = VALIDATION_SEEDS[:validation_seed_count]
    validation, validation_metrics, validation_shares = run_final_validation(
        graph,
        sensors,
        groups,
        zone_by_node,
        demand_test,
        od_share,
        passages_per_agent,
        selected_seeds,
    )
    validation.to_csv(RESULTS_DIR / "final_validation.csv", index=False)
    validation_metrics.to_csv(RESULTS_DIR / "final_validation_metrics.csv", index=False)
    validation_shares.to_csv(RESULTS_DIR / "final_validation_shares.csv", index=False)

    parameters = pd.DataFrame(
        [
            {
                "train_years": "2023,2024",
                "test_year": TEST_YEAR,
                "primary_day_type": PRIMARY_DAY_TYPE,
                "primary_hour": PRIMARY_HOUR,
                "strategy": STRATEGY,
                "od_share": od_share,
                "observed_training_Kotlarska_share": od_report.iloc[0][
                    "observed_Kotlarska_share"
                ],
                "passages_per_agent": passages_per_agent,
                "validation_seeds": ",".join(map(str, selected_seeds)),
                "engine": "src/simulator.py",
                "graph_filter": "bicycle_only=True",
                "sensor_map": "configs/sensor_map.csv",
                "measurement_window": "[08:00,09:00)",
                "warm_up_minutes": calibration.WARM_UP_SECONDS // 60,
            }
        ]
    )
    parameters.to_csv(RESULTS_DIR / "final_model_parameters.csv", index=False)

    create_plots(demand_test, validation)
    write_report(
        quality,
        demand_metrics,
        validation_metrics,
        od_share,
        float(od_report.iloc[0]["observed_Kotlarska_share"]),
        passages_per_agent,
        validation_seed_count,
    )

    print("\nModel popytu — 2025, dni robocze 8:00")
    print(demand_metrics[demand_metrics["subset"] == "weekday_08"].to_string(index=False))
    print("\nWalidacja zintegrowana")
    print(validation_metrics.to_string(index=False))
    print("\nScenariusze: pominięte; dotychczasowe wyniki pochodzą ze starego silnika.")
    print(f"\nRaport: {REPORT_PATH}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--validation-seeds", type=int, default=30, choices=range(1, 31), metavar="1-30"
    )
    args = parser.parse_args()
    main(args.validation_seeds)
