# Day-ahead forecasting of French electricity demand

[![CI](https://github.com/BADIAMOHAMEDAYMANE/power-forecast-etl/actions/workflows/ci.yml/badge.svg)](https://github.com/BADIAMOHAMEDAYMANE/power-forecast-etl/actions/workflows/ci.yml)
[![MIT licence](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)

[🇫🇷 Français](README.md) · 🇬🇧 English

> A complete data pipeline, from the APIs to the dashboard: daily collection (electricity demand from RTE, the French grid operator, and weather for 8 cities), a PostgreSQL warehouse modelled with dbt, Airflow orchestration, and a LightGBM model that forecasts the next 24 hours.

![Dashboard, in French: forecasts, model results and data quality](docs/img/tableau_de_bord.gif)

*The dashboard, the code comments and the documents in `docs/` are in French.*

## At a glance

- **1.95% error** (MAPE) on 2026, a period the model had never seen and was evaluated on only once. The naive method (same hour, one week earlier) gets 6.41%.
- **The model looks better than RTE's own forecast, but it is not.** My result was too good, so I looked for the reason and found that the comparison was unfair ([see below](#why-i-dont-claim-to-beat-rte)).
- **Tested against data leakage**: the same SQL computes the features for training and for production, and tests check that nothing goes beyond what is known at forecast time.
- **56 unit tests, 4 integration tests, 47 data tests**, and continuous integration.

## The problem

A grid operator has to balance supply and demand at every moment. Forecasting tomorrow's demand helps plan production. Demand depends mostly on **temperature** (many French homes use electric heating), the **hour**, the **day of the week** and **public holidays**.

So every day D at 12:00 UTC, the task is to forecast the 24 UTC hours of D+1, using only what is known at that moment. The task, the anti-leakage rule and the evaluation protocol were [written before any modelling code](docs/cadrage.md).

## Results

The model was selected on 2025, retrained on 2022-2025, then evaluated **only once** on the test set, from 1 January to 17 December 2026. The code refuses a second evaluation unless explicitly forced.

| Test set, 2026 (8,423 hours) | MAPE | MAE (MW) |
|---|---|---|
| Naive: same hour, one week earlier | 6.41% | 3,391 |
| RTE's published day-ahead forecast | 2.76% | 1,388 |
| **LightGBM (this project)** | **1.95%** | **1,020** |

The success criterion, set before opening the test set, was to beat the naive method every month. It is met: 12 months out of 12.

### Why I don't claim to beat RTE

RTE's forecast looked about 1 GW too low, which was suspicious. RTE actually publishes **two measurements** of demand: a real-time one, then a consolidated one several weeks later, which is 784 MW higher on average. Its forecast follows the first one, and I was mostly scoring it against the second. Over the same hours of September and October, the same forecast goes from 2.14% to 1.45% error depending on the measurement:

![Mean error of the same RTE forecast by hour, against the consolidated and the real-time measurements](docs/img/rte_deux_mesures_en.png)

On the part of the test set where the target is the real-time measurement (November and December), **RTE gets 1.44% and my model 2.47%**: RTE is still better.

### Where the model fails

Probable causes of the 10 worst days of 2026:

- **the weather forecast** (4 to 5 days): up to 2.8 °C too warm on 7 and 8 December;
- **public holidays** (2 days): Wednesday 11 November is overestimated by 5.8 GW; Sunday 1 November is underestimated, because the model adds the Sunday drop to the holiday drop;
- **inertia** at the end of the January cold spell (1 day);
- **2 days remain unexplained.**

Breakdowns by month, hour and type of day, experiments and checks: [docs/resultats.md](docs/resultats.md).

## Architecture

```mermaid
flowchart LR
    A[éCO2mix API<br/>RTE / ODRÉ] --> B
    M[Open-Meteo API<br/>8 cities] --> B
    B[(Bronze<br/>raw Parquet,<br/>never modified)] --> C[Python cleaning<br/>clock changes, gaps,<br/>source priority]
    C --> D[(Silver<br/>PostgreSQL)]
    D --> E[dbt<br/>star schema<br/>+ 47 tests]
    E --> F[(Gold<br/>facts, dimensions,<br/>model features)]
    F --> G[LightGBM + MLflow:<br/>tracking, registry]
    G -- exported model --> P[(D+1 forecasts<br/>ml.predictions)]
    F --> P
    P --> H[Streamlit<br/>dashboard]
    F --> H
    O{{Airflow 3<br/>06:00 UTC: data<br/>12:00 UTC: forecast}} -.-> B & C & E & P
```

- **06:00 UTC, the data.** The DAG reloads the last 120 days, because RTE publishes its consolidated data up to 3 months late. If a dbt test fails, the run fails.
- **12:00 UTC, the forecast.** The DAG waits until the 10:00 UTC demand is published, recomputes the features, then forecasts. If a feature is missing, it refuses to forecast.
- **Airflow holds no business logic**: each task calls a function of the package, tested without Airflow.

Every technical choice is explained in the [log of 26 decisions](docs/decisions.md).

## Data quality

Exploring the raw data revealed two anomalies, present every year when the clocks change:

- **in spring**, 4 rows are labelled 02:00-02:45, an hour that does not exist in Paris → removed;
- **in autumn**, a whole hour is missing → interpolated, flagged, and excluded from both training and evaluation.

| What is checked | How |
|---|---|
| Cleaning rules, HTTP retries, metrics, checks before forecasting | 56 unit tests, without network or database |
| Idempotent loading: less reliable data never overwrites more reliable data | 4 tests on a real PostgreSQL |
| No missing hour, plausible demand, less than 0.1% of imputed hours | dbt tests, on every load |
| Anti-leakage rule: features recomputed with the future hidden, and known answers written by hand | 2 dbt tests, checked against 4 deliberate errors |
| Only allowed features enter the model | the code rejects any undeclared column, including RTE's forecast |

Volumes: more than 43,000 hours since 2022, from 174,000 éCO2mix rows and 696,000 weather rows. The pitfalls of each source are described in [docs/sources.md](docs/sources.md).

## Run it

Requirements: Docker Desktop, conda (or any Python 3.12 environment) and `make`. On macOS, LightGBM also needs `brew install libomp`.

```bash
conda create -n power python=3.12 -y && conda activate power
pip install -r requirements.txt && pip install -e .
cp .env.example .env        # then replace the change_me_local_only values

make db-up                  # PostgreSQL in Docker
make db-migrate             # schema and migrations
make backfill               # history since 2022 (several minutes)
make dbt-build              # gold layer and its tests
make train                  # trains on 2022-2024, compares on 2025
make evaluate               # final evaluation on 2026, only once
make export-model           # puts the selected model into production
make airflow-up             # Airflow (localhost:8081) and dashboard (localhost:8501)
```

Both DAGs are paused on first start: enable them in the Airflow interface, using the account set in `.env`. Other useful commands: `make test`, `make lint`, `make mlflow-ui` (experiment tracking), `make predict DAY=YYYY-MM-DD`.

<details>
<summary>Repository layout</summary>

```
src/power_forecast/   Python package: extract/, transform/, load/, model/, dashboard/, pipeline.py, cli.py
dbt/                  SQL models (staging, marts, ml), seeds (cities, public holidays), tests
dags/                 the two Airflow DAGs
dashboard/            read-only Streamlit dashboard
tests/                unit tests, and integration tests (marked "db")
sql/                  PostgreSQL schema and migrations
scripts/              generation of the seeds and of the README figures
config/cities.yaml    weather cities and their weights
.github/workflows/    continuous integration
docs/                 framing, results, decisions, data sources (in French)
```

</details>

<details>
<summary>The morning DAG in Airflow</summary>

![DAG graph in Airflow](docs/img/airflow_graph.png)

</details>

## Limits and next steps

- **Daily forecasts have only just started** (December 2026): their score in real conditions has not been measured yet. A forecast computed late is labelled as such.
- **Everything runs on my computer**: if it is off at 12:00 UTC, there is no forecast that day. The next step would be a small server.
- **Public holidays**: the model has seen about forty of them, and does not learn well that their effect depends on the day of the week.
- **Weather**: a single model (GFS) and 8 cities. Combining several models could reduce the main cause of large errors.
- **RTE's publication time**: if RTE publishes after 12:00 UTC, it has more information than this model does. The DAG now records this with each forecast.

These ideas will have to be judged on 2027: the 2026 test set has been used once and can no longer decide between two models.

## Stack

Python 3.12 · pandas · PostgreSQL 17 · dbt 1.12 · Apache Airflow 3.4 · LightGBM 4.7 · MLflow 3.18 · Streamlit 1.68 · Docker Compose · pytest · ruff · GitHub Actions

## Licences

Code under the [MIT licence](LICENSE). Demand data: RTE, [éCO2mix](https://odre.opendatasoft.com/explore/dataset/eco2mix-national-cons-def/), via ODRÉ, Licence Ouverte v2.0 (Etalab), as of 23 December 2026. Weather data: [Open-Meteo.com](https://open-meteo.com/), CC BY 4.0.
