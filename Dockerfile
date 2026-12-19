# Image Airflow du projet : Airflow 3.4.1 + le package power_forecast + dbt + LightGBM.
# Construite par `make airflow-up` (docker compose up --build).
FROM apache/airflow:3.4.1-python3.12

ARG AIRFLOW_VERSION=3.4.1
ARG PYTHON_VERSION=3.12

# dbt dans son propre environnement Python (D12) : ses dépendances ne se mélangent pas à
# celles d'Airflow, et ses versions restent exactement celles de requirements.txt.
USER root
# libgomp1 : OpenMP, dont LightGBM a besoin sous Linux (absent de l'image Airflow).
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/requirements.txt
RUN python -m venv /opt/dbt-venv \
    && grep '^dbt-' /tmp/requirements.txt | xargs /opt/dbt-venv/bin/pip install --no-cache-dir \
    && mkdir -p /opt/project \
    && chown airflow:root /opt/project
USER airflow

# Le package, en mode éditable : le dossier ./src monté par docker-compose remplace celui
# copié ici, donc modifier le code ne demande pas de reconstruire l'image.
# Les versions des bibliothèques communes (SQLAlchemy, pandas...) sont celles validées
# par Airflow (fichier de contraintes officiel), pas celles de requirements.txt (D12).
# LightGBM, pour le DAG de prévision : sa version vient de requirements.txt, la même qu'à
# l'entraînement. MLflow n'est pas installé : le DAG lit un modèle exporté (D24).
COPY --chown=airflow:root pyproject.toml /opt/project/
COPY --chown=airflow:root src/ /opt/project/src/
RUN pip install --no-cache-dir "apache-airflow==${AIRFLOW_VERSION}" -e /opt/project \
    "$(grep '^lightgbm==' /tmp/requirements.txt)" \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-${PYTHON_VERSION}.txt"
