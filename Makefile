# Raccourcis. Les commandes Python supposent que l'environnement du projet est activé.
.PHONY: db-up db-down db-shell db-migrate test test-all lint backfill dbt-debug dbt-build \
	airflow-up airflow-down dag-check dag-trigger train evaluate mlflow-ui export-model predict \
	dashboard

db-up:        ## Démarre PostgreSQL (Docker)
	docker compose up -d postgres

db-down:      ## Arrête tout : PostgreSQL et Airflow (les données restent dans le volume)
	docker compose down

db-shell:     ## Ouvre psql dans le conteneur
	docker compose exec postgres sh -c 'psql -U $$POSTGRES_USER -d $$POSTGRES_DB'

db-migrate:   ## Applique le schéma et les migrations sql/ à une base existante (idempotent)
	for f in sql/001_schema.sql sql/002_weather_sources.sql sql/003_predictions.sql; do \
		docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -q -U $$POSTGRES_USER -d $$POSTGRES_DB' < $$f || exit 1; \
	done

test:         ## Tests unitaires (sans réseau ni base)
	pytest -m "not db"

test-all:     ## Tous les tests, y compris l'intégration PostgreSQL
	pytest

lint:
	ruff check src tests scripts dags dashboard && ruff format --check src tests scripts dags dashboard

backfill:     ## Charge l'historique depuis START (défaut 2022-01-01)
	python -m power_forecast.cli run --start $${START:-2022-01-01}

dbt-debug:    ## Vérifie que dbt se connecte à PostgreSQL
	cd dbt && dotenv -f ../.env run -- dbt debug

dbt-build:    ## Construit et teste la couche gold
	cd dbt && dotenv -f ../.env run -- dbt build

airflow-up:   ## Construit les images, démarre Airflow (http://localhost:8081) et le tableau de bord (8501)
	docker compose up -d --build

airflow-down: ## Arrête Airflow (PostgreSQL continue de tourner)
	docker compose stop airflow-apiserver airflow-scheduler airflow-dag-processor

dag-check:    ## Liste les DAG chargés et les erreurs d'import
	docker compose exec airflow-scheduler airflow dags list
	docker compose exec airflow-scheduler airflow dags list-import-errors

dag-trigger:  ## Demande une exécution du DAG au scheduler (suivi dans l'interface)
	docker compose exec airflow-scheduler airflow dags trigger power_forecast_daily

train:        ## Entraîne sur 2022-2024 et compare les modèles sur la validation 2025
	python -m power_forecast.cli train

evaluate:     ## Évaluation finale sur le test 2026, une seule fois (refusée ensuite sans --force)
	python -m power_forecast.cli evaluate

export-model: ## Exporte le modèle « champion » du registre MLflow vers models/champion (D24)
	python -m power_forecast.cli export-model

predict:      ## Prévision de demain, après 11:30 UTC (ou DAY=AAAA-MM-JJ) : données, variables, prévision
	python -m power_forecast.cli prepare-forecast $(if $(DAY),--day $(DAY))
	cd dbt && dotenv -f ../.env run -- dbt build --select +ml_features
	python -m power_forecast.cli predict $(if $(DAY),--day $(DAY))

dashboard:    ## Tableau de bord en local : http://localhost:8501 (dans Docker : make airflow-up)
	streamlit run dashboard/app.py --server.port 8501

mlflow-ui:    ## Interface MLflow : http://localhost:5001 (le port 5000 est souvent pris sur macOS)
	mlflow ui --backend-store-uri sqlite:///mlflow.db --port 5001
