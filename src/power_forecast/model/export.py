"""Export du modèle retenu : du registre MLflow vers models/champion/ (D24).

Le DAG de prévision tourne dans l'image Airflow, qui a LightGBM mais pas MLflow. Il lit
donc un fichier : le modèle au format texte de LightGBM (model.txt), et ses métadonnées
(meta.json : nom, version, run, variables attendues). Mettre un autre modèle en
production = déplacer l'alias « champion » dans MLflow, puis réexporter.

L'export copie aussi les résultats du test de ce modèle, tels qu'enregistrés lors de
l'évaluation unique (D21) : le tableau de bord les affiche sans jamais recalculer le
modèle sur le test (D25).

    python -m power_forecast.cli export-model      (ou make export-model)
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import mlflow
import mlflow.lightgbm
import pandas as pd
from mlflow import MlflowClient

from power_forecast.model.evaluate import ALIAS, REGISTERED_MODEL
from power_forecast.model.predict import MODEL_DIR, check_meta
from power_forecast.model.train import TRACKING_URI

# Artefacts du run d'évaluation copiés à côté du modèle, pour le tableau de bord.
TEST_ARTIFACTS = ["predictions_test.csv", "scores_par_nature.csv", "erreurs_par_jour.csv"]


def main(alias: str = ALIAS, model_dir: Path = MODEL_DIR) -> dict:
    mlflow.set_tracking_uri(TRACKING_URI)
    version = MlflowClient().get_model_version_by_alias(REGISTERED_MODEL, alias)
    booster = mlflow.lightgbm.load_model(f"models:/{REGISTERED_MODEL}@{alias}")
    meta = {
        "model_name": REGISTERED_MODEL,
        "version": version.version,
        "alias": alias,
        "run_id": version.run_id,
        "features": booster.feature_name(),
        "n_trees": booster.num_trees(),
        "exported_at": pd.Timestamp.now(tz="UTC").isoformat(timespec="seconds"),
    }
    check_meta(meta)  # le modèle attend-il bien les variables du code actuel ?

    # Écriture dans un dossier voisin, puis remplacement : jamais de modèle à moitié écrit.
    tmp = model_dir.with_name(f"{model_dir.name}.tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    booster.save_model(str(tmp / "model.txt"))
    for name in TEST_ARTIFACTS:
        mlflow.artifacts.download_artifacts(
            run_id=version.run_id, artifact_path=name, dst_path=str(tmp)
        )
    meta["test_artifacts"] = TEST_ARTIFACTS
    (tmp / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), "utf-8")
    shutil.rmtree(model_dir, ignore_errors=True)
    tmp.rename(model_dir)

    size_mb = (model_dir / "model.txt").stat().st_size / 1e6
    where = model_dir.relative_to(model_dir.parents[1])
    print(
        f"Exporté : {REGISTERED_MODEL} v{meta['version']} (alias « {alias} »), "
        f"{meta['n_trees']} arbres, {size_mb:.0f} Mo -> {where}/"
    )
    return meta
