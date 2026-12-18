"""DAG quotidien du projet : bronze -> silver -> gold.

    extract_eco2mix ──┐
                      ├──> transform_load ──> dbt_build
    extract_weather ──┘

Chaque tâche appelle une fonction de `power_forecast.pipeline` (D8) : toute la logique est
dans le package, testée sans Airflow. Le DAG ne décide que de l'ordre, des dates et des
réessais.

Les imports du projet sont faits DANS les tâches : le dag-processor relit ce fichier toutes
les 30 s, et importer pandas à chaque lecture le ralentirait pour rien.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from airflow.sdk import dag, task

WEATHER_SOURCE = "historical_forecast"  # prévisions archivées, jamais la météo observée (D6)
DBT_DIR = "/opt/project/dbt"
DBT_BIN = "/opt/dbt-venv/bin/dbt"  # environnement Python séparé d'Airflow (D12)


def _window(dag_run):
    """[start, end] traité par cette exécution : les 120 jours avant son jour UTC.

    `run_after` est toujours renseigné (exécution planifiée ou manuelle), et une
    exécution relancée plus tard garde le sien : relancer « hier » retraite la fenêtre
    d'hier.
    """
    from power_forecast.pipeline import daily_window

    return daily_window(dag_run.run_after.date())


@dag(
    dag_id="power_forecast_daily",
    schedule="0 6 * * *",  # 06:00 UTC : bien avant la prévision de J+1 faite à 12:00
    start_date=datetime(2026, 12, 1, tzinfo=UTC),
    catchup=False,  # pas de rattrapage : la fenêtre de 120 jours couvre déjà le passé récent
    max_active_runs=1,  # deux exécutions en même temps écriraient les mêmes fichiers bronze
    default_args={"retries": 3, "retry_delay": timedelta(minutes=10)},
    tags=["power-forecast"],
    doc_md=__doc__,
)
def power_forecast_daily():
    @task
    def extract_eco2mix(dag_run=None):
        from power_forecast import pipeline

        pipeline.extract_eco2mix(*_window(dag_run))

    @task
    def extract_weather(dag_run=None):
        from power_forecast import pipeline

        pipeline.extract_weather(*_window(dag_run), WEATHER_SOURCE)

    @task
    def transform_load(dag_run=None):
        from power_forecast import pipeline

        pipeline.transform_load(*_window(dag_run), WEATHER_SOURCE)

    @task.bash(cwd=DBT_DIR)
    def dbt_build():
        return f"{DBT_BIN} build --profiles-dir ."

    [extract_eco2mix(), extract_weather()] >> transform_load() >> dbt_build()


power_forecast_daily()
