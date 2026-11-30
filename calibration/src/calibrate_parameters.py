import argparse
from collections import defaultdict
from pathlib import Path
from random import Random
import sys

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import model_alpha as model

CANDIDATES_PATH = ROOT / "calibration/results/processed/sensor_edge_candidates_alpha.csv"
REFERENCE_PATH = ROOT / "calibration/results/processed/calibration_hourly_reference.csv"
OD_MATRIX_PATH = ROOT / "calibration/results/processed/od_assignment_matrix.csv"
OUTPUT_DIR = ROOT / "calibration/results/processed"

N_VALUES = [400, 500, 600, 700, 717, 800, 900, 1000, 1100]
BIKE_FACTORS = [1.00, 0.95, 0.90, 0.85, 0.80, 0.75, 0.70]

SENSORS = ["Kotlarska", "Grzegórzecka"]
OD_N_VALUES = range(800, 1601, 50)
OD_SHARES = [percent / 1000 for percent in range(400, 751, 25)]
FIT_SEEDS = range(42, 47)
VALIDATION_SEEDS = range(47, 52)


def load_data(month=10):
    candidates = pd.read_csv(
        CANDIDATES_PATH,
        dtype={"u": str, "v": str, "key": str}
    )

    candidates = candidates[
        candidates["coord_source"] == "metadane_licznikow.csv"
    ]

    reference = pd.read_csv(REFERENCE_PATH)

    reference = reference[
        (reference["year"] == 2025)
        & (reference["month"] == month)
        & (reference["day_type"] == "weekday")
        & (reference["hour"] == 8)
    ]

    targets = reference.set_index("sensor")["avg"].to_dict()

    if any(sensor not in targets for sensor in SENSORS):
        raise ValueError("Brak danych referencyjnych.")

    return candidates, targets



def count_sensor_passages(crossings, candidates, *, require_match=True):
    normalized_crossings = {
        (str(u), str(v), str(key)): count
        for (u, v, key), count in crossings.items()
    }

    result = {sensor: 0 for sensor in SENSORS}
    matched_edges = 0

    for row in candidates.itertuples(index=False):
        edge = (str(row.u), str(row.v), str(row.key))

        if edge in normalized_crossings:
            matched_edges += 1

        result[row.sensor_name] += normalized_crossings.get(edge, 0)

    if require_match and matched_edges == 0:
        raise RuntimeError(
            "Nie znaleziono żadnej krawędzi licznika w wynikach symulacji."
        )

    return result


def calculate_metrics(counts, targets):
    errors = np.array([
        counts[sensor] - targets[sensor]
        for sensor in SENSORS
    ])

    return {
        "MAE": np.mean(np.abs(errors)),
        "RMSE": np.sqrt(np.mean(errors ** 2)),
        "WAPE_pct": (
            np.abs(errors).sum()
            / sum(targets.values()) * 100
        )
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
        raise ValueError("Macierz OD nie odpowiada parom stref w grafie.")
    favors_kotlarska = matrix["p_Kotlarska"] > matrix["p_Grzegorzecka"]
    kotlarska_pairs = {pair for pair, favored in zip(pairs, favors_kotlarska) if favored}
    groups = sorted(kotlarska_pairs), sorted(expected - kotlarska_pairs)
    if not all(groups):
        raise ValueError("Obie grupy OD muszą zawierać pary stref.")
    return groups, zone_by_node


def summarize_od_runs(runs, targets):
    return {
        **{sensor: np.mean([counts[sensor] for counts in runs]) for sensor in SENSORS},
        **pd.DataFrame([calculate_metrics(counts, targets) for counts in runs]).mean().to_dict(),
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
        trip_groups.append([trip for row in zip(*(pools[pair] for pair in order)) for trip in row])
    return trip_groups


def run_od_grid(graph, candidates, groups, zone_by_node, configurations, seeds):
    """Sum passages from shared trip samples. Trips in model alpha are independent."""
    allocations = [allocate_od_trips(n, share) for n, share in configurations]
    requested_sizes = [sorted(set(sizes)) for sizes in zip(*allocations)]
    pool_size = od_pool_size(groups, allocations)
    runs = [[] for _ in configurations]

    for seed in seeds:
        print(f"Symulacja OD, seed={seed}", flush=True)
        trip_groups = draw_od_group_trips(graph, groups, zone_by_node, pool_size, seed)
        group_counts = []
        for trips, sizes in zip(trip_groups, requested_sizes):
            totals = dict.fromkeys(SENSORS, 0)
            counts_by_size = {}
            offset = 0
            for size in sizes:
                crossings, _ = model.simulate(graph, trips[offset:size], "shortest")
                counts = count_sensor_passages(crossings, candidates, require_match=False)
                totals = {sensor: totals[sensor] + counts[sensor] for sensor in SENSORS}
                counts_by_size[size] = totals
                offset = size
            group_counts.append(counts_by_size)

        for position, (first, second) in enumerate(allocations):
            runs[position].append({
                sensor: group_counts[0][first][sensor] + group_counts[1][second][sensor]
                for sensor in SENSORS
            })
    return runs


def load_confirmed_od_data():
    candidates, targets = load_data()
    candidates = candidates[candidates["confirmed"]]
    graph = model.load_network(model.GRAPH_PATH)
    graph_edges = {(str(u), str(v), str(key)) for u, v, key in graph.edges(keys=True)}
    sensor_edges = set(zip(candidates["u"], candidates["v"], candidates["key"]))
    if set(candidates["sensor_name"]) != set(SENSORS) or not sensor_edges <= graph_edges:
        raise ValueError("Brak poprawnego, potwierdzonego przypisania dla obu liczników.")
    return graph, candidates, targets


def od_grid_configurations(groups):
    baseline = (600, len(groups[0]) / sum(map(len, groups)))
    grid = [(n, share) for n in OD_N_VALUES for share in OD_SHARES]
    return grid, baseline


def calibrate_od():
    graph, candidates, targets = load_confirmed_od_data()
    groups, zone_by_node = load_od_groups(graph)
    grid, baseline = od_grid_configurations(groups)
    fit_runs = run_od_grid(graph, candidates, groups, zone_by_node, [*grid, baseline], FIT_SEEDS)
    fit_results = pd.DataFrame([
        {"agents": n, "od_share": share, **summarize_od_runs(runs, targets)}
        for (n, share), runs in zip(grid, fit_runs)
    ])
    best_index = fit_results.sort_values(["MAE", "RMSE"]).index[0]
    best = grid[best_index]

    _, validation_targets = load_data(month=11)
    validation_runs = run_od_grid(
        graph, candidates, groups, zone_by_node, [best, baseline], VALIDATION_SEEDS
    )
    evaluation = []
    for period, observed, seeds, selected_runs in (
        ("2025-10", targets, FIT_SEEDS, [fit_runs[best_index], fit_runs[-1]]),
        ("2025-11", validation_targets, VALIDATION_SEEDS, validation_runs),
    ):
        comparisons = zip(("calibrated_od", "uniform_od"), (best, baseline), selected_runs)
        for label, (n, share), runs in comparisons:
            evaluation.append({
                "period": period,
                "scenario": label,
                "agents": n,
                "od_share": share,
                "seeds": ",".join(map(str, seeds)),
                **{f"observed_{sensor}": observed[sensor] for sensor in SENSORS},
                **summarize_od_runs(runs, observed),
            })
    report = pd.DataFrame(evaluation)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    fit_results.to_csv(OUTPUT_DIR / "od_calibration_grid.csv", index=False, float_format="%.6f")
    report.to_csv(OUTPUT_DIR / "od_calibration_evaluation.csv", index=False, float_format="%.6f")
    print(report.to_string(index=False))


def compare_od_strategies():
    evaluation_path = OUTPUT_DIR / "od_calibration_evaluation.csv"
    if not evaluation_path.is_file():
        raise FileNotFoundError("Uruchom najpierw kalibrację z opcją --od.")
    evaluation = pd.read_csv(evaluation_path)
    fit = evaluation.loc[
        (evaluation["period"] == "2025-10") & (evaluation["scenario"] == "calibrated_od")
    ].iloc[0]
    agents, share = int(fit["agents"]), float(fit["od_share"])
    allocation = allocate_od_trips(agents, share)

    graph, candidates, fit_targets = load_confirmed_od_data()
    _, validation_targets = load_data(month=11)
    groups, zone_by_node = load_od_groups(graph)
    grid, baseline = od_grid_configurations(groups)
    fit_allocations = [allocate_od_trips(n, weight) for n, weight in [*grid, baseline]]
    validation_allocations = [allocation, allocate_od_trips(*baseline)]
    periods = (
        ("2025-10", fit_targets, FIT_SEEDS, fit_allocations),
        ("2025-11", validation_targets, VALIDATION_SEEDS, validation_allocations),
    )
    strategies = ("shortest", "bike_preferred_osm")
    rows = []
    for period, targets, seeds, allocations in periods:
        pool_size = od_pool_size(groups, allocations)
        runs = {strategy: [] for strategy in strategies}
        for seed in seeds:
            print(f"Porównanie strategii, okres={period}, seed={seed}", flush=True)
            trip_groups = draw_od_group_trips(graph, groups, zone_by_node, pool_size, seed)
            trips = trip_groups[0][:allocation[0]] + trip_groups[1][:allocation[1]]
            for strategy in strategies:
                crossings, _ = model.simulate(graph, trips, strategy)
                counts = count_sensor_passages(crossings, candidates, require_match=False)
                runs[strategy].append(counts)

        for strategy, counts_by_seed in runs.items():
            errors = [calculate_metrics(counts, targets)["MAE"] for counts in counts_by_seed]
            rows.append({
                "period": period,
                "strategy": strategy,
                "agents": agents,
                "od_share": share,
                "seeds": ",".join(map(str, seeds)),
                **{f"observed_{sensor}": targets[sensor] for sensor in SENSORS},
                **summarize_od_runs(counts_by_seed, targets),
                "MAE_min": min(errors),
                "MAE_max": max(errors),
            })
    report = pd.DataFrame(rows)
    report.to_csv(OUTPUT_DIR / "od_strategy_comparison.csv", index=False, float_format="%.6f")
    print(report.to_string(index=False))


def main():
    candidates, targets = load_data()
    graph = model.load_network(model.GRAPH_PATH)

    demand_results = []

    print("KALIBRACJA LICZBY AGENTÓW")

    for n in N_VALUES:
        trips = model.draw_trips(
            graph,
            n,
            seed=model.SEED
        )

        crossings, _ = model.simulate(
            graph,
            trips,
            "shortest"
        )

        counts = count_sensor_passages(crossings, candidates)
        metrics = calculate_metrics(counts, targets)

        demand_results.append({
            "agents": n,
            **counts,
            **metrics
        })

        print(
            f"N={n}: "
            f"Kotlarska={counts['Kotlarska']}, "
            f"Grzegorzecka={counts['Grzegórzecka']}, "
            f"MAE={metrics['MAE']:.2f}"
        )

    demand_df = pd.DataFrame(demand_results)
    best_row = demand_df.sort_values(
        ["MAE", "RMSE"]
    ).iloc[0]

    best_n = int(best_row["agents"])

    trips = model.draw_trips(
        graph,
        best_n,
        seed=model.SEED
    )

    factor_results = []

    print("\nKALIBRACJA PREFERENCJI INFRASTRUKTURY")

    for factor in BIKE_FACTORS:
        model.BIKE_PREFERENCE_FACTOR = factor

        crossings, _ = model.simulate(
            graph,
            trips,
            "bike_preferred"
        )

        counts = count_sensor_passages(crossings, candidates)
        metrics = calculate_metrics(counts, targets)

        factor_results.append({
            "agents": best_n,
            "bike_preference_factor": factor,
            **counts,
            **metrics
        })

        print(
            f"beta={factor}: "
            f"Kotlarska={counts['Kotlarska']}, "
            f"Grzegorzecka={counts['Grzegórzecka']}, "
            f"MAE={metrics['MAE']:.2f}"
        )

    factor_df = pd.DataFrame(factor_results)

    best_factor = factor_df.sort_values(
        ["MAE", "RMSE"]
    ).iloc[0]

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    demand_df.to_csv(
        OUTPUT_DIR / "demand_calibration.csv",
        index=False
    )

    factor_df.to_csv(
        OUTPUT_DIR / "preference_calibration.csv",
        index=False
    )

    print("\nNAJLEPSZA LICZBA AGENTÓW:")
    print(best_row.to_string())

    print("\nNAJLEPSZY WSPÓŁCZYNNIK:")
    print(best_factor.to_string())

    print("\nZapisano wyniki w:", OUTPUT_DIR)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--od", action="store_true", help="Kalibruj liczbę podróży oraz udział grupy OD.")
    mode.add_argument("--compare-od", action="store_true", help="Porównaj trasy OSM na wspólnych podróżach OD.")
    args = parser.parse_args()
    if args.od:
        calibrate_od()
    elif args.compare_od:
        compare_od_strategies()
    else:
        main()
