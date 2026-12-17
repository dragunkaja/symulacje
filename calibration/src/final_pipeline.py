"""Końcowy, możliwie prosty pipeline kalibracji i walidacji projektu.

Uruchomienie z katalogu głównego repozytorium:

    python calibration/src/final_pipeline.py

Pipeline:
1. waliduje dane wejściowe,
2. uczy sezonowy model popytu na latach 2023-2024,
3. kalibruje jeden zagregowany parametr OD na latach 2023-2024,
4. waliduje bezwzględne przepływy w roku 2025,
5. wykonuje dwa hipotetyczne scenariusze infrastrukturalne,
6. zapisuje tabele, wykresy i raport końcowy.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

import networkx as nx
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
from matplotlib.lines import Line2D

import calibrate_parameters as calibration
import model_alpha as model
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
REFERENCE_SCENARIO_MONTH = 10
CALIBRATION_AGENTS = 1000
OD_SHARES = [value / 1000 for value in range(400, 751, 25)]
CALIBRATION_SEEDS = list(range(42, 52))
VALIDATION_SEEDS = list(range(100, 130))
SCENARIO_SEEDS = list(range(200, 210))
STRATEGY = "shortest"
IMPROVEMENT_FACTOR = 0.70


def run_configurations(
    graph,
    candidates,
    groups,
    zone_by_node,
    configurations,
    seeds,
    strategy=STRATEGY,
):
    """Wydajnie uruchamia wiele wartości liczby agentów i udziału OD."""
    allocations = [calibration.allocate_od_trips(n, share) for n, share in configurations]
    requested_sizes = [sorted(set(sizes)) for sizes in zip(*allocations)]
    pool_size = calibration.od_pool_size(groups, allocations)
    runs = [[] for _ in configurations]

    for seed in seeds:
        print(f"  symulacja: strategia={strategy}, seed={seed}", flush=True)
        trip_groups = calibration.draw_od_group_trips(
            graph, groups, zone_by_node, pool_size, seed
        )
        group_counts = []
        for trips, sizes in zip(trip_groups, requested_sizes):
            totals = dict.fromkeys(calibration.SENSORS, 0)
            counts_by_size = {}
            offset = 0
            for size in sizes:
                crossings, _ = model.simulate(graph, trips[offset:size], strategy)
                counts = calibration.count_sensor_passages(
                    crossings, candidates, require_match=False
                )
                totals = {
                    sensor: totals[sensor] + counts[sensor]
                    for sensor in calibration.SENSORS
                }
                counts_by_size[size] = totals.copy()
                offset = size
            group_counts.append(counts_by_size)

        for position, (first, second) in enumerate(allocations):
            runs[position].append(
                {
                    sensor: (
                        group_counts[0][first][sensor]
                        + group_counts[1][second][sensor]
                    )
                    for sensor in calibration.SENSORS
                }
            )
    return runs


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

    return seasonal, test, pd.DataFrame(metric_rows)


def calibrate_od_share(graph, candidates, groups, zone_by_node, training_data):
    primary = training_data[
        (training_data["day_type"] == PRIMARY_DAY_TYPE)
        & (training_data["hour"] == PRIMARY_HOUR)
    ]
    observed_share = float(
        primary["observed_Kotlarska"].sum() / primary["observed_total"].sum()
    )
    configurations = [(CALIBRATION_AGENTS, share) for share in OD_SHARES]
    print("\nKalibracja udziału OD na latach 2023-2024")
    runs = run_configurations(
        graph,
        candidates,
        groups,
        zone_by_node,
        configurations,
        CALIBRATION_SEEDS,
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
    candidates,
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
        (int(row.predicted_agents), od_share)
        for row in primary.itertuples(index=False)
    ]

    print("\nKońcowa walidacja na 2025 roku")
    runs = run_configurations(
        graph,
        candidates,
        groups,
        zone_by_node,
        configurations,
        seeds,
    )

    rows = []
    for period, selected_runs in zip(primary.itertuples(index=False), runs):
        sensor_samples = {
            sensor: np.asarray([item[sensor] for item in selected_runs], dtype=float)
            for sensor in calibration.SENSORS
        }
        sensor_samples["Total"] = (
            sensor_samples["Kotlarska"] + sensor_samples["Grzegórzecka"]
        )
        observed_values = {
            "Kotlarska": float(period.observed_Kotlarska),
            "Grzegórzecka": float(period.observed_Grzegorzecka),
            "Total": float(period.observed_total),
        }
        for sensor, samples in sensor_samples.items():
            predicted_mean = float(samples.mean())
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
                    "predicted_std": float(samples.std(ddof=1)),
                    "predicted_p05": float(np.quantile(samples, 0.05)),
                    "predicted_p95": float(np.quantile(samples, 0.95)),
                    "error": predicted_mean - observed,
                    "absolute_error": abs(predicted_mean - observed),
                }
            )

    validation = pd.DataFrame(rows)
    metric_rows = []
    for sensor, subset in validation.groupby("sensor"):
        metric_rows.append(
            {
                "sensor": sensor,
                **calculate_metrics(subset["observed"], subset["predicted_mean"]),
            }
        )

    pivot_observed = validation[validation["sensor"].isin(calibration.SENSORS)].pivot(
        index="month", columns="sensor", values="observed"
    )
    pivot_predicted = validation[validation["sensor"].isin(calibration.SENSORS)].pivot(
        index="month", columns="sensor", values="predicted_mean"
    )
    share_rows = []
    for month in pivot_observed.index:
        observed_total = pivot_observed.loc[month].sum()
        predicted_total = pivot_predicted.loc[month].sum()
        share_rows.append(
            {
                "month": int(month),
                "observed_Kotlarska_share": (
                    pivot_observed.loc[month, "Kotlarska"] / observed_total
                ),
                "predicted_Kotlarska_share": (
                    pivot_predicted.loc[month, "Kotlarska"] / predicted_total
                ),
            }
        )

    return validation, pd.DataFrame(metric_rows), pd.DataFrame(share_rows)


def _segment(u, v):
    return tuple(sorted((str(u), str(v))))


def _remove_segment(graph, segment):
    modified = graph.copy()
    u, v = segment
    for source, target in ((u, v), (v, u)):
        if modified.has_edge(source, target):
            for key in list(modified[source][target]):
                modified.remove_edge(source, target, key)
    return modified


def _improve_segment(graph, segment):
    modified = graph.copy()
    u, v = segment
    for source, target in ((u, v), (v, u)):
        if modified.has_edge(source, target):
            for attributes in modified[source][target].values():
                attributes["scenario_cost_factor"] = IMPROVEMENT_FACTOR
                attributes["ztp_bike_infrastructure"] = "yes"
    return modified


def _segment_has_ztp(graph, segment):
    u, v = segment
    for source, target in ((u, v), (v, u)):
        if graph.has_edge(source, target):
            for attributes in graph[source][target].values():
                if str(attributes.get("ztp_bike_infrastructure", "no")).lower() == "yes":
                    return True
    return False


def _reference_trips(graph, groups, zone_by_node, agents, share, seed):
    allocation = calibration.allocate_od_trips(agents, share)
    pool_size = calibration.od_pool_size(groups, [allocation])
    trip_groups = calibration.draw_od_group_trips(
        graph, groups, zone_by_node, pool_size, seed
    )
    return trip_groups[0][: allocation[0]] + trip_groups[1][: allocation[1]]


def choose_scenario_edges(graph, candidates, groups, zone_by_node, agents, share):
    trips = _reference_trips(graph, groups, zone_by_node, agents, share, SCENARIO_SEEDS[0])
    crossings, _ = model.simulate(graph, trips, "shortest")
    segment_flow = {}
    for (u, v, _), count in crossings.items():
        segment = _segment(u, v)
        segment_flow[segment] = segment_flow.get(segment, 0) + count

    sensor_segments = {
        _segment(row.u, row.v) for row in candidates.itertuples(index=False)
    }
    ranked = sorted(segment_flow, key=segment_flow.get, reverse=True)

    closure_segment = None
    for segment in ranked:
        if segment in sensor_segments:
            continue
        modified = _remove_segment(graph, segment)
        if modified.number_of_edges() < graph.number_of_edges() and nx.is_strongly_connected(modified):
            closure_segment = segment
            break
    if closure_segment is None:
        raise RuntimeError("Nie znaleziono bezpiecznego odcinka do scenariusza zamknięcia.")

    sample_trips = trips[: min(300, len(trips))]
    baseline_routes = [
        model.find_route(graph, trip.origin, trip.destination, "scenario")
        for trip in sample_trips
    ]
    best_improvement = None
    best_changed = -1
    for segment in ranked[:100]:
        if (
            segment in sensor_segments
            or segment == closure_segment
            or _segment_has_ztp(graph, segment)
        ):
            continue
        modified = _improve_segment(graph, segment)
        changed = sum(
            model.find_route(modified, trip.origin, trip.destination, "scenario")
            != baseline
            for trip, baseline in zip(sample_trips, baseline_routes)
        )
        if changed > best_changed:
            best_improvement = segment
            best_changed = changed
    if best_improvement is None:
        raise RuntimeError("Nie znaleziono odcinka do scenariusza poprawy.")

    selection = pd.DataFrame(
        [
            {
                "scenario": "closure",
                "u": closure_segment[0],
                "v": closure_segment[1],
                "baseline_sample_flow": segment_flow[closure_segment],
                "selection_note": "Najbardziej obciążony odcinek spoza liczników, którego usunięcie zachowuje silną spójność grafu.",
            },
            {
                "scenario": "improvement",
                "u": best_improvement[0],
                "v": best_improvement[1],
                "baseline_sample_flow": segment_flow[best_improvement],
                "selection_note": f"Odcinek bez ZTP; koszt uogólniony zmniejszony do {IMPROVEMENT_FACTOR:.2f} długości.",
            },
        ]
    )
    return closure_segment, best_improvement, selection


def route_statistics(graph, trips, strategy, baseline_routes=None):
    lengths = []
    infrastructure_trips = 0
    changed = 0
    routes = []
    for index, trip in enumerate(trips):
        route = model.find_route(graph, trip.origin, trip.destination, strategy)
        routes.append(route)
        route_length = 0.0
        uses_infrastructure = False
        for u, v in zip(route, route[1:]):
            _, attributes = model.chosen_edge(graph, u, v, strategy)
            route_length += model.edge_length(attributes)
            if str(attributes.get("ztp_bike_infrastructure", "no")).lower() == "yes":
                uses_infrastructure = True
        lengths.append(route_length)
        infrastructure_trips += uses_infrastructure
        if baseline_routes is not None and route != baseline_routes[index]:
            changed += 1
    return {
        "mean_route_length_m": float(np.mean(lengths)),
        "infrastructure_trip_share_pct": infrastructure_trips / len(trips) * 100,
        "changed_routes_pct": changed / len(trips) * 100,
    }, routes


def run_scenarios(
    graph,
    candidates,
    groups,
    zone_by_node,
    agents,
    od_share,
    seeds,
):
    closure, improvement, selection = choose_scenario_edges(
        graph, candidates, groups, zone_by_node, agents, od_share
    )
    graphs = {
        "baseline": graph,
        "closure": _remove_segment(graph, closure),
        "improvement": _improve_segment(graph, improvement),
    }
    raw_rows = []
    print("\nScenariusze infrastrukturalne")
    for seed in seeds:
        print(f"  scenariusze: seed={seed}", flush=True)
        trips = _reference_trips(graph, groups, zone_by_node, agents, od_share, seed)
        baseline_stats, baseline_routes = route_statistics(graph, trips, "scenario")
        for scenario, scenario_graph in graphs.items():
            crossings, durations = model.simulate(scenario_graph, trips, "scenario")
            counts = calibration.count_sensor_passages(
                crossings, candidates, require_match=False
            )
            if scenario == "baseline":
                route_stats = baseline_stats | {"changed_routes_pct": 0.0}
            else:
                route_stats, _ = route_statistics(
                    scenario_graph, trips, "scenario", baseline_routes
                )
            raw_rows.append(
                {
                    "scenario": scenario,
                    "seed": seed,
                    "Kotlarska": counts["Kotlarska"],
                    "Grzegórzecka": counts["Grzegórzecka"],
                    "total_sensor_passages": counts["Kotlarska"] + counts["Grzegórzecka"],
                    "mean_travel_time_min": float(np.mean(durations) / 60),
                    **route_stats,
                }
            )

    raw = pd.DataFrame(raw_rows)
    metrics = [
        "Kotlarska",
        "Grzegórzecka",
        "total_sensor_passages",
        "mean_travel_time_min",
        "mean_route_length_m",
        "infrastructure_trip_share_pct",
        "changed_routes_pct",
    ]
    summary = raw.groupby("scenario")[metrics].agg(["mean", "std"]).reset_index()
    summary.columns = [
        column if isinstance(column, str) else "_".join(part for part in column if part)
        for column in summary.columns
    ]
    baseline = summary[summary["scenario"] == "baseline"].iloc[0]
    for metric in metrics:
        summary[f"delta_{metric}"] = summary[f"{metric}_mean"] - baseline[f"{metric}_mean"]
    return raw, summary, selection


def create_plots(demand_test, validation, scenario_summary):
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    primary = demand_test[
        (demand_test["day_type"] == PRIMARY_DAY_TYPE)
        & (demand_test["hour"] == PRIMARY_HOUR)
    ].sort_values("month")

    fig, axis = plt.subplots(figsize=(9, 4.8))
    axis.plot(primary["month"], primary["observed_total"], marker="o", label="obserwacja")
    axis.plot(
        primary["month"],
        primary["seasonal_prediction"],
        marker="o",
        label="model sezonowy",
    )
    axis.plot(
        primary["month"],
        primary["baseline_prediction"],
        linestyle="--",
        label="baseline bez miesiąca",
    )
    axis.set(title="Całkowity popyt w 2025 r. — dni robocze, 8:00", xlabel="Miesiąc", ylabel="rowery/h")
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
        axis.plot(subset["month"], subset["predicted_mean"], marker="o", label="symulacja")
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

    ordered = scenario_summary.set_index("scenario").loc[
        ["baseline", "closure", "improvement"]
    ]
    labels = ["bazowy", "zamknięcie", "poprawa"]
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.5))
    axes[0].bar(labels, ordered["mean_travel_time_min_mean"])
    axes[0].set_ylabel("min")
    axes[0].set_title("Średni czas podróży")
    axes[1].bar(labels, ordered["mean_route_length_m_mean"])
    axes[1].set_ylabel("m")
    axes[1].set_title("Średnia długość trasy")
    axes[2].bar(labels, ordered["changed_routes_pct_mean"])
    axes[2].set_ylabel("%")
    axes[2].set_title("Podróże ze zmienioną trasą")
    for axis in axes:
        axis.grid(axis="y", alpha=0.25)
        axis.tick_params(axis="x", rotation=15)
    fig.suptitle("Scenariusze infrastrukturalne")
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "scenario_comparison.png", dpi=180)
    plt.close(fig)


def create_scenario_map(graph, candidates, scenario_selection):
    """Zapisuje prostą mapę wybranych odcinków scenariuszowych i liczników."""
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    positions = {
        str(node): (float(attributes["x"]), float(attributes["y"]))
        for node, attributes in graph.nodes(data=True)
    }
    fig, axis = plt.subplots(figsize=(8, 8))
    nx.draw_networkx_edges(
        graph,
        positions,
        ax=axis,
        edge_color="#c8c8c8",
        width=0.45,
        alpha=0.65,
        arrows=False,
    )

    sensor_segments = sorted({_segment(row.u, row.v) for row in candidates.itertuples()})
    nx.draw_networkx_edges(
        graph,
        positions,
        edgelist=sensor_segments,
        ax=axis,
        edge_color="#2563eb",
        width=3.0,
        arrows=False,
    )
    colors = {"closure": "#dc2626", "improvement": "#16a34a"}
    for row in scenario_selection.itertuples(index=False):
        segment = [(str(row.u), str(row.v))]
        nx.draw_networkx_edges(
            graph,
            positions,
            edgelist=segment,
            ax=axis,
            edge_color=colors[row.scenario],
            width=4.0,
            arrows=False,
        )
    axis.legend(
        handles=[
            Line2D([0], [0], color="#2563eb", lw=3, label="liczniki"),
            Line2D([0], [0], color="#dc2626", lw=4, label="zamknięcie"),
            Line2D([0], [0], color="#16a34a", lw=4, label="poprawa"),
        ],
        loc="upper left",
    )
    axis.set_title("Odcinki wybrane do scenariuszy")
    axis.set_axis_off()
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "scenario_edges_map.png", dpi=180)
    plt.close(fig)


def _markdown_metrics(dataframe, key_column):
    header = f"| {key_column} | MAE | RMSE | WAPE | bias |\n|---|---:|---:|---:|---:|"
    rows = [header]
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
    scenario_summary,
    scenario_selection,
):
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    demand_weekday = demand_metrics[demand_metrics["subset"] == "weekday_08"].copy()
    scenario_lines = [
        "| Scenariusz | Kotlarska | Grzegórzecka | czas [min] | zmienione trasy |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in scenario_summary.itertuples(index=False):
        scenario_lines.append(
            f"| {row.scenario} | {row.Kotlarska_mean:.1f} | "
            f"{row.Grzegórzecka_mean:.1f} | {row.mean_travel_time_min_mean:.2f} | "
            f"{row.changed_routes_pct_mean:.1f}% |"
        )

    selected_lines = []
    for row in scenario_selection.itertuples(index=False):
        selected_lines.append(f"- `{row.scenario}`: odcinek `{row.u}–{row.v}` — {row.selection_note}")

    content = f"""# Raport końcowy — symulacja ruchu rowerowego

## Zakres

Model przewiduje bezwzględną średnią liczbę przejazdów na godzinę na licznikach
Kotlarska i Grzegórzecka. Model popytu uczono na latach 2023–2024. Rok 2025
pozostawiono wyłącznie do walidacji czasowej. Główny eksperyment dotyczy dni
roboczych o godzinie 8:00.

## Jakość danych

- wykonane kontrole: {len(quality_report)};
- zaliczone: {(quality_report['status'] == 'PASS').sum()};
- niezaliczone: {(quality_report['status'] == 'FAIL').sum()}.

Profile miesięczne są zgodne z danymi dziennymi, zawierają 24 godziny i nie
mają ujemnych wartości w okresie analitycznym. Punkty liczników są przypisane
do dwóch skierowanych krawędzi. Przyjęto założenie, że opublikowane natężenie
jest sumą obu kierunków.

## Model popytu

Model sezonowy jest średnią historyczną dla kombinacji miesiąc–typ dnia–godzina.
Baseline zna jedynie typ dnia i godzinę, ale ignoruje miesiąc.

{_markdown_metrics(demand_weekday.rename(columns={'model': 'wariant'}), 'wariant')}

## Kalibracja OD

- obserwowany udział Kotlarskiej w treningu: {observed_share:.3f};
- wybrany zagregowany udział grupy OD: {od_share:.3f};
- średnia liczba przejazdów przez liczniki na jednego agenta: {passages_per_agent:.4f}.

Pełna macierz 30 par OD nie jest identyfikowalna przy dwóch licznikach. Wynik
należy interpretować jako kalibrację jednego zagregowanego scenariusza OD.
Tabela `sensitivity_analysis.csv` pokazuje zmianę przewidywanego udziału
Kotlarskiej dla wszystkich sprawdzonych wartości `od_share` od 0,40 do 0,75.

## Walidacja zintegrowanego modelu na 2025 roku

{_markdown_metrics(validation_metrics, 'sensor')}

Przedziały predykcji wynikają z 30 realizacji z różnymi ziarnami. Parametry
modelu nie były ponownie dopasowywane do 2025 roku.

## Scenariusze infrastrukturalne

{chr(10).join(selected_lines)}

{chr(10).join(scenario_lines)}

Scenariusze są hipotetycznymi eksperymentami „co-jeśli”. Nie są prognozą
skutków zatwierdzonej inwestycji.

## Ograniczenia

- dostępne są tylko dwa liczniki, oba używane przy kalibracji struktury OD;
- nie wykonano niezależnej walidacji przestrzennej na trzecim liczniku;
- źródła i cele podróży są syntetyczne;
- model popytu odwzorowuje sezonowość historyczną, ale nie wykorzystuje pogody;
- sieć OSM i dane pomiarowe mogą reprezentować różne momenty w czasie;
- model nie zawiera korków, sygnalizacji ani interakcji między rowerzystami.

## Pliki wynikowe

- `calibration/results/processed/data_quality_report.csv`;
- `calibration/results/processed/demand_model_validation.csv`;
- `calibration/results/processed/od_share_calibration.csv`;
- `calibration/results/processed/final_validation.csv`;
- `calibration/results/processed/final_validation_metrics.csv`;
- `calibration/results/processed/sensitivity_analysis.csv`;
- `calibration/results/processed/scenario_results.csv`;
- `calibration/results/processed/scenario_summary.csv`;
- `reports/figures/demand_validation_2025.png`;
- `reports/figures/final_validation_2025.png`;
- `reports/figures/scenario_comparison.png`;
- `reports/figures/scenario_edges_map.png`.
"""
    REPORT_PATH.write_text(content, encoding="utf-8")


def main(validation_seed_count=30, scenario_seed_count=10):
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

    hourly = pd.read_csv(REFERENCE_PATH)
    dataset = build_demand_dataset(hourly)
    dataset.to_csv(RESULTS_DIR / "demand_dataset.csv", index=False)
    seasonal, demand_test, demand_metrics = prepare_demand_results(dataset)
    demand_test.to_csv(RESULTS_DIR / "demand_model_validation.csv", index=False)
    demand_metrics.to_csv(RESULTS_DIR / "demand_model_metrics.csv", index=False)

    graph, candidates, _ = calibration.load_confirmed_od_data()
    groups, zone_by_node = calibration.load_od_groups(graph)
    training = dataset[dataset["year"].isin(TRAIN_YEARS)]
    od_report, od_share, passages_per_agent = calibrate_od_share(
        graph, candidates, groups, zone_by_node, training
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

    selected_validation_seeds = VALIDATION_SEEDS[:validation_seed_count]
    validation, validation_metrics, validation_shares = run_final_validation(
        graph,
        candidates,
        groups,
        zone_by_node,
        demand_test,
        od_share,
        passages_per_agent,
        selected_validation_seeds,
    )
    validation.to_csv(RESULTS_DIR / "final_validation.csv", index=False)
    validation_metrics.to_csv(RESULTS_DIR / "final_validation_metrics.csv", index=False)
    validation_shares.to_csv(RESULTS_DIR / "final_validation_shares.csv", index=False)

    primary_reference = demand_test[
        (demand_test["month"] == REFERENCE_SCENARIO_MONTH)
        & (demand_test["day_type"] == PRIMARY_DAY_TYPE)
        & (demand_test["hour"] == PRIMARY_HOUR)
    ].iloc[0]
    scenario_agents = max(
        1, int(round(primary_reference["seasonal_prediction"] / passages_per_agent))
    )
    selected_scenario_seeds = SCENARIO_SEEDS[:scenario_seed_count]
    scenario_raw, scenario_summary, scenario_selection = run_scenarios(
        graph,
        candidates,
        groups,
        zone_by_node,
        scenario_agents,
        od_share,
        selected_scenario_seeds,
    )
    scenario_raw.to_csv(RESULTS_DIR / "scenario_results.csv", index=False)
    scenario_summary.to_csv(RESULTS_DIR / "scenario_summary.csv", index=False)
    scenario_selection.to_csv(RESULTS_DIR / "scenario_edge_selection.csv", index=False)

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
                "validation_seeds": ",".join(map(str, selected_validation_seeds)),
                "scenario_seeds": ",".join(map(str, selected_scenario_seeds)),
            }
        ]
    )
    parameters.to_csv(RESULTS_DIR / "final_model_parameters.csv", index=False)

    create_plots(demand_test, validation, scenario_summary)
    create_scenario_map(graph, candidates, scenario_selection)
    write_report(
        quality,
        demand_metrics,
        validation_metrics,
        od_share,
        float(od_report.iloc[0]["observed_Kotlarska_share"]),
        passages_per_agent,
        scenario_summary,
        scenario_selection,
    )

    print("\nModel popytu — 2025, dni robocze 8:00")
    print(
        demand_metrics[demand_metrics["subset"] == "weekday_08"].to_string(index=False)
    )
    print("\nWalidacja zintegrowana")
    print(validation_metrics.to_string(index=False))
    print("\nScenariusze")
    print(scenario_summary.to_string(index=False))
    print(f"\nRaport: {REPORT_PATH}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--validation-seeds",
        type=int,
        default=30,
        choices=range(1, 31),
        metavar="1-30",
    )
    parser.add_argument(
        "--scenario-seeds",
        type=int,
        default=10,
        choices=range(1, 11),
        metavar="1-10",
    )
    args = parser.parse_args()
    main(args.validation_seeds, args.scenario_seeds)
