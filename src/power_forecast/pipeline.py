"""Enchaînement des étapes. Indépendant de tout orchestrateur : Airflow (semaine 2) ne fera
qu'appeler ces fonctions, une tâche par étape.
"""

from __future__ import annotations

from datetime import date


def extract(start: date, end: date, weather_source: str) -> None:
    """TODO (semaine 1, jour 5) : appeler extract_definitive, extract_realtime et
    extract_weather (villes de config/cities.yaml, dossier BRONZE_DIR), puis afficher
    le nombre de fichiers écrits par source.
    """
    raise NotImplementedError


def transform_load(start: date, end: date, weather_source: str) -> None:
    """TODO (semaine 1, jour 5) :
    1. lire les fichiers bronze qui couvrent [start, end] (éCO2mix définitif + DERNIER
       instantané temps réel ; météo de `weather_source`) ;
    2. clean_consumption(...) et mise au format de silver.weather_hourly ;
    3. upsert(...) dans les deux tables, avec priority_col="nature_priority" pour la
       consommation ;
    4. afficher lignes lues / lignes chargées / heures imputées.
    """
    raise NotImplementedError


def run(start: date, end: date, weather_source: str) -> None:
    extract(start, end, weather_source)
    transform_load(start, end, weather_source)
