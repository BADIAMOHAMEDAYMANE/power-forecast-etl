"""Extraction de la météo horaire depuis Open-Meteo (gratuit, sans clé, CC BY 4.0).

Quatre API, qui ne servent pas au même moment (voir docs/sources.md) :
- archive             : météo observée (réanalyse), pour l'analyse ;
- historical_forecast : premières heures de chaque prévision, assemblées (presque de
                        l'observé), pour l'analyse ;
- previous_runs       : valeur prévue 24 h et 48 h avant l'heure cible, modèle GFS, pour
                        ENTRAÎNER le modèle dans les mêmes conditions qu'en production (D15) ;
- forecast            : prévision d'aujourd'hui et de demain, modèle GFS, pour PRÉDIRE
                        demain avec la même météo qu'à l'entraînement (D15, D23).

Limites de l'offre gratuite : 600 appels/min, 5 000/heure, 10 000/jour, usage non commercial.
Une requête d'un an pour 8 villes pèse environ 2,5 Mo et met 25 à 35 s à répondre.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from power_forecast.config import City
from power_forecast.extract.common import get_with_retry, write_atomic

URLS = {
    "archive": "https://archive-api.open-meteo.com/v1/archive",
    "historical_forecast": "https://historical-forecast-api.open-meteo.com/v1/forecast",
    "forecast": "https://api.open-meteo.com/v1/forecast",
    "previous_runs": "https://previous-runs-api.open-meteo.com/v1/forecast",
}
# previous_runs (entraînement) et forecast (production) : un seul modèle, GFS. Le choix
# automatique d'Open-Meteo change de modèle au fil du temps, et GFS est le seul archivé
# depuis 2021 (D15) : le modèle doit voir en production la météo qu'il a apprise.
GFS_MODEL = "gfs_global"
GFS_SOURCES = {"previous_runs", "forecast"}
# previous_runs : suffixe des variables dans l'API -> valeur de `source` dans silver.
LEADS = {"previous_day1": "_previous_day1", "previous_day2": "_previous_day2"}
HOURLY_VARS = ["temperature_2m", "shortwave_radiation", "wind_speed_10m", "cloud_cover"]
# Noms des colonnes dans silver.weather_hourly
RENAME = {
    "temperature_2m": "temperature_c",
    "shortwave_radiation": "shortwave_radiation_wm2",
    "wind_speed_10m": "wind_speed_kmh",
    "cloud_cover": "cloud_cover_pct",
}
OUTPUT_COLUMNS = ["ts_utc", "city", "source", *RENAME.values()]
TIMEOUT_S = 180  # une année pour 8 villes peut prendre plus de 30 s
BACKOFF_S = 30.0  # Open-Meteo compte ses limites à la minute : on attend 30 s, puis 60 s


def _to_long(payload: dict | list[dict], cities: list[City], source: str) -> pd.DataFrame:
    """Transforme la réponse JSON d'Open-Meteo en format long : une ligne par heure et ville.

    Avec plusieurs lieux, l'API renvoie une liste dans l'ordre des coordonnées envoyées ;
    avec un seul lieu, elle renvoie un objet seul.
    Pour `previous_runs`, chaque heure donne DEUX lignes : `previous_day1` (prévu 24 h
    avant) et `previous_day2` (prévu 48 h avant), lues dans les variables suffixées.
    """
    results = payload if isinstance(payload, list) else [payload]
    if len(results) != len(cities):
        raise ValueError(f"{len(results)} résultats reçus pour {len(cities)} villes")
    variants = LEADS if source == "previous_runs" else {source: ""}
    frames = []
    for city, result in zip(cities, results, strict=True):
        hourly = result["hourly"]
        ts = pd.to_datetime(hourly["time"], utc=True)  # timezone=GMT
        for out_source, suffix in variants.items():
            df = pd.DataFrame(
                {RENAME[v]: hourly[f"{v}{suffix}"] for v in HOURLY_VARS}, dtype="float64"
            )
            df.insert(0, "ts_utc", ts)
            df.insert(1, "city", city.name)
            df.insert(2, "source", out_source)
            frames.append(df)
    return pd.concat(frames, ignore_index=True)[OUTPUT_COLUMNS]


def fetch(cities: list[City], start: date, end: date, source: str) -> pd.DataFrame:
    """Télécharge la météo horaire de toutes les villes en UN appel.

    Toujours en UTC (timezone=GMT). Pour `forecast`, `start` et `end` sont ignorés :
    on demande aujourd'hui et demain, de 00:00 à 23:00 UTC (forecast_days=2).
    Sortie au format long : ts_utc, city, source + les colonnes de RENAME
    (pour `previous_runs`, source vaut `previous_day1` ou `previous_day2`).
    """
    if source not in URLS:
        raise ValueError(f"Source inconnue : {source} (attendu : {sorted(URLS)})")
    params = {
        "latitude": ",".join(str(c.latitude) for c in cities),
        "longitude": ",".join(str(c.longitude) for c in cities),
        "hourly": ",".join(HOURLY_VARS),
        "timezone": "GMT",
    }
    if source in GFS_SOURCES:
        params["models"] = GFS_MODEL
    if source == "previous_runs":
        params["hourly"] = ",".join(f"{v}{sfx}" for sfx in LEADS.values() for v in HOURLY_VARS)
    if source == "forecast":
        params["forecast_days"] = 2
    else:
        params["start_date"] = start.isoformat()
        params["end_date"] = end.isoformat()
    resp = get_with_retry(URLS[source], params, timeout=TIMEOUT_S, backoff_s=BACKOFF_S)
    return _to_long(resp.json(), cities, source)


def _year_is_complete(path: Path, year: int, cities: list[City]) -> bool:
    """Vrai si le fichier va jusqu'au 31/12 23:00 UTC et contient exactement ces villes."""
    existing = pd.read_parquet(path, columns=["ts_utc", "city"])
    last_hour = pd.Timestamp(f"{year}-12-31T23:00:00Z")
    same_cities = set(existing["city"]) == {c.name for c in cities}
    return existing["ts_utc"].max() >= last_hour and same_cities


def extract_weather(
    cities: list[City],
    start: date,
    end: date,
    source: str,
    bronze_dir: Path,
    force: bool = False,
) -> list[Path]:
    """Écrit la météo dans la couche bronze et renvoie la liste des fichiers écrits.

    - archive / historical_forecast / previous_runs : un fichier par année civile,
      bronze/weather/{source}/AAAA.parquet, toujours du 1er janvier au 31 décembre
      (ou à aujourd'hui pour l'année en cours). Une année déjà complète, avec les mêmes
      villes, est sautée ; l'année en cours est toujours retéléchargée ;
    - forecast : un instantané par exécution, bronze/weather/forecast/AAAA-MM-JJ.parquet.
    """
    out_dir = bronze_dir / "weather" / source
    out_dir.mkdir(parents=True, exist_ok=True)
    today = date.today()

    if source == "forecast":
        path = out_dir / f"{today}.parquet"
        write_atomic(fetch(cities, today, today, source), path)
        return [path]

    end = min(end, today)  # l'historique s'arrête à aujourd'hui (l'API refuse au-delà de J+15)
    written = []
    for year in range(start.year, end.year + 1):
        path = out_dir / f"{year}.parquet"
        if path.exists() and not force and _year_is_complete(path, year, cities):
            continue
        df = fetch(cities, date(year, 1, 1), min(date(year, 12, 31), end), source)
        write_atomic(df, path)
        print(f"{source}/{path.name} : {len(df)} lignes")
        written.append(path)
    return written
