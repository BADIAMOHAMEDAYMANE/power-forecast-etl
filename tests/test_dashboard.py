"""Tests des calculs du tableau de bord (sans Streamlit, sans base)."""

from __future__ import annotations

import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from power_forecast.dashboard.data import (
    assemble,
    latest_forecast,
    load_dbt_results,
    mape_by,
    scores_same_hours,
    to_long,
)


def hourly_of(start: str, hours: int) -> pd.DataFrame:
    """Le réel (heure n -> 50 000 + n MW) et la prévision RTE, au pas horaire."""
    ts = pd.date_range(pd.Timestamp(start, tz="UTC"), periods=hours, freq="h")
    reel = 50_000.0 + np.arange(hours)
    return pd.DataFrame(
        {"ts_utc": ts, "reel_mw": reel, "rte_mw": reel - 1_000, "nature_priority": 1}
    )


def test_naive_is_the_same_hour_one_week_before_and_period_is_trimmed():
    hourly = hourly_of("2026-12-01", 24 * 9)  # 1er au 9 décembre
    df = assemble(hourly, None, None, date(2026, 12, 8), date(2026, 12, 9))
    assert df["ts_utc"].min() == pd.Timestamp("2026-12-08T00:00Z") and len(df) == 48
    assert (df["reel_mw"] - df["naif_mw"] == 168).all()
    assert df["heure_paris"].iloc[0] == pd.Timestamp("2026-12-08 01:00")  # UTC+1 en hiver
    assert (df["nature"] == "temps réel").all()


def live_of(hours: pd.Series, predicted_at: str) -> pd.DataFrame:
    """Prévisions du 18/12, à émettre le 17/12 à 12:00 UTC, calculées à `predicted_at`."""
    return pd.DataFrame(
        {
            "ts_utc": hours,
            "prediction_mw": 2.0,
            "issued_at_utc": pd.Timestamp("2026-12-17T12:00Z"),
            "predicted_at": pd.Timestamp(predicted_at),
        }
    )


def test_production_forecast_wins_over_test_on_the_same_hour():
    hourly = hourly_of("2026-12-10", 24 * 9)
    hours = hourly["ts_utc"].iloc[-24:]
    test = pd.DataFrame({"ts_utc": hours, "lightgbm_mw": 1.0})
    live = live_of(hours.iloc[:12], "2026-12-17T12:05Z")
    df = assemble(hourly, test, live, date(2026, 12, 18), date(2026, 12, 18))
    assert df["origine"].value_counts().to_dict() == {"production": 12, "test": 12}
    assert set(df.loc[df["origine"] == "production", "lightgbm_mw"]) == {2.0}


def test_forecast_computed_after_the_fact_is_labelled_late():
    hourly = hourly_of("2026-12-10", 24 * 9)
    hours = hourly["ts_utc"].iloc[-24:]
    for predicted_at, origin in [
        ("2026-12-17T13:10Z", "production"),  # dernier réessai du DAG : encore à l'heure
        ("2026-12-18T01:40Z", "en retard"),  # calculée le jour même : météo plus récente
    ]:
        live = live_of(hours, predicted_at)
        df = assemble(hourly, None, live, date(2026, 12, 18), date(2026, 12, 18))
        assert set(df["origine"]) == {origin}


def test_scores_use_only_hours_where_every_forecast_is_known():
    df = pd.DataFrame(
        {
            "reel_mw": [100.0, 100.0, 100.0],
            "lightgbm_mw": [101.0, 102.0, 150.0],
            "rte_mw": [110.0, 110.0, None],  # 3e heure : RTE inconnu
            "naif_mw": [90.0, 90.0, 90.0],
        }
    )
    scores = scores_same_hours(df).set_index("prévision")
    assert scores.loc["LightGBM", "MAPE (%)"] == pytest.approx(1.5)  # la 3e heure est exclue
    assert (scores["heures"] == 2).all()


def test_mape_by_month_use_paris_time():
    # 31/01 23:00 UTC = 1er février minuit à Paris : compte pour février
    ts = pd.to_datetime(["2026-01-31T22:00Z", "2026-01-31T23:00Z"])
    test = pd.DataFrame(
        {"ts_utc": ts, "reel_mw": 100.0, "lightgbm_mw": [101.0, 104.0], "rte_mw": 100.0,
         "naif_mw": 100.0}
    )  # fmt: skip
    by_month = mape_by(test, "mois")
    assert by_month.loc[1, "LightGBM"] == pytest.approx(1.0)
    assert by_month.loc[2, "LightGBM"] == pytest.approx(4.0)


def test_latest_forecast_keeps_the_last_day_only():
    ts = pd.date_range(pd.Timestamp("2026-12-19", tz="UTC"), periods=48, freq="h")
    live = pd.DataFrame(
        {"ts_utc": ts, "target_date": [d.date() for d in ts], "prediction_mw": 55_000.0}
    )
    day = latest_forecast(live)
    assert len(day) == 24 and set(day["target_date"]) == {date(2026, 12, 20)}
    assert latest_forecast(live.iloc[0:0]) is None


def test_to_long_keeps_missing_values_so_that_lines_break():
    df = pd.DataFrame(
        {
            "heure_paris": pd.to_datetime(["2026-12-19 01:00"] * 1),
            "reel_mw": [None],
            "rte_mw": [1.0],
        }
    )
    long = to_long(df, {"Réel": "reel_mw", "RTE": "rte_mw"})
    assert long["série"].tolist() == ["Réel", "RTE"]
    assert long["MW"].isna().tolist() == [True, False]


def test_dbt_results_are_read_by_step(tmp_path):
    model = {"unique_id": "model.power_dbt.ml_features", "status": "success", "failures": None}
    test = {"unique_id": "test.power_dbt.not_null_ml_features_ts_utc.ab12", "status": "fail"}
    results = [{**model, "execution_time": 1.234}, {**test, "failures": 3, "execution_time": 0.1}]
    path = tmp_path / "run_results.json"
    path.write_text(
        json.dumps({"metadata": {"generated_at": "2026-12-19T12:03:00Z"}, "results": results})
    )
    when, steps = load_dbt_results(path)
    assert when == pd.Timestamp("2026-12-19T12:03:00Z")
    assert steps["nom"].tolist() == ["ml_features", "not_null_ml_features_ts_utc"]
    assert steps.loc[1, ["type", "statut", "echecs"]].tolist() == ["test", "fail", 3]
    assert load_dbt_results(tmp_path / "absent.json")[0] is None
