# Prévision de la consommation électrique française : pipeline ETL et modèle J+1

> Un pipeline de données quotidien qui croise la consommation électrique nationale (RTE) et la météo de 8 grandes villes, nettoie les pièges du changement d'heure, alimente un entrepôt PostgreSQL modélisé avec dbt, puis prévoit la consommation heure par heure du lendemain.

🚧 **Projet en cours** : les sections marquées `<à mesurer>` seront remplies avec des résultats réels.

<!-- GIF du tableau de bord ici (semaine 3) -->

## Le problème

Le gestionnaire du réseau électrique doit équilibrer à chaque instant production et consommation. Prévoir la consommation du lendemain sert à planifier la production. Elle dépend surtout de la **température** (chauffage électrique), de l'**heure**, du **jour de la semaine** et des **jours fériés**.

Ce projet construit toute la chaîne : collecte automatique, nettoyage, entrepôt de données, modèle et tableau de bord. Il compare honnêtement le modèle à une méthode naïve et à la prévision officielle publiée par RTE.

## Architecture

```mermaid
flowchart LR
    A[API éCO2mix<br/>RTE / ODRÉ] --> B
    M[API Open-Meteo<br/>8 villes] --> B
    B[(Bronze<br/>Parquet brut)] --> C[Nettoyage Python<br/>heure d'été, trous,<br/>priorité des sources]
    C --> D[(Silver<br/>PostgreSQL)]
    D --> E[dbt<br/>schéma en étoile + tests]
    E --> F[(Gold<br/>faits, dimensions,<br/>features ML)]
    F --> G[LightGBM<br/>+ MLflow]
    F --> H[Tableau de bord<br/>Streamlit]
    G --> H
    O{{Airflow<br/>exécution quotidienne}} -.-> B & C & E
```

## Données

| Source | Contenu | Licence |
|---|---|---|
| [éCO2mix national](https://odre.opendatasoft.com/explore/dataset/eco2mix-national-cons-def/) (RTE via ODRÉ) | consommation nationale au quart d'heure depuis 2012, prévision J-1 de RTE | Licence Ouverte v2.0 (Etalab) |
| [Open-Meteo](https://open-meteo.com/) | température, rayonnement, vent, nébulosité, à l'heure | CC BY 4.0 |

Détails, volumes et accès : [docs/sources.md](docs/sources.md).

## Qualité des données : ce que le pipeline corrige

En explorant les données brutes, j'ai trouvé deux anomalies liées au changement d'heure, présentes chaque année :

- **Au printemps**, 4 lignes étiquetées 02:00-02:45, une heure qui n'existe pas à Paris. Elles créent des doublons d'horodatage UTC. → supprimées.
- **À l'automne**, il manque une heure entière, 00:00-00:45 UTC. → interpolée et marquée `is_imputed`, pour être exclue de l'évaluation.

Autres traitements :
- passage du pas de 15 ou 30 min au pas horaire, par moyenne (des MW, pas des MWh) ;
- fusion des données temps réel et définitives (la plus fiable gagne) ;
- chargement idempotent (relancer le pipeline ne crée aucun doublon).

Chaque règle est couverte par un test (`tests/`), et dbt vérifie la complétude et la plausibilité de l'entrepôt.

### En chiffres (backfill du 18/12/2026)

| | |
|---|---|
| Période couverte | 01/01/2022 → 18/12/2026 |
| Lignes brutes éCO2mix lues | 174 044 |
| Heures chargées (`silver.consumption_hourly`) | 43 511, **aucune heure manquante** (vérifié en SQL) |
| Heures imputées | 5 : une par passage à l'heure d'hiver, de 2022 à 2026 |
| Lignes météo (8 villes) | 348 096 |
| Durée d'un `transform-load` complet | environ 37 s |
| Relance du pipeline | idempotente : aucun doublon, aucun changement |

## Résultats

Période de test : `<à mesurer>` (jamais vue pendant l'entraînement ni le réglage).

| Modèle | MAPE | MAE (MW) |
|---|---|---|
| Naïf : même heure, J-7 | `<à mesurer>` | `<à mesurer>` |
| Prévision J-1 publiée par RTE | `<à mesurer>` | `<à mesurer>` |
| LightGBM (ce projet) | `<à mesurer>` | `<à mesurer>` |

## Analyse d'erreurs

`<à rédiger en semaine 3 : les pires jours et leurs causes>`

## Lancer le projet
```bash
conda create -n power python=3.12 -y && conda activate power
pip install -r requirements.txt
pip install -e .            # installe le package du projet
cp .env.example .env        # puis change le mot de passe
make db-up                  # PostgreSQL dans Docker, port 5433
make test                   # tests unitaires
make backfill               # historique depuis 2022 (premier lancement : plusieurs minutes)
make dbt-build              # couche gold (modèles + tests de qualité)
```

### Orchestration quotidienne (Airflow 3.4.1)
```bash
make airflow-up             # construit l'image et démarre Airflow (premier lancement : quelques minutes)
make dag-check              # le DAG est chargé, sans erreur d'import
make dag-trigger            # lance une exécution (à suivre dans l'interface)
```
Interface : http://localhost:8081, avec le compte `AIRFLOW_ADMIN_USER` / `AIRFLOW_ADMIN_PASSWORD` de `.env`.
Le DAG `power_forecast_daily` tourne chaque jour à 06:00 UTC : extraction éCO2mix et météo en
parallèle, chargement silver, puis `dbt build`. Chaque exécution retraite les 120 derniers jours,
pour récupérer les données consolidées que RTE publie avec retard.

## Limites et pistes

`<à rédiger : ce qui n'a pas marché, ce que le modèle ne sait pas faire, ce que j'améliorerais>`

## Stack

Python · pandas · PostgreSQL · dbt · Apache Airflow · LightGBM · MLflow · Streamlit · Docker Compose · pytest · GitHub Actions

## Mentions

Données de consommation : RTE, éCO2mix, via ODRÉ, Licence Ouverte v2.0 (Etalab), mise à jour du `<date>`.
Données météo : [Open-Meteo.com](https://open-meteo.com/), CC BY 4.0.
