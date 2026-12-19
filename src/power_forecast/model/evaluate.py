"""Évaluation finale sur le TEST (01/01 → 17/12/2026), une seule fois (cadrage, section 6 ; D21).

Protocole fixé avant d'ouvrir le test :
1. le nombre d'arbres est celui que l'arrêt anticipé trouve sur la validation 2025,
   exactement comme dans `make train` ;
2. le modèle est réentraîné sur 2022-2025 (entraînement + validation) avec ce nombre d'arbres ;
3. naïf, RTE et LightGBM sont scorés sur les mêmes heures de 2026 ;
4. le modèle est enregistré dans le registre MLflow, avec l'alias « champion ».

Une deuxième évaluation est refusée sans --force : regarder le test, changer le modèle puis
recommencer reviendrait à choisir le modèle sur le test.

    python -m power_forecast.cli evaluate      (ou make evaluate)
"""

from __future__ import annotations

import mlflow
import mlflow.lightgbm
import pandas as pd
from mlflow import MlflowClient
from sqlalchemy import Engine, text

from power_forecast.load.postgres import get_engine
from power_forecast.model.features import (
    BENCHMARK,
    FEATURES,
    TARGET,
    evaluable,
    load_ml_features,
    trainable,
)
from power_forecast.model.metrics import daily_errors, day_type, mape, months_won
from power_forecast.model.train import (
    EXPERIMENT,
    fit_final,
    fit_lightgbm,
    git_commit,
    importance,
    log_scores,
    matrix,
    model_params,
    print_scores,
    use_experiment,
)
from power_forecast.transform.clean import NATURE_PRIORITY

PERIOD = "test 2026"
NATURES = {prio: label.removeprefix("Données ") for label, prio in NATURE_PRIORITY.items()}
REGISTERED_MODEL = "prevision_j1_lightgbm"
ALIAS = "champion"
MODELS = {  # nom : question posée (description du run MLflow)
    "naif_j-7": "plancher : la même heure une semaine avant",
    "rte": "référence professionnelle : prévision J-1 publiée par RTE",
    "lightgbm": "modèle final : réentraîné sur 2022-2025, nombre d'arbres choisi en validation",
}


def _previous_evaluations() -> list:
    """Évaluations finales déjà terminées dans MLflow."""
    experiment = mlflow.get_experiment_by_name(EXPERIMENT)
    return MlflowClient().search_runs(
        [experiment.experiment_id],
        filter_string=(
            f"tags.periode_evaluee = '{PERIOD}' and attributes.run_name = 'test_lightgbm' "
            "and attributes.status = 'FINISHED'"
        ),
    )


def _observed_temperature(engine: Engine, start: pd.Timestamp, end: pd.Timestamp) -> pd.Series:
    """Température proche de l'observé (historical_forecast), pour analyser les pires jours.

    Jamais une variable du modèle : elle n'est connue qu'après coup.
    """
    query = text(
        "select ts_utc, temperature_hf_c from gold.fct_consumption_hourly "
        "where ts_utc between :start and :end"
    )
    with engine.connect() as conn:
        df = pd.read_sql(query, conn, params={"start": start, "end": end})
    return df.set_index("ts_utc")["temperature_hf_c"]


def _by_nature(test: pd.DataFrame) -> pd.DataFrame:
    """Scores selon la mesure de la cible : consolidée, puis temps réel en fin d'année (D22).

    RTE prévoit la mesure temps réel ; la consolidée, publiée plus tard, est plus haute.
    """

    def one(g: pd.DataFrame) -> pd.Series:
        row = {"du": g["target_date"].min(), "au": g["target_date"].max(), "heures": len(g)}
        for name in ("lightgbm", "rte"):
            row[f"mape_{name}"] = mape(g[TARGET], g[f"pred_{name}"])
            row[f"biais_{name}_mw"] = (g[f"pred_{name}"] - g[TARGET]).mean()
        return pd.Series(row)

    table = test.groupby("target_nature_priority").apply(one)
    return table.rename(index=NATURES).sort_values("du")


def _print_by_nature(table: pd.DataFrame) -> None:
    print("\nSelon la mesure de la cible (RTE prévoit la mesure temps réel, D22) :")
    for nature, r in table.iterrows():
        print(
            f"  {nature:<12} du {r['du']:%d/%m} au {r['au']:%d/%m}, {r['heures']:>5} h : "
            f"LightGBM {r['mape_lightgbm']:.2f} % (biais {r['biais_lightgbm_mw']:+5.0f} MW), "
            f"RTE {r['mape_rte']:.2f} % (biais {r['biais_rte_mw']:+5.0f} MW)"
        )


def _print_worst(worst: pd.DataFrame) -> None:
    table = pd.DataFrame(
        {
            "jour": worst["jour"],
            "type": worst["type"],
            "LightGBM": worst["mae_lightgbm"].round().astype(int),
            "RTE": worst["mae_rte"].round().astype(int),
            "naïf": worst["mae_naif_j-7"].round().astype(int),
            "biais": worst["biais_mw"].round().astype(int),
            "t. prévue": worst["temp_prevue_c"].map("{:.1f}".format),
            "err. météo": worst["erreur_meteo_c"].map("{:+.1f}".format),
        }
    )
    table.index = table.index.strftime("%d/%m/%Y")
    print("\nLes 10 pires jours de LightGBM (MAE journalière en MW ; biais = prévu − réel ;")
    print("err. météo = température prévue la veille − proche de l'observé, en °C) :")
    print(table.to_string())


def main(force: bool = False) -> None:
    use_experiment()
    previous = _previous_evaluations()
    if previous and not force:
        when = pd.Timestamp(min(r.info.start_time for r in previous), unit="ms", tz="UTC")
        raise SystemExit(
            f"Le {PERIOD} a déjà été évalué (run test_lightgbm du {when:%d/%m/%Y %H:%M} UTC).\n"
            "Le rouvrir pour changer le modèle reviendrait à le choisir sur le test.\n"
            "Pour relancer quand même (après une correction de données, par exemple) :\n"
            "    python -m power_forecast.cli evaluate --force"
        )

    engine = get_engine()
    df = load_ml_features(engine, splits=("train", "validation", "test"))
    df["day_type"] = day_type(df)
    train = df[(df["split"] == "train") & trainable(df)]
    valid = df[(df["split"] == "validation") & evaluable(df)]
    full = df[df["split"].isin(["train", "validation"]) & trainable(df)]
    test = df[(df["split"] == "test") & evaluable(df)].copy()

    print("1/3 Nombre d'arbres : arrêt anticipé sur la validation 2025...", flush=True)
    n_trees = fit_lightgbm(train, valid, FEATURES).best_iteration
    print(f"2/3 Réentraînement sur {len(full)} heures (2022-2025), {n_trees} arbres...", flush=True)
    final = fit_final(full, FEATURES, n_trees)
    print(
        f"3/3 Test : {len(test)} heures, du {test['target_date'].min():%d/%m/%Y} "
        f"au {test['target_date'].max():%d/%m/%Y}",
        flush=True,
    )

    test["pred_naif_j-7"] = test["lag_168h_mw"]
    test["pred_rte"] = test[BENCHMARK]
    test["pred_lightgbm"] = final.predict(matrix(test, FEATURES))
    observed = _observed_temperature(engine, test["ts_utc"].min(), test["ts_utc"].max())
    test["erreur_meteo_c"] = test["temperature_c"] - test["ts_utc"].map(observed)
    daily = daily_errors(
        test,
        TARGET,
        {name: f"pred_{name}" for name in ("lightgbm", "rte", "naif_j-7")},
        extra={"temp_prevue_c": "temperature_c", "erreur_meteo_c": "erreur_meteo_c"},
    )
    worst = daily.nlargest(10, "mae_lightgbm")
    by_nature = _by_nature(test)

    tags = {
        "periode_evaluee": PERIOD,
        "git_commit": git_commit(),
        "evaluation_n": str(len(previous) + 1),  # 1 tant que le test n'a été ouvert qu'une fois
    }
    results, version = {}, None
    for name, question in MODELS.items():
        with mlflow.start_run(run_name=f"test_{name}", description=question, tags=tags):
            results[name] = log_scores(test, f"pred_{name}", prefix="test")
            if name != "lightgbm":
                continue
            mlflow.log_params(model_params(full, FEATURES, n_trees))
            mlflow.log_text(
                importance(final, FEATURES).to_csv(float_format="%.4f"), "importance.csv"
            )
            mlflow.log_text(daily.to_csv(float_format="%.2f"), "erreurs_par_jour.csv")
            mlflow.log_text(by_nature.to_csv(float_format="%.3f"), "scores_par_nature.csv")
            columns = ["ts_utc", TARGET, *(f"pred_{n}" for n in MODELS)]
            mlflow.log_text(
                test[columns].to_csv(index=False, float_format="%.1f"), "predictions_test.csv"
            )
            info = mlflow.lightgbm.log_model(
                final,
                name="model",
                input_example=matrix(full, FEATURES).head(5),
                registered_model_name=REGISTERED_MODEL,
            )
            version = info.registered_model_version
            MlflowClient().set_registered_model_alias(REGISTERED_MODEL, ALIAS, version)

    print_scores(results)
    naive, n = months_won(test, "pred_lightgbm", "pred_naif_j-7", TARGET)
    rte, _ = months_won(test, "pred_lightgbm", "pred_rte", TARGET)
    verdict = "TENU" if naive == n else "NON TENU"
    print(f"\nCritère fixé avant le test, battre le naïf chaque mois : {verdict} ({naive}/{n}).")
    print(f"LightGBM bat RTE {rte} mois sur {n} (pas d'objectif : écart mesuré et expliqué).")
    _print_by_nature(by_nature)
    _print_worst(worst)
    print(
        f"\nModèle enregistré : {REGISTERED_MODEL}, version {version}, "
        f"alias « {ALIAS} ». Détails : make mlflow-ui."
    )
