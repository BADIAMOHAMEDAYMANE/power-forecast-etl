"""Spécification du chargement idempotent (test d'intégration : PostgreSQL de test requis).

Lancer avec `make db-up` puis `make test-all`.
"""

from __future__ import annotations

import pandas as pd
import pytest
from sqlalchemy import text

from power_forecast.load.postgres import upsert

pytestmark = pytest.mark.db
TABLE = "silver.consumption_hourly"


def rows(value: float, priority: int, n: int = 3) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "ts_utc": pd.date_range("2026-09-01", periods=n, freq="1h", tz="UTC"),
            "consumption_mw": value,
            "rte_forecast_d1_mw": 50_000.0,
            "n_points": 4,
            "nature_priority": priority,
            "is_imputed": False,
        }
    )


def table_state(engine) -> pd.DataFrame:
    with engine.connect() as conn:
        return pd.read_sql(
            text(f"SELECT ts_utc, consumption_mw, nature_priority FROM {TABLE} ORDER BY ts_utc"),
            conn,
        )


def test_running_twice_creates_no_duplicates(clean_db):
    upsert(rows(40_000, 1), TABLE, ["ts_utc"], clean_db, priority_col="nature_priority")
    upsert(rows(40_000, 1), TABLE, ["ts_utc"], clean_db, priority_col="nature_priority")

    assert len(table_state(clean_db)) == 3


def test_more_reliable_data_replaces_realtime(clean_db):
    upsert(rows(40_000, 1), TABLE, ["ts_utc"], clean_db, priority_col="nature_priority")
    upsert(rows(41_000, 2), TABLE, ["ts_utc"], clean_db, priority_col="nature_priority")

    state = table_state(clean_db)
    assert (state["consumption_mw"] == 41_000).all()
    assert (state["nature_priority"] == 2).all()


def test_realtime_never_overwrites_definitive(clean_db):
    upsert(rows(41_000, 3), TABLE, ["ts_utc"], clean_db, priority_col="nature_priority")
    upsert(rows(99_000, 1), TABLE, ["ts_utc"], clean_db, priority_col="nature_priority")

    state = table_state(clean_db)
    assert (state["consumption_mw"] == 41_000).all()
    assert (state["nature_priority"] == 3).all()
