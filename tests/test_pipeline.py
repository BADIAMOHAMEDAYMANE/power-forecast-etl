"""Tests de la fenêtre de l'exécution quotidienne (sans réseau ni base)."""

from __future__ import annotations

from datetime import date

from power_forecast.pipeline import LOOKBACK_DAYS, daily_window


def test_daily_window_ends_on_run_day_and_spans_lookback():
    start, end = daily_window(date(2026, 12, 19))
    assert end == date(2026, 12, 19)
    assert (end - start).days == LOOKBACK_DAYS


def test_daily_window_crosses_new_year():
    assert daily_window(date(2027, 1, 10), lookback_days=20) == (
        date(2026, 12, 21),
        date(2027, 1, 10),
    )
