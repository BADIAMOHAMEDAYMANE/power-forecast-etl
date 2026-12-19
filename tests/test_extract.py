"""Tests de l'extraction, sans réseau : on remplace requests.get par une fausse fonction."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
import requests

from power_forecast.config import City
from power_forecast.extract import common
from power_forecast.extract import weather as weather_module
from power_forecast.extract.weather import GFS_MODEL, OUTPUT_COLUMNS, _to_long


class FakeResponse:
    def __init__(self, status_code: int):
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


@pytest.fixture
def fake_get(monkeypatch):
    """Rejoue une suite de réponses (codes HTTP ou exceptions) et compte les appels."""
    calls = []

    def install(*responses):
        queue = list(responses)

        def _get(url, params=None, timeout=None):
            calls.append(url)
            item = queue.pop(0)
            if isinstance(item, Exception):
                raise item
            return FakeResponse(item)

        monkeypatch.setattr(common.requests, "get", _get)
        monkeypatch.setattr(common.time, "sleep", lambda s: None)  # pas d'attente réelle
        return calls

    return install


# --- get_with_retry ------------------------------------------------------------------


def test_retries_on_server_error_then_succeeds(fake_get):
    calls = fake_get(503, 200)
    assert common.get_with_retry("https://api.test").status_code == 200
    assert len(calls) == 2


def test_retries_on_network_error(fake_get):
    calls = fake_get(requests.ConnectionError("coupure"), 200)
    assert common.get_with_retry("https://api.test").status_code == 200
    assert len(calls) == 2


def test_client_error_is_not_retried(fake_get):
    calls = fake_get(404, 200)
    with pytest.raises(requests.HTTPError):
        common.get_with_retry("https://api.test")
    assert len(calls) == 1


def test_gives_up_after_all_attempts(fake_get):
    calls = fake_get(503, 503, 503)
    with pytest.raises(requests.HTTPError):
        common.get_with_retry("https://api.test", attempts=3)
    assert len(calls) == 3


# --- weather._to_long ----------------------------------------------------------------


PARIS = City("Paris", 48.8566, 2.3522, 3.0)
LYON = City("Lyon", 45.764, 4.8357, 1.0)


def payload(temps: list[float | None]) -> dict:
    """Une réponse Open-Meteo minimale pour un lieu (timezone=GMT)."""
    n = len(temps)
    return {
        "hourly": {
            "time": [f"2025-01-01T{h:02d}:00" for h in range(n)],
            "temperature_2m": temps,
            "shortwave_radiation": [0.0] * n,
            "wind_speed_10m": [10.0] * n,
            "cloud_cover": [50.0] * n,
        }
    }


def test_several_cities_become_long_format():
    out = _to_long([payload([5.0, 6.0]), payload([1.0, None])], [PARIS, LYON], "archive")

    assert list(out.columns) == OUTPUT_COLUMNS
    assert len(out) == 4
    assert out["ts_utc"].dt.tz is not None and str(out["ts_utc"].dt.tz) == "UTC"
    assert out.loc[out["city"] == "Lyon", "temperature_c"].isna().sum() == 1
    assert (out["source"] == "archive").all()
    assert out.loc[0, "ts_utc"] == pd.Timestamp("2025-01-01T00:00:00Z")


def test_single_city_response_is_an_object_not_a_list():
    out = _to_long(payload([5.0]), [PARIS], "forecast")
    assert len(out) == 1 and out.loc[0, "city"] == "Paris"


def test_city_count_mismatch_raises():
    with pytest.raises(ValueError):
        _to_long([payload([5.0])], [PARIS, LYON], "archive")


def test_previous_runs_gives_one_row_per_lead():
    """previous_runs : pour chaque heure, une ligne « prévu la veille », une « l'avant-veille »."""
    hourly = {"time": ["2025-01-01T00:00", "2025-01-01T01:00"]}
    for v in ("temperature_2m", "shortwave_radiation", "wind_speed_10m", "cloud_cover"):
        hourly[f"{v}_previous_day1"] = [1.0, 2.0]
        hourly[f"{v}_previous_day2"] = [10.0, None]  # trou de l'archive GFS

    out = _to_long({"hourly": hourly}, [PARIS], "previous_runs")

    assert list(out.columns) == OUTPUT_COLUMNS
    assert sorted(out["source"].unique()) == ["previous_day1", "previous_day2"]
    day1 = out[out["source"] == "previous_day1"]
    day2 = out[out["source"] == "previous_day2"]
    assert day1["temperature_c"].tolist() == [1.0, 2.0]
    assert day2["temperature_c"].iloc[0] == 10.0 and pd.isna(day2["temperature_c"].iloc[1])


@pytest.mark.parametrize(
    ("source", "model"),
    [("previous_runs", GFS_MODEL), ("forecast", GFS_MODEL), ("archive", None)],
)
def test_training_and_production_weather_use_the_same_gfs_model(monkeypatch, source, model):
    """D15 : le modèle apprend sur GFS prévu la veille, il doit prévoir avec GFS aussi."""
    sent = {}

    class Response:
        def json(self):
            hourly = {"time": ["2026-12-20T00:00"]}
            for v in ("temperature_2m", "shortwave_radiation", "wind_speed_10m", "cloud_cover"):
                for suffix in ("", "_previous_day1", "_previous_day2"):
                    hourly[f"{v}{suffix}"] = [1.0]
            return {"hourly": hourly}

    def fake_get(url, params, timeout, backoff_s):
        sent.update(params)
        return Response()

    monkeypatch.setattr(weather_module, "get_with_retry", fake_get)
    weather_module.fetch([PARIS], date(2026, 12, 19), date(2026, 12, 19), source)
    assert sent.get("models") == model
