"""Prosty sezonowy model całkowitego popytu rowerowego.

Model przewiduje łączną średnią liczbę przejazdów przez Kotlarską i
Grzegórzecką dla kombinacji: miesiąc, typ dnia i godzina. Dane z lat
2023-2024 są używane do uczenia, a rok 2025 pozostaje zbiorem testowym.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


SENSORS = ("Kotlarska", "Grzegórzecka")
GROUP_COLUMNS = ["month", "day_type", "hour"]


def build_demand_dataset(hourly_reference: pd.DataFrame) -> pd.DataFrame:
    """Zamienia profile obu liczników na jedną tabelę modelową."""
    required = {"sensor", "year", "month", "day_type", "hour", "avg"}
    missing = required - set(hourly_reference.columns)
    if missing:
        raise ValueError(f"Brak kolumn w danych godzinowych: {sorted(missing)}")

    selected = hourly_reference[hourly_reference["sensor"].isin(SENSORS)].copy()
    pivot = selected.pivot_table(
        index=["year", "month", "day_type", "hour"],
        columns="sensor",
        values="avg",
        aggfunc="first",
    ).reset_index()

    if any(sensor not in pivot.columns for sensor in SENSORS):
        raise ValueError("Brak profilu dla co najmniej jednego licznika.")
    if pivot[list(SENSORS)].isna().any().any():
        raise ValueError("Niepełne pary profili Kotlarska-Grzegórzecka.")
    if (pivot[list(SENSORS)] < 0).any().any():
        raise ValueError("Natężenie nie może być ujemne.")

    pivot = pivot.rename(
        columns={
            "Kotlarska": "observed_Kotlarska",
            "Grzegórzecka": "observed_Grzegorzecka",
        }
    )
    pivot["observed_total"] = (
        pivot["observed_Kotlarska"] + pivot["observed_Grzegorzecka"]
    )
    return pivot.sort_values(["year", "month", "day_type", "hour"]).reset_index(drop=True)


@dataclass
class SeasonalDemandModel:
    """Średnia historyczna dla miesiąca, typu dnia i godziny."""

    profile: pd.Series | None = None

    def fit(self, data: pd.DataFrame) -> "SeasonalDemandModel":
        if data.empty:
            raise ValueError("Zbiór treningowy jest pusty.")
        self.profile = data.groupby(GROUP_COLUMNS)["observed_total"].mean()
        return self

    def predict(self, data: pd.DataFrame) -> np.ndarray:
        if self.profile is None:
            raise RuntimeError("Najpierw wywołaj fit().")
        predictions = []
        for row in data.itertuples(index=False):
            key = (int(row.month), str(row.day_type), int(row.hour))
            if key not in self.profile.index:
                raise ValueError(f"Brak profilu sezonowego dla {key}.")
            predictions.append(max(0.0, float(self.profile.loc[key])))
        return np.asarray(predictions)


@dataclass
class HourlyBaseline:
    """Baseline ignorujący miesiąc; zna tylko typ dnia i godzinę."""

    profile: pd.Series | None = None

    def fit(self, data: pd.DataFrame) -> "HourlyBaseline":
        if data.empty:
            raise ValueError("Zbiór treningowy jest pusty.")
        self.profile = data.groupby(["day_type", "hour"])["observed_total"].mean()
        return self

    def predict(self, data: pd.DataFrame) -> np.ndarray:
        if self.profile is None:
            raise RuntimeError("Najpierw wywołaj fit().")
        predictions = []
        for row in data.itertuples(index=False):
            key = (str(row.day_type), int(row.hour))
            if key not in self.profile.index:
                raise ValueError(f"Brak baseline'u dla {key}.")
            predictions.append(max(0.0, float(self.profile.loc[key])))
        return np.asarray(predictions)


def calculate_metrics(observed, predicted) -> dict[str, float]:
    observed = np.asarray(observed, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    if observed.shape != predicted.shape or observed.size == 0:
        raise ValueError("Wektory metryk muszą mieć ten sam niezerowy rozmiar.")

    errors = predicted - observed
    denominator = np.abs(observed).sum()
    return {
        "MAE": float(np.abs(errors).mean()),
        "RMSE": float(np.sqrt(np.mean(errors**2))),
        "WAPE_pct": float(np.abs(errors).sum() / denominator * 100) if denominator else np.nan,
        "bias": float(errors.mean()),
    }
