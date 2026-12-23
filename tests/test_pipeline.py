"""Tests des fenêtres de l'exécution quotidienne et de la prévision (sans réseau ni base)."""

from __future__ import annotations

from datetime import date

import pandas as pd

from power_forecast.pipeline import (
    LOOKBACK_DAYS,
    consumption_cutoff,
    daily_window,
    forecast_window,
    is_past,
    last_published,
)


def test_daily_window_ends_on_run_day_and_spans_lookback():
    day = date(2026, 12, 19)
    start, end = daily_window(day, today=day)
    assert end == day
    assert (end - start).days == LOOKBACK_DAYS


def test_daily_window_crosses_new_year():
    day = date(2027, 1, 10)
    assert daily_window(day, lookback_days=20, today=day) == (date(2026, 12, 21), day)


def test_late_runs_load_until_today_so_that_no_hour_is_missing():
    # Machine éteinte du 20 au 23/12 : Airflow relance l'exécution du 20/12 le 23/12
    today = date(2026, 12, 23)
    assert daily_window(date(2026, 12, 20), today=today)[1] == today
    assert forecast_window(date(2026, 12, 20), today=today)[1] == today


def test_only_finished_days_are_past():
    today = date(2026, 12, 23)
    assert is_past(date(2026, 12, 22), today)
    assert not is_past(today, today)  # en retard, mais la journée n'est pas finie
    assert not is_past(date(2026, 12, 24), today)


# --- prévision quotidienne (D16, D23) ---------------------------------------------------


def test_forecast_needs_consumption_until_j_10_45_utc():
    # prévoir le 20/12 : il faut le dernier quart d'heure de l'heure J 10:00, le 19/12
    assert consumption_cutoff(date(2026, 12, 20)) == pd.Timestamp("2026-12-19T10:45Z")


def test_forecast_window_covers_the_168h_lag_and_ends_on_the_target_day():
    start, end = forecast_window(date(2026, 12, 20), today=date(2026, 12, 19))
    assert end == date(2026, 12, 20)
    # le retard de 168 h de la première heure prévue (20/12 00:00) tombe le 13/12
    assert start <= date(2026, 12, 13)


def test_last_published_ignores_quarter_hours_without_consumption():
    snapshot = pd.DataFrame(
        {
            "date_heure": pd.to_datetime(
                ["2026-12-19T10:30Z", "2026-12-19T10:45Z", "2026-12-19T11:00Z"]
            ),
            "consommation": [61_000.0, 60_800.0, None],  # 11:00 : pas encore publié
        }
    )
    assert last_published(snapshot) == pd.Timestamp("2026-12-19T10:45Z")
    assert last_published(snapshot.assign(consommation=None)) is None
