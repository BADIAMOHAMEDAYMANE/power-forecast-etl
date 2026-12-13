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

from datetime import date
from pathlib import Path

import pandas as pd

BASE_URL = "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets"
DATASET_DEFINITIVE = "eco2mix-national-cons-def"
DATASET_REALTIME = "eco2mix-national-tr"
COLUMNS = ["date", "heure", "date_heure", "consommation", "prevision_j1", "nature"]


def fetch_month(dataset: str, year: int, month: int) -> pd.DataFrame:
    """Télécharge un mois complet (bornes en UTC) d'un jeu éCO2mix.

    TODO (semaine 1, jour 2) :
    - utiliser l'endpoint d'export `{BASE_URL}/{dataset}/exports/parquet` (pas de limite
      de 10 000 lignes, contrairement à `/records`) ;
    - paramètres : `select` = les COLUMNS, `where` = "date_heure >= 'AAAA-MM-01' and
      date_heure < 'mois suivant'" ;
    - timeout, et 3 essais avec attente croissante si l'API répond 429 ou 5xx ;
    - lire la réponse avec `pd.read_parquet(io.BytesIO(resp.content))`.

    Renvoie un DataFrame avec exactement les colonnes COLUMNS ; `date_heure` en UTC.
    """
    raise NotImplementedError


def fetch_realtime() -> pd.DataFrame:
    """Télécharge toute la fenêtre temps réel (~10 000 lignes, petite : pas de filtre).

    TODO (semaine 1, jour 2) : même logique que fetch_month, sans `where`.
    """
    raise NotImplementedError


def extract_definitive(start: date, end: date, bronze_dir: Path, force: bool = False) -> list[Path]:
    """Écrit un fichier par mois : bronze/eco2mix/definitive/AAAA-MM.parquet.

    TODO (semaine 1, jour 2) — chargement incrémental :
    - parcourir les mois de `start` à `end` ;
    - sauter un mois dont le fichier existe déjà ET dont toutes les lignes sont
      « Données définitives » (elles ne changeront plus) ; retélécharger sinon, car RTE
      remplace les données consolidées par les définitives (en 2026, tout est encore
      « consolidé ») ; `force=True` retélécharge tout ;
    - ne pas écrire de fichier vide (mois pas encore publié) ;
    - renvoyer la liste des fichiers écrits.
    """
    raise NotImplementedError


def extract_realtime(bronze_dir: Path, run_date: date) -> Path:
    """Écrit un instantané : bronze/eco2mix/realtime/AAAA-MM-JJ.parquet.

    TODO (semaine 1, jour 2) : un fichier par exécution (on garde l'historique des
    instantanés, c'est le principe d'une couche bronze en ajout seul).
    """
    raise NotImplementedError
