"""Regression tests for the provisional counter mapping and directed reachability."""

import csv
from pathlib import Path
import sys
import tempfile
import unittest

import networkx as nx
import pandas as pd
from shapely.geometry import LineString

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "calibration/src"))

from audit_sensor_map import MAP_PATH, PROJECT, candidate_table, load_inputs, orient_line
from grzegorzki_bike_network_project.src.validate_graph import sensor_reachability
from sensors import SensorEdge, load_sensor_map


class SensorMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph, cls.edges, cls.points = load_inputs()
        cls.mappings = load_sensor_map(MAP_PATH, cls.graph)

    def test_selected_edges_project_to_both_directions(self):
        for source, entries in self.mappings.items():
            for entry in entries:
                with self.subTest(source=source, edge=entry.edge):
                    geometry = self.edges[entry.edge]
                    point = self.points[source, entry.sensor_id]
                    self.assertAlmostEqual(
                        geometry.project(point, normalized=True), entry.fraction
                    )
                    reverse = next(
                        other for other in entries
                        if other.sensor_id == entry.sensor_id and other.direction != entry.direction
                    )
                    self.assertAlmostEqual(entry.fraction + reverse.fraction, 1)
                    self.assertLess(
                        geometry.interpolate(entry.fraction, normalized=True).distance(
                            self.edges[reverse.edge].interpolate(reverse.fraction, normalized=True)
                        ), 1e-5,
                    )
                    self.assertEqual(entry.status, "provisional")

    def test_alternatives_are_separate_and_only_configured_edges_are_selected(self):
        primary, alternate = (self.mappings[source] for source in (
            "metadane_licznikow.csv", "wspolrzedne_licznikow.csv"
        ))
        self.assertEqual(len(primary), 4)
        self.assertEqual(len(alternate), 4)
        self.assertTrue({row.edge for row in primary}.isdisjoint(row.edge for row in alternate))
        candidates = candidate_table(self.graph, self.edges, self.points, self.mappings, 30)
        self.assertEqual(int(candidates["selected"].sum()), 8)
        self.assertTrue((candidates.groupby(["source", "sensor_id"])["selected"].sum() == 2).all())

    def test_orientation_of_reversed_graphml_geometry(self):
        graph = nx.MultiDiGraph()
        graph.add_node("u", x=19.95, y=50.05)
        graph.add_node("v", x=19.951, y=50.05)
        start = PROJECT.transform(19.95, 50.05)
        end = PROJECT.transform(19.951, 50.05)
        line = orient_line(graph, ("u", "v", "0"), LineString([end, start]))
        self.assertEqual(list(line.coords), [start, end])

    def load_rows(self, *rows):
        graph = nx.MultiDiGraph()
        graph.add_edges_from([(1, 2, 0), (1, 2, 1), (2, 1, 0)])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sensor_map.csv"
            with path.open("w", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=SensorEdge.__dataclass_fields__)
                writer.writeheader()
                writer.writerows(rows)
            return load_sensor_map(path, graph)

    def test_status_is_preserved_and_validated(self):
        row = dict(sensor_id="s", u="1", v="2", key="0", fraction=0.2,
                   direction="forward", source="test", status="verified", notes="")
        self.assertEqual(self.load_rows(row)["test"][0].status, "verified")
        with self.assertRaisesRegex(ValueError, "unknown status"):
            self.load_rows(row | {"status": "confirmed"})

    def test_rejects_missing_edge_and_overlapping_parallel_candidates(self):
        row = dict(sensor_id="s", u="1", v="2", key="0", fraction=0.2,
                   direction="forward", source="test", status="provisional", notes="")
        with self.assertRaisesRegex(ValueError, "unknown edge"):
            self.load_rows(row | {"key": "4"})
        with self.assertRaisesRegex(ValueError, "duplicate direction"):
            self.load_rows(row, row | {"key": "1"})
        with self.assertRaisesRegex(ValueError, "inconsistent reverse fraction"):
            self.load_rows(row, row | {"u": "2", "v": "1", "direction": "reverse"})


class ReachabilityTests(unittest.TestCase):
    def test_directed_reachability_preserves_node_and_key_types(self):
        candidates = pd.DataFrame([
            {"sensor_id": "start", "u": "1", "v": "2", "key": "0"},
            {"sensor_id": "end", "u": "2", "v": "3", "key": "0"},
        ])
        for convert in (int, str):
            with self.subTest(convert=convert):
                graph = nx.MultiDiGraph()
                graph.add_edges_from([tuple(map(convert, edge)) for edge in [(1, 2, 0), (2, 3, 0)]])
                result = sensor_reachability(graph, candidates).set_index("source_sensor")
                self.assertTrue(result.loc["start", "end"])
                self.assertFalse(result.loc["end", "start"])
                with self.assertRaisesRegex(ValueError, "unknown edge"):
                    sensor_reachability(graph, candidates.assign(key="1"))


if __name__ == "__main__":
    unittest.main()
