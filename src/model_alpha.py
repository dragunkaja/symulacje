"""Wspólne przygotowanie grafu, stref, podróży i tras rowerowych."""

from __future__ import annotations

import random
from ast import literal_eval
from dataclasses import dataclass
from pathlib import Path
import json
from pyproj import Transformer
from shapely.geometry import Point, shape

import networkx as nx

GRAPH_PATH = Path("data/processed/osm_kotlarska_ztp.graphml")
ZONES_PATH = Path("data/Rejony_komunikacyjne.geojson")
MIN_NODES_PER_ZONE = 10
MIN_TRIP_LENGTH_M = 300
MAX_TRIP_LENGTH_M = 2500
SEED = 42
SIMULATION_SECONDS = 3600

@dataclass(frozen=True)
class Trip:
    origin: str
    destination: str
    start_second: int
    speed_kmh: float


def load_network(path: Path, *, bicycle_only: bool = False) -> nx.MultiDiGraph:
    graph = nx.read_graphml(path)
    if not graph.is_directed():
        raise ValueError("Oczekiwany jest graf skierowany OSMnx.")
    if not graph.is_multigraph():
        graph = nx.MultiDiGraph(graph)

    if bicycle_only:
        graph.remove_edges_from([
            (u, v, key) for u, v, key, attrs in graph.edges(keys=True, data=True)
            if not bicycle_allowed(attrs)
        ])

    # Pozostawiamy tylko największą silnie spójną składową,
    # aby każda wybrana para węzłów miała możliwą trasę.
    component = max(nx.strongly_connected_components(graph), key=len)
    graph = graph.subgraph(component).copy()
    print(f"Wczytany spójny podgraf: {len(graph.nodes)} węzłów, "
          f"{len(graph.edges)} krawędzi")
    return graph

def load_zones(graph: nx.MultiDiGraph) -> dict[str, list[str]]:
    with ZONES_PATH.open(encoding="utf-8") as file:
        data = json.load(file)

    transformer = Transformer.from_crs(
        "EPSG:4326",
        "EPSG:2178",
        always_xy=True
    )

    polygons = [
        (
            str(feature["properties"]["numer_rej"]),
            shape(feature["geometry"])
        )
        for feature in data["features"]
    ]

    zones = {}

    for node, attributes in graph.nodes(data=True):
        x, y = transformer.transform(
            float(attributes["x"]),
            float(attributes["y"])
        )

        point = Point(x, y)

        for zone_id, polygon in polygons:
            if polygon.covers(point):
                zones.setdefault(zone_id, []).append(node)
                break

    return {
        zone_id: nodes
        for zone_id, nodes in zones.items()
        if len(nodes) >= MIN_NODES_PER_ZONE
    }

def edge_length(attributes: dict) -> float:
    return float(attributes["length"])


def tag_values(value):
    """Normalize scalar OSM tags and lists serialized in GraphML."""
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            value = literal_eval(value)
        except (ValueError, SyntaxError):
            pass
    if isinstance(value, (tuple, list, set)):
        return {str(item).strip().lower() for item in value}
    return {str(value).strip().lower()} if value is not None else set()


def bicycle_allowed(attributes: dict) -> bool:
    bicycle = tag_values(attributes.get("bicycle"))
    if bicycle & {"no", "private", "dismount"}:
        return False
    if bicycle & {"yes", "designated", "permissive", "official"}:
        return True
    access = tag_values(attributes.get("access"))
    highway = tag_values(attributes.get("highway"))
    return not (access & {"no", "private", "permit", "customers"}
                or highway & {"motorway", "motorway_link", "steps"})


def has_bicycle_infrastructure(attributes: dict) -> bool:
    if not bicycle_allowed(attributes):
        return False
    cycleway_tags = ("cycleway", "cycleway:left", "cycleway:right", "cycleway:both")
    return (
        "yes" in tag_values(attributes.get("ztp_bike_infrastructure"))
        or "cycleway" in tag_values(attributes.get("highway"))
        or any(tag_values(attributes.get(tag)) & {"lane", "track", "opposite_lane", "opposite_track"}
               for tag in cycleway_tags)
        or ("path" in tag_values(attributes.get("highway"))
            and "designated" in tag_values(attributes.get("bicycle")))
    )


def edge_cost(attributes: dict, strategy: str, *, preference: float = 1.0) -> float:
    length = edge_length(attributes)

    if strategy == "shortest":
        return length

    if strategy == "infrastructure_preferred":
        return length * preference if has_bicycle_infrastructure(attributes) else length

    raise ValueError("Nieznana strategia")


def find_route(graph: nx.MultiDiGraph, origin: str,
               destination: str, strategy: str,
               *, preference: float = 1.0) -> list[str]:
    if strategy not in {"shortest", "infrastructure_preferred"}:
        raise ValueError("Nieznana strategia")

    if not 0 < preference <= 1:
        raise ValueError("Preference must be in (0, 1].")

    # MultiDiGraph może mieć kilka równoległych krawędzi u -> v.
    def weight(u: str, v: str, alternatives: dict) -> float:
        return min(edge_cost(attrs, strategy, preference=preference) for attrs in alternatives.values())

    return nx.shortest_path(graph, origin, destination, weight=weight)


def chosen_edge(graph: nx.MultiDiGraph, u: str, v: str,
                strategy: str, *, preference: float = 1.0) -> tuple[str, dict]:
    return min(graph[u][v].items(), key=lambda item: edge_cost(item[1], strategy, preference=preference))


def draw_trips(
    graph: nx.MultiDiGraph,
    count: int,
    seed: int = SEED
) -> list[Trip]:
    rng = random.Random(seed)
    zones = load_zones(graph)

    zone_ids = sorted(zones)

    od_pairs = [
        (origin, destination)
        for origin in zone_ids
        for destination in zone_ids
        if origin != destination
    ]

    if not od_pairs:
        raise ValueError("Nie znaleziono poprawnych par OD.")

    rng.shuffle(od_pairs)

    base_count, remainder = divmod(count, len(od_pairs))

    trips = []

    for pair_index, (origin_zone, destination_zone) in enumerate(od_pairs):
        target_count = base_count + (pair_index < remainder)
        accepted = 0
        attempts = 0
        max_attempts = max(target_count * 100, 100)

        while accepted < target_count and attempts < max_attempts:
            attempts += 1

            origin = rng.choice(zones[origin_zone])
            destination = rng.choice(zones[destination_zone])

            try:
                route = find_route(
                    graph,
                    origin,
                    destination,
                    "shortest"
                )
            except nx.NetworkXNoPath:
                continue

            length = sum(
                edge_length(chosen_edge(graph, u, v, "shortest")[1])
                for u, v in zip(route, route[1:])
            )

            if not MIN_TRIP_LENGTH_M <= length <= MAX_TRIP_LENGTH_M:
                continue

            trips.append(
                Trip(
                    origin=origin,
                    destination=destination,
                    start_second=rng.randrange(0, SIMULATION_SECONDS),
                    speed_kmh=rng.uniform(12, 18)
                )
            )

            accepted += 1

        if accepted < target_count:
            raise ValueError(
                f"Nie udało się wygenerować podróży dla OD "
                f"{origin_zone} -> {destination_zone}. "
                f"Uzyskano {accepted}/{target_count}."
            )

    return trips

