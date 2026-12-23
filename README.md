# Prévision de la consommation électrique française : pipeline ETL et modèle J+1

[![CI](https://github.com/BADIAMOHAMEDAYMANE/power-forecast-etl/actions/workflows/ci.yml/badge.svg)](https://github.com/BADIAMOHAMEDAYMANE/power-forecast-etl/actions/workflows/ci.yml)

> Un pipeline de données quotidien qui croise la consommation électrique nationale (RTE) et la météo de 8 grandes villes, nettoie les pièges du changement d'heure, alimente un entrepôt PostgreSQL modélisé avec dbt, puis prévoit la consommation heure par heure du lendemain.

🚧 **Projet en cours.** Le pipeline, l'entrepôt de données, l'orchestration quotidienne et la table des variables du modèle (testée contre les fuites) sont terminés et tournent. Le modèle est entraîné, validé sur 2025, évalué une seule fois sur 2026, et prévoit chaque jour le lendemain ; un tableau de bord montre le tout. Reste la mise en forme finale.

<!-- GIF du tableau de bord ici (à enregistrer) -->

## Le problème

Le gestionnaire du réseau électrique doit équilibrer à chaque instant production et consommation. Prévoir la consommation du lendemain sert à planifier la production. Elle dépend surtout de la **température** (chauffage électrique), de l'**heure**, du **jour de la semaine** et des **jours fériés**.

Ce projet construit toute la chaîne : collecte automatique, nettoyage, entrepôt de données, modèle et tableau de bord. Il compare honnêtement le modèle à une méthode naïve et à la prévision officielle publiée par RTE.

## Architecture

```mermaid
flowchart LR
    A[API éCO2mix<br/>RTE / ODRÉ] --> B
    M[API Open-Meteo<br/>8 villes] --> B
    B[(Bronze<br/>Parquet brut,<br/>jamais modifié)] --> C[Nettoyage Python<br/>heure d'été, trous,<br/>priorité des sources]
    C --> D[(Silver<br/>PostgreSQL)]
    D --> E[dbt<br/>schéma en étoile<br/>+ 45 tests]
    E --> F[(Gold<br/>faits, dimensions,<br/>variables du modèle)]
    F --> G[LightGBM + MLflow : suivi, registre]
    G -- modèle exporté --> P[(Prévisions de J+1<br/>ml.predictions)]
    F --> P
    P --> H[Tableau de bord<br/>Streamlit]
    F --> H
    O{{Airflow 3<br/>06:00 UTC : données<br/>12:00 UTC : prévision}} -.-> B & C & E & P
```

**Architecture médaillon** : le bronze garde la réponse brute des API, le silver contient les données nettoyées (une ligne par heure, en UTC), le gold les tables prêtes pour l'analyse et le modèle. Si le nettoyage a un bug, on rejoue depuis le bronze sans réinterroger les API.

Chaque choix technique est justifié dans le [journal des décisions](docs/decisions.md).

## Données

| Source | Contenu | Licence |
|---|---|---|
| [éCO2mix national](https://odre.opendatasoft.com/explore/dataset/eco2mix-national-cons-def/) (RTE via ODRÉ) | consommation nationale au quart d'heure depuis 2012, prévision J-1 de RTE | Licence Ouverte v2.0 (Etalab) |
| [Open-Meteo](https://open-meteo.com/) | température, rayonnement, vent, nébulosité, à l'heure, **telles que prévues la veille** (modèle GFS ; avant 2024, seule la température est archivée) | CC BY 4.0 |

La température « nationale » est la moyenne des 8 villes pondérée par la population de leur aire d'attraction (INSEE), calculée en SQL. Détails, volumes et accès : [docs/sources.md](docs/sources.md).

## Qualité des données : ce que le pipeline corrige

En explorant les données brutes, j'ai trouvé deux anomalies liées au changement d'heure, présentes chaque année :

- **Au printemps**, 4 lignes étiquetées 02:00-02:45, une heure qui n'existe pas à Paris. Elles créent des doublons d'horodatage UTC. → supprimées.
- **À l'automne**, il manque une heure entière, 00:00-00:45 UTC. → interpolée et marquée `is_imputed`, pour être exclue de l'évaluation.

Autres traitements :
- passage du pas de 15 ou 30 min au pas horaire, par moyenne (des MW, pas des MWh) ;
- fusion des données temps réel et définitives : la plus fiable gagne, et une relance ne laisse jamais une donnée moins fiable en écraser une plus fiable ;
- chargement idempotent : relancer le pipeline ne crée aucun doublon.

### Ce qui est vérifié automatiquement

| Où | Quoi |
|---|---|
| `pytest` (54 tests unitaires + 4 d'intégration PostgreSQL) | chaque règle de nettoyage, les réessais HTTP, l'upsert et sa règle de priorité, les métriques, et le **contrat des variables** : le code d'entraînement refuse toute colonne que dbt ne déclare pas comme variable, dont la prévision RTE |
| `dbt build` (45 tests) | clés uniques et non nulles ; **aucune heure manquante** ; consommation entre 25 000 et 100 000 MW (réel : 29 916 à 90 252 MW) ; **moins de 0,1 % d'heures imputées** ; température nationale présente sur toutes les heures couvertes par la météo, sauf un trou documenté de l'archive météo ; 11 jours fériés par an |
| tests anti-fuite (dbt, sur `ml_features`) | réponses connues écrites à la main pour 15 heures à prévoir (bornes du découpage, changements d'heure) ; recalcul de **toutes** les heures avec l'historique masqué après J 10:00 UTC. Vérifiés en introduisant 4 erreurs exprès : toutes attrapées |
| fraîcheur des sources (dbt) | alerte si silver n'a pas été rechargé depuis 26 h, erreur après 50 h |

### En chiffres (backfill du 18/12/2026)

| | |
|---|---|
| Période couverte | 01/01/2022 → 18/12/2026 |
| Lignes brutes éCO2mix lues | 174 044 |
| Heures chargées (`silver.consumption_hourly`) | 43 511, **aucune heure manquante** |
| Heures imputées | 5 : une par passage à l'heure d'hiver, de 2022 à 2026 |
| Lignes météo (8 villes, prévision de la veille et de l'avant-veille) | 696 192 |
| Durée d'un `transform-load` complet | environ 37 s |
| Relance du pipeline | idempotente : aucun doublon, aucun changement |
| Corrélation consommation / température nationale | −0,57 avec la prévision émise la veille (−0,59 avec une météo quasi observée) : plus il fait froid, plus on consomme |

## Orchestration quotidienne (Airflow)

![Graphe du DAG dans Airflow](docs/img/airflow_graph.png)

Le DAG `power_forecast_daily` tourne chaque jour à 06:00 UTC, bien avant la prévision de J+1 faite à 12:00 :

1. `extract_eco2mix` et `extract_weather` en parallèle → bronze ;
2. `transform_load` → silver ;
3. `dbt_build` → gold, avec ses tests : si un test échoue, l'exécution est rouge.

Chaque exécution retraite les **120 derniers jours**, parce que RTE publie ses données consolidées avec jusqu'à 3 mois de retard. Chaque tâche a 3 réessais espacés de 10 min (les API publiques ont des lenteurs passagères), et une seule exécution tourne à la fois.

Le DAG `power_forecast_predict` tourne chaque jour à **12:00 UTC** et prévoit les 24 heures UTC du lendemain :

1. `extract_realtime` et `extract_weather_forecast` en parallèle. La première **échoue tant que la consommation de 10:00 UTC n'est pas publiée**, et Airflow réessaie toutes les 10 min, jusqu'à 6 fois. La seconde prend la prévision GFS d'aujourd'hui et de demain, le même modèle météo qu'à l'entraînement ;
2. `transform_load` → silver, sur les 9 jours utiles aux variables ;
3. `dbt_features` → `ml_features` et ses tests. Les variables de demain sont calculées par **le même SQL qu'à l'entraînement** ;
4. `predict` → `ml.predictions`. Le modèle est un fichier exporté du registre MLflow (l'image a LightGBM, pas MLflow), et il refuse de prévoir si une variable manque.

Airflow ne contient aucune logique : chaque tâche appelle une fonction du package `power_forecast`, testé sans Airflow. Airflow 3.4.1 tourne en LocalExecutor, et sa base de métadonnées est une base séparée sur le même serveur PostgreSQL.

## Résultats

La tâche, la règle anti-fuite et le protocole d'évaluation ont été fixés avant tout code de modélisation : [docs/cadrage.md](docs/cadrage.md). Les variables du modèle sont construites en SQL, dans `ml_features` : une ligne par heure à prévoir, avec uniquement ce qui est connu à J 12:00 UTC (calendrier, température prévue la veille, consommation jusqu'à J 10:00 UTC).

Le modèle a été choisi sur la validation 2025 : LightGBM y fait 2,00 % de MAPE. Il a ensuite été réentraîné sur 2022-2025, puis évalué **une seule fois** sur le test, du 01/01 au 17/12/2026. Ces données n'avaient servi ni à l'entraînement ni au réglage ; le code refuse une seconde évaluation.

| Modèle (test 2026, 8 423 heures) | MAPE | MAE (MW) |
|---|---|---|
| Naïf : même heure, J-7 | 6,41 % | 3 391 |
| Prévision J-1 publiée par RTE | 2,76 % | 1 388 |
| **LightGBM (ce projet)** | **1,95 %** | **1 020** |

**Ce tableau ne veut pas dire que le modèle bat RTE.** La prévision de RTE paraissait systématiquement trop basse d'environ 1 GW. En cherchant pourquoi, j'ai mesuré que RTE prévoit la consommation **temps réel**, alors que la consommation **consolidée**, publiée plus tard et utilisée ici comme vérité, est plus haute de 784 MW en moyenne, avec exactement le même profil horaire. Sur les heures où la vérité est la mesure temps réel (fin octobre → décembre), RTE fait **1,44 %** contre 2,47 % pour LightGBM. Le modèle divise l'erreur du naïf par plus de trois et bat le naïf chaque mois, le critère fixé avant le test ; RTE reste meilleur.

## Analyse d'erreurs

Les 10 pires jours de 2026 ont des causes identifiables :
- la **prévision météo** de la veille (jusqu'à 2,8 °C trop douce les 7 et 8 décembre) ;
- les **jours fériés hors du lundi-vendredi habituel** : le 11/11, un mercredi, est surestimé de 5,8 GW ; le 01/11, un dimanche, est sous-estimé, car le modèle cumule la baisse du dimanche et celle du férié ;
- l'**inertie** à la fin de la vague de froid de janvier.

Deux jours restent inexpliqués. Détails, tableaux par mois, par heure et par type de jour, et vérifications : [docs/resultats.md](docs/resultats.md).

## Lancer le projet

Prérequis : Docker Desktop, conda (ou un autre environnement Python 3.12) et `make`.

```bash
conda create -n power python=3.12 -y && conda activate power
pip install -r requirements.txt
pip install -e .            # installe le package du projet
cp .env.example .env        # puis remplace les valeurs change_me_local_only
make db-up                  # PostgreSQL dans Docker, port 5433
make db-migrate             # applique le schéma et les migrations de sql/ (sans risque si déjà fait)
make test                   # tests unitaires
make backfill               # historique depuis 2022 (premier lancement : plusieurs minutes)
make dbt-build              # couche gold : modèles + tests de qualité
brew install libomp        # macOS seulement : OpenMP, nécessaire à LightGBM
make train                 # entraîne sur 2022-2024, compare sur 2025 (environ 2 min)
make evaluate              # évaluation finale sur 2026, une seule fois (environ 2 min)
make mlflow-ui              # suivi des essais : http://localhost:5001
make export-model           # modèle « champion » du registre MLflow -> models/champion/
make predict                # prévision de demain, après 11:30 UTC (ou DAY=AAAA-MM-JJ)
make dashboard              # tableau de bord : http://localhost:8501
```

Orchestration quotidienne :
```bash
make airflow-up             # construit l'image et démarre Airflow (premier lancement : quelques minutes)
make dag-check              # les deux DAG sont chargés, sans erreur d'import
make dag-trigger            # lance une exécution du DAG du matin
```
Interface : http://localhost:8081, avec le compte `AIRFLOW_ADMIN_USER` / `AIRFLOW_ADMIN_PASSWORD` de `.env`. `make airflow-up` démarre aussi le tableau de bord dans son propre conteneur : http://localhost:8501.

## Organisation du dépôt

```
src/power_forecast/   package Python : extract/ (API), transform/ (nettoyage), load/ (upsert), model/ (variables, métriques, entraînement, évaluation finale, export, prévision), pipeline.py, cli.py
tests/                tests pytest (unitaires, et intégration PostgreSQL marquée « db »)
dbt/                  modèles SQL staging, marts et ml (variables du modèle), seeds (villes, jours fériés), tests de qualité et anti-fuite
dags/                 DAG Airflow : données à 06:00 UTC, prévision à 12:00 UTC (orchestration seulement)
dashboard/            tableau de bord Streamlit : prévisions, modèle, qualité des données (lecture seule)
sql/                  schéma silver et table des prévisions, créés au premier démarrage de PostgreSQL
models/               modèle exporté pour la production (hors Git, recréé par make export-model)
config/cities.yaml    villes météo et poids de population
.github/workflows/    intégration continue : lint, tests unitaires, PostgreSQL, modèles dbt
docs/                 cadrage du modèle, résultats, décisions techniques, sources de données
```

## Limites et pistes

- La température nationale repose sur 8 grandes aires urbaines (environ 24 millions d'habitants) : la Bretagne, le Massif central et le pourtour méditerranéen hors Marseille sont peu représentés.
- Les données consolidées de RTE arrivent jusqu'à 3 mois après coup : les derniers mois reposent sur le temps réel, moins fiable, jusqu'à leur remplacement automatique.
- Airflow tourne sur une seule machine (LocalExecutor) : suffisant pour 9 tâches par jour, pas pour des centaines.
- Si l'ordinateur est éteint à 12:00 UTC, la prévision du jour n'est pas faite : le DAG ne rattrape pas une prévision passée, qui n'aurait plus de sens. Après un arrêt de plusieurs jours, `make dag-trigger` recharge les données manquantes. Une prévision calculée après coup reste possible (`make predict DAY=...`), mais le tableau de bord l'étiquette « en retard ».
- *Le reste viendra avec le modèle : ce qu'il ne sait pas faire, et ce que j'améliorerais.*

## Stack

**En place :** Python 3.12 · pandas · PostgreSQL 17 · dbt 1.12 · Apache Airflow 3.4 · Docker Compose · LightGBM 4.7 · MLflow 3.18 · Streamlit 1.68 · Altair · pytest · ruff · GitHub Actions

## Mentions

Données de consommation : RTE, éCO2mix, via ODRÉ, Licence Ouverte v2.0 (Etalab), téléchargées le 18/12/2026.
Données météo : [Open-Meteo.com](https://open-meteo.com/), CC BY 4.0.
