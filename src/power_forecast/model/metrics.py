"""Métriques d'erreur et découpages (cadrage, section 6)."""

from __future__ import annotations

import numpy as np
import pandas as pd

DAY_TYPES = ["ouvre", "week-end", "ferie", "pont"]


def mape(y_true, y_pred) -> float:
    """Erreur absolue moyenne en pourcentage du réel (la consommation n'est jamais nulle)."""
    y_true, y_pred = np.asarray(y_true, float), np.asarray(y_pred, float)
    return float(np.mean(np.abs(y_pred - y_true) / np.abs(y_true)) * 100)


def mae(y_true, y_pred) -> float:
    """Erreur absolue moyenne, en MW."""
    y_true, y_pred = np.asarray(y_true, float), np.asarray(y_pred, float)
    return float(np.mean(np.abs(y_pred - y_true)))


def day_type(df: pd.DataFrame) -> pd.Series:
    """Type du jour de la cible. Un férié tombé un week-end compte comme férié."""
    labels = np.select(
        [
            df["is_holiday"].astype(bool),
            df["is_bridge"].astype(bool),
            df["is_weekend"].astype(bool),
        ],
        ["ferie", "pont", "week-end"],
        default="ouvre",
    )
    return pd.Series(labels, index=df.index, name="day_type")


def scores(df: pd.DataFrame, pred: str, target: str, by: str | None = None) -> pd.DataFrame:
    """MAPE (%), MAE (MW) et nombre d'heures, au global ou par groupe."""

    def one(g: pd.DataFrame) -> pd.Series:
        return pd.Series(
            {"mape": mape(g[target], g[pred]), "mae": mae(g[target], g[pred]), "n": len(g)}
        )

    if by is None:
        return one(df).to_frame("global").T
    return df.groupby(by, sort=True)[[target, pred]].apply(one)
