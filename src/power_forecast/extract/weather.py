"""Extraction de la météo horaire depuis Open-Meteo (gratuit, sans clé, CC BY 4.0).

Trois API, qui ne servent pas au même moment (voir docs/sources.md) :
- archive             : météo observée (réanalyse), pour l'analyse ;
- historical_forecast : prévisions archivées (au moins depuis mars 2021), pour ENTRAÎNER
                        le modèle dans les mêmes conditions qu'en production ;
- forecast            : prévision des prochains jours, pour PRÉDIRE demain.

Limites de l'offre gratuite : 600 appels/min, 5 000/heure, 10 000/jour, usage non commercial.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd

from power_forecast.config import City

URLS = {
    "archive": "https://archive-api.open-meteo.com/v1/archive",
    "historical_forecast": "https://historical-forecast-api.open-meteo.com/v1/forecast",
    "forecast": "https://api.open-meteo.com/v1/forecast",
}
HOURLY_VARS = ["temperature_2m", "shortwave_radiation", "wind_speed_10m", "cloud_cover"]
# Noms des colonnes dans silver.weather_hourly
RENAME = {
    "temperature_2m": "temperature_c",
    "shortwave_radiation": "shortwave_radiation_wm2",
    "wind_speed_10m": "wind_speed_kmh",
    "cloud_cover": "cloud_cover_pct",
}


def fetch(cities: list[City], start: date, end: date, source: str) -> pd.DataFrame:
    """Télécharge la météo horaire de toutes les villes en UN appel.

    TODO (semaine 1, jour 3) :
    - l'API accepte plusieurs lieux : latitude=48.85,45.76&longitude=2.35,4.83 ;
      elle renvoie alors une LISTE de résultats, dans le même ordre que les villes ;
    - toujours passer timezone=GMT : on reste en UTC partout dans le projet ;
    - pour `forecast`, utiliser forecast_days=2 au lieu de start_date/end_date ;
    - format long en sortie : ts_utc (UTC, tz-aware), city, source + les colonnes de RENAME.
    """
    raise NotImplementedError


def extract_weather(
    cities: list[City], start: date, end: date, source: str, bronze_dir: Path
) -> list[Path]:
    """Écrit bronze/weather/{source}/AAAA.parquet, un fichier par année.

    TODO (semaine 1, jour 3) : découper la période par année (réponses plus petites),
    même logique incrémentale que pour éCO2mix (l'année en cours est toujours retéléchargée).
    """
    raise NotImplementedError
