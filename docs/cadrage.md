# Cadrage du modèle de prévision J+1

Écrit le 18/12/2026, **avant** tout code de modélisation. Chaque chiffre vient d'une mesure sur les données du projet ; la façon de le reproduire est donnée en annexe.

## 1. La tâche

- **Chaque jour J à 12:00 UTC**, prévoir la consommation nationale (France métropolitaine, éCO2mix) de chacune des **24 heures UTC de J+1**, de 00:00 à 23:00 UTC (D1).
- Sortie : 24 valeurs en MW, chacune étant la puissance moyenne de l'heure (D3).
- Ce qu'on appelle la **cible** : une heure `t` de J+1. Une prévision = 24 cibles.

## 2. Ce que l'on sait à J 12:00 UTC (règle anti-fuite)

**Règle : une variable n'est autorisée pour la cible `t` que si elle est connue à J 12:00 UTC.** Une variable qui viole cette règle rend le score de test trop optimiste, et le modèle décevra en production.

### Ce qui est disponible, et quand (mesuré)

| Information | Disponibilité mesurée | Retenu |
|---|---|---|
| Consommation réelle (temps réel RTE) | publiée avec **16 à 36 min** de retard (3 instantanés : 13, 17 et 18/12/2026) | dernière heure complète connue à J 12:00 = **J 10:00 UTC** (marge d'une heure) |
| Calendrier de J+1 (jour de semaine, fériés, ponts) | connu à l'avance | autorisé |
| Météo de J+1 | seule une **prévision** existe à J 12:00 | prévision émise la veille (section 3) |
| Prévision J-1 de RTE (`prevision_j1`) | présente pour J+1 dans tous nos instantanés pris à J après 19:45 UTC ; heure de publication exacte **non mesurée** | **référence à battre, jamais une variable** |

### Variables de consommation passée

| Variable, pour la cible `t` | Moment concerné | Autorisée ? |
|---|---|---|
| consommation à `t - 24 h` | J, même heure | **Non** : connue seulement si `t` ≤ J+1 10:00. Une variable connue pour certaines heures seulement fausserait le modèle |
| consommation à `t - 48 h` | J-1, même heure | oui |
| consommation à `t - 168 h` | une semaine avant | oui |
| dernière consommation connue (J 10:00) | la même pour les 24 cibles | oui |
| moyenne de la journée J-1 | J-1 entière | oui |
| température **observée** à `t` | J+1 | **non** : c'est le futur |
| `prevision_j1` de RTE | J+1 | **non** : c'est la référence. L'utiliser reviendrait à corriger RTE, pas à le concurrencer |

## 3. La météo d'entraînement : D6 corrigée (D15)

**Le problème.** D6 prévoyait d'entraîner sur l'API `historical_forecast` d'Open-Meteo. Sa [documentation](https://open-meteo.com/en/docs/historical-forecast-api) indique qu'elle **assemble les premières heures de chaque calcul de prévision** : ce sont des prévisions à quelques heures d'échéance, très proches de la météo réelle. Or à J 12:00, la prévision pour J+1 a une échéance d'environ **12 h** (J+1 00:00) à **36 h** (J+1 23:00).

**Ce que ça coûte (mesuré).**
- Écart entre la prévision faite la veille et la prévision à courte échéance, à Paris, modèle GFS : **0,60 °C en moyenne** en 2025 comme en 2026, avec des écarts allant jusqu'à **7,1 °C**.
- Sensibilité de la consommation à la température, jours ouvrés à moins de 15 °C en moyenne : **−2 076 MW par °C** (R² = 0,83, 705 jours).
- Donc 0,6 °C d'écart ≈ **1 250 MW**, et un raté de 6 °C ≈ **12 000 MW**. Entraîné sur `historical_forecast`, le modèle ferait trop confiance à la température, et son score de validation serait trop beau.

**La décision.** Entraîner sur l'API **Previous Runs** d'Open-Meteo, variable `temperature_2m_previous_day1` : la valeur **prévue 24 h avant** l'heure cible ([documentation](https://open-meteo.com/en/docs/previous-runs-api)). Avec le modèle **GFS** (`models=gfs_global`) imposé :

| Constat | Conséquence |
|---|---|
| Le choix automatique (`best_match`) change de modèle au fil du temps (vérifié : valeurs identiques à GFS en 2022, différentes en 2026) | on impose un seul modèle, sinon la météo change de nature entre l'entraînement (2022-2024) et le test (2026) |
| La plupart des modèles ne sont archivés que depuis 2024 ; GFS l'est depuis 2021 | GFS est le seul choix qui couvre toute la période |
| Couverture GFS mesurée (8 villes, 2022 → 18/12/2026) : température complète, **sauf du 30/12/2023 00:00 au 19/01/2024 11:00 UTC** (492 heures, toutes les villes). Le rayonnement, le vent et les nuages prévus la veille n'existent qu'**à partir du 19/01/2024 12:00 UTC** (vérifié directement auprès de l'API) | les jours touchés sont retirés de l'entraînement ; validation et test sont complets. **Seule la température sert de variable météo** : prendre les autres variables ailleurs réintroduirait la fuite, et n'entraîner que depuis 2024 laisserait 11 mois |
| En production, la prévision viendra de l'API `forecast`, avec le même modèle GFS | mêmes données à l'entraînement et en production |

**Approximation assumée.** `previous_day1` a toujours 24 h d'échéance, alors que la vraie va de 12 à 36 h : un peu pessimiste pour la nuit de J+1, un peu optimiste pour le soir. Contrôle prévu : réentraîner avec `previous_day2` (48 h) et comparer. Si le score varie peu, l'approximation ne pèse pas. **Fait le 18/12/2026** : 2,059 % de MAPE de validation dans les deux cas ([résultats](resultats.md)).

`historical_forecast` et `archive` restent dans silver : ils servent à l'analyse (par exemple mesurer l'erreur de la prévision météo les pires jours).

**Mis en place le 18/12/2026** : `fct_consumption_hourly.temperature_c` est désormais la prévision de la veille, avec `temperature_d2_c` (avant-veille) et `temperature_hf_c` (historical_forecast) à côté. Premiers constats :
- corrélation avec la consommation : **−0,573** avec la température prévue la veille, contre −0,589 avec `historical_forecast` : la vraie prévision explique un peu moins ;
- à l'heure record du 6 janvier 2026 à 10 h (90 252 MW), la veille, GFS prévoyait **−0,44 °C** en moyenne nationale ; `historical_forecast` donne −2,02 °C ;
- l'écart moyen entre les deux séries nationales est de 1,0 °C. C'est plus que les 0,6 °C mesurés à Paris, car il mélange l'effet de l'échéance et la différence entre GFS et les modèles du choix automatique.

## 4. Découpage dans le temps

| Période | Dates (cibles) | Rôle |
|---|---|---|
| Entraînement | 08/01/2022 → 31/12/2024, sans le trou GFS | apprendre (les 7 premiers jours servent au retard de 168 h) |
| Validation | 2025 | choisir les variables et les réglages, arrêt anticipé de LightGBM |
| Test | 01/01/2026 → 17/12/2026 | **une seule évaluation, à la fin**, après réentraînement sur entraînement + validation |

- **Jamais de découpage aléatoire** : deux heures voisines se ressemblent. Avec un découpage au hasard, le modèle verrait au test des heures presque identiques à celles de l'entraînement : fuite par autocorrélation.
- **Risque identifié : 2022.** La consommation a baissé après 2022 (crise de l'énergie, sobriété) : moyenne **51 386 MW** en 2022, **49 722 MW** en 2023, puis stable entre 50 et 51 GW (50 792 MW en 2026). À vérifier en validation : entraîner avec et sans 2022, ou avec une variable « année ». **Vérifié le 18/12/2026** : sans 2022, la validation se dégrade (2,12 % contre 2,00 %) ; on la garde.
- Novembre et décembre 2026 reposent sur les données temps réel de RTE (moins fiables que le consolidé, D10). On l'indiquera avec les résultats.

## 5. Les modèles comparés

| Modèle | Définition | Rôle |
|---|---|---|
| Naïf | consommation à `t - 168 h` (même heure, une semaine avant) | plancher : tout modèle doit le battre nettement |
| RTE | `prevision_j1` publiée par RTE | **référence professionnelle**, sans doute meilleure : on se compare honnêtement |
| LightGBM | **un seul modèle** pour les 24 heures, l'heure étant une variable | le modèle du projet |

Pourquoi un seul modèle plutôt que 24 : environ 25 500 heures d'entraînement au total, soit à peine 1 060 par heure si on faisait un modèle par heure.

**Équité de la comparaison avec RTE.** Si RTE publie sa prévision après 12:00 UTC, elle utilise plus d'information que nous. **À mesurer** grâce au DAG : son instantané temps réel de 06:00 UTC dira si la prévision de J+1 existe déjà le matin de J. *Toujours pas mesuré au 19/12/2026 : aucun instantané n'a encore été pris le matin.*

**Mesuré le 19/12/2026 : la mesure compte autant que l'heure.** RTE prévoit la consommation **temps réel** ; la consolidée, publiée plus tard, est plus haute de 784 MW en moyenne. Juger RTE sur la consolidée lui ajoute une erreur qui n'est pas la sienne (D22, [résultats](resultats.md)).

## 6. L'évaluation

- **Métriques :** MAPE (principale, celle qu'on peut comparer à RTE) et MAE en MW.
- **Découpages :** par heure de J+1, par mois, par type de jour (ouvré, week-end, férié, pont).
- **Mêmes heures pour les trois modèles :** consommation réelle connue, heure non imputée (D4), prévision RTE disponible.
- **Analyse d'erreurs :** les 10 pires jours de 2026 (MAE journalière) et leur cause : jour férié, pont, vague de froid, erreur de la prévision météo (mesurable en comparant à `archive`).
- **Critères fixés avant de voir les résultats :** LightGBM doit battre le naïf **chaque mois** de 2026 ; l'écart avec RTE est mesuré et expliqué, sans objectif chiffré.
- **Suivi :** chaque essai dans MLflow (variables utilisées, réglages, métriques de validation).

**Fait le 19/12/2026** ([résultats](resultats.md)) :
- test 2026 : LightGBM 1,95 %, RTE 2,76 %, naïf 6,41 % ;
- critère tenu : le naïf est battu 12 mois sur 12 ;
- sur la même mesure (temps réel, novembre-décembre), RTE fait mieux : 1,44 % contre 2,47 % ;
- l'erreur météo des pires jours est mesurée avec `historical_forecast` au lieu d'`archive`, qui n'a pas été chargée.

## 7. Ce que ça implique pour la suite

1. **Pipeline :** nouvelle source météo `previous_runs` (GFS, `previous_day1` et `previous_day2`), en bronze et silver, puis rechargement de 2022 à 2026.
2. **dbt :** modèle `ml_features`, une ligne par cible, uniquement avec les variables autorisées de la section 2.
3. **Tests :** vérifier sur quelques cibles que chaque retard pointe bien sur la bonne heure (`t - 48 h`, `t - 168 h`) et qu'aucune variable ne dépasse J 10:00 UTC.
4. **Production :** une prévision émise chaque jour à 12:00 UTC (temps réel RTE à jour + prévision GFS), enregistrée pour être comparée au réel le lendemain. **Fait le 19/12/2026** (D23, D24) : DAG `power_forecast_predict`, table `ml.predictions`.

## Annexe : reproduire les mesures

Sensibilité à la température (PostgreSQL, couche gold). Mesurée avec la température
`historical_forecast`, la plus proche de l'observé, conservée dans `temperature_hf_c` :
```sql
with daily as (
    select date_local, avg(consumption_mw) as mw, avg(temperature_hf_c) as t,
           bool_or(is_weekend or is_holiday) as off
    from gold.fct_consumption_hourly
    where consumption_mw is not null and temperature_hf_c is not null
    group by date_local
    having count(*) >= 23
)
select regr_slope(mw, t) as mw_par_degre, regr_r2(mw, t) as r2, count(*) as jours
from daily
where t < 15 and not off;
```

Prévisions de la veille, modèle GFS, Paris, un jour donné :
```
https://previous-runs-api.open-meteo.com/v1/forecast?latitude=48.8566&longitude=2.3522
    &timezone=GMT&models=gfs_global&start_date=2025-01-10&end_date=2025-01-10
    &hourly=temperature_2m,temperature_2m_previous_day1,temperature_2m_previous_day2
```

Retard de publication de la consommation : pour chaque instantané `data/bronze/eco2mix/realtime/*.parquet`, comparer l'heure d'écriture du fichier à la dernière `date_heure` dont `consommation` est renseignée.
