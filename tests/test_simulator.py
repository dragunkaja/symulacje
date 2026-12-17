"""Small graph tests for routing, the event queue and hourly demand."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import networkx as nx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from model_alpha import Trip, bicycle_allowed, has_bicycle_infrastructure, load_network
from run_alpha import GRAPH_PATH, SENSOR_MAP, draw_hourly_demand
from sensors import SensorEdge, load_sensor_map
from simulator import simulate
from verify_alpha import verify


def counter(u, v, fraction, key="0"):
    return SensorEdge("test", u, v, key, fraction)


class AlphaSimulatorTests(unittest.TestCase):
    def test_verification_rejects_an_incorrect_exit_time(self):
        graph = nx.MultiDiGraph()
        graph.add_edge("A", "B", length=100)
        trips = [Trip("A", "B", 0, 18)]
        result = simulate(graph, trips, [], "shortest")
        verify(graph, trips, [], result, "shortest", 1.0, (0, 3600))
        edge, _ = result.cyclists[0].edge_exits[0]
        result.cyclists[0].edge_exits[0] = (edge, 19)
        with self.assertRaisesRegex(ValueError, "błędny czas odcinka"):
            verify(graph, trips, [], result, "shortest", 1.0, (0, 3600))

    def test_sensor_window_reverse_and_arrival_after_window(self):
        graph = nx.MultiDiGraph()
        graph.add_edge("A", "B", length=100)
        graph.add_edge("B", "A", length=100)
        trips = [
            Trip("A", "B", -5, 18),     # crossing at 0
            Trip("A", "B", -6, 18),     # crossing at -1
            Trip("B", "A", 3584, 18),   # crossing at 3599
            Trip("B", "A", 3585, 18),   # crossing at 3600
        ]
        result = simulate(graph, trips, [
            counter("A", "B", 0.25), counter("B", "A", 0.75),
        ], "shortest")
        self.assertEqual(result.sensor_counts["test"], 2)
        self.assertEqual(result.started_in_window, 2)
        self.assertEqual(result.travel_times, [20] * 4)
        self.assertEqual([rider.arrival_time for rider in result.cyclists], [15, 14, 3604, 3605])
        self.assertTrue(all(rider.state == "arrived" and rider.current_edge is None
                            for rider in result.cyclists))

    def test_mid_edge_preference_changes_route_and_preserves_physical_time(self):
        graph = nx.MultiDiGraph()
        graph.add_edge("A", "B", length=50)
        graph.add_edge("B", "C", length=50)
        graph.add_edge("A", "C", length=110, highway="path", ztp_bike_infrastructure="yes")
        trips = [Trip("A", "C", 0, 18), Trip("A", "C", 1, 18)]
        sensors = [counter("A", "C", 1)]
        shortest = simulate(graph, trips, sensors, "shortest", window=(0, 23))
        preferred = simulate(graph, trips, sensors, "infrastructure_preferred",
                             preference=0.90, window=(0, 23))
        self.assertEqual(shortest.travel_times, [20, 20])
        self.assertEqual(preferred.travel_times, [22, 22])
        self.assertEqual(shortest.sensor_counts["test"], 0)
        self.assertEqual(preferred.sensor_counts["test"], 1)
        self.assertEqual([rider.trip for rider in preferred.cyclists], trips)

    def test_only_the_selected_parallel_edge_counts(self):
        graph = nx.MultiDiGraph()
        graph.add_edge("A", "B", key=0, length=100)
        graph.add_edge("A", "B", key=1, length=110, cycleway="lane")
        trip = Trip("A", "B", 0, 18)
        sensors = [counter("A", "B", 0)]
        result = simulate(graph, [trip], sensors, "infrastructure_preferred", preference=0.8)
        self.assertEqual(result.sensor_counts["test"], 0)
        self.assertEqual(result.cyclists[0].route, [(("A", "B", 1), 110)])

    def test_infrastructure_and_access_tags(self):
        self.assertTrue(has_bicycle_infrastructure({"highway": "['path', 'cycleway']"}))
        self.assertTrue(has_bicycle_infrastructure({"highway": "path", "ztp_bike_infrastructure": "yes"}))
        self.assertTrue(has_bicycle_infrastructure({"cycleway:right": ["no", "track"]}))
        self.assertFalse(has_bicycle_infrastructure({"highway": "cycleway", "bicycle": "no"}))
        self.assertTrue(bicycle_allowed({"access": "no", "bicycle": "designated"}))
        self.assertFalse(bicycle_allowed({"access": "['private', 'destination']"}))
        self.assertFalse(has_bicycle_infrastructure({"cycleway": "shared_lane"}))

    def test_reference_counter_edges_are_accessible_and_get_same_preference(self):
        graph = load_network(ROOT / GRAPH_PATH, bicycle_only=True)
        sensors = load_sensor_map(ROOT / SENSOR_MAP, graph)
        self.assertEqual(len(sensors), 4)
        self.assertEqual({sensor.sensor_id for sensor in sensors}, {"kotlarska", "grzegorzecka"})
        for sensor in sensors:
            u, v, key = sensor.edge
            attrs = graph.edges[u, v, int(key)]
            self.assertTrue(bicycle_allowed(attrs))
            self.assertTrue(has_bicycle_infrastructure(attrs))

    @patch("run_alpha.draw_trips")
    def test_warm_up_is_extra_and_does_not_change_hourly_trips(self, draw):
        def fake_trips(graph, count, seed):
            return [Trip("A", "B", start, 18) for start in range(count)]
        draw.side_effect = fake_trips
        with_warmup = draw_hourly_demand(None, 1200, 900, 42)
        without_warmup = draw_hourly_demand(None, 1200, 0, 42)
        self.assertEqual(with_warmup[:1200], without_warmup)
        self.assertEqual(len(with_warmup), 1500)
        self.assertTrue(all(-900 <= trip.start_second < 0 for trip in with_warmup[1200:]))
        self.assertEqual(with_warmup, draw_hourly_demand(None, 1200, 900, 42))
        draw.assert_any_call(None, 300, seed=43)


if __name__ == "__main__":
    unittest.main()
