import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import networkx as nx
import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "calibration" / "src"))
sys.path.insert(0, str(ROOT / "src"))

import calibrate_parameters as calibration  # noqa: E402
from demand_model import (  # noqa: E402
    HourlyBaseline,
    SeasonalDemandModel,
    build_demand_dataset,
    calculate_metrics,
)
from model_alpha import Trip, bicycle_allowed  # noqa: E402
from sensors import SensorEdge  # noqa: E402
from validate_input_data import validate_inputs  # noqa: E402


class DemandModelTests(unittest.TestCase):
    def setUp(self):
        rows = []
        for year, kotlarska, grzegorzecka in (
            (2023, 100, 80),
            (2024, 120, 100),
            (2025, 110, 90),
        ):
            for sensor, value in (
                ("Kotlarska", kotlarska),
                ("Grzegórzecka", grzegorzecka),
            ):
                rows.append(
                    {
                        "sensor": sensor,
                        "year": year,
                        "month": 1,
                        "day_type": "weekday",
                        "hour": 8,
                        "avg": value,
                    }
                )
        self.dataset = build_demand_dataset(pd.DataFrame(rows))

    def test_dataset_sums_sensors(self):
        self.assertEqual(self.dataset.loc[0, "observed_total"], 180)

    def test_seasonal_prediction_uses_training_mean(self):
        train = self.dataset[self.dataset["year"] < 2025]
        test = self.dataset[self.dataset["year"] == 2025]
        prediction = SeasonalDemandModel().fit(train).predict(test)
        self.assertAlmostEqual(prediction[0], 200)

    def test_baseline_prediction_is_nonnegative(self):
        train = self.dataset[self.dataset["year"] < 2025]
        test = self.dataset[self.dataset["year"] == 2025]
        prediction = HourlyBaseline().fit(train).predict(test)
        self.assertTrue(np.all(prediction >= 0))

    def test_metrics_include_bias(self):
        metrics = calculate_metrics([10, 20], [12, 18])
        self.assertEqual(metrics["MAE"], 2)
        self.assertEqual(metrics["bias"], 0)


class CurrentDataIntegrationTests(unittest.TestCase):
    def test_current_inputs_pass_quality_checks(self):
        report = validate_inputs()
        failures = report[report["status"] == "FAIL"]
        self.assertTrue(failures.empty, failures.to_string(index=False))

    def test_calibration_uses_filtered_graph_and_authoritative_sensor_map(self):
        graph, sensors, _ = calibration.load_calibration_inputs()
        self.assertTrue(all(bicycle_allowed(attrs) for *_, attrs in graph.edges(data=True)))
        self.assertEqual(calibration.SENSOR_MAP_PATH, ROOT / "configs" / "sensor_map.csv")
        self.assertEqual({sensor.sensor_id for sensor in sensors}, set(calibration.SENSOR_IDS.values()))


class CalibrationDesIntegrationTests(unittest.TestCase):
    def test_calibration_counts_sensor_at_fraction_and_does_not_call_legacy_simulator(self):
        graph = nx.MultiDiGraph()
        graph.add_edge("A", "B", key="0", length=100)
        sensor = SensorEdge("kotlarska", "A", "B", "0", 0.25)
        trips = [Trip("A", "B", -5, 18)]

        with patch.object(
            calibration.model,
            "simulate",
            side_effect=AssertionError("legacy"),
            create=True,
        ):
            counts = calibration.simulate_sensor_counts(graph, trips, [sensor])

        self.assertEqual(counts, {"Kotlarska": 1, "Grzegórzecka": 0})

    def test_calibration_des_is_reproducible_for_the_same_trips(self):
        graph = nx.MultiDiGraph()
        graph.add_edge("A", "B", key="0", length=100)
        sensor = SensorEdge("grzegorzecka", "A", "B", "0", 0.5)
        trips = [Trip("A", "B", second, 18) for second in (0, 10, 3590)]

        first = calibration.simulate_sensor_counts(graph, trips, [sensor])
        second = calibration.simulate_sensor_counts(graph, trips, [sensor])
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
