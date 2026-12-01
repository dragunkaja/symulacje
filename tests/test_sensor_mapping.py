"""Validate the counter CSV and preserve directed graph reachability."""

from pathlib import Path
import sys
import tempfile
import unittest

import networkx as nx
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from grzegorzki_bike_network_project.src.validate_graph import sensor_reachability
from sensors import load_sensor_map


class SensorMappingTests(unittest.TestCase):
    def load_rows(self, *rows):
        graph = nx.MultiDiGraph()
        graph.add_edges_from([(1, 2, 0), (1, 2, 1), (2, 1, 0)])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sensor_map.csv"
            path.write_text(
                "sensor_id,u,v,key,fraction\n" + "\n".join(rows) + "\n",
                encoding="utf-8",
            )
            return load_sensor_map(path, graph)

    def test_loads_opposing_edges_of_a_single_cross_section(self):
        first, second = self.load_rows("s,1,2,0,0.2", "s,2,1,0,0.8")
        self.assertEqual(first.edge, ("1", "2", "0"))
        self.assertEqual(second.edge, ("2", "1", "0"))
        self.assertEqual((first.fraction, second.fraction), (0.2, 0.8))

    def test_rejects_invalid_edges_and_positions(self):
        for row, error in (
            ("s,2,1,4,0.8", "unknown edge"),
            ("s,2,1,0,1.1", "fraction must be"),
            ("s,2,1,0,0.2", "inconsistent reverse fraction"),
            ("s,1,2,1,0.8", "opposing edges"),
            ("s,1,2,0,0.2", "two distinct directed edges"),
        ):
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, error):
                self.load_rows("s,1,2,0,0.2", row)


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
