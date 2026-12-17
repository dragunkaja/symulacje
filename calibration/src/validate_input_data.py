"""Walidacja danych wejściowych używanych w końcowym eksperymencie."""

from __future__ import annotations

import ast
import calendar
from pathlib import Path

import networkx as nx
import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
RESULTS_DIR = ROOT / "calibration" / "results" / "processed"
DAILY_PATH = DATA_DIR / "Liczniki-dzienne.csv"
MONTHLY_PATH = DATA_DIR / "wszystkie_dane_miesieczne.csv"
GRAPH_PATH = DATA_DIR / "processed" / "osm_kotlarska_ztp.graphml"
CANDIDATES_PATH = RESULTS_DIR / "sensor_edge_candidates_alpha.csv"
SENSORS = ("Kotlarska", "Grzegórzecka")
MONTHLY_FIELDS = (("kotlarska", "Kotlarska"), ("grzegorzecka", "Grzegórzecka"))


def _check(name, passed, value, expected, details=""):
    return {
        "check": name,
        "status": "PASS" if passed else "FAIL",
        "value": value,
        "expected": expected,
        "details": details,
    }


def validate_inputs() -> pd.DataFrame:
    checks = []
    daily = pd.read_csv(DAILY_PATH, parse_dates=["Date"])
    monthly = pd.read_csv(MONTHLY_PATH)

    duplicate_dates = int(daily["Date"].duplicated().sum())
    checks.append(_check("daily_duplicate_dates", duplicate_dates == 0, duplicate_dates, 0))

    calendar_index = pd.date_range(daily["Date"].min(), daily["Date"].max(), freq="D")
    missing_days = len(calendar_index.difference(pd.DatetimeIndex(daily["Date"])))
    checks.append(_check("daily_missing_calendar_days", missing_days == 0, missing_days, 0))

    analysis_daily = daily[daily["Date"].dt.year.between(2023, 2025)].copy()
    for sensor in SENSORS:
        values = pd.to_numeric(analysis_daily[sensor], errors="coerce")
        missing = int(values.isna().sum())
        negative = int((values < 0).sum())
        checks.append(_check(f"{sensor}_missing_2023_2025", missing == 0, missing, 0))
        checks.append(_check(f"{sensor}_negative_2023_2025", negative == 0, negative, 0))

    expected_months = 36
    checks.append(
        _check(
            "monthly_period_count",
            len(monthly) == expected_months,
            len(monthly),
            expected_months,
            "12 miesięcy dla każdego roku 2023-2025",
        )
    )

    daily_indexed = daily.set_index("Date")
    bad_day_coverage = 0
    bad_totals = 0
    bad_hour_profiles = 0
    source_mismatches = 0
    profile_order_errors = 0

    for record in monthly.itertuples(index=False):
        year, month = int(record.rok), int(record.miesiac)
        expected_days = calendar.monthrange(year, month)[1]
        for field, sensor in MONTHLY_FIELDS:
            profile = ast.literal_eval(getattr(record, field))
            days = profile.get("daily", [])
            if len(days) != expected_days:
                bad_day_coverage += 1
            if sum(float(item["count"]) for item in days) != float(profile.get("total", 0)):
                bad_totals += 1

            for day in days:
                date = pd.Timestamp(day["date"])
                if date in daily_indexed.index:
                    reference = daily_indexed.at[date, sensor]
                    if pd.notna(reference) and float(day["count"]) != float(reference):
                        source_mismatches += 1

            for profile_type in ("hourly_weekday", "hourly_weekend"):
                hours = profile.get(profile_type, [])
                hour_numbers = sorted(int(item["hour"]) for item in hours)
                if len(hours) != 24:
                    bad_hour_profiles += 1
                if hour_numbers != list(range(24)):
                    profile_order_errors += 1

    checks.extend(
        [
            _check("monthly_daily_coverage", bad_day_coverage == 0, bad_day_coverage, 0),
            _check("monthly_totals", bad_totals == 0, bad_totals, 0),
            _check("monthly_vs_daily_source", source_mismatches == 0, source_mismatches, 0),
            _check("hourly_profile_length", bad_hour_profiles == 0, bad_hour_profiles, 0),
            _check("hourly_profile_hours", profile_order_errors == 0, profile_order_errors, 0),
        ]
    )

    candidates = pd.read_csv(CANDIDATES_PATH, dtype={"u": str, "v": str, "key": str})
    confirmed = candidates[candidates["confirmed"].astype(bool)]
    confirmed_counts = confirmed.groupby("sensor_name").size().to_dict()
    for sensor in SENSORS:
        count = int(confirmed_counts.get(sensor, 0))
        checks.append(_check(f"{sensor}_confirmed_edges", count == 2, count, 2))
    maximum_distance = float(confirmed["distance_m"].max()) if not confirmed.empty else float("inf")
    checks.append(
        _check(
            "sensor_edge_max_distance_m",
            maximum_distance <= 5,
            round(maximum_distance, 3),
            "<= 5 m",
        )
    )

    graph = nx.read_graphml(GRAPH_PATH)
    missing_lengths = 0
    nonpositive_lengths = 0
    for _, _, attributes in graph.edges(data=True):
        if "length" not in attributes:
            missing_lengths += 1
        elif float(attributes["length"]) <= 0:
            nonpositive_lengths += 1
    checks.extend(
        [
            _check("graph_is_directed", graph.is_directed(), graph.is_directed(), True),
            _check("graph_missing_lengths", missing_lengths == 0, missing_lengths, 0),
            _check("graph_nonpositive_lengths", nonpositive_lengths == 0, nonpositive_lengths, 0),
        ]
    )

    return pd.DataFrame(checks)


def main() -> None:
    report = validate_inputs()
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    report_path = RESULTS_DIR / "data_quality_report.csv"
    summary_path = RESULTS_DIR / "data_quality_summary.txt"
    report.to_csv(report_path, index=False)

    failed = report[report["status"] == "FAIL"]
    summary = [
        f"Kontrole: {len(report)}",
        f"PASS: {(report['status'] == 'PASS').sum()}",
        f"FAIL: {len(failed)}",
        "",
        "Założenie wymagające potwierdzenia źródłowego:",
        "Wartości obu liczników są traktowane jako suma dwóch kierunków.",
    ]
    if not failed.empty:
        summary.extend(["", "Nieudane kontrole:", failed.to_string(index=False)])
    summary_path.write_text("\n".join(summary) + "\n", encoding="utf-8")
    print(report.to_string(index=False))
    print(f"\nZapisano: {report_path}")
    print(f"Zapisano: {summary_path}")
    if not failed.empty:
        raise SystemExit("Walidacja danych wykryła błędy krytyczne.")


if __name__ == "__main__":
    main()
