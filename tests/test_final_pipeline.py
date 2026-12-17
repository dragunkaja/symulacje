import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "calibration" / "src"))

from demand_model import (  # noqa: E402
    HourlyBaseline,
    SeasonalDemandModel,
    build_demand_dataset,
    calculate_metrics,
)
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


if __name__ == "__main__":
    unittest.main()
