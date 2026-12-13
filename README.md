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
cp .env.example .env
docker compose up -d
python -m power_forecast.cli run --start 2022-01-01
```

## Limites et pistes

`<à rédiger : ce qui n'a pas marché, ce que le modèle ne sait pas faire, ce que j'améliorerais>`

## Stack

Python · pandas · PostgreSQL · dbt · Apache Airflow · LightGBM · MLflow · Streamlit · Docker Compose · pytest · GitHub Actions

## Mentions

Données de consommation : RTE, éCO2mix, via ODRÉ, Licence Ouverte v2.0 (Etalab), mise à jour du `<date>`.
Données météo : [Open-Meteo.com](https://open-meteo.com/), CC BY 4.0.
