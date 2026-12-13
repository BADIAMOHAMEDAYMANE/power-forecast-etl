"""Outils partagés par les extracteurs : appel HTTP avec réessais, écriture atomique."""

from __future__ import annotations

import time
from pathlib import Path

import pandas as pd
import requests

RETRY_STATUS = {429, 500, 502, 503, 504}  # erreurs passagères : un nouvel essai a du sens


def get_with_retry(
    url: str,
    params: dict | None = None,
    *,
    attempts: int = 3,
    timeout: float = 60,
    backoff_s: float = 2.0,
) -> requests.Response:
    """GET avec réessais.

    - erreur réseau, 429 ou 5xx : on attend backoff_s, puis 2 × backoff_s..., et on réessaie ;
    - 400, 404... : c'est notre requête qui est fausse, on plante tout de suite ;
    - après `attempts` échecs, l'exception remonte.
    """
    for attempt in range(1, attempts + 1):
        wait = backoff_s * 2 ** (attempt - 1)
        try:
            resp = requests.get(url, params=params, timeout=timeout)
        except (requests.Timeout, requests.ConnectionError):
            if attempt == attempts:
                raise
            time.sleep(wait)
            continue
        if resp.status_code in RETRY_STATUS and attempt < attempts:
            time.sleep(wait)
            continue
        resp.raise_for_status()
        return resp
    raise RuntimeError(f"Échec après {attempts} tentatives : {url}")


def write_atomic(df: pd.DataFrame, path: Path) -> None:
    """Écrit dans un fichier temporaire puis renomme : jamais de fichier à moitié écrit."""
    tmp = path.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)
