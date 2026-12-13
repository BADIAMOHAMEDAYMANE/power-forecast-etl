"""Spécification du nettoyage. Ces tests échouent tant que transform/clean.py n'est pas écrit.

Les cas de changement d'heure reproduisent des anomalies réellement constatées dans
éCO2mix (docs/sources.md) ; les valeurs de consommation sont synthétiques.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from power_forecast.transform.clean import (
    clean_consumption,
    drop_dst_phantoms,
    fill_short_gaps,
    merge_by_priority,
    to_hourly,
)

DEF = "Données définitives"
CONS = "Données consolidées"
TR = "Données temps réel"


def raw(rows: list[tuple[str, str, str, float | None]], nature: str = DEF) -> pd.DataFrame:
    """rows = [(date, heure, date_heure UTC ISO, consommation)] comme dans l'API."""
    df = pd.DataFrame(rows, columns=["date", "heure", "date_heure", "consommation"])
    df["date_heure"] = pd.to_datetime(df["date_heure"], utc=True)
    df["prevision_j1"] = 50_000.0
    df["nature"] = nature
    return df


def realistic_day(local_day: str, missing_utc: list[str] = ()) -> pd.DataFrame:
    """Un jour local complet au pas de 15 min, étiqueté comme éCO2mix le fait :
    consommation à :00 et :30 seulement, prévision RTE à chaque quart d'heure."""
    day = pd.Timestamp(local_day)
    # Piège : ajouter Timedelta(days=1) à une heure DÉJÀ localisée ajoute 24 h exactement,
    # pas un jour calendaire. On calcule les bornes en heure locale « naïve », puis on localise.
    start = day.tz_localize("Europe/Paris").tz_convert("UTC")
    end = (day + pd.Timedelta(days=1)).tz_localize("Europe/Paris").tz_convert("UTC")
    ts = pd.date_range(start, end, freq="15min", inclusive="left")
    ts = ts[~ts.isin(pd.to_datetime(list(missing_utc), utc=True))]
    local = ts.tz_convert("Europe/Paris")
    hours_from_start = (ts - start).total_seconds() / 3600
    conso = np.where(ts.minute % 30 == 0, 40_000 + 100 * hours_from_start, np.nan)
    return pd.DataFrame(
        {
            "date": local.strftime("%Y-%m-%d"),
            "heure": local.strftime("%H:%M"),
            "date_heure": ts,
            "consommation": conso,
            "prevision_j1": 50_000.0,
            "nature": DEF,
        }
    )


# --- drop_dst_phantoms ---------------------------------------------------------------


def test_spring_phantom_hour_is_dropped():
    # 30 mars 2025 : à 01:00 UTC, Paris passe de 02:00 (CET) à 03:00 (CEST).
    # éCO2mix contient quand même 02:00-02:45, rangées sur les mêmes UTC que 03:00-03:45.
    df = raw(
        [
            ("2025-03-30", "01:30", "2025-03-30T00:30:00Z", 46_000),
            ("2025-03-30", "01:45", "2025-03-30T00:45:00Z", None),
            ("2025-03-30", "02:00", "2025-03-30T01:00:00Z", 47_832),  # fantôme
            ("2025-03-30", "02:15", "2025-03-30T01:15:00Z", None),  # fantôme
            ("2025-03-30", "02:30", "2025-03-30T01:30:00Z", 48_415),  # fantôme
            ("2025-03-30", "02:45", "2025-03-30T01:45:00Z", None),  # fantôme
            ("2025-03-30", "03:00", "2025-03-30T01:00:00Z", 45_500),
            ("2025-03-30", "03:15", "2025-03-30T01:15:00Z", None),
            ("2025-03-30", "03:30", "2025-03-30T01:30:00Z", 45_200),
            ("2025-03-30", "03:45", "2025-03-30T01:45:00Z", None),
        ]
    )
    out = drop_dst_phantoms(df)

    assert len(out) == 6
    assert not out["date_heure"].duplicated().any()
    assert not out["heure"].isin(["02:00", "02:15", "02:30", "02:45"]).any()
    kept = out.set_index("heure")["consommation"]
    assert kept["03:00"] == 45_500 and kept["03:30"] == 45_200


def test_normal_day_is_untouched():
    df = realistic_day("2025-06-15")
    out = drop_dst_phantoms(df)
    assert len(out) == len(df) == 96


# --- merge_by_priority ---------------------------------------------------------------


def test_most_reliable_nature_wins():
    df = pd.concat(
        [
            raw([("2026-09-01", "00:00", "2026-08-31T22:00:00Z", 41_000)], nature=TR),
            raw([("2026-09-01", "00:00", "2026-08-31T22:00:00Z", 40_500)], nature=CONS),
            raw([("2026-09-01", "00:30", "2026-08-31T22:30:00Z", 40_000)], nature=TR),
        ]
    )
    out = merge_by_priority(df).set_index("heure")

    assert len(out) == 2
    assert out.loc["00:00", "consommation"] == 40_500
    assert out.loc["00:00", "priority"] == 2
    assert out.loc["00:30", "priority"] == 1


def test_unknown_nature_raises():
    df = raw([("2026-09-01", "00:00", "2026-08-31T22:00:00Z", 41_000)], nature="Inconnue")
    with pytest.raises(ValueError):
        merge_by_priority(df)


# --- to_hourly -----------------------------------------------------------------------


def test_hourly_is_a_mean_of_non_null_values():
    # Puissance en MW : 40 000 MW pendant 30 min puis 42 000 MW = 41 000 MW en moyenne.
    df = raw(
        [
            ("2025-01-10", "13:00", "2025-01-10T12:00:00Z", 40_000),
            ("2025-01-10", "13:15", "2025-01-10T12:15:00Z", None),
            ("2025-01-10", "13:30", "2025-01-10T12:30:00Z", 42_000),
            ("2025-01-10", "13:45", "2025-01-10T12:45:00Z", None),
        ]
    )
    out = to_hourly(df, ["consommation", "prevision_j1"])

    assert list(out["ts_utc"]) == [pd.Timestamp("2025-01-10T12:00:00Z")]
    assert out.loc[0, "consommation"] == 41_000
    assert out.loc[0, "n_points"] == 2


def test_hourly_grid_is_complete():
    df = raw(
        [
            ("2025-01-10", "13:00", "2025-01-10T12:00:00Z", 40_000),
            ("2025-01-10", "15:00", "2025-01-10T14:00:00Z", 44_000),
        ]
    )
    out = to_hourly(df, ["consommation"])

    assert len(out) == 3
    missing = out[out["ts_utc"] == pd.Timestamp("2025-01-10T13:00:00Z")].iloc[0]
    assert np.isnan(missing["consommation"]) and missing["n_points"] == 0


# --- fill_short_gaps -----------------------------------------------------------------


def hourly(values: list[float | None]) -> pd.DataFrame:
    ts = pd.date_range("2025-01-01", periods=len(values), freq="1h", tz="UTC")
    return pd.DataFrame({"ts_utc": ts, "consommation": pd.Series(values, dtype="float64")})


def test_short_gap_is_interpolated_and_flagged():
    out = fill_short_gaps(hourly([100, None, 300]), "consommation", max_gap=3)

    assert out["consommation"].tolist() == [100, 200, 300]
    assert out["is_imputed"].tolist() == [False, True, False]


def test_long_gap_stays_empty():
    out = fill_short_gaps(hourly([100, None, None, None, None, 600]), "consommation", max_gap=3)

    assert out["consommation"].iloc[1:5].isna().all()
    assert not out["is_imputed"].any()


def test_edges_are_never_extrapolated():
    out = fill_short_gaps(hourly([None, 100, 200, None]), "consommation", max_gap=3)

    assert np.isnan(out["consommation"].iloc[0]) and np.isnan(out["consommation"].iloc[-1])
    assert not out["is_imputed"].any()


# --- clean_consumption (bout en bout) ------------------------------------------------


def test_autumn_day_has_25_hours_and_one_imputed():
    # 26 oct. 2025 : journée de 25 h à Paris. éCO2mix n'a AUCUNE ligne de 00:00 à 00:45 UTC
    # (la première heure 02:00-02:59, encore en heure d'été, est perdue).
    df = realistic_day(
        "2025-10-26",
        missing_utc=[
            "2025-10-26T00:00:00Z",
            "2025-10-26T00:15:00Z",
            "2025-10-26T00:30:00Z",
            "2025-10-26T00:45:00Z",
        ],
    )
    out = clean_consumption(df)

    assert list(out.columns[:6]) == [
        "ts_utc",
        "consumption_mw",
        "rte_forecast_d1_mw",
        "n_points",
        "nature_priority",
        "is_imputed",
    ]
    assert len(out) == 25
    assert out["ts_utc"].diff().dropna().eq(pd.Timedelta(hours=1)).all()
    imputed = out[out["is_imputed"]]
    assert list(imputed["ts_utc"]) == [pd.Timestamp("2025-10-26T00:00:00Z")]
    before, gap, after = out.set_index("ts_utc")["consumption_mw"].loc[
        "2025-10-25T23:00:00Z":"2025-10-26T01:00:00Z"
    ]
    assert gap == pytest.approx((before + after) / 2)


def test_spring_day_has_23_hours_without_duplicates():
    # 30 mars 2025 : journée de 23 h, plus les 4 lignes fantômes 02:00-02:45 vues dans l'API.
    df = realistic_day("2025-03-30")
    phantoms = raw(
        [
            ("2025-03-30", f"02:{m}", f"2025-03-30T01:{m}:00Z", 99_999)
            for m in ("00", "15", "30", "45")
        ]
    )
    out = clean_consumption(pd.concat([df, phantoms], ignore_index=True))

    assert len(out) == 23
    assert out["ts_utc"].is_unique
    assert (out["consumption_mw"] < 99_999).all()
