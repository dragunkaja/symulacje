"""Run both alpha routing strategies for the same synthetic hourly demand."""

import argparse
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean

from model_alpha import GRAPH_PATH, SIMULATION_SECONDS, draw_trips, load_network
from sensors import load_sensor_map
from simulator import simulate
from verify_alpha import verify

SENSOR_MAP = Path("configs/sensor_map.csv")
SENSOR_SOURCE = "metadane_licznikow.csv"


def draw_hourly_demand(graph, hourly_trips, warm_up_seconds, seed):
    """Keep N starts in the observed hour and generate warm-up starts separately."""
    trips = draw_trips(graph, hourly_trips, seed=seed)
    warm_up_count = round(hourly_trips * warm_up_seconds / SIMULATION_SECONDS)
    if warm_up_count:
        trips += [
            replace(trip, start_second=trip.start_second * warm_up_seconds / SIMULATION_SECONDS
                    - warm_up_seconds)
            for trip in draw_trips(graph, warm_up_count, seed=seed + 1)
        ]
    return trips


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trips-per-hour", type=int, default=1200)
    parser.add_argument("--warm-up-minutes", type=int, default=15)
    parser.add_argument("--preference", type=float, required=True,
                        help="Scenario multiplier for infrastructure edges, in (0, 1].")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output-dir", type=Path, default=Path("results/alpha_des"))
    parser.add_argument("--plot", action="store_true", help="Save a comparison plot.")
    args = parser.parse_args()
    if args.trips_per_hour <= 0 or args.warm_up_minutes < 0:
        parser.error("Use a positive trip count and a nonnegative warm-up.")
    if not 0 < args.preference <= 1:
        parser.error("--preference must be in (0, 1].")

    graph = load_network(GRAPH_PATH, bicycle_only=True)
    sensors = load_sensor_map(SENSOR_MAP, graph)
    trips = draw_hourly_demand(graph, args.trips_per_hour, args.warm_up_minutes * 60, args.seed)
    report = {
        "graph_sha256": sha256(GRAPH_PATH.read_bytes()).hexdigest(),
        "graph_nodes": graph.number_of_nodes(),
        "graph_edges": graph.number_of_edges(),
        "sensor_map_sha256": sha256(SENSOR_MAP.read_bytes()).hexdigest(),
        "sensor_source": SENSOR_SOURCE,
        "sensor_status": "provisional",
        "sensor_directions": "both (assumption)",
        "hour": "08:00–09:00",
        "seed": args.seed,
        "warm_up_seed": args.seed + 1,
        "warm_up_minutes": args.warm_up_minutes,
        "warm_up_starts": len(trips) - args.trips_per_hour,
        "trips_per_hour": args.trips_per_hour,
        "demand": "balanced across directed OD pairs",
        "strategies": {},
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    window = (0, SIMULATION_SECONDS)
    scenarios = []
    for strategy, preference, label in (
        ("shortest", 1.0, "Najkrótsza trasa"),
        ("infrastructure_preferred", args.preference, "Preferencja infrastruktury"),
    ):
        result = simulate(graph, trips, sensors, strategy, window=window, preference=preference)
        verification = verify(graph, trips, sensors, result, strategy, preference, window)
        scenarios.append((label, result))
        travel_times = result.travel_times
        measured = [rider for rider in result.cyclists if 0 <= rider.trip.start_second < SIMULATION_SECONDS]
        report["strategies"][strategy] = {
            "preference": preference,
            "cyclists": len(result.cyclists),
            "started_in_window": result.started_in_window,
            "completed": len(travel_times),
            "verification": verification,
            "sensor_crossings_in_window": dict(result.sensor_counts),
            "mean_travel_minutes": round(mean(travel_times) / 60, 3),
            "mean_travel_minutes_for_window_departures": round(mean(
                rider.arrival_time - rider.trip.start_second for rider in measured
            ) / 60, 3),
        }

    shortest, preferred = (result for _, result in scenarios)
    report["agents_with_changed_route"] = sum(
        first.route != second.route for first, second in zip(shortest.cyclists, preferred.cyclists)
    )
    if args.plot:
        from plot_alpha import plot_results

        plot_results(graph, scenarios, window, args.output_dir / "comparison.png")

    output = json.dumps(report, ensure_ascii=False, indent=2)
    (args.output_dir / "summary.json").write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
