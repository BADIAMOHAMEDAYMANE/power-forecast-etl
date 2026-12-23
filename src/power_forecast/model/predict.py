"""Prévision quotidienne : à J 12:00 UTC, les 24 heures UTC de J+1 (D16, D23).

Les variables sont celles de l'entraînement, lues dans gold.ml_features : une seule
définition, en SQL (D18). Le modèle vient d'un fichier exporté du registre MLflow
(`make export-model`, D24) : l'image Airflow a LightGBM, pas MLflow.

    python -m power_forecast.cli predict [--day AAAA-MM-JJ]     (défaut : demain, en UTC)

LightGBM n'est importé que dans `main` : les tests unitaires s'en passent.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import Engine, text

from power_forecast.config import ROOT
from power_forecast.load.postgres import get_engine, upsert
from power_forecast.model.features import BENCHMARK, FEATURES
from power_forecast.model.metrics import WEEKDAYS

MODEL_DIR = ROOT / "models" / "champion"
TABLE = "ml.predictions"
KEY = ["ts_utc", "model_name", "model_version"]
PLAUSIBLE_MW = (25_000, 100_000)  # mêmes bornes que le test dbt assert_consumption_plausible


def read_meta(model_dir: Path = MODEL_DIR) -> dict:
    """Métadonnées du modèle exporté : nom, version, variables attendues."""
    path = model_dir / "meta.json"
    if not path.exists():
        raise FileNotFoundError(f"Aucun modèle dans {model_dir} : lance d'abord make export-model")
    return json.loads(path.read_text(encoding="utf-8"))


def check_meta(meta: dict, features: list[str] = FEATURES) -> None:
    """Le modèle doit attendre exactement les variables du code, dans le même ordre.

    Sinon, le code a changé depuis l'entraînement : prévoir donnerait un résultat faux
    sans aucune erreur visible.
    """
    if meta["features"] != features:
        raise ValueError(
            f"Le modèle {meta['model_name']} v{meta['version']} attend {meta['features']}, "
            f"le code fournit {features}. Réentraîner, ou réexporter le bon modèle."
        )


def load_rows(engine: Engine, target_day: date) -> pd.DataFrame:
    """Les lignes de ml_features du jour à prévoir, triées par heure."""
    query = text("select * from gold.ml_features where target_date = :day order by ts_utc")
    with engine.connect() as conn:
        return pd.read_sql(query, conn, params={"day": target_day})


def check_ready(rows: pd.DataFrame, target_day: date, features: list[str] = FEATURES) -> None:
    """Refuse de prévoir avec des données incomplètes : mieux vaut rien qu'une fausse prévision."""
    problems = []
    if len(rows) != 24:
        problems.append(f"{len(rows)} heure(s) au lieu de 24 : prévision météo chargée ?")
    empty = {f: int(n) for f, n in rows[features].isna().sum().items() if n} if len(rows) else {}
    if empty:
        problems.append(f"variables vides (nombre d'heures) : {empty}")
    if problems:
        raise ValueError(
            f"Prévision du {target_day:%d/%m/%Y} impossible : {' ; '.join(problems)}. "
            "Après un arrêt de plusieurs jours, recharger d'abord les données : DAG "
            "power_forecast_daily (make dag-trigger), puis relancer la prévision."
        )


def predict_values(booster, rows: pd.DataFrame, features: list[str] = FEATURES) -> np.ndarray:
    """Prévisions en MW ; échoue si une valeur sort des bornes plausibles."""
    pred = np.asarray(booster.predict(rows[features].astype("float64")), dtype=float)
    lo, hi = PLAUSIBLE_MW
    if not ((pred >= lo) & (pred <= hi)).all():
        raise ValueError(f"Prévision hors de [{lo}, {hi}] MW : {pred.min():.0f} à {pred.max():.0f}")
    return pred


def build_output(
    rows: pd.DataFrame, pred: np.ndarray, meta: dict, predicted_at: pd.Timestamp
) -> pd.DataFrame:
    """Lignes de ml.predictions. La prévision RTE n'y est que si elle était déjà publiée."""
    return pd.DataFrame(
        {
            "ts_utc": rows["ts_utc"],
            "target_date": rows["target_date"],
            "issued_at_utc": rows["issued_at_utc"],
            "predicted_at": predicted_at,
            "model_name": meta["model_name"],
            "model_version": str(meta["version"]),
            "prediction_mw": pred,
            "rte_forecast_at_issue_mw": rows[BENCHMARK],
        }
    )


def _mw(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ")


def _print_summary(out: pd.DataFrame, rows: pd.DataFrame, target_day: date) -> None:
    first = out.iloc[0]
    day = pd.Timestamp(target_day)
    print(
        f"Prévision du {WEEKDAYS[day.day_of_week]} {day:%d/%m/%Y}, "
        f"modèle {first['model_name']} v{first['model_version']}, "
        f"calculée le {first['predicted_at']:%d/%m %H:%M} UTC"
    )
    print(f"\n{'heure UTC':<10}{'Paris':>7}{'prévision':>11}{'RTE':>9}")
    for o, hour_paris in zip(out.itertuples(index=False), rows["hour_local"], strict=True):
        rte = o.rte_forecast_at_issue_mw
        rte_txt = "—" if pd.isna(rte) else _mw(rte)
        print(f"{o.ts_utc:%H:%M}{hour_paris:>10} h{_mw(o.prediction_mw):>11}{rte_txt:>9}")
    peak = out.loc[out["prediction_mw"].idxmax()]
    print(
        f"\nMoyenne {_mw(out['prediction_mw'].mean())} MW ; "
        f"pointe {_mw(peak['prediction_mw'])} MW à {peak['ts_utc']:%H:%M} UTC."
    )
    # RTE prévoit par jour de Paris : l'heure 23:00 UTC appartient à son jour suivant.
    known = out["rte_forecast_at_issue_mw"].notna()
    if known.any():
        gap = (out["prediction_mw"] - out["rte_forecast_at_issue_mw"])[known].mean()
        sign = "+" if gap >= 0 else "−"
        print(
            f"Prévision RTE déjà publiée pour {known.sum()} h sur 24 : "
            f"nous − RTE = {sign}{_mw(abs(gap))} MW en moyenne."
        )
    else:
        print("Prévision RTE pas encore publiée au moment du calcul.")


def main(target_day: date | None = None, model_dir: Path = MODEL_DIR) -> pd.DataFrame:
    import lightgbm as lgb

    from power_forecast.pipeline import tomorrow_utc

    target_day = target_day or tomorrow_utc()
    meta = read_meta(model_dir)
    check_meta(meta)
    engine = get_engine()
    rows = load_rows(engine, target_day)
    check_ready(rows, target_day)
    booster = lgb.Booster(model_file=str(model_dir / "model.txt"))
    out = build_output(rows, predict_values(booster, rows), meta, pd.Timestamp.now(tz="UTC"))
    n = upsert(out, TABLE, KEY, engine)
    _print_summary(out, rows, target_day)
    print(f"{n} heures enregistrées dans {TABLE}.")
    return out
