# Sources de données

Tout ce qui suit a été vérifié en interrogeant les API le **13 décembre 2026**. Les volumes et les dates bougent : revérifie avant de les citer dans le README final.

## 1. éCO2mix national (RTE, diffusé par ODRÉ)

| | |
|---|---|
| Producteur | RTE (gestionnaire du réseau de transport d'électricité) |
| Diffusion | ODRÉ, plateforme Opendatasoft : `https://odre.opendatasoft.com` |
| Licence | **Licence Ouverte v2.0 (Etalab)** : réutilisation libre, y compris commerciale, à condition de citer la source et la date de mise à jour |
| Clé d'API | aucune |

### Les deux jeux utilisés

| Jeu (`dataset_id`) | Période (heure de Paris) | Lignes | Nature |
|---|---|---|---|
| `eco2mix-national-cons-def` | 01/01/2012 → 31/08/2026 | 514 272 | « Données définitives » jusqu'à fin 2025, « Données consolidées » pour 2026 |
| `eco2mix-national-tr` | 01/09/2026 → 14/12/2026 | 10 080 (105 jours) | « Données temps réel », fenêtre glissante, inclut la prévision RTE du lendemain |

Le 13/12/2026, les deux jeux se suivaient sans trou ni recouvrement. Ça changera : le jeu définitif avance par à-coups, le temps réel glisse chaque jour. **Le pipeline doit gérer le recouvrement** (priorité définitive > consolidée > temps réel) et alerter s'il apparaît un trou entre les deux.

### Champs utilisés

| Champ | Type | Sens |
|---|---|---|
| `date_heure` | datetime **UTC** | horodatage de référence |
| `date`, `heure` | texte, heure **de Paris** | étiquettes locales (servent à détecter les anomalies) |
| `consommation` | entier, **MW** | puissance moyenne consommée sur le pas de temps |
| `prevision_j1` | entier, MW | prévision publiée par RTE la veille : notre référence à battre |
| `nature` | texte | définitive / consolidée / temps réel |

### Accès

- `/records` : pratique pour explorer, mais limité (100 lignes par page, 10 000 au total avec `offset`).
- **`/exports/parquet`** : sans limite de lignes, filtrable. C'est celui du pipeline. Exemple vérifié :

```
GET https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/eco2mix-national-cons-def/exports/parquet
    ?select=date,heure,date_heure,consommation,prevision_j1,nature
    &where=date_heure >= '2025-01-01' and date_heure < '2025-02-01'
```
→ 2 976 lignes (31 jours × 96 quarts d'heure), 38 Ko.

### Pièges constatés dans les données

1. **Pas de temps mélangés.** Les deux jeux ont une ligne par quart d'heure, mais dans le jeu définitif la consommation n'est renseignée qu'à :00 et :30 (257 135 valeurs sur 514 272). Dans le temps réel, elle l'est tous les quarts d'heure. → passage au pas horaire par **moyenne**.
2. **Passage à l'heure d'été : 4 lignes fantômes.** Le 30/03/2025, le jeu contient des lignes étiquetées `02:00` à `02:45`, une heure qui n'existe pas à Paris. Leur `date_heure` (01:00 à 01:45 UTC) est le même que celui des vraies lignes `03:00` à `03:45`. Résultat : **4 doublons d'horodatage UTC** sur l'année 2025.
3. **Passage à l'heure d'hiver : une heure perdue.** Le 26/10/2025 (jeu définitif) comme le 25/10/2026 (temps réel), **aucune ligne entre 00:00 et 00:45 UTC** : la première occurrence de 02:00-02:59 (encore en heure d'été) manque. Chaque jour local a toujours 96 lignes, alors qu'il devrait en avoir 92 au printemps et 100 à l'automne.
   Ces deux anomalies reviennent **chaque année** : de 2022 à 2026, un export par mois UTC donne 2 980 lignes en mars et 2 972 en octobre, au lieu de 2 976 pour un mois de 31 jours.
4. **Les données sont révisées.** Les données « consolidées » de 2026 deviendront « définitives » : un mois déjà téléchargé peut changer.
5. **Unités.** MW = une puissance, pas une énergie. La moyenne de deux demi-heures donne la puissance moyenne de l'heure ; leur somme n'a pas de sens.
6. **Les types diffèrent d'un jeu à l'autre.** Par exemple, `gaz_cogen` est du texte dans le jeu définitif et un entier dans le temps réel. Ne te fie pas à l'inférence de schéma : sélectionne explicitement les colonnes et force leurs types.
7. **Les natures suivent l'heure de Paris, les fichiers suivent l'UTC.** Le fichier de décembre 2025 (mois UTC) contient le 31/12 de 23:00 à 23:45 UTC, soit le 1er janvier 2026 à Paris, encore « consolidé ». Ce mois n'est donc pas entièrement définitif, et le pipeline le retélécharge comme ceux de 2026.
8. **La mesure temps réel est plus basse que la consolidée.** Sur les mêmes quarts d'heure (septembre-octobre 2026, seule période présente dans les deux jeux), la consommation consolidée dépasse la temps réel de **+784 MW** en moyenne : +2 400 MW à 13 h, +1 160 MW à minuit, légèrement moins vers 7 h et 19 h (heure de Paris). La prévision J-1 de RTE est **identique** dans les deux jeux, et elle vise la mesure temps réel : comparée à la consolidée, elle paraît trop basse d'environ 1 GW. → toujours comparer une prévision RTE à la même mesure ([résultats](resultats.md), D22).
9. **RTE prévoit par jour de Paris.** Sa prévision J-1 couvre le jour local, de 00:00 à 23:45 à Paris, soit de 23:00 UTC la veille à 22:45 UTC. Pour un jour UTC, l'heure 23:00 UTC appartient donc au jour de Paris suivant : à midi, RTE n'a publié au mieux que 23 heures sur 24 de notre jour cible.

## 2. Open-Meteo (météo horaire)

| | |
|---|---|
| Licence des données | **CC BY 4.0** (`https://open-meteo.com/en/licence`) : citer Open-Meteo avec un lien |
| Conditions | API gratuite pour un **usage non commercial** : < 600 appels/min, 5 000/heure, 10 000/jour, 300 000/mois (`https://open-meteo.com/en/terms`) |
| Clé d'API | aucune |

### Trois API, trois usages

| `source` | URL | Usage dans le projet |
|---|---|---|
| `archive` | `https://archive-api.open-meteo.com/v1/archive` | météo « observée » (réanalyse), pour l'analyse |
| `historical_forecast` | `https://historical-forecast-api.open-meteo.com/v1/forecast` | premières heures de chaque prévision, assemblées (presque de l'observé), disponibles au moins depuis le 01/03/2021 (testé) : prévu pour l'entraînement, remplacé par `previous_runs` (D15) |
| `forecast` | `https://api.open-meteo.com/v1/forecast` | prévision d'aujourd'hui et de demain (`forecast_days=2`, 48 heures UTC), **modèle GFS imposé** comme pour l'entraînement (`models=gfs_global`, vérifié le 19/12/2026 : mêmes noms de variables, aucune valeur vide) : **pour prédire demain** (D23) |
| `previous_runs` | `https://previous-runs-api.open-meteo.com/v1/forecast` | valeur prévue 24 h (`_previous_day1`) ou 48 h (`_previous_day2`) avant l'heure cible ; modèle GFS (`models=gfs_global`) archivé depuis 2021, trou du 30/12/2023 00:00 au 19/01/2024 11:00 UTC (492 heures) ; **avant le 19/01/2024 12:00 UTC, seule la température est archivée** (rayonnement, vent et nuages vides, vérifié à la source) ; 8 villes et 8 variables sur un an : 3,7 Mo, environ 20 s : **pour entraîner le modèle** (D15, depuis le 18/12/2026) |

Pourquoi ne pas entraîner sur l'archive ? En production, le modèle ne connaîtra que la **prévision** météo de demain, jamais la météo réelle. L'entraîner sur la météo réelle le rendrait trop optimiste : c'est une fuite d'information. Garde l'archive pour mesurer l'écart.

Le 13/12/2026, l'archive renvoyait déjà des valeurs jusqu'à 23:00 UTC le jour même : les jours les plus récents ne sont donc pas des observations définitives.

### Variables (vérifiées sur les trois API)

| Variable API | Unité | Colonne silver |
|---|---|---|
| `temperature_2m` | °C | `temperature_c` |
| `shortwave_radiation` | W/m² | `shortwave_radiation_wm2` |
| `wind_speed_10m` | km/h | `wind_speed_kmh` |
| `cloud_cover` | % | `cloud_cover_pct` |

### Détails utiles

- **Plusieurs lieux en un appel** : `latitude=48.8566,45.764&longitude=2.3522,4.8357` renvoie une liste, dans l'ordre des coordonnées.
- Toujours `timezone=GMT` : les heures reviennent en UTC.
- **Requêtes lourdes** : un an pour 8 villes = environ 2,5 Mo et 25 à 35 s de réponse. D'où un délai d'attente de 180 s dans le code.
- **Plage autorisée** de l'API de prévisions archivées : du 01/01/2016 à aujourd'hui + 15 jours. Au-delà, l'API répond 400. Le code s'arrête donc à aujourd'hui.
- Les coordonnées sont recalées sur la grille du modèle : Paris (48,8566 ; 2,3522) revient en (48,89 ; 2,29). Normal.

## 3. Populations (pondération de la température)

Chaque ville pèse selon la population de son **aire d'attraction** (zonage INSEE 2020 : la ville, sa banlieue et les communes dont une part importante des actifs y travaille).

| Ville | Code de l'aire | Population 2023 |
|---|---|---|
| Paris | AAV2020-001 | 13 320 752 |
| Lyon | AAV2020-002 | 2 339 329 |
| Marseille - Aix-en-Provence | AAV2020-003 | 1 917 728 |
| Lille (partie française) | AAV2020-004 | 1 530 624 |
| Toulouse | AAV2020-005 | 1 529 112 |
| Bordeaux | AAV2020-006 | 1 426 278 |
| Nantes | AAV2020-008 | 1 050 815 |
| Strasbourg (partie française) | AAV2020-010 | 875 163 |

Source : INSEE, « Dossier complet » de chaque aire, tableau *POP T2 - Population en historique depuis 1968*, recensement 2023 (exploitation principale), géographie au 01/01/2026. URL : `https://www.insee.fr/fr/statistiques/2011101?geo=AAV2020-<code>`, consulté le 13/12/2026.

Ces 8 aires réunissent environ 24 millions d'habitants, un bon tiers de la population française. Limite à connaître : la Bretagne, le Massif central et le pourtour méditerranéen hors Marseille sont peu représentés.

## Mentions à reprendre dans le README

> Données de consommation : RTE, éCO2mix, via ODRÉ, Licence Ouverte v2.0 (Etalab), mise à jour du `<date>`.
> Données météo : [Open-Meteo.com](https://open-meteo.com/), CC BY 4.0.
