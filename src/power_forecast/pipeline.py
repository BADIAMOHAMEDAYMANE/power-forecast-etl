"""Enchaînement des étapes. Indépendant de tout orchestrateur : Airflow (semaine 2) ne fera
qu'appeler ces fonctions, une tâche par étape.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from power_forecast.config import BRONZE_DIR, load_cities
from power_forecast.extract.eco2mix import extract_definitive, extract_realtime
from power_forecast.extract.weather import extract_weather
from power_forecast.load.postgres import get_engine, upsert
from power_forecast.transform.clean import clean_consumption


def _between(df: pd.DataFrame, col: str, start: date, end: date) -> pd.DataFrame:
    """Garde les lignes dont `col` est dans [start 00:00 UTC, lendemain de end 00:00 UTC[."""
    lo = pd.Timestamp(start, tz="UTC")
    hi = pd.Timestamp(end, tz="UTC") + pd.Timedelta(days=1)
    return df[(df[col] >= lo) & (df[col] < hi)]


def _read_parquets(files: list) -> pd.DataFrame:
    if not files:
        raise FileNotFoundError("Aucun fichier bronze pour cette période : lance d'abord extract")
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def _read_consumption(start: date, end: date) -> pd.DataFrame:
    """Mois définitifs de la période + le DERNIER instantané temps réel."""
    folder = BRONZE_DIR / "eco2mix"
    months = [
        f
        for f in sorted((folder / "definitive").glob("*.parquet"))
        if f"{start:%Y-%m}" <= f.stem <= f"{end:%Y-%m}"
    ]
    snapshots = sorted((folder / "realtime").glob("*.parquet"))
    raw = _read_parquets(months + snapshots[-1:])
    return _between(raw, "date_heure", start, end)


def _read_weather(start: date, end: date, source: str) -> pd.DataFrame:
    """Années de la période ; pour `forecast`, le dernier instantané (demain compris)."""
    files = sorted((BRONZE_DIR / "weather" / source).glob("*.parquet"))
    if source == "forecast":
        return _read_parquets(files[-1:])
    years = [f for f in files if str(start.year) <= f.stem <= str(end.year)]
    return _between(_read_parquets(years), "ts_utc", start, end)


def extract(start: date, end: date, weather_source: str) -> None:
    """TODO (semaine 1, jour 5) : appeler extract_definitive, extract_realtime et
    extract_weather (villes de config/cities.yaml, dossier BRONZE_DIR), puis afficher
    le nombre de fichiers écrits par source.
    """
    definitive = extract_definitive(start, end, BRONZE_DIR)
    realtime = extract_realtime(BRONZE_DIR, run_date=date.today())
    weather = extract_weather(load_cities(), start, end, weather_source, BRONZE_DIR)

    print(f"éCO2mix définitif : {len(definitive)} fichier(s) écrit(s)")
    print(f"éCO2mix temps réel : instantané {realtime.name}")
    print(f"Météo {weather_source} : {len(weather)} fichier(s) écrit(s)")


def transform_load(start: date, end: date, weather_source: str) -> None:
    """TODO (semaine 1, jour 5) :
    1. lire les fichiers bronze qui couvrent [start, end] (éCO2mix définitif + DERNIER
       instantané temps réel ; météo de `weather_source`) ;
    2. clean_consumption(...) et mise au format de silver.weather_hourly ;
    3. upsert(...) dans les deux tables, avec priority_col="nature_priority" pour la
       consommation ;
    4. afficher lignes lues / lignes chargées / heures imputées.
    """
    engine = get_engine()

    raw = _read_consumption(start, end)
    consumption = clean_consumption(raw, max_gap_hours=3)
    n_cons = upsert(
        consumption,
        "silver.consumption_hourly",
        ["ts_utc"],
        engine,
        priority_col="nature_priority",
    )

    weather = _read_weather(start, end, weather_source)
    weather = weather.drop_duplicates(["ts_utc", "city", "source"], keep="last")
    n_weather = upsert(weather, "silver.weather_hourly", ["ts_utc", "city", "source"], engine)

    print(
        f"Consommation : {len(raw)} lignes lues -> {len(consumption)} heures, "
        f"{n_cons} chargées, {consumption['is_imputed'].sum()} imputée(s)"
    )
    print(f"Météo {weather_source} : {len(weather)} lignes lues, {n_weather} chargées")


def run(start: date, end: date, weather_source: str) -> None:
    extract(start, end, weather_source)
    transform_load(start, end, weather_source)
