# Résultats

Protocole : [cadrage](cadrage.md). Chaque chiffre vient d'un run MLflow (`make train` pour la validation, `make evaluate` pour le test, puis `make mlflow-ui`, expérience `prevision_j1`).

## Test 2026 (19/12/2026)

Évaluation **unique**, avec un protocole fixé avant d'ouvrir le test (D21). Le nombre d'arbres vient de l'arrêt anticipé en validation (6 408). Le modèle est réentraîné sur 2022-2025 (34 364 heures), puis scoré sur les **8 423 heures** du 01/01 au 17/12/2026, les mêmes pour les trois modèles. La seule heure exclue est l'heure perdue du passage à l'heure d'hiver (25/10/2026).

| Modèle | MAPE | MAE (MW) |
|---|---|---|
| Naïf : même heure, J-7 | 6,41 % | 3 391 |
| Prévision J-1 de RTE | 2,76 % | 1 388 |
| **LightGBM** | **1,95 %** | **1 020** |

- **Critère fixé avant le test : battre le naïf chaque mois. Tenu, 12 mois sur 12.**
- Validation 2,00 %, test 1,95 % : le choix du nombre d'arbres en validation n'a pas rendu le modèle trop optimiste.
- Le modèle enregistré (`prevision_j1_lightgbm`, alias `champion`) redonne exactement ces prévisions une fois rechargé.

### Battre RTE ? Pas sur la même mesure

Sur le tableau ci-dessus, LightGBM bat RTE. Mais ce n'est pas une comparaison équitable. **RTE prévoit la consommation telle qu'il la mesure en temps réel.** La consommation *consolidée*, publiée des semaines plus tard, est plus haute : **+784 MW en moyenne**, mesuré sur les mêmes quarts d'heure de septembre-octobre 2026. L'écart atteint +2 400 MW à 13 h et +1 160 MW à minuit. Ce profil est très proche de celui du « biais » de RTE trouvé en validation ([sources](sources.md), piège 8). La cible du test est consolidée jusqu'au 31 octobre, puis temps réel :

| Mesure de la cible | Période | Heures | LightGBM | RTE | Biais LightGBM | Biais RTE |
|---|---|---|---|---|---|---|
| consolidée | 01/01 → 31/10 | 7 294 | **1,87 %** | 2,96 % | −319 MW | −1 153 MW |
| temps réel | 31/10 → 17/12 | 1 129 | 2,47 % | **1,44 %** | +108 MW | +204 MW |

- Face à la consolidée, RTE paraît trop bas de 1,15 GW. Face à la mesure qu'il vise, son biais tombe à +0,2 GW.
- LightGBM, qui se recale sur la dernière consommation connue, a peu de biais sur les deux mesures.
- **Sur la même mesure, RTE fait mieux : 1,44 % contre 2,47 %.** Ces deux mois ne représentent pas toute l'année : l'écart exact peut dépendre de la saison.
- **L'effet de la mesure, lui, ne dépend pas de la saison.** Vérifié le 23/12/2026 sans effet de saison, sur les mêmes 2 928 mesures de septembre-octobre : la même prévision RTE fait 2,14 % d'erreur face à la consolidée (biais −606 MW), et 1,45 % face à la temps réel (+178 MW). Figure : `python scripts/figure_rte.py`.

**Conclusion : LightGBM divise l'erreur du naïf par plus de trois, mais il ne bat pas RTE.** RTE dispose d'une meilleure météo et de bien plus de données. Désormais, les prévisions RTE sont comparées à la même mesure (D22).

### Mois par mois (MAPE, %)

| | jan | fév | mar | avr | mai | juin | juil | août | sep | oct | nov* | déc* |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Naïf | 10,17 | 8,64 | 6,72 | 9,71 | 5,38 | 5,35 | 5,15 | 3,48 | 2,08 | 4,52 | 8,76 | 7,83 |
| RTE | **2,08** | 2,62 | 3,08 | 3,62 | 3,98 | 3,67 | 3,06 | 2,91 | 2,43 | 2,17 | **1,32** | **1,64** |
| LightGBM | 2,55 | **1,95** | **2,76** | **1,92** | **1,94** | **1,71** | **1,71** | **1,49** | **1,13** | **1,55** | 2,35 | 2,69 |

\* cible temps réel, jusqu'au 17/12. RTE gagne en janvier, mois d'hiver (comme en validation), puis en novembre et en décembre, où il est enfin jugé sur sa mesure.

### Par type de jour et par heure (MAPE, %)

| | ouvré | week-end | férié | pont |
|---|---|---|---|---|
| Heures | 5 761 | 2 351 | 239 | 72 |
| Naïf | 6,09 | 6,49 | 13,05 | 7,05 |
| RTE | 2,61 | 3,06 | **3,43** | 2,39 |
| LightGBM | **1,86** | **1,98** | 3,90 | **1,71** |

- **Les jours fériés sont le point faible.** Il y en a 10 en 2026. LightGBM fait mieux que RTE sur 6, aussi bien le 1er janvier, et moins bien sur 3 : les deux fériés tombés un week-end (15/08 et 01/11, sous-estimés) et le 11/11, un mercredi (surestimé de 5,8 GW). `is_holiday` ne pèse que 0,6 % du gain : avec une quarantaine de fériés dans l'entraînement, le modèle apprend mal leur effet, qui dépend du jour de la semaine.
- Par heure, LightGBM reste entre 1,8 et 2,4 %. RTE fait mieux à 4 h-5 h, 7 h-8 h, 19 h et 22 h-23 h ; les heures de 5 h à 8 h et 19 h sont celles où l'écart entre les deux mesures est faible ou négatif.
- **Importance des variables (gain)** : dernière consommation connue 46 %, consommation à t - 168 h 19 %, à t - 48 h 17 %, température moyenne sur 24 h 7,0 %, heure 3,9 %, jour de la semaine 2,9 %, température de l'heure 1,5 %.

### Les 10 pires jours et leurs causes

MAE journalière de LightGBM (cadrage, section 6). Le biais vaut prévu − réel. L'erreur météo vaut la température prévue la veille − la température proche de l'observé (`historical_forecast`) : un nombre positif signifie une prévision trop douce. Sur toute l'année, cette erreur moyenne vaut +0,07 °C par jour (écart-type 0,76 °C) ; elle ne dépasse 2 °C que 4 jours.

| Jour | Type | LightGBM (MW) | RTE (MW) | Biais | Erreur météo | Cause probable |
|---|---|---|---|---|---|---|
| mer 11/11 | férié | 5 841 | 740 | +5 841 | −0,4 °C | férié en semaine : le modèle n'applique qu'une partie de la baisse |
| dim 15/03 | week-end | 4 411 | 2 324 | −4 411 | +0,6 °C | nuit et matin plus froids que prévu (+1,5 °C) ; RTE se trompe aussi |
| lun 14/12 | ouvré | 3 896 | 914 | +3 896 | −1,4 °C | prévision trop froide, jusqu'à −2 °C le soir |
| jeu 08/01 | ouvré | 3 714 | 1 792 | +3 714 | −0,9 °C | fin de la vague de froid : le modèle reste accroché à la dernière consommation connue (88 GW, deux jours après le record du 6 janvier) |
| lun 07/12 | ouvré | 3 491 | 2 790 | −3 480 | **+2,7 °C** | prévision trop douce, un des 4 jours au-delà de 2 °C ; RTE se trompe aussi |
| mar 20/01 | ouvré | 3 208 | 1 596 | −3 208 | +1,6 °C | prévision trop douce |
| mar 08/12 | ouvré | 3 196 | 1 397 | −3 190 | **+2,8 °C** | même épisode que le 07/12 |
| mer 21/01 | ouvré | 3 093 | 1 537 | −3 093 | +0,3 °C | non expliquée : la consommation reste au niveau de la semaine précédente, et le naïf fait mieux |
| jeu 22/01 | ouvré | 3 030 | 1 290 | −3 030 | −0,1 °C | idem |
| dim 01/11 | férié | 2 820 | 581 | −2 555 | +1,2 °C | férié un dimanche : le modèle cumule la baisse du dimanche et celle du férié |

En résumé :
- **la météo prévue** explique 4 à 5 jours ;
- **les jours fériés** en expliquent 2 ;
- **l'inertie après une vague de froid** en explique 1 ;
- **2 restent sans explication.**

Fichier complet : `erreurs_par_jour.csv`, dans le run `test_lightgbm`.

### Pistes, à valider sur une nouvelle période

Le test est maintenant ouvert : l'utiliser pour améliorer le modèle reviendrait à choisir le modèle sur le test. Ces pistes devront donc être jugées sur des données nouvelles (2027) :
- distinguer un férié en semaine d'un férié le week-end, ou donner un effet propre à chaque férié ;
- réduire l'erreur météo, la première cause des grosses erreurs : moyenne de plusieurs modèles, plus de villes ;
- suivre en production le biais selon la nature de la mesure (D22).

### Limites

- L'heure de publication de la prévision RTE n'est toujours pas mesurée (cadrage, section 5). Si RTE la publie après 12:00 UTC, il dispose de plus d'information que nous.
- L'erreur météo est mesurée avec `historical_forecast`, faute d'avoir chargé `archive`. C'est une série proche de l'observé, mais calculée avec d'autres modèles que GFS.
- La vue « selon la mesure de la cible » a été ajoutée **après** la première ouverture du test, pour l'analyse. Elle ne change ni le modèle ni ses scores.

## Validation 2025 (18/12/2026)

Entraînement : 08/01/2022 → 31/12/2024, sans le trou GFS, soit 25 605 heures. Validation : les **8 759 heures de 2025** où la consommation est connue, non interpolée, et où RTE a publié sa prévision. Ce sont les mêmes heures pour tous les modèles. La seule heure exclue est le 26/10/2025 à 00:00 UTC : la première heure de 2 h du passage à l'heure d'hiver, absente d'eCO2mix chaque année ([sources.md](sources.md), anomalie 3). C'est pourquoi la colonne n vaut 364 à 2 h dans `scores_par_heure.csv`.

| Modèle | Question posée | MAPE | MAE (MW) | Arbres |
|---|---|---|---|---|
| Naïf : même heure, J-7 | plancher | 6,43 % | 3 461 | |
| Prévision J-1 de RTE | référence professionnelle | 2,81 % | 1 395 | |
| **LightGBM** | modèle de référence, toutes les variables | **2,00 %** | **1 058** | 6 408 |
| LightGBM sans la moyenne sur 24 h | que rapporte l'inertie thermique ? | 2,06 % | 1 088 | 3 874 |
| LightGBM, température prévue l'avant-veille, sans moyenne | effet de l'échéance météo | 2,06 % | 1 085 | 2 144 |
| LightGBM sans 2022 | 2022 est d'avant la sobriété | 2,12 % | 1 122 | 6 061 |

Deux exécutions successives donnent exactement les mêmes chiffres (`deterministic=True`, graine fixée).

### Ce que les essais disent

- **L'approximation de l'échéance ne pèse pas (contrôle du cadrage, section 3).** Remplacer la température prévue 24 h avant par celle prévue 48 h avant ne change pas le score : 2,059 % contre 2,059 %. Une échéance de 12 à 36 h au lieu de 24 h ne changera donc pas grand-chose.
- **On garde 2022.** Sans elle, le score se dégrade : 2,12 % contre 2,00 %. Avoir plus d'années compte davantage que l'écart de niveau d'avant la sobriété, que les variables de consommation récente absorbent.
- **On garde la moyenne sur 24 h** : 2,06 % → 2,00 %.
- **Importance des variables (gain)** : dernière consommation connue 43 %, consommation à t - 168 h 22 %, à t - 48 h 17 %, température moyenne sur 24 h 6,5 %, heure 3,9 %, jour de la semaine 2,8 %, température de l'heure 1,4 %. Le reste est sous 1,2 %.
- **Le nombre d'arbres compte peu.** La MAPE de validation ne gagne plus que 0,03 point après 2 000 arbres. L'arrêt anticipé, choisi sur la validation, ne rend donc ce score que très légèrement optimiste.

### LightGBM, naïf et RTE, mois par mois (MAPE, %)

| | jan | fév | mar | avr | mai | juin | juil | août | sep | oct | nov | déc |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Naïf | 10,24 | 8,21 | 12,34 | 6,17 | 5,50 | 3,65 | 4,73 | 3,81 | 2,40 | 2,90 | 9,35 | 7,91 |
| RTE | **2,23** | **2,21** | 2,31 | 3,58 | 4,27 | 2,72 | 2,65 | 2,84 | 2,86 | 2,84 | 2,82 | 2,39 |
| LightGBM | 3,15 | 3,18 | **2,07** | **1,92** | **1,70** | **1,29** | **2,02** | **1,47** | **1,28** | **1,32** | **2,45** | **2,18** |

LightGBM bat le naïf **12 mois sur 12**, le critère fixé pour le test. Il bat RTE 10 mois sur 12, mais **pas en janvier ni en février** : l'hiver, la température pèse le plus, et RTE dispose d'une bien meilleure météo que la prévision GFS de 8 villes.

### Par type de jour (MAPE, %)

| | ouvré | week-end | férié | pont |
|---|---|---|---|---|
| Heures | 5 904 | 2 471 | 264 | 120 |
| Naïf | 5,87 | 7,12 | 10,81 | 10,19 |
| RTE | 2,58 | 3,07 | 5,56 | 2,75 |
| LightGBM | **1,89** | **2,10** | **3,26** | **2,29** |

### Pourquoi RTE fait moins bien que prévu

Avant de croire à ce résultat, nous avons cherché une erreur de notre côté.

- **Pas de décalage horaire.** Décaler la prévision RTE d'une heure fait monter son erreur : 3,21 % avec une heure de plus, 5,20 % avec une heure de moins, contre 2,81 % sans décalage.
- **Un biais systématique.** Sur nos données, la prévision J-1 de RTE est en dessous de la consommation publiée : −574 MW en moyenne en 2022, puis **environ −1 000 MW chaque année depuis 2023**. Le biais atteint −2 100 MW à minuit et entre 13 h et 16 h (heure de Paris). C'est à ces heures que RTE fait 4 à 4,5 % d'erreur.
- Aux heures où RTE n'a presque pas de biais (5 h, 8 h-9 h, 22 h-23 h), **RTE fait mieux que LightGBM**. Notre avantage vient surtout de ce biais, que LightGBM corrige en partant de la dernière consommation connue.
- **Cause trouvée le 19/12/2026 : ce n'est pas un biais de RTE.** RTE prévoit la consommation temps réel, alors que la validation le juge sur la consommation définitive, plus haute. Voir « Battre RTE ? Pas sur la même mesure » dans la partie test.

C'est la **validation** : elle a servi à choisir les variables et le nombre d'arbres. Le chiffre qui compte est celui du test 2026, plus haut.
