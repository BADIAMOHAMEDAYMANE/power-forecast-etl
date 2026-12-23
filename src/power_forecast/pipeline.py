"""Enchaînement des étapes. Indépendant de tout orchestrateur : le DAG Airflow
(dags/power_forecast_daily.py) ne fait qu'appeler ces fonctions, une tâche par étape (D8).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pandas as pd

from power_forecast.config import BRONZE_DIR, load_cities
from power_forecast.extract import eco2mix
from power_forecast.extract import weather as open_meteo
from power_forecast.load.postgres import get_engine, upsert
from power_forecast.transform.clean import clean_consumption

# Exécution quotidienne : on retraite les 120 derniers jours. RTE publie le consolidé avec
# jusqu'à 3 mois de retard (septembre et octobre 2026 sont arrivés mi-décembre) : sur cette
# fenêtre, l'upsert remplace le temps réel par le consolidé dès qu'il paraît (D5, D13).
LOOKBACK_DAYS = 120


# Prévision quotidienne (D16, D23) : à J 12:00 UTC, les 24 heures UTC de J+1. Il faut 7 jours
# d'historique (retard de 168 h) ; on recharge 8 jours, plus J et J+1.
FORECAST_HISTORY_DAYS = 8


def today_utc() -> date:
    return datetime.now(UTC).date()


def tomorrow_utc() -> date:
    """Jour prévu par défaut : demain, en UTC (à Paris, après minuit, « demain » serait J+2)."""
    return today_utc() + timedelta(days=1)


def daily_window(
    run_day: date, lookback_days: int = LOOKBACK_DAYS, today: date | None = None
) -> tuple[date, date]:
    """Période [start, end] traitée par l'exécution quotidienne du jour `run_day`.

    Une exécution en retard va jusqu'à AUJOURD'HUI, pas jusqu'à `run_day` : les API ne
    donnent que le présent. S'arrêter à `run_day` laisserait un trou entre la consommation
    et la météo prévue, qui commence aujourd'hui (arrivé le 23/12/2026, après 3 jours d'arrêt).
    """
    return run_day - timedelta(days=lookback_days), max(run_day, today or today_utc())


def forecast_window(target_day: date, today: date | None = None) -> tuple[date, date]:
    """Période [start, end] rechargée avant de prévoir `target_day` (J+1), sans trou."""
    start = target_day - timedelta(days=FORECAST_HISTORY_DAYS + 1)
    return start, max(target_day, today or today_utc())


def is_past(target_day: date, today: date | None = None) -> bool:
    """Vrai si le jour à prévoir est déjà terminé : le « prévoir » n'aurait plus de sens."""
    return target_day < (today or today_utc())


def consumption_cutoff(target_day: date) -> pd.Timestamp:
    """Dernier quart d'heure qui doit être publié pour prévoir `target_day` : J 10:45 UTC.

    La variable la plus récente est la consommation de l'heure J 10:00 (D16), moyenne de
    ses quatre quarts d'heure : 10:00, 10:15, 10:30 et 10:45.
    """
    return pd.Timestamp(target_day, tz="UTC") - pd.Timedelta(hours=13, minutes=15)


def last_published(raw: pd.DataFrame) -> pd.Timestamp | None:
    """Dernier quart d'heure dont la consommation figure dans un instantané temps réel."""
    known = raw.loc[raw["consommation"].notna(), "date_heure"]
    return known.max() if len(known) else None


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
    """Années de la période ; pour `forecast`, le dernier instantané (demain compris).

    Pour `previous_runs`, chaque fichier contient les sources `previous_day1` et
    `previous_day2` (voir extract.weather._to_long).
    """
    files = sorted((BRONZE_DIR / "weather" / source).glob("*.parquet"))
    if source == "forecast":
        return _read_parquets(files[-1:])
    years = [f for f in files if str(start.year) <= f.stem <= str(end.year)]
    return _between(_read_parquets(years), "ts_utc", start, end)


def extract_eco2mix(start: date, end: date) -> None:
    """Bronze éCO2mix : mois consolidés/définitifs de [start, end] + instantané temps réel.

    L'instantané porte la date du jour réel (pas celle de l'exécution) : l'API temps réel
    ne renvoie que la fenêtre actuelle.
    """
    definitive = eco2mix.extract_definitive(start, end, BRONZE_DIR)
    realtime = eco2mix.extract_realtime(BRONZE_DIR, run_date=date.today())
    print(f"éCO2mix définitif : {len(definitive)} fichier(s) écrit(s)")
    print(f"éCO2mix temps réel : instantané {realtime.name}")


def extract_realtime_for_forecast(target_day: date) -> None:
    """Instantané temps réel pour prévoir `target_day` ; échoue si c'est trop tôt.

    Si la consommation de J 10:00 UTC n'est pas encore publiée, la prévision manquerait
    sa variable la plus importante : on s'arrête, et Airflow réessaie 10 minutes plus tard.
    """
    path = eco2mix.extract_realtime(BRONZE_DIR, run_date=date.today(), label="prevision")
    snapshot = pd.read_parquet(path, columns=["date_heure", "consommation", "prevision_j1"])
    last, needed = last_published(snapshot), consumption_cutoff(target_day)
    if last is None or last < needed:
        seen = "rien" if last is None else f"{last:%d/%m %H:%M} UTC"
        raise RuntimeError(
            f"Trop tôt pour prévoir le {target_day:%d/%m/%Y} : consommation publiée jusqu'à "
            f"{seen}, il faut {needed:%d/%m %H:%M} UTC (D16). Réessayer après 11:30 UTC."
        )
    tomorrow = _between(snapshot, "date_heure", target_day, target_day)
    rte = "déjà publiée" if tomorrow["prevision_j1"].notna().any() else "pas encore publiée"
    print(f"éCO2mix temps réel : instantané {path.name}, consommation jusqu'à {last:%d/%m %H:%M}")
    print(f"Prévision J-1 de RTE pour le {target_day:%d/%m} : {rte}")


def extract_weather(start: date, end: date, weather_source: str) -> None:
    """Bronze météo : villes de config/cities.yaml, source `weather_source`."""
    written = open_meteo.extract_weather(load_cities(), start, end, weather_source, BRONZE_DIR)
    print(f"Météo {weather_source} : {len(written)} fichier(s) écrit(s)")


def extract(start: date, end: date, weather_source: str) -> None:
    """Les deux extractions à la suite (CLI). Airflow les lance en parallèle."""
    extract_eco2mix(start, end)
    extract_weather(start, end, weather_source)


def transform_load(start: date, end: date, weather_source: str) -> None:
    """Bronze -> silver sur [start, end] :
    1. lit les fichiers bronze (éCO2mix définitif + DERNIER instantané temps réel ;
       météo de `weather_source`) ;
    2. nettoie la consommation (clean_consumption) et dédoublonne la météo ;
    3. upsert dans les deux tables ; pour la consommation, une donnée moins fiable
       n'écrase jamais une donnée plus fiable (priority_col, D5) ;
    4. affiche lignes lues / lignes chargées / heures imputées.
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


def prepare_forecast(target_day: date) -> None:
    """Données de la prévision de `target_day`, à la suite (CLI) : instantané temps réel,
    météo prévue (GFS), puis silver. Airflow lance les deux extractions en parallèle."""
    extract_realtime_for_forecast(target_day)
    extract_weather(*forecast_window(target_day), "forecast")
    transform_load(*forecast_window(target_day), "forecast")
