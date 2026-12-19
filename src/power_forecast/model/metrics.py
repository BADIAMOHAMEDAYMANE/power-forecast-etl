"""Métriques d'erreur et découpages (cadrage, section 6)."""

from __future__ import annotations

import numpy as np
import pandas as pd

DAY_TYPES = ["ouvre", "week-end", "ferie", "pont"]
WEEKDAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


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


def months_won(df: pd.DataFrame, pred: str, other: str, target: str) -> tuple[int, int]:
    """Nombre de mois où `pred` a une MAPE plus basse que `other`, et nombre de mois."""
    ours = scores(df, pred, target, by="month")["mape"]
    theirs = scores(df, other, target, by="month")["mape"]
    return int((ours < theirs).sum()), len(ours)


def daily_errors(
    df: pd.DataFrame,
    target: str,
    preds: dict[str, str],
    extra: dict[str, str] | None = None,
) -> pd.DataFrame:
    """Erreurs jour par jour, pour chercher les pires jours (cadrage, section 6).

    Un jour = les 24 heures UTC d'une même prévision (`target_date`). `preds` associe un nom
    de modèle à sa colonne de prévision : MAE journalière de chacun, et biais moyen
    (prévu − réel, en MW) du premier. `extra` : colonnes moyennées sur le jour, par exemple
    la température. `df` doit avoir la colonne `day_type`.
    """
    days = df["target_date"]
    columns = {f"mae_{name}": (df[col] - df[target]).abs() for name, col in preds.items()}
    columns["biais_mw"] = df[next(iter(preds.values()))] - df[target]
    columns.update({name: df[col] for name, col in (extra or {}).items()})
    daily = pd.DataFrame(columns).groupby(days).mean()
    daily.insert(0, "jour", [WEEKDAYS[d.day_of_week] for d in daily.index])
    # la journée UTC chevauche deux jours locaux : on garde le type le plus fréquent
    daily.insert(1, "type", df["day_type"].groupby(days).agg(lambda s: s.mode().iat[0]))
    return daily
