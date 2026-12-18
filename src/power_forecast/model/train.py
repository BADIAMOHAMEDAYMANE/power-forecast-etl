"""Entraînement sur 2022-2024 et comparaison des modèles sur la VALIDATION (2025).

Le test (2026) n'est même pas lu ici : il sera évalué une seule fois, à la fin (D17).
Chaque modèle est un run MLflow : variables, réglages, scores au global, par heure, par
mois et par type de jour.

    python -m power_forecast.cli train      (ou make train)
    make mlflow-ui                          puis http://localhost:5001
"""

from __future__ import annotations

import os
import subprocess

import lightgbm as lgb
import mlflow
import pandas as pd

from power_forecast.config import ROOT
from power_forecast.load.postgres import get_engine
from power_forecast.model.features import (
    BENCHMARK,
    TARGET,
    VARIANTS,
    Variant,
    check_features,
    evaluable,
    load_ml_features,
    trainable,
)
from power_forecast.model.metrics import day_type, scores

EXPERIMENT = "prevision_j1"
TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", f"sqlite:///{ROOT / 'mlflow.db'}")

# Réglages fixés avant les essais, sans recherche : le nombre d'arbres est choisi par
# l'arrêt anticipé sur la validation (cadrage, section 4).
PARAMS = {
    "objective": "regression",
    "metric": ["mape", "l1"],  # la première sert à l'arrêt anticipé
    "learning_rate": 0.03,
    "num_leaves": 63,
    "min_data_in_leaf": 50,
    "feature_fraction": 0.9,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "lambda_l2": 1.0,
    "seed": 42,
    "deterministic": True,
    "force_col_wise": True,
    "verbosity": -1,
}
# Plafond assez haut pour ne jamais décider à la place de l'arrêt anticipé. Mesuré le
# 18/12/2026 : la MAPE de validation ne gagne plus que 0,03 point après 2 000 arbres.
MAX_ROUNDS = 10_000
EARLY_STOPPING_ROUNDS = 200


def _matrix(df: pd.DataFrame, features: list[str]) -> pd.DataFrame:
    return df[features].astype("float64")


def fit_lightgbm(train: pd.DataFrame, valid: pd.DataFrame, features: list[str]) -> lgb.Booster:
    """Un seul modèle pour les 24 heures ; s'arrête quand la MAPE de validation ne baisse plus."""
    check_features(features)
    dtrain = lgb.Dataset(_matrix(train, features), label=train[TARGET])
    dvalid = lgb.Dataset(_matrix(valid, features), label=valid[TARGET], reference=dtrain)
    return lgb.train(
        PARAMS,
        dtrain,
        num_boost_round=MAX_ROUNDS,
        valid_sets=[dvalid],
        valid_names=["validation"],
        callbacks=[
            lgb.early_stopping(EARLY_STOPPING_ROUNDS, first_metric_only=True, verbose=False)
        ],
    )


def _git_commit() -> str:
    """Commit du code entraîné ; « +modifs » si le dépôt diffère de ce commit.

    Sans ce suffixe, un run lancé avant le commit porterait le commit précédent,
    qui ne contient pas le code qui l'a produit.
    """

    def git(*args: str) -> str:
        out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
        return out.stdout.strip()

    try:
        head = git("rev-parse", "--short", "HEAD")
        dirty = git("status", "--porcelain")  # fichiers ignorés (mlflow.db, data/) exclus
    except OSError:
        return "inconnu"
    if not head:
        return "inconnu"
    return f"{head}+modifs" if dirty else head


def _use_experiment() -> None:
    mlflow.set_tracking_uri(TRACKING_URI)
    if mlflow.get_experiment_by_name(EXPERIMENT) is None:
        mlflow.create_experiment(EXPERIMENT, artifact_location=(ROOT / "mlruns").as_uri())
    mlflow.set_experiment(EXPERIMENT)


def _log_scores(valid: pd.DataFrame, pred: str) -> dict[str, float]:
    """Scores de validation dans le run MLflow actif ; renvoie les scores globaux."""
    overall = scores(valid, pred, TARGET).iloc[0]
    mlflow.log_metrics({"val_mape": overall["mape"], "val_mae_mw": overall["mae"]})
    for by, name in [("hour_local", "heure"), ("month", "mois")]:
        table = scores(valid, pred, TARGET, by=by)
        for key, row in table.iterrows():  # courbes dans l'interface : une valeur par étape
            mlflow.log_metric(f"val_mape_par_{name}", row["mape"], step=int(key))
        mlflow.log_text(table.to_csv(float_format="%.3f"), f"scores_par_{name}.csv")
    table = scores(valid, pred, TARGET, by="day_type")
    mlflow.log_metrics({f"val_mape_{key}": row["mape"] for key, row in table.iterrows()})
    mlflow.log_text(table.to_csv(float_format="%.3f"), "scores_par_type_de_jour.csv")
    return {"mape": overall["mape"], "mae": overall["mae"]}


def _run_variant(variant: Variant, train: pd.DataFrame, valid: pd.DataFrame) -> pd.Series:
    if variant.train_from is not None:
        train = train[train["target_date"] >= pd.Timestamp(variant.train_from)]
    booster = fit_lightgbm(train, valid, variant.features)
    pred = booster.predict(_matrix(valid, variant.features), num_iteration=booster.best_iteration)
    importance = pd.Series(
        booster.feature_importance("gain"), index=variant.features, name="gain"
    ).sort_values(ascending=False)
    mlflow.log_params(
        {
            "features": ",".join(variant.features),
            "train_from": str(train["target_date"].min().date()),
            "train_to": str(train["target_date"].max().date()),
            "n_train": len(train),
            "best_iteration": booster.best_iteration,
            **{f"lgbm_{k}": v for k, v in PARAMS.items()},
        }
    )
    mlflow.log_text((importance / importance.sum()).to_csv(float_format="%.4f"), "importance.csv")
    return pd.Series(pred, index=valid.index)


def main() -> None:
    _use_experiment()
    df = load_ml_features(get_engine(), splits=("train", "validation"))
    df["day_type"] = day_type(df)
    train = df[(df["split"] == "train") & trainable(df)]
    valid = df[(df["split"] == "validation") & evaluable(df)].copy()
    print(f"Entraînement : {len(train)} heures ; validation 2025 : {len(valid)} heures")

    baselines = [
        ("naif_j-7", "lag_168h_mw", "plancher : la même heure une semaine avant"),
        ("rte", BENCHMARK, "référence professionnelle : prévision J-1 publiée par RTE"),
    ]
    runs = []  # (nom, question posée, version de LightGBM ou None pour une référence)
    for name, column, question in baselines:
        valid[f"pred_{name}"] = valid[column]
        runs.append((name, question, None))
    for variant in VARIANTS:
        runs.append((variant.name, variant.question, variant))

    results = {}
    for name, question, variant in runs:
        tags = {"periode_evaluee": "validation 2025", "git_commit": _git_commit()}
        with mlflow.start_run(run_name=name, description=question, tags=tags):
            if variant is not None:
                valid[f"pred_{name}"] = _run_variant(variant, train, valid)
            results[name] = _log_scores(valid, f"pred_{name}")

    print(f"\n{'modèle':<32}{'MAPE':>8}{'MAE (MW)':>11}")
    for name, s in results.items():
        print(f"{name:<32}{s['mape']:>7.2f}%{s['mae']:>11,.0f}".replace(",", " "))

    monthly = {
        name: scores(valid, f"pred_{name}", TARGET, by="month")["mape"]
        for name in ("naif_j-7", "rte", "lightgbm")
    }
    beats_naive = int((monthly["lightgbm"] < monthly["naif_j-7"]).sum())
    beats_rte = int((monthly["lightgbm"] < monthly["rte"]).sum())
    print(f"\nLightGBM bat le naïf {beats_naive} mois sur 12, et RTE {beats_rte} mois sur 12.")
    print(f"Détails : make mlflow-ui, expérience « {EXPERIMENT} ».")
