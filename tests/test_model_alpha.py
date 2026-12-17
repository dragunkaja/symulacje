"""Testy prototypu: python -m unittest discover -s tests -v"""
import sys
import unittest
from pathlib import Path

import networkx as nx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from model_alpha import edge_cost, find_route


class ModelAlphaTests(unittest.TestCase):
    def setUp(self):
        self.g = nx.MultiDiGraph()
        self.g.add_edge("A", "B", length=100, highway="residential")
        self.g.add_edge("B", "C", length=100, highway="residential")
        self.g.add_edge("A", "C", length=250, highway="cycleway")

    def test_length_weight(self):
        self.assertEqual(find_route(self.g, "A", "C", "shortest"), ["A", "B", "C"])

    def test_infrastructure_preference(self):
        self.assertEqual(
            find_route(self.g, "A", "C", "infrastructure_preferred", preference=0.7),
            ["A", "C"],
        )

    def test_cost(self):
        ztp_edge = {"length": 100, "highway": "path", "ztp_bike_infrastructure": "yes"}
        self.assertEqual(
            edge_cost(ztp_edge, "infrastructure_preferred", preference=0.7),
            70,
        )


if __name__ == "__main__":
    unittest.main()
