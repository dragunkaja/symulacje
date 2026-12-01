"""Load one physical cross-section per counter and location source."""

from collections import defaultdict
import csv
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SensorEdge:
    sensor_id: str
    u: str
    v: str
    key: str
    fraction: float
    direction: str
    source: str
    status: str
    notes: str

    @property
    def edge(self):
        return self.u, self.v, self.key


def load_sensor_map(path: Path, graph, *, source: str | None = None) -> dict[str, list[SensorEdge]]:
    """Validate the selected source or all alternatives against a graph."""
    graph_edges = {(str(u), str(v), str(key)) for u, v, key in graph.edges(keys=True)}
    by_sensor = defaultdict(list)

    with path.open(newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            if source is not None and row["source"] != source:
                continue
            row["fraction"] = float(row["fraction"])
            entry = SensorEdge(**row)
            if entry.edge not in graph_edges:
                raise ValueError(f"{entry.sensor_id}: unknown edge {entry.edge}")
            if not 0 <= entry.fraction <= 1:
                raise ValueError(f"{entry.sensor_id}: fraction must be in [0, 1]")
            if entry.status not in {"provisional", "verified"}:
                raise ValueError(f"{entry.sensor_id}: unknown status {entry.status}")
            if entry.direction not in {"forward", "reverse"}:
                raise ValueError(f"{entry.sensor_id}: unknown direction {entry.direction}")
            by_sensor[entry.source, entry.sensor_id].append(entry)

    by_source = defaultdict(list)
    for (source, sensor_id), entries in by_sensor.items():
        by_direction = {entry.direction: entry for entry in entries}
        if len(by_direction) != len(entries):
            raise ValueError(f"{sensor_id}: duplicate direction in {source}")
        if len(entries) == 2:
            forward, reverse = by_direction["forward"], by_direction["reverse"]
            if (forward.u, forward.v) != (reverse.v, reverse.u):
                raise ValueError(f"{sensor_id}: directions must share a cross-section")
            if abs(forward.fraction + reverse.fraction - 1) > 1e-6:
                raise ValueError(f"{sensor_id}: inconsistent reverse fraction")
        by_source[source].extend(entries)
    return dict(by_source)
