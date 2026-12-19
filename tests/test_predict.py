"""Tests de la prévision quotidienne : contrôles avant de prévoir, et table des prévisions.

Sans LightGBM : un faux modèle suffit pour vérifier ce que le code fait autour.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import text

from power_forecast.load.postgres import upsert
from power_forecast.model.features import BENCHMARK, FEATURES
from power_forecast.model.predict import (
    KEY,
    TABLE,
    build_output,
    check_meta,
    check_ready,
    predict_values,
)

DAY = date(2026, 12, 20)
META = {"model_name": "prevision_j1_lightgbm", "version": "1", "features": list(FEATURES)}


def rows_of(day: date = DAY, n: int = 24) -> pd.DataFrame:
    """Les lignes de ml_features d'un jour à prévoir, toutes variables renseignées."""
    ts = pd.date_range(pd.Timestamp(day, tz="UTC"), periods=n, freq="h")
    df = pd.DataFrame({f: 1.0 for f in FEATURES}, index=range(n))
    df.insert(0, "ts_utc", ts)
    df["target_date"] = day
    df["issued_at_utc"] = pd.Timestamp(day, tz="UTC") - pd.Timedelta(hours=12)
    df["hour_local"] = (ts + pd.Timedelta(hours=1)).hour
    df[BENCHMARK] = np.nan  # RTE pas encore publié à midi
    return df


class FakeBooster:
    def __init__(self, value: float):
        self.value = value

    def predict(self, X):
        assert list(X.columns) == FEATURES  # mêmes variables, dans le même ordre
        return np.full(len(X), self.value)


# --- contrôles avant de prévoir --------------------------------------------------------


def test_model_trained_on_other_features_is_refused():
    check_meta(META)  # ne lève rien
    other = {**META, "features": [f for f in FEATURES if f != "temperature_c"]}
    with pytest.raises(ValueError, match="attend"):
        check_meta(other)


def test_complete_day_is_ready():
    check_ready(rows_of(), DAY)  # ne lève rien


def test_missing_hour_is_refused():
    with pytest.raises(ValueError, match="23 heure"):
        check_ready(rows_of(n=23), DAY)


def test_missing_variable_is_refused_and_named():
    rows = rows_of()
    rows.loc[:, "last_known_mw"] = np.nan  # consommation de J 10:00 pas encore chargée
    with pytest.raises(ValueError, match="last_known_mw"):
        check_ready(rows, DAY)


def test_implausible_prediction_is_refused():
    assert predict_values(FakeBooster(55_000.0), rows_of()).mean() == 55_000.0
    with pytest.raises(ValueError, match="hors de"):
        predict_values(FakeBooster(5_000.0), rows_of())


def test_output_keeps_rte_only_if_already_published():
    rows = rows_of()
    rows.loc[:11, BENCHMARK] = 52_000.0
    out = build_output(rows, np.full(24, 55_000.0), META, pd.Timestamp("2026-12-19T12:05Z"))
    assert set(KEY) <= set(out.columns) and len(out) == 24
    assert out["rte_forecast_at_issue_mw"].notna().sum() == 12
    assert (out["model_version"] == "1").all()


# --- table ml.predictions (PostgreSQL de test) ---------------------------------------


@pytest.mark.db
def test_rerunning_the_forecast_replaces_it(engine):
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {TABLE}"))
    first = build_output(rows_of(), np.full(24, 55_000.0), META, pd.Timestamp("2026-12-19T12:05Z"))
    second = first.assign(prediction_mw=56_000.0, predicted_at=pd.Timestamp("2026-12-19T13:00Z"))
    upsert(first, TABLE, KEY, engine)
    upsert(second, TABLE, KEY, engine)
    with engine.connect() as conn:
        n, mean = conn.execute(text(f"select count(*), avg(prediction_mw) from {TABLE}")).one()
    assert (n, mean) == (24, 56_000.0)  # une prévision par heure : la dernière gagne
