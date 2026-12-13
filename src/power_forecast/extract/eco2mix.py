"""Extraction des données éCO2mix nationales (RTE) depuis l'API d'ODRÉ.

Tout est documenté dans docs/sources.md (champs, pas de temps, pièges vérifiés).

Deux jeux de données :
- `eco2mix-national-cons-def` : consolidé puis définitif, depuis 2012, publié avec
  plusieurs semaines de retard. Consommation toutes les 30 min (vide à :15 et :45).
- `eco2mix-national-tr` : temps réel, fenêtre glissante d'environ 105 jours, contient aussi
  la prévision RTE du lendemain. Consommation toutes les 15 min.

Couche bronze : on écrit la réponse brute en Parquet et on ne la modifie plus jamais.
"""

from __future__ import annotations

import io
import time
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pandas as pd
import requests

BASE_URL = "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets"
DATASET_DEFINITIVE = "eco2mix-national-cons-def"
DATASET_REALTIME = "eco2mix-national-tr"
COLUMNS = ["date", "heure", "date_heure", "consommation", "prevision_j1", "nature"]
RETRY_STATUS = {429, 500, 502, 503, 504}  # codes d'erreur qui méritent un nouvel essai
DEFINITIVE = "Données définitives"
TIMEOUT_S = 60


def _get_parquet(url: str, params: dict | None = None, attempts: int = 3) -> pd.DataFrame:
    """Appelle l'API et renvoie la réponse Parquet sous forme de DataFrame.

    - erreur réseau, 429 ou 5xx : on attend 2 s, puis 4 s, et on réessaie ;
    - 400 ou 404 : c'est notre requête qui est fausse, on plante tout de suite ;
    - après `attempts` échecs, l'exception remonte.
    """
    for attempt in range(1, attempts + 1):
        try:
            resp = requests.get(url, params=params, timeout=TIMEOUT_S)
        except (requests.Timeout, requests.ConnectionError):
            if attempt == attempts:
                raise
            time.sleep(2**attempt)
            continue
        if resp.status_code in RETRY_STATUS and attempt < attempts:
            time.sleep(2**attempt)
            continue
        resp.raise_for_status()
        return pd.read_parquet(io.BytesIO(resp.content))
    raise RuntimeError(f"Échec après {attempts} tentatives : {url}")


def fetch_month(dataset: str, year: int, month: int) -> pd.DataFrame:
    """Télécharge un mois complet (bornes en UTC) d'un jeu éCO2mix.

    Utilise l'endpoint d'export, sans limite de lignes (contrairement à `/records`).
    Renvoie exactement les colonnes COLUMNS, triées par `date_heure` (UTC).
    Un mois pas encore publié renvoie un DataFrame vide, sans erreur.
    """
    next_year, next_month = (year + 1, 1) if month == 12 else (year, month + 1)
    where = (
        f"date_heure >= '{year}-{month:02d}-01' and date_heure < '{next_year}-{next_month:02d}-01'"
    )
    params = {"select": ",".join(COLUMNS), "where": where}
    df = _get_parquet(f"{BASE_URL}/{dataset}/exports/parquet", params)
    return df[COLUMNS].sort_values("date_heure").reset_index(drop=True)


def fetch_realtime() -> pd.DataFrame:
    """Télécharge toute la fenêtre temps réel (~10 000 lignes, petite : pas de filtre).

    Les dernières lignes n'ont pas de consommation, seulement la prévision RTE :
    ce sont les heures de demain.
    """
    params = {"select": ",".join(COLUMNS)}
    df = _get_parquet(f"{BASE_URL}/{DATASET_REALTIME}/exports/parquet", params)
    return df[COLUMNS].sort_values("date_heure").reset_index(drop=True)


def _months(start: date, end: date) -> Iterator[tuple[int, int]]:
    """Donne (année, mois) pour chaque mois entre start et end inclus."""
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        yield year, month
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)


def _write_atomic(df: pd.DataFrame, path: Path) -> None:
    """Écrit dans un fichier temporaire puis renomme : jamais de fichier à moitié écrit."""
    tmp = path.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)


def extract_definitive(start: date, end: date, bronze_dir: Path, force: bool = False) -> list[Path]:
    """Écrit un fichier par mois UTC : bronze/eco2mix/definitive/AAAA-MM.parquet.

    Chargement incrémental :
    - un mois déjà présent et entièrement « Données définitives » est sauté : il ne
      changera plus ;
    - les autres sont retéléchargés, car RTE remplace les données consolidées par les
      définitives ; `force=True` retélécharge tout ;
    - un mois pas encore publié (réponse vide) n'est pas écrit.

    Renvoie la liste des fichiers écrits.
    """
    out_dir = bronze_dir / "eco2mix" / "definitive"
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for year, month in _months(start, end):
        path = out_dir / f"{year}-{month:02d}.parquet"
        if path.exists() and not force:
            existing = pd.read_parquet(path, columns=["nature"])
            if (existing["nature"] == DEFINITIVE).all():
                continue
        df = fetch_month(DATASET_DEFINITIVE, year, month)
        if df.empty:
            continue
        _write_atomic(df, path)
        print(f"{path.name} : {len(df)} lignes")
        written.append(path)
    return written


def extract_realtime(bronze_dir: Path, run_date: date) -> Path:
    """Écrit un instantané : bronze/eco2mix/realtime/AAAA-MM-JJ.parquet.

    Un fichier par exécution : on garde l'historique des instantanés (couche bronze en
    ajout seul). Relancer le même jour remplace l'instantané du jour.
    """
    out_dir = bronze_dir / "eco2mix" / "realtime"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{run_date}.parquet"
    _write_atomic(fetch_realtime(), path)
    return path
