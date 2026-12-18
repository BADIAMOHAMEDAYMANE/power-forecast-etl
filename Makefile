# Raccourcis. Les commandes Python supposent que ton environnement est activé.
.PHONY: db-up db-down db-shell test test-all lint backfill dbt-debug dbt-build

db-up:        ## Démarre PostgreSQL (Docker)
	docker compose up -d postgres

db-down:      ## Arrête PostgreSQL (les données restent dans le volume Docker)
	docker compose down

db-shell:     ## Ouvre psql dans le conteneur
	docker compose exec postgres sh -c 'psql -U $$POSTGRES_USER -d $$POSTGRES_DB'

test:         ## Tests unitaires (sans réseau ni base)
	pytest -m "not db"

test-all:     ## Tous les tests, y compris l'intégration PostgreSQL
	pytest

lint:
	ruff check src tests && ruff format --check src tests

backfill:     ## Charge l'historique depuis START (défaut 2022-01-01)
	python -m power_forecast.cli run --start $${START:-2022-01-01}

dbt-debug:    ## Vérifie que dbt se connecte à PostgreSQL
	cd dbt && dotenv -f ../.env run -- dbt debug

dbt-build:    ## Construit et teste la couche gold
	cd dbt && dotenv -f ../.env run -- dbt build
