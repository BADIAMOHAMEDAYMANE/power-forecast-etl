"""Variables du modèle : lecture de gold.ml_features et contrat des colonnes.

Le rôle de chaque colonne (feature, target, benchmark...) est déclaré une seule fois, dans
dbt/models/ml/_ml.yml (D18). Le code Python le relit pour refuser toute variable interdite,
par exemple la prévision de RTE ou la cible elle-même.

Ce module n'importe ni LightGBM ni MLflow : les tests unitaires s'en passent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pandas as pd
import yaml
from sqlalchemy import Engine, text

from power_forecast.config import ROOT

ML_SCHEMA_FILE = ROOT / "dbt" / "models" / "ml" / "_ml.yml"
TARGET = "target_mw"
BENCHMARK = "rte_forecast_mw"  # prévision J-1 de RTE : référence à battre, jamais une variable
ALLOWED_ROLES = {"feature", "check"}

# Le modèle de référence utilise toutes les colonnes `feature` de ml_features.
FEATURES = [
    # calendrier de la cible
    "hour_local",
    "day_of_week",
    "month",
    "day_of_year",
    "is_weekend",
    "is_holiday",
    "is_bridge",
    # température prévue la veille (D15)
    "temperature_c",
    "temperature_mean_24h_c",
    # consommation publiée à J 10:00 UTC (D16)
    "lag_48h_mw",
    "lag_168h_mw",
    "last_known_mw",
    "prev_day_mean_mw",
]


@dataclass(frozen=True)
class Variant:
    """Une version de LightGBM à comparer sur la validation."""

    name: str
    question: str
    features: list[str] = field(default_factory=lambda: list(FEATURES))
    train_from: date | None = None  # None : toute la période d'entraînement


def _without(features: list[str], removed: str) -> list[str]:
    return [f for f in features if f != removed]


_NO_MEAN = _without(FEATURES, "temperature_mean_24h_c")

# Les essais prévus par le cadrage, plus l'apport de la moyenne sur 24 h (D18).
VARIANTS = [
    Variant("lightgbm", "modèle de référence, toutes les variables"),
    Variant(
        "lightgbm_sans_moyenne_24h",
        "que rapporte l'inertie thermique (température moyenne sur 24 h) ?",
        _NO_MEAN,
    ),
    Variant(
        "lightgbm_j-2_sans_moyenne_24h",
        "effet de l'échéance météo : à comparer à lightgbm_sans_moyenne_24h (cadrage, section 3)",
        ["temperature_d2_c" if f == "temperature_c" else f for f in _NO_MEAN],
    ),
    Variant(
        "lightgbm_sans_2022",
        "2022 est d'avant la sobriété : l'enlever aide-t-il ? (cadrage, section 4)",
        train_from=date(2023, 1, 1),
    ),
]


def column_roles(path: Path = ML_SCHEMA_FILE) -> dict[str, str]:
    """Rôle de chaque colonne de ml_features, tel que déclaré dans le YAML de dbt."""
    with open(path, encoding="utf-8") as f:
        schema = yaml.safe_load(f)
    model = next(m for m in schema["models"] if m["name"] == "ml_features")
    return {c["name"]: c["config"]["meta"]["role"] for c in model["columns"]}


def check_features(features: list[str], roles: dict[str, str] | None = None) -> None:
    """Refuse toute colonne qui n'est pas une variable autorisée (règle anti-fuite)."""
    roles = column_roles() if roles is None else roles
    refused = {f: roles.get(f, "inconnue") for f in features if roles.get(f) not in ALLOWED_ROLES}
    if refused:
        raise ValueError(f"Colonnes refusées comme variables (rôle dans _ml.yml) : {refused}")


def load_ml_features(engine: Engine, splits: tuple[str, ...]) -> pd.DataFrame:
    """Lit gold.ml_features pour les périodes demandées seulement, triées par heure."""
    query = text("select * from gold.ml_features where split = any(:splits) order by ts_utc")
    with engine.connect() as conn:
        df = pd.read_sql(query, conn, params={"splits": list(splits)})
    df["target_date"] = pd.to_datetime(df["target_date"])
    return df


def trainable(df: pd.DataFrame) -> pd.Series:
    """Heures utilisables pour apprendre : consommation connue et non interpolée (D4)."""
    return df[TARGET].notna() & ~df["target_is_imputed"].astype(bool)


def evaluable(df: pd.DataFrame) -> pd.Series:
    """Heures d'évaluation, les mêmes pour tous les modèles : il faut aussi la prévision RTE."""
    return trainable(df) & df[BENCHMARK].notna()
