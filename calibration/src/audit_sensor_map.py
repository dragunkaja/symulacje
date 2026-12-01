"""Audit both counter coordinate sources against the reference ZTP graph."""

import argparse
from hashlib import sha256
from pathlib import Path
import sys

import networkx as nx
import pandas as pd
from pyproj import Transformer
from shapely.geometry import Point

from prepare_calibration_data import REPO_ROOT, load_edge_geometries, load_sensor_coordinates

sys.path.insert(0, str(REPO_ROOT / "src"))
from sensors import load_sensor_map

GRAPH_PATH = REPO_ROOT / "data/processed/osm_kotlarska_ztp.graphml"
MAP_PATH = REPO_ROOT / "configs/sensor_map.csv"
OUTPUT_DIR = REPO_ROOT / "calibration/results/p0"
PROJECT = Transformer.from_crs("EPSG:4326", "EPSG:2180", always_xy=True)
PRIMARY_SOURCE = "metadane_licznikow.csv"
SENSOR_NAMES = {"kotlarska": "Kotlarska", "grzegorzecka": "Grzegórzecka"}


def orient_line(graph, edge, geometry):
    u = graph.nodes[edge[0]]
    start_node = Point(PROJECT.transform(float(u["x"]), float(u["y"])))
    if start_node.distance(Point(geometry.coords[-1])) < start_node.distance(
        Point(geometry.coords[0])
    ):
        return geometry.reverse()
    return geometry


def load_inputs():
    graph = nx.read_graphml(GRAPH_PATH, edge_key_type=str, force_multigraph=True)
    edges = {
        (u, v, key): orient_line(graph, (u, v, key), geometry)
        for u, v, key, _, geometry in load_edge_geometries(graph, PROJECT)
    }
    coordinates = load_sensor_coordinates()
    sensor_ids = {name: sensor_id for sensor_id, name in SENSOR_NAMES.items()}
    points = {
        (row.coord_source, sensor_ids[row.name]): Point(PROJECT.transform(row.longitude, row.latitude))
        for row in coordinates.itertuples(index=False)
    }
    return graph, edges, points


def candidate_table(graph, edges, points, mappings, radius):
    component = max(nx.strongly_connected_components(graph), key=len)
    selected = {
        (source, entry.sensor_id, entry.edge)
        for source, entries in mappings.items() for entry in entries
    }
    rows = []
    for (source, sensor), point in points.items():
        distances = sorted((line.distance(point), edge) for edge, line in edges.items())
        minimum = distances[0][0]
        for distance, edge in distances:
            is_selected = (source, sensor, edge) in selected
            if distance > max(radius, minimum) and not is_selected:
                continue
            u, v, key = edge
            attributes = graph.edges[edge]
            rows.append({
                "source": source, "sensor_id": sensor, "u": u, "v": v, "key": key,
                "distance_m": distance,
                "projected_fraction": edges[edge].project(point, normalized=True),
                "selected": is_selected,
                "has_reverse": graph.has_edge(v, u),
                "in_largest_scc": u in component and v in component,
                **{tag: attributes.get(tag, "") for tag in (
                    "highway", "oneway", "access", "bicycle", "cycleway",
                    "ztp_bike_infrastructure", "ztp_bike_overlap_ratio",
                )},
            })
    return pd.DataFrame(rows)


def plot_locations(edges, points, mappings, path):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    from matplotlib.ticker import MaxNLocator

    names = sorted({sensor for _, sensor in points})
    fig, axes = plt.subplots(1, len(names), figsize=(11, 5), layout="constrained")
    colors = {PRIMARY_SOURCE: "#007e80", "wspolrzedne_licznikow.csv": "#b04e16"}
    for sensor, ax in zip(names, axes):
        bounds = [point for (_, name), point in points.items() if name == sensor]
        ax.add_collection(LineCollection(
            [list(line.coords) for line in edges.values()], colors="#c3cad0", linewidths=1
        ))
        for source, entries in mappings.items():
            entry = next(item for item in entries if item.sensor_id == sensor
                         and item.direction == "forward")
            point = points[source, sensor]
            line = edges[entry.edge]
            projection = line.interpolate(entry.fraction, normalized=True)
            color = colors[source]
            ax.plot(*line.xy, color=color, linewidth=4, alpha=0.8, zorder=2)
            ax.plot([point.x, projection.x], [point.y, projection.y], "--", color=color, zorder=3)
            ax.scatter(projection.x, projection.y, marker="x", color=color, s=55, zorder=5)
            ax.scatter(point.x, point.y, facecolor="white", edgecolor=color, s=95, zorder=4)
            ax.annotate(f"{line.distance(point):.2f} m", (point.x, point.y),
                        xytext=(7, 7), textcoords="offset points", color=color)
            bounds.append(projection)

        ax.set_xlim(min(p.x for p in bounds) - 85, max(p.x for p in bounds) + 85)
        ax.set_ylim(min(p.y for p in bounds) - 85, max(p.y for p in bounds) + 85)
        ax.set_aspect("equal")
        ax.set_title(SENSOR_NAMES[sensor])
        ax.set_xlabel("Wschód [m]")
        ax.ticklabel_format(useOffset=False, style="plain")
        ax.xaxis.set_major_locator(MaxNLocator(5))
        x0, x1 = ax.get_xlim()
        y0, y1 = ax.get_ylim()
        ax.hlines(y0 + 0.06 * (y1 - y0), x0 + 12, x0 + 62, color="#30343b", lw=2)
        ax.text(x0 + 37, y0 + 0.09 * (y1 - y0), "50 m", ha="center", fontsize=9)
    axes[0].set_ylabel("Północ [m] · EPSG:2180")
    fig.suptitle("Dwa warianty lokalizacji liczników na grafie ZTP", fontweight="bold")
    fig.legend(
        [plt.Line2D([0], [0], color=color, lw=4) for color in colors.values()],
        list(colors), loc="outside lower center", ncols=2, frameon=False,
        title="Okrąg · współrzędne źródłowe      × · przekrój na wybranym odcinku",
    )
    fig.savefig(path, dpi=170, facecolor="white")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--radius", type=float, default=30)
    args = parser.parse_args()
    if args.radius <= 0:
        parser.error("--radius must be positive")
    graph, edges, points = load_inputs()
    mappings = load_sensor_map(MAP_PATH, graph)
    configured = {(source, entry.sensor_id) for source, entries in mappings.items()
                  for entry in entries if entry.direction == "forward"}
    if configured != points.keys():
        raise ValueError("The map must cover each coordinate source and counter.")
    for source, entries in mappings.items():
        for entry in entries:
            projected = edges[entry.edge].project(points[source, entry.sensor_id], normalized=True)
            if abs(projected - entry.fraction) > 1e-6:
                raise ValueError(f"{entry.sensor_id}: stale fraction for {entry.edge} in {source}")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    table = candidate_table(graph, edges, points, mappings, args.radius)
    table.to_csv(args.output_dir / "sensor_candidates.csv", index=False, float_format="%.6f")
    plot_locations(edges, points, mappings, args.output_dir / "sensor_locations.png")
    print(f"Graph SHA-256: {sha256(GRAPH_PATH.read_bytes()).hexdigest()}")
    print(f"Sensor map SHA-256: {sha256(MAP_PATH.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
