# Prévoir la consommation électrique française du lendemain

[![CI](https://github.com/BADIAMOHAMEDAYMANE/power-forecast-etl/actions/workflows/ci.yml/badge.svg)](https://github.com/BADIAMOHAMEDAYMANE/power-forecast-etl/actions/workflows/ci.yml)
[![Licence MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

🇫🇷 Français · [🇬🇧 English](README.en.md)

> Une chaîne de données complète, de l'API au tableau de bord : collecte quotidienne (consommation RTE, météo de 8 villes), entrepôt PostgreSQL modélisé avec dbt, orchestration Airflow, et un modèle LightGBM qui prévoit les 24 heures du lendemain.

![Tableau de bord : prévisions, résultats du modèle et qualité des données](docs/img/tableau_de_bord.gif)

## En bref

- **1,95 % d'erreur** (MAPE) sur 2026, une période jamais vue par le modèle et évaluée une seule fois. La méthode naïve (même heure, une semaine avant) fait 6,41 %.
- **Le modèle semble battre RTE, mais ne le bat pas.** Mon résultat était trop beau : j'ai cherché pourquoi, et trouvé que la comparaison n'était pas équitable ([voir plus bas](#pourquoi-je-nannonce-pas-avoir-battu-rte)).
- **Règle anti-fuite testée** : les variables sont calculées par le même SQL à l'entraînement et en production, et des tests vérifient que rien ne dépasse ce qui est connu à l'heure de la prévision.
- **56 tests unitaires, 4 tests d'intégration, 47 tests de données**, et une intégration continue.

## Le problème

Le gestionnaire du réseau doit équilibrer à chaque instant production et consommation. Prévoir la consommation du lendemain sert à planifier la production. Elle dépend surtout de la **température** (chauffage électrique), de l'**heure**, du **jour de la semaine** et des **jours fériés**.

Chaque jour J à 12:00 UTC, il faut donc prévoir les 24 heures UTC de J+1, avec uniquement ce qui est connu à ce moment-là. La tâche, la règle anti-fuite et le protocole d'évaluation ont été [écrits avant tout code de modélisation](docs/cadrage.md).

## Résultats

Le modèle a été choisi sur 2025, réentraîné sur 2022-2025, puis évalué **une seule fois** sur le test, du 01/01 au 17/12/2026. Le code refuse une seconde évaluation, sauf demande explicite.

| Test 2026 (8 423 heures) | MAPE | MAE (MW) |
|---|---|---|
| Naïf : même heure, J-7 | 6,41 % | 3 391 |
| Prévision J-1 publiée par RTE | 2,76 % | 1 388 |
| **LightGBM (ce projet)** | **1,95 %** | **1 020** |

Le critère fixé avant le test, battre la méthode naïve chaque mois, est tenu : 12 mois sur 12.

### Pourquoi je n'annonce pas avoir battu RTE

La prévision de RTE paraissait trop basse d'environ 1 GW, ce qui était suspect. RTE publie en fait **deux mesures** de la consommation : une en temps réel, puis une consolidée, des semaines plus tard, plus haute de 784 MW en moyenne. Sa prévision suit la première, et je la jugeais surtout sur la seconde. Sur les mêmes heures de septembre-octobre, la même prévision passe de 2,14 % à 1,45 % d'erreur selon la mesure choisie :

![Erreur moyenne de la même prévision RTE par heure, face à la mesure consolidée et face à la mesure temps réel](docs/img/rte_deux_mesures.png)

Sur la partie du test où la cible est la mesure temps réel (novembre-décembre), **RTE fait 1,44 % et mon modèle 2,47 %** : RTE reste meilleur.

### Où le modèle se trompe

Les causes probables des 10 pires jours de 2026 :

- **la météo prévue** (4 à 5 jours) : jusqu'à 2,8 °C trop douce les 7 et 8 décembre ;
- **les jours fériés** (2 jours) : le mercredi 11/11 est surestimé de 5,8 GW ; le dimanche 01/11 est sous-estimé, car le modèle cumule la baisse du dimanche et celle du férié ;
- **l'inertie** à la fin de la vague de froid de janvier (1 jour) ;
- **2 jours restent inexpliqués.**

Tableaux par mois, par heure et par type de jour, essais et vérifications : [docs/resultats.md](docs/resultats.md).

## Architecture

```mermaid
flowchart LR
    A[API éCO2mix<br/>RTE / ODRÉ] --> B
    M[API Open-Meteo<br/>8 villes] --> B
    B[(Bronze<br/>Parquet brut,<br/>jamais modifié)] --> C[Nettoyage Python<br/>heure d'été, trous,<br/>priorité des sources]
    C --> D[(Silver<br/>PostgreSQL)]
    D --> E[dbt<br/>schéma en étoile<br/>+ 47 tests]
    E --> F[(Gold<br/>faits, dimensions,<br/>variables du modèle)]
    F --> G[LightGBM + MLflow : suivi, registre]
    G -- modèle exporté --> P[(Prévisions de J+1<br/>ml.predictions)]
    F --> P
    P --> H[Tableau de bord<br/>Streamlit]
    F --> H
    O{{Airflow 3<br/>06:00 UTC : données<br/>12:00 UTC : prévision}} -.-> B & C & E & P
```

- **06:00 UTC, les données.** Le DAG recharge les 120 derniers jours, car RTE publie ses données consolidées avec jusqu'à 3 mois de retard. Si un test dbt échoue, l'exécution est rouge.
- **12:00 UTC, la prévision.** Le DAG attend que la consommation de 10:00 UTC soit publiée, recalcule les variables, puis prévoit. S'il manque une variable, il refuse de prévoir.
- **Airflow ne contient aucune logique métier** : chaque tâche appelle une fonction du package, testée sans Airflow.

Chaque choix technique est justifié dans le [journal des 26 décisions](docs/decisions.md).

## Qualité des données

L'exploration des données brutes a révélé deux anomalies, présentes chaque année au changement d'heure :

- **au printemps**, 4 lignes étiquetées 02:00-02:45, une heure qui n'existe pas à Paris → supprimées ;
- **à l'automne**, une heure entière manque → interpolée, marquée, et exclue de l'entraînement comme de l'évaluation.

| Ce qui est vérifié | Comment |
|---|---|
| Règles de nettoyage, réessais HTTP, métriques, contrôles avant de prévoir | 56 tests unitaires, sans réseau ni base |
| Chargement idempotent : une donnée moins fiable n'écrase jamais une plus fiable | 4 tests sur un vrai PostgreSQL |
| Aucune heure manquante, consommation plausible, moins de 0,1 % d'heures imputées | tests dbt, à chaque chargement |
| Règle anti-fuite : variables recalculées en masquant le futur, et réponses connues écrites à la main | 2 tests dbt, éprouvés avec 4 erreurs introduites exprès |
| Seules les variables autorisées entrent dans le modèle | le code refuse toute colonne non déclarée, dont la prévision RTE |

Volumes : plus de 43 000 heures depuis 2022, 174 000 lignes éCO2mix et 696 000 lignes météo lues. Les pièges de chaque source sont dans [docs/sources.md](docs/sources.md).

## Lancer le projet

Prérequis : Docker Desktop, conda (ou un autre environnement Python 3.12) et `make`. Sur macOS, LightGBM demande aussi `brew install libomp`.

```bash
conda create -n power python=3.12 -y && conda activate power
pip install -r requirements.txt && pip install -e .
cp .env.example .env        # puis remplacer les valeurs change_me_local_only

make db-up                  # PostgreSQL dans Docker
make db-migrate             # schéma et migrations
make backfill               # historique depuis 2022 (plusieurs minutes)
make dbt-build              # couche gold et ses tests
make train                  # entraîne sur 2022-2024, compare sur 2025
make evaluate               # évaluation finale sur 2026, une seule fois
make export-model           # met le modèle retenu en production
make airflow-up             # Airflow (localhost:8081) et tableau de bord (localhost:8501)
```

Les deux DAG sont en pause au premier démarrage : il faut les activer dans l'interface d'Airflow, avec le compte défini dans `.env`. Autres commandes utiles : `make test`, `make lint`, `make mlflow-ui` (suivi des essais), `make predict DAY=AAAA-MM-JJ`.

<details>
<summary>Organisation du dépôt</summary>

```
src/power_forecast/   package Python : extract/, transform/, load/, model/, dashboard/, pipeline.py, cli.py
dbt/                  modèles SQL (staging, marts, ml), seeds (villes, jours fériés), tests
dags/                 les deux DAG Airflow
dashboard/            tableau de bord Streamlit, en lecture seule
tests/                tests unitaires, et d'intégration (marqués « db »)
sql/                  schéma et migrations PostgreSQL
scripts/              génération des seeds et de la figure du README
config/cities.yaml    villes météo et leur poids
.github/workflows/    intégration continue
docs/                 cadrage, résultats, décisions, sources de données
```

</details>

<details>
<summary>Le DAG du matin dans Airflow</summary>

![Graphe du DAG dans Airflow](docs/img/airflow_graph.png)

</details>

## Limites et pistes

- **Les prévisions quotidiennes viennent de démarrer** (décembre 2026) : leur score en conditions réelles n'est pas encore mesuré. Une prévision calculée en retard est étiquetée comme telle.
- **Tout tourne sur mon ordinateur** : s'il est éteint à 12:00 UTC, il n'y a pas de prévision ce jour-là. L'étape suivante serait un petit serveur.
- **Jours fériés** : le modèle en a vu une quarantaine, et apprend mal que leur effet dépend du jour de la semaine.
- **Météo** : un seul modèle (GFS) et 8 villes. En combiner plusieurs pourrait réduire la première cause de grosses erreurs.
- **Heure de publication de RTE** : si RTE publie après 12:00 UTC, il dispose de plus d'information que nous. Le DAG l'enregistre désormais à chaque prévision.

Ces pistes devront être jugées sur 2027 : le test 2026 a servi une fois, il ne peut plus départager deux modèles.

## Stack

Python 3.12 · pandas · PostgreSQL 17 · dbt 1.12 · Apache Airflow 3.4 · LightGBM 4.7 · MLflow 3.18 · Streamlit 1.68 · Docker Compose · pytest · ruff · GitHub Actions

## Licences

Code sous [licence MIT](LICENSE). Données de consommation : RTE, [éCO2mix](https://odre.opendatasoft.com/explore/dataset/eco2mix-national-cons-def/), via ODRÉ, Licence Ouverte v2.0 (Etalab), données au 23/12/2026. Données météo : [Open-Meteo.com](https://open-meteo.com/), CC BY 4.0.
