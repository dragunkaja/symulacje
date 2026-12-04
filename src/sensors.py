"""Load the working bidirectional cross-sections from the counter metadata."""

from collections import defaultdict
import csv
from dataclasses import dataclass
from math import isclose
from pathlib import Path


@dataclass(frozen=True)
class SensorEdge:
    sensor_id: str
    u: str
    v: str
    key: str
    fraction: float

    @property
    def edge(self):
        return self.u, self.v, self.key


def load_sensor_map(path: Path, graph) -> list[SensorEdge]:
    """Require one pair of opposing edges per counter."""
    graph_edges = {(str(u), str(v), str(key)) for u, v, key in graph.edges(keys=True)}
    by_sensor = defaultdict(list)

    with path.open(newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            row["fraction"] = float(row["fraction"])
            entry = SensorEdge(**row)
            if entry.edge not in graph_edges:
                raise ValueError(f"{entry.sensor_id}: unknown edge {entry.edge}")
            if not 0 <= entry.fraction <= 1:
                raise ValueError(f"{entry.sensor_id}: fraction must be in [0, 1]")
            by_sensor[entry.sensor_id].append(entry)

    if not by_sensor:
        raise ValueError("The sensor map is empty.")
    for sensor, entries in by_sensor.items():
        if len(entries) != 2 or len({entry.edge for entry in entries}) != 2:
            raise ValueError(f"{sensor}: expected two distinct directed edges")
        first, second = entries
        if first.u == first.v or (first.u, first.v) != (second.v, second.u):
            raise ValueError(f"{sensor}: expected opposing edges")
        if not isclose(first.fraction + second.fraction, 1, abs_tol=1e-6):
            raise ValueError(f"{sensor}: inconsistent reverse fraction")
    return [entry for entries in by_sensor.values() for entry in entries]
