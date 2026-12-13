# Feuille de route : 3 semaines, environ 15 h par semaine

But : un projet **terminé, qui tourne et qui est bien expliqué** sur GitHub avant tes candidatures PFE de janvier. Pousse dès le jour 1 (dépôt privé) et commite tous les jours : un historique régulier se voit. Rends le dépôt public à la fin de la semaine 2, quand le README tient debout.

**Règle d'or : c'est toi qui écris le code.** En entretien, chaque ligne peut donner lieu à une question. Demande-moi des **indices**, des relectures et des explications, pas des solutions toutes faites. Les tests de `tests/` sont ton cahier des charges : tu as fini une étape quand ils passent au vert.

---

## Semaine 1 (14 → 20 déc.) : l'ETL en Python pur, sans Airflow

### Jour 1 : installation

À lancer depuis le dossier du projet, environnement en Python 3.12 (plus sûr que 3.13 pour dbt et Airflow) :

```bash
conda create -n power python=3.12 -y
```
```bash
conda activate power
```
```bash
pip install -r requirements.txt
```
```bash
cp .env.example .env
```
Change le mot de passe dans `.env` (aux deux endroits : `POSTGRES_PASSWORD` et les deux URL). Ouvre Docker Desktop, puis :
```bash
make db-up
```
```bash
make test
```
**11 tests rouges : c'est normal**, c'est le travail de la semaine. Puis crée le dépôt :
```bash
git init && git add . && git commit -m "Squelette du projet"
```
```bash
gh repo create power-forecast-etl --private --source . --push
```

✅ Fini quand : `docker compose ps` montre `power-postgres` en état *healthy*, `make test` s'exécute, et le dépôt existe sur GitHub.

### Jour 2 : extraction éCO2mix (`extract/eco2mix.py`)

- `fetch_month`, `fetch_realtime`, `extract_definitive`, `extract_realtime` (les docstrings disent quoi faire).
- Teste à la main sur un mois, puis sur 2022-2026. Compte les lignes : 96 par jour.

✅ Fini quand : `data/bronze/eco2mix/definitive/` contient un fichier par mois, et une relance ne retélécharge que les mois non définitifs.
🎤 Question d'entretien : *« Pourquoi l'endpoint d'export plutôt que `/records` ? Et que se passe-t-il si l'API tombe en plein milieu ? »*

### Jour 3 : extraction météo (`extract/weather.py`)

- `fetch` en un seul appel pour les 8 villes, sortie en format long.
- Remplace les poids de `config/cities.yaml` par les chiffres INSEE et cite la source dans `docs/sources.md`.

✅ Fini quand : `data/bronze/weather/historical_forecast/` contient 2022 à 2026, 24 lignes par jour et par ville.
🎤 *« Pourquoi entraîner sur des prévisions météo et pas sur la météo réelle ? »* (voir D6)

### Jour 4 : transformation (`transform/clean.py`)

- Fais passer `tests/test_transform.py`, une fonction à la fois, dans l'ordre du fichier.
- Le plus dur : `fill_short_gaps` (un trou long ne doit pas être rempli à moitié).

✅ Fini quand : `make test` est entièrement vert (les 11 tests de transformation, plus ceux de l'extraction).
🎤 *« Combien d'heures a un jour local à Paris ? »* (23, 24 ou 25), et raconte les deux anomalies trouvées dans éCO2mix.

### Jour 5 : chargement et assemblage (`load/postgres.py`, `pipeline.py`)

- `upsert`, puis `pipeline.extract` et `pipeline.transform_load`.
- `make test-all` : les 3 tests d'intégration doivent passer aussi.
- Lance `make backfill`, puis relance-le : le nombre de lignes ne doit pas bouger.

✅ Fini quand : `silver.consumption_hourly` couvre 2022 → aujourd'hui sans trou (vérifie-le en SQL), et une relance du pipeline ne modifie rien.
🎤 *« C'est quoi un chargement idempotent, et comment tu l'as garanti ? »*

### Week-end : note les chiffres réels

Nombre de lignes, heures imputées, durée d'un backfill complet. Ce sont tes premiers vrais chiffres pour le README.

---

## Semaine 2 (21 → 27 déc.) : dbt, qualité des données, Airflow

### dbt (2 jours)

- `pip install dbt-postgres holidays`, puis `dbt init` dans `dbt/`. Le fichier `profiles.yml` lit ses identifiants dans les variables d'environnement, jamais en clair.
- **Sources** : `silver.consumption_hourly`, `silver.weather_hourly`, avec un test de fraîcheur sur `loaded_at`.
- **Seeds** : `dim_city.csv` (villes et poids) et `holidays_fr.csv`. Ce dernier est généré une fois par un petit script avec la bibliothèque `holidays` ; ce script est commité.
- **Modèles** :
  - `stg_*` : vues de renommage ;
  - `dim_date` : calendrier, jours fériés, ponts ;
  - `fct_consumption_hourly` : consommation, prévision RTE et **température nationale pondérée en SQL** (`sum(temp × poids) / sum(poids)` par heure : si une ville manque, le dénominateur s'ajuste tout seul) ;
  - `ml_features` : voir la semaine 3.
- **Tests dbt** :
  - `unique` et `not_null` sur les clés ;
  - consommation dans une plage plausible (par exemple 25 000 à 100 000 MW, à justifier à partir des minimums et maximums réels) ;
  - un test singulier « aucune heure manquante sur la période » ;
  - un test singulier « moins de 0,1 % d'heures imputées ».

✅ Fini quand : `dbt build` passe au vert.
🎤 *« Pourquoi le nettoyage en Python et la modélisation en SQL ? »*

### Airflow (2 jours)

- Pars du `docker-compose.yaml` officiel d'Airflow 3 (guide « Running Airflow in Docker » sur airflow.apache.org ; prends la dernière version 3.x stable et note-la).
- Simplifie-le : **LocalExecutor** (pas de Celery ni de Redis, ta machine a 16 Go de RAM). Pour la base de métadonnées d'Airflow, utilise une base `airflow` séparée sur le même serveur PostgreSQL.
- Monte `dags/`, `src/` et `data/` dans les conteneurs. Installe le package via un petit `Dockerfile` (`FROM apache/airflow:<version>`).
- DAG quotidien, en TaskFlow (`from airflow.sdk import dag, task` en Airflow 3) :
  `extract_eco2mix` et `extract_weather` en parallèle → `transform_load` → `dbt_build`.
  Ajoute 3 essais avec 10 min d'attente entre chacun, et une exécution par jour.
- Chaque tâche appelle les fonctions de `pipeline.py` (D8), rien de plus.

✅ Fini quand : le DAG est vert sur 3 exécutions d'affilée. Fais une capture du graphe pour le README.
🎤 *« Que se passe-t-il si la tâche météo échoue mais pas éCO2mix ? Et si tu relances hier ? »*

### Fin de semaine 2

README à jour (architecture, comment lancer, qualité des données), puis **dépôt public**.

---

## Semaine 3 (28 déc. → 3 janv.) : modèle, tableau de bord, vitrine

### Cadrage (à écrire AVANT de coder)

- **Tâche** : chaque jour J à 12:00 UTC, prévoir les 24 heures de J+1.
- **Règle anti-fuite** : une variable n'est utilisable que si elle est connue à J 12:00. Par exemple, la consommation à H-48 et H-168 est autorisée ; celle de la veille à la même heure ne l'est pas toujours.
- **Découpage temporel**, jamais aléatoire : entraînement 2022-2024, validation 2025, test 2026.

### Modèles (2 jours)

| Modèle | Rôle |
|---|---|
| Naïf « même heure, J-7 » | plancher : tout modèle doit le battre nettement |
| Prévision J-1 de RTE (`prevision_j1`) | **référence professionnelle**, très probablement meilleure que toi : c'est normal, compare-toi honnêtement |
| LightGBM (météo, calendrier, retards autorisés) | ton modèle |

- **Métriques** : MAPE, MAE en MW, découpées par heure, par mois et par type de jour.
- **Analyse d'erreurs** : les 10 pires jours, et pourquoi (jours fériés, ponts, vague de froid, erreur de prévision météo).
- **Suivi** : chaque essai dans **MLflow** (`mlflow ui --backend-store-uri sqlite:///mlflow.db`).

### Tableau de bord Streamlit (1 jour)

1. Réel / ta prévision / prévision RTE, avec un sélecteur de dates.
2. Qualité des données : dernière mise à jour, heures imputées, résultats des tests dbt.
3. Modèle : tableau des métriques, pires jours.

### Industrialisation et vitrine (1 à 2 jours)

- GitHub Actions : `ruff`, plus `pytest -m "not db"`. En bonus, un service PostgreSQL dans la CI pour les tests d'intégration.
- Le tableau de bord ajouté au `docker-compose.yml`.
- README final : GIF du tableau de bord, tableau de résultats **avec tes vrais chiffres**, analyse d'erreurs, limites.
- Puce CV, uniquement avec des chiffres mesurés : on la rédige ensemble.

---

## Si tu prends du retard

Dans l'ordre, coupe : le service PostgreSQL de la CI, puis la page « Modèle » du tableau de bord, puis MLflow. **Ne coupe jamais** les tests, l'analyse d'erreurs ou le README : ce sont eux qui font la différence pour un recruteur.
