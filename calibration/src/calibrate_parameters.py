"""Kalibracja popytu OD uruchamiana na wspólnym silniku DES.

Aktywna kalibracja korzysta z tego samego grafu, mapy czujników, okna
pomiarowego i mechanizmu trasowania co ``src/run_alpha.py``.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from random import Random
import sys

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import model_alpha as model
from sensors import load_sensor_map
from simulator import simulate as des_simulate


REFERENCE_PATH = ROOT / "calibration/results/processed/calibration_hourly_reference.csv"
OD_MATRIX_PATH = ROOT / "calibration/results/processed/od_assignment_matrix.csv"
SENSOR_MAP_PATH = ROOT / "configs/sensor_map.csv"
OUTPUT_DIR = ROOT / "calibration/results/processed"

SENSORS = ["Kotlarska", "Grzegórzecka"]
SENSOR_IDS = {"Kotlarska": "kotlarska", "Grzegórzecka": "grzegorzecka"}
WINDOW = (0, model.SIMULATION_SECONDS)
WARM_UP_SECONDS = 15 * 60
PREFERRED_STRATEGY_FACTOR = 0.90

OD_N_VALUES = range(800, 1601, 50)
OD_SHARES = [percent / 1000 for percent in range(400, 751, 25)]
FIT_SEEDS = range(42, 47)
VALIDATION_SEEDS = range(47, 52)


def load_targets(month=10, *, years=(2025,)):
    reference = pd.read_csv(REFERENCE_PATH)
    selected = reference[
        reference["year"].isin(years)
        & (reference["month"] == month)
        & (reference["day_type"] == "weekday")
        & (reference["hour"] == 8)
    ]
    targets = selected.groupby("sensor")["avg"].mean().to_dict()
    if any(sensor not in targets for sensor in SENSORS):
        raise ValueError("Brak danych referencyjnych dla obu liczników.")
    return targets


def load_calibration_inputs(month=10):
    """Wczytuje jedyny aktywny graf i jedyną mapę czujników."""
    graph = model.load_network(ROOT / model.GRAPH_PATH, bicycle_only=True)
    sensors = load_sensor_map(SENSOR_MAP_PATH, graph)
    if {sensor.sensor_id for sensor in sensors} != set(SENSOR_IDS.values()):
        raise ValueError("Mapa czujników nie zawiera dokładnie obu liczników.")
    return graph, sensors, load_targets(month)


def count_sensor_passages(sensor_counts):
    """Tłumaczy stabilne identyfikatory na etykiety z tabel pomiarowych."""
    return {
        label: int(sensor_counts.get(sensor_id, 0))
        for label, sensor_id in SENSOR_IDS.items()
    }


def simulate_sensor_counts(
    graph,
    trips,
    sensors,
    strategy="shortest",
    *,
    preference=1.0,
):
    result = des_simulate(
        graph,
        trips,
        sensors,
        strategy,
        window=WINDOW,
        preference=preference,
    )
    return count_sensor_passages(result.sensor_counts)


def calculate_metrics(counts, targets):
    errors = np.array([counts[sensor] - targets[sensor] for sensor in SENSORS])
    return {
        "MAE": np.mean(np.abs(errors)),
        "RMSE": np.sqrt(np.mean(errors**2)),
        "WAPE_pct": np.abs(errors).sum() / sum(targets.values()) * 100,
    }


def load_od_groups(graph):
    zones = model.load_zones(graph)
    zone_by_node = {node: zone for zone, nodes in zones.items() for node in nodes}
    matrix = pd.read_csv(
        OD_MATRIX_PATH, dtype={"origin_zone": str, "destination_zone": str}
    )
    pairs = list(zip(matrix["origin_zone"], matrix["destination_zone"]))
    expected = {
        (origin, destination)
        for origin in zones
        for destination in zones
        if origin != destination
    }
    if len(pairs) != len(expected) or set(pairs) != expected:
        raise ValueError(
            "Macierz OD nie odpowiada strefom aktywnego grafu. "
            "Uruchom calibration/src/analyze_od_identifiability.py."
        )
    favors_kotlarska = matrix["p_Kotlarska"] > matrix["p_Grzegorzecka"]
    first_group = {pair for pair, favored in zip(pairs, favors_kotlarska) if favored}
    groups = sorted(first_group), sorted(expected - first_group)
    if not all(groups):
        raise ValueError("Obie zagregowane grupy OD muszą zawierać pary stref.")
    return groups, zone_by_node


def summarize_od_runs(runs, targets):
    return {
        **{sensor: np.mean([counts[sensor] for counts in runs]) for sensor in SENSORS},
        **pd.DataFrame([calculate_metrics(counts, targets) for counts in runs])
        .mean()
        .to_dict(),
    }


def allocate_od_trips(agents, share):
    first = round(agents * share)
    return first, agents - first


def od_pool_size(groups, allocations):
    trips_per_pair = max(
        (max(sizes) + len(pairs) - 1) // len(pairs)
        for pairs, sizes in zip(groups, zip(*allocations))
    )
    return trips_per_pair * sum(map(len, groups))


def draw_od_group_trips(graph, groups, zone_by_node, pool_size, seed):
    pools = defaultdict(list)
    for trip in model.draw_trips(graph, pool_size, seed=seed):
        pools[zone_by_node[trip.origin], zone_by_node[trip.destination]].append(trip)

    rng = Random(seed)
    trip_groups = []
    for pairs in groups:
        order = rng.sample(pairs, len(pairs))
        trip_groups.append(
            [trip for row in zip(*(pools[pair] for pair in order)) for trip in row]
        )
    return trip_groups


def _warm_up_trips(trips, warm_up_seconds=WARM_UP_SECONDS):
    return [
        replace(
            trip,
            start_second=(
                trip.start_second * warm_up_seconds / model.SIMULATION_SECONDS
                - warm_up_seconds
            ),
        )
        for trip in trips
    ]


def _incremental_counts(
    graph,
    sensors,
    trips,
    sizes,
    strategy,
    preference,
):
    totals = dict.fromkeys(SENSORS, 0)
    counts_by_size = {0: totals.copy()}
    offset = 0
    for size in sizes:
        counts = simulate_sensor_counts(
            graph,
            trips[offset:size],
            sensors,
            strategy,
            preference=preference,
        )
        totals = {sensor: totals[sensor] + counts[sensor] for sensor in SENSORS}
        counts_by_size[size] = totals.copy()
        offset = size
    return counts_by_size


def run_configurations(
    graph,
    sensors,
    groups,
    zone_by_node,
    configurations,
    seeds,
    strategy="shortest",
    *,
    preference=1.0,
):
    """Uruchamia konfiguracje na wspólnych próbach popytu wraz z rozgrzewką."""
    allocations = [allocate_od_trips(n, share) for n, share in configurations]
    warm_allocations = [
        tuple(round(size * WARM_UP_SECONDS / model.SIMULATION_SECONDS) for size in sizes)
        for sizes in allocations
    ]
    requested_sizes = [sorted(set(sizes)) for sizes in zip(*allocations)]
    requested_warm_sizes = [sorted(set(sizes)) for sizes in zip(*warm_allocations)]
    pool_size = od_pool_size(groups, allocations)
    warm_pool_size = od_pool_size(groups, warm_allocations)
    runs = [[] for _ in configurations]

    for seed in seeds:
        print(f"  symulacja DES: strategia={strategy}, seed={seed}", flush=True)
        trip_groups = draw_od_group_trips(graph, groups, zone_by_node, pool_size, seed)
        warm_groups = [
            _warm_up_trips(trips)
            for trips in draw_od_group_trips(
                graph, groups, zone_by_node, warm_pool_size, seed + 100_000
            )
        ]

        group_counts = []
        for group_index in range(len(groups)):
            main_counts = _incremental_counts(
                graph,
                sensors,
                trip_groups[group_index],
                requested_sizes[group_index],
                strategy,
                preference,
            )
            warm_counts = _incremental_counts(
                graph,
                sensors,
                warm_groups[group_index],
                requested_warm_sizes[group_index],
                strategy,
                preference,
            )
            group_counts.append((main_counts, warm_counts))

        for position, allocation in enumerate(allocations):
            warm_allocation = warm_allocations[position]
            runs[position].append(
                {
                    sensor: sum(
                        group_counts[group_index][0][allocation[group_index]][sensor]
                        + group_counts[group_index][1][warm_allocation[group_index]][sensor]
                        for group_index in range(len(groups))
                    )
                    for sensor in SENSORS
                }
            )
    return runs


def od_grid_configurations(groups):
    baseline = (600, len(groups[0]) / sum(map(len, groups)))
    return [(n, share) for n in OD_N_VALUES for share in OD_SHARES], baseline


def calibrate_od():
    graph, sensors, targets = load_calibration_inputs()
    groups, zone_by_node = load_od_groups(graph)
    grid, baseline = od_grid_configurations(groups)
    fit_runs = run_configurations(
        graph, sensors, groups, zone_by_node, [*grid, baseline], FIT_SEEDS
    )
    fit_results = pd.DataFrame(
        [
            {"agents": n, "od_share": share, **summarize_od_runs(runs, targets)}
            for (n, share), runs in zip(grid, fit_runs)
        ]
    )
    best_index = fit_results.sort_values(["MAE", "RMSE"]).index[0]
    best = grid[best_index]

    validation_targets = load_targets(month=11)
    validation_runs = run_configurations(
        graph,
        sensors,
        groups,
        zone_by_node,
        [best, baseline],
        VALIDATION_SEEDS,
    )
    evaluation = []
    for period, observed, seeds, selected_runs in (
        ("2025-10", targets, FIT_SEEDS, [fit_runs[best_index], fit_runs[-1]]),
        ("2025-11", validation_targets, VALIDATION_SEEDS, validation_runs),
    ):
        comparisons = zip(("calibrated_od", "uniform_od"), (best, baseline), selected_runs)
        for label, (n, share), runs in comparisons:
            evaluation.append(
                {
                    "period": period,
                    "scenario": label,
                    "agents": n,
                    "od_share": share,
                    "seeds": ",".join(map(str, seeds)),
                    **{f"observed_{sensor}": observed[sensor] for sensor in SENSORS},
                    **summarize_od_runs(runs, observed),
                }
            )
    report = pd.DataFrame(evaluation)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    fit_results.to_csv(
        OUTPUT_DIR / "od_calibration_grid.csv", index=False, float_format="%.6f"
    )
    report.to_csv(
        OUTPUT_DIR / "od_calibration_evaluation.csv", index=False, float_format="%.6f"
    )
    print(report.to_string(index=False))


def compare_od_strategies():
    parameters_path = OUTPUT_DIR / "final_model_parameters.csv"
    if not parameters_path.is_file():
        raise FileNotFoundError("Uruchom najpierw calibration/src/final_pipeline.py.")
    parameters = pd.read_csv(parameters_path).iloc[0]
    configuration = (1000, float(parameters["od_share"]))

    graph, sensors, fit_targets = load_calibration_inputs()
    groups, zone_by_node = load_od_groups(graph)
    rows = []
    for period, targets, seeds in (
        ("2025-10", fit_targets, FIT_SEEDS),
        ("2025-11", load_targets(month=11), VALIDATION_SEEDS),
    ):
        for strategy, preference in (
            ("shortest", 1.0),
            ("infrastructure_preferred", PREFERRED_STRATEGY_FACTOR),
        ):
            selected_runs = run_configurations(
                graph,
                sensors,
                groups,
                zone_by_node,
                [configuration],
                seeds,
                strategy,
                preference=preference,
            )[0]
            errors = [calculate_metrics(counts, targets)["MAE"] for counts in selected_runs]
            rows.append(
                {
                    "period": period,
                    "strategy": strategy,
                    "preference": preference,
                    "agents": configuration[0],
                    "od_share": configuration[1],
                    "seeds": ",".join(map(str, seeds)),
                    **{f"observed_{sensor}": targets[sensor] for sensor in SENSORS},
                    **summarize_od_runs(selected_runs, targets),
                    "MAE_min": min(errors),
                    "MAE_max": max(errors),
                }
            )
    report = pd.DataFrame(rows)
    report.to_csv(
        OUTPUT_DIR / "od_strategy_comparison.csv", index=False, float_format="%.6f"
    )
    print(report.to_string(index=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--compare-strategies",
        action="store_true",
        help="Porównaj dwie aktywne strategie na tych samych podróżach.",
    )
    args = parser.parse_args()
    if args.compare_strategies:
        compare_od_strategies()
    else:
        calibrate_od()


if __name__ == "__main__":
    main()
