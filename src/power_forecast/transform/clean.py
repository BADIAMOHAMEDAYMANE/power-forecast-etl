"""Nettoyage de la consommation : changement d'heure, priorité des sources, pas horaire, trous.

La température nationale pondérée est calculée en SQL dans dbt (semaine 2).

Ces fonctions sont spécifiées par tests/test_transform.py : implémente-les jusqu'à ce que
`make test` passe au vert. Elles sont pures (pas de réseau, pas de base) : faciles à tester.

Conventions du projet :
- tout est en UTC dans le code et la base ; l'heure de Paris ne sert qu'à l'affichage ;
- la consommation est une PUISSANCE en MW : passer au pas horaire = MOYENNE, pas somme.
"""

from __future__ import annotations

import pandas as pd

PARIS = "Europe/Paris"
NATURE_PRIORITY = {
    "Données définitives": 3,
    "Données consolidées": 2,
    "Données temps réel": 1,
}


def drop_dst_phantoms(df: pd.DataFrame) -> pd.DataFrame:
    """Supprime les lignes dont l'étiquette locale (date, heure) n'existe pas.

    Constaté dans les données (docs/sources.md) : le jour du passage à l'heure d'été,
    éCO2mix contient des lignes étiquetées 02:00 à 02:45, une heure qui n'existe pas à Paris.
    Leur `date_heure` (UTC) tombe sur celui des vraies lignes 03:00 à 03:45 : doublons.

    Règle : garder une ligne seulement si `date_heure` converti en heure de Paris donne
    exactement `date` + " " + `heure`.

    Entrée : colonnes `date` ('AAAA-MM-JJ'), `heure` ('HH:MM'), `date_heure` (UTC, tz-aware).
    Sortie : mêmes colonnes, lignes fantômes retirées.
    """
    local = df["date_heure"].dt.tz_convert(PARIS).dt.strftime("%Y-%m-%d %H:%M")
    label = df["date"] + " " + df["heure"]
    return df[local == label]


def merge_by_priority(df: pd.DataFrame) -> pd.DataFrame:
    """Garde une seule ligne par `date_heure` : celle de la nature la plus fiable.

    Les jeux définitif et temps réel peuvent se recouvrir : définitive > consolidée > temps réel
    (voir NATURE_PRIORITY). Ajoute une colonne `priority` (int).
    Lève ValueError si une nature est inconnue : mieux vaut planter que mal classer.
    """
    unknown = set(df["nature"]) - set(NATURE_PRIORITY)
    if unknown:
        raise ValueError(f"Nature(s) inconnue(s) dans éCO2mix : {unknown}")
    out = df.assign(priority=df["nature"].map(NATURE_PRIORITY))
    out = out.sort_values("priority", ascending=False)
    return out.drop_duplicates(subset="date_heure", keep="first")


def to_hourly(df: pd.DataFrame, value_cols: list[str], ts_col: str = "date_heure") -> pd.DataFrame:
    """Passe au pas horaire UTC.

    - chaque colonne de `value_cols` = moyenne des valeurs NON nulles de l'heure ;
    - `n_points` = nombre de valeurs non nulles de `value_cols[0]` dans l'heure ;
    - la grille horaire est COMPLÈTE entre la première et la dernière heure : une heure sans
      aucune mesure apparaît quand même, avec des NaN et n_points = 0 ;
    - colonne de temps en sortie : `ts_utc`.
    """
    hourly = df.set_index(ts_col)[value_cols].resample("h")
    out = hourly.mean()
    out["n_points"] = hourly[value_cols[0]].count()
    return out.rename_axis("ts_utc").reset_index()


def fill_short_gaps(
    df: pd.DataFrame, col: str, max_gap: int, ts_col: str = "ts_utc"
) -> pd.DataFrame:
    """Interpole linéairement les trous de `col` d'au plus `max_gap` heures consécutives.

    - ajoute `is_imputed` (bool) : True seulement pour les valeurs inventées par interpolation ;
    - un trou PLUS LONG que `max_gap` reste entièrement NaN. Attention : `interpolate(limit=n)`
      de pandas remplit les n premières valeurs d'un long trou ; ce n'est pas ce qu'on veut ;
    - les NaN en début ou en fin de série ne sont jamais remplis (pas d'extrapolation).
    """
    s = df[col]
    is_na = s.isna()
    run_id = (~is_na).cumsum()
    run_len = is_na.groupby(run_id).transform("sum")
    interpolated = s.interpolate(limit_area="inside")
    fillable = is_na & (run_len <= max_gap) & interpolated.notna()
    out = df.copy()
    out[col] = s.where(~fillable, interpolated)
    out["is_imputed"] = fillable
    return out


def clean_consumption(raw: pd.DataFrame, max_gap_hours: int = 3) -> pd.DataFrame:
    """Enchaîne le nettoyage de la consommation, du brut éCO2mix au format silver.

    Étapes : drop_dst_phantoms -> merge_by_priority -> to_hourly(consommation, prevision_j1)
    -> fill_short_gaps(consommation) -> renommage.

    Sortie, une ligne par heure UTC (colonnes de silver.consumption_hourly) :
    ts_utc, consumption_mw, rte_forecast_d1_mw, n_points, nature_priority (la plus FAIBLE
    priorité parmi les mesures de l'heure, par prudence), is_imputed.
    """
    df = drop_dst_phantoms(raw)
    df = merge_by_priority(df)
    hourly = to_hourly(df, ["consommation", "prevision_j1"])
    hourly = fill_short_gaps(hourly, "consommation", max_gap=max_gap_hours)

    prio = df.set_index("date_heure")["priority"].resample("h").min()
    hourly["nature_priority"] = hourly["ts_utc"].map(prio).astype("Int16")

    out = hourly.rename(
        columns={"consommation": "consumption_mw", "prevision_j1": "rte_forecast_d1_mw"}
    )
    return out[
        [
            "ts_utc",
            "consumption_mw",
            "rte_forecast_d1_mw",
            "n_points",
            "nature_priority",
            "is_imputed",
        ]
    ]
