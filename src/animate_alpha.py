
"""Animate cyclists moving through the simulated bicycle network."""

import argparse
import os
from pathlib import Path
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FuncAnimation, PillowWriter
from pyproj import Transformer

from model_alpha import (
    GRAPH_PATH,
    SIMULATION_SECONDS,
    load_network,
)
from run_alpha import draw_hourly_demand
from sensors import load_sensor_map
from simulator import simulate


ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--strategy",
        choices=["shortest", "infrastructure_preferred"],
        default="shortest",
    )
    parser.add_argument("--trips-per-hour", type=int, default=1200)
    parser.add_argument("--preference", type=float, default=0.90)
    parser.add_argument(
        "--step",
        type=int,
        default=10,
        help="Simulation seconds between animation frames.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("results/alpha_des/animation.gif"),
    )

    args = parser.parse_args()

    os.chdir(ROOT)

    # Load graph, sensors and demand.
    graph = load_network(GRAPH_PATH, bicycle_only=True)
    
    sensors = load_sensor_map(Path("configs/sensor_map.csv"), graph)

    warm_up_seconds = 15 * 60

    trips = draw_hourly_demand(
        graph,
        args.trips_per_hour,
        warm_up_seconds,
        seed=42,
    )

    preference = (
        1.0 if args.strategy == "shortest"
        else args.preference
    )

    print("Uruchamiam symulację...")

    result = simulate(
        graph,
        trips,
        sensors,
        args.strategy,
        window=(0, SIMULATION_SECONDS),
        preference=preference,
    )

    print(f"Zasymulowano {len(result.cyclists)} rowerzystów.")

    # Convert coordinates from EPSG:4326 to EPSG:3857.
    transformer = Transformer.from_crs(
        "EPSG:4326",
        "EPSG:3857",
        always_xy=True,
    )

    def coordinates(node):
        data = graph.nodes[node]

        return transformer.transform(
            data["x"],
            data["y"],
        )

    # Calculate map boundaries.
    all_coordinates = [
        coordinates(node)
        for node in graph.nodes
    ]

    all_x = [point[0] for point in all_coordinates]
    all_y = [point[1] for point in all_coordinates]

    margin_x = (max(all_x) - min(all_x)) * 0.05
    margin_y = (max(all_y) - min(all_y)) * 0.05

    xmin = min(all_x) - margin_x
    xmax = max(all_x) + margin_x
    ymin = min(all_y) - margin_y
    ymax = max(all_y) + margin_y

    # Create figure and set map boundaries.
    fig, ax = plt.subplots(figsize=(12, 9))

    ax.set_xlim(xmin, xmax)
    ax.set_ylim(ymin, ymax)

    # Add OpenStreetMap background.
    print("Pobieram mapę OpenStreetMap...")

    # Draw bicycle road network.
    print("Rysuję graf rowerowy...")

    for u, v, data in graph.edges(data=True):
        x1, y1 = coordinates(u)
        x2, y2 = coordinates(v)

        ax.plot(
            [x1, x2],
            [y1, y2],
            color="gray",
            linewidth=0.7,
            alpha=0.7,
            zorder=2,
        )

    # Draw sensor positions.
    node_lookup = {
        str(node): node
        for node in graph.nodes
    }

    for sensor in sensors:
        u, v = sensor.edge[:2]

        u = node_lookup.get(str(u))
        v = node_lookup.get(str(v))

        if u is None or v is None:
            continue

        x1, y1 = coordinates(u)
        x2, y2 = coordinates(v)

        fraction = sensor.fraction

        sx = x1 + fraction * (x2 - x1)
        sy = y1 + fraction * (y2 - y1)

        ax.scatter(
            sx,
            sy,
            color="red",
            marker="D",
            s=35,
            zorder=4,
        )

    # Precompute cyclist movements along edges.
    movements = []

    for rider in result.cyclists:
        rider_movements = []

        for (edge, entry), (exit_edge, exit_time) in zip(
            rider.edge_entries,
            rider.edge_exits,
        ):
            u, v, key = edge

            x1, y1 = coordinates(u)
            x2, y2 = coordinates(v)

            rider_movements.append(
                (entry, exit_time, x1, y1, x2, y2)
            )

        movements.append(rider_movements)

    # Create animated cyclist dots.
    cyclists_plot = ax.scatter(
        [],
        [],
        s=12,
        color="royalblue",
        alpha=0.9,
        zorder=3,
    )

    # Simulation clock.
    clock = ax.text(
        0.02,
        0.96,
        "",
        transform=ax.transAxes,
        fontsize=12,
        verticalalignment="top",
        bbox=dict(
            facecolor="white",
            alpha=0.85,
        ),
        zorder=5,
    )

    strategy_name = (
        "Najkrótsza trasa"
        if args.strategy == "shortest"
        else "Preferencja infrastruktury"
    )

    ax.set_title(
        f"Symulacja ruchu rowerowego – {strategy_name}",
        fontsize=14,
    )

    ax.set_aspect("equal")
    ax.axis("off")

    # Animation time: warm-up + measured hour.
    frames = np.arange(
        -warm_up_seconds,
        SIMULATION_SECONDS + 1,
        args.step,
    )

    def update(current_time):
        positions = []

        for rider_movements in movements:
            for t0, t1, x1, y1, x2, y2 in rider_movements:

                if t0 <= current_time < t1:
                    fraction = (current_time - t0) / (t1 - t0)

                    x = x1 + fraction * (x2 - x1)
                    y = y1 + fraction * (y2 - y1)

                    positions.append((x, y))
                    break

        if positions:
            cyclists_plot.set_offsets(
                np.array(positions)
            )
        else:
            cyclists_plot.set_offsets(
                np.empty((0, 2))
            )

        # Update clock.
        if current_time < 0:
            clock.set_text(
                f"Rozgrzewka: {-int(current_time)} s do 08:00"
            )
        else:
            total_minutes = int(current_time // 60)
            hours = 8 + total_minutes // 60
            minutes = total_minutes % 60
            seconds = int(current_time % 60)

            clock.set_text(
                f"Czas: {hours:02d}:{minutes:02d}:{seconds:02d}"
            )

        return cyclists_plot, clock

    animation = FuncAnimation(
        fig,
        update,
        frames=frames,
        interval=100,
        blit=True,
    )

    # Save GIF.
    args.output.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    print("Zapisuję animację GIF...")

    animation.save(
        args.output,
        writer=PillowWriter(fps=10),
    )

    plt.close(fig)

    print(f"Zapisano animację: {args.output}")


if __name__ == "__main__":
    main()
