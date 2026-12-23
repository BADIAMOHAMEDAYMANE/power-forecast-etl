"""DAG de prévision : chaque jour à 12:00 UTC (J), les 24 heures UTC de J+1 (D16, D23).

    extract_realtime ─────────┐
                              ├──> transform_load ──> dbt_features ──> predict
    extract_weather_forecast ─┘

- extract_realtime : instantané temps réel de midi. Échoue tant que la consommation de
  J 10:00 UTC n'est pas publiée ; Airflow réessaie toutes les 10 minutes.
- extract_weather_forecast : prévision GFS d'aujourd'hui et de demain (même modèle qu'à
  l'entraînement, D15).
- transform_load : silver, sur les 9 jours utiles aux variables, plus demain.
- dbt_features : ml_features et ce dont il dépend, avec leurs tests. Les variables sont
  calculées par le même SQL qu'à l'entraînement (D18).
- predict : modèle exporté de MLflow (models/champion, D24), puis ml.predictions.

Comme le DAG du matin, il n'appelle que des fonctions du package `power_forecast` (D8),
importées dans les tâches pour ne pas ralentir le dag-processor.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from airflow.sdk import dag, task

DBT_DIR = "/opt/project/dbt"
DBT_BIN = "/opt/dbt-venv/bin/dbt"  # environnement Python séparé d'Airflow (D12)


def _target_day(dag_run):
    """Le jour prévu : le lendemain du jour UTC de l'exécution (manuelle ou planifiée).

    Après un arrêt, Airflow peut relancer une vieille exécution malgré catchup=False. Si
    son jour est déjà passé, tout est sauté : rien à prévoir, et ce n'est pas une erreur.
    """
    from airflow.sdk.exceptions import AirflowSkipException

    from power_forecast.pipeline import is_past

    day = dag_run.run_after.date() + timedelta(days=1)
    if is_past(day):
        raise AirflowSkipException(f"Le {day:%d/%m/%Y} est déjà passé : rien à prévoir")
    return day


@dag(
    dag_id="power_forecast_predict",
    schedule="0 12 * * *",  # J 12:00 UTC : la consommation de J 10:00 est publiée vers 11:00
    start_date=datetime(2026, 12, 1, tzinfo=UTC),
    catchup=False,  # une prévision passée n'a plus de sens : on ne rattrape pas
    max_active_runs=1,
    # 6 essais espacés de 10 minutes : jusqu'à 13:00 UTC si RTE publie en retard.
    default_args={"retries": 6, "retry_delay": timedelta(minutes=10)},
    tags=["power-forecast"],
    doc_md=__doc__,
)
def power_forecast_predict():
    @task
    def extract_realtime(dag_run=None):
        from power_forecast import pipeline

        pipeline.extract_realtime_for_forecast(_target_day(dag_run))

    @task
    def extract_weather_forecast(dag_run=None):
        from power_forecast import pipeline

        pipeline.extract_weather(*pipeline.forecast_window(_target_day(dag_run)), "forecast")

    @task
    def transform_load(dag_run=None):
        from power_forecast import pipeline

        pipeline.transform_load(*pipeline.forecast_window(_target_day(dag_run)), "forecast")

    @task.bash(cwd=DBT_DIR)
    def dbt_features():
        return f"{DBT_BIN} build --select +ml_features --profiles-dir ."

    @task
    def predict(dag_run=None):
        from power_forecast.model import predict as model

        model.main(_target_day(dag_run))

    extracted = [extract_realtime(), extract_weather_forecast()]
    extracted >> transform_load() >> dbt_features() >> predict()


power_forecast_predict()
