# Journal des décisions

Une ligne par choix technique : le contexte, la décision, la raison. C'est ta meilleure préparation d'entretien : si tu ne sais pas défendre une ligne, retravaille-la avant de la garder.

Les décisions D1 à D8 ont été prises au démarrage du projet. Relis-les, reformule-les avec tes mots, et ajoute les tiennes à la suite.

| # | Décision | Pourquoi |
|---|---|---|
| D1 | Tout est en **UTC** (code, Parquet, base). L'heure de Paris ne sert qu'à l'affichage. | En heure locale, une journée fait 23, 24 ou 25 h et certaines heures n'existent pas ou existent deux fois. En UTC, chaque heure est unique. |
| D2 | Architecture **médaillon** : bronze = Parquet brut, jamais modifié ; silver = PostgreSQL nettoyé ; gold = modèles dbt. | Si le nettoyage a un bug, on rejoue depuis le bronze sans réinterroger les API. |
| D3 | Pas horaire = **moyenne** des mesures, pas somme. | La consommation est une puissance (MW), pas une énergie (MWh). |
| D4 | Les 4 lignes fantômes du printemps sont **supprimées**. L'heure perdue de l'automne est **interpolée et marquée** `is_imputed`. | Une heure qui n'existe pas n'a pas de valeur valable. Une heure manquante isolée s'interpole bien, et le marquage permet de l'exclure de l'évaluation. |
| D5 | Une ligne par heure, la nature la plus fiable gagne. L'upsert ne laisse **jamais** une donnée moins fiable écraser une donnée plus fiable. | Les jeux définitif et temps réel se recouvrent ; une relance du pipeline ne doit pas dégrader la base. |
| D6 | Le modèle est entraîné sur les **prévisions météo archivées**, pas sur la météo observée. | En production, on ne connaît que la prévision de demain. Sinon, le score de test serait trop optimiste (fuite d'information). |
| D7 | Le PostgreSQL du projet écoute sur le port **5433**. | Le 5432 est pris par le PostgreSQL Homebrew de la machine. |
| D8 | Le pipeline est un **package Python avec une CLI**, et Airflow ne fait que l'appeler. | On le teste sans Airflow, et on peut changer d'orchestrateur sans réécrire la logique. |
| D9 | L'`upsert` envoie les données par paquets de 1 000 lignes (`chunksize=1_000`). | PostgreSQL accepte au plus 65 535 paramètres par requête. Le backfill complet charge environ 43 500 heures × 6 colonnes, soit plus de 260 000 valeurs : sans découpage, la requête échoue (constaté en test). Par paquets de 1 000 lignes, on reste à 6 000 à 7 000 paramètres par requête, et toutes les requêtes restent dans la même transaction. |
| D10 | `nature_priority` d'une heure = la priorité la **plus faible** de ses mesures ; vide pour une heure imputée. | Par prudence : une heure qui mélange du définitif et du temps réel ne vaut pas mieux que sa partie la moins fiable. Ainsi, l'upsert laissera une version plus fiable la remplacer plus tard (D5). Une heure imputée n'a aucune mesure, donc aucune nature : on laisse la colonne vide plutôt que d'inventer une fiabilité. |
| D11 | dbt **1.x** (`dbt-core` 1.12, `dbt-postgres` 1.11), versions figées. | dbt 2, installé par défaut par `pip install dbt` depuis septembre 2026, ne gère pas PostgreSQL. Sans version figée, pip installait aussi une bêta. |
| D12 | Image Airflow = `apache/airflow:3.4.1` + le package installé **avec le fichier de contraintes d'Airflow** ; dbt dans un **environnement Python séparé** (`/opt/dbt-venv`). Métadonnées d'Airflow dans une base `airflow` du même serveur PostgreSQL ; LocalExecutor. | Airflow fige ses dépendances (SQLAlchemy 2.0.59 au lieu de notre 2.1.10) : les respecter évite de casser Airflow. dbt a ses propres dépendances, on ne les mélange pas. Une seule machine : pas besoin de Celery ni de Redis, et un seul serveur PostgreSQL suffit. |
| D13 | DAG quotidien à **06:00 UTC**, qui retraite les **120 derniers jours** ; 3 réessais espacés de 10 min ; une seule exécution à la fois. | RTE publie le consolidé avec jusqu'à 3 mois de retard (septembre et octobre 2026 sont arrivés mi-décembre) : sur 120 jours, l'upsert remplace le temps réel dès que le consolidé paraît (D5). 06:00 laisse le temps aux réessais avant la prévision de 12:00. Deux exécutions simultanées écriraient les mêmes fichiers bronze. |
| D14 | L'interface Airflow écoute sur le port **8081** de la machine. | Le 8080 est déjà pris par le phpMyAdmin d'un autre projet (même logique que D7). |
