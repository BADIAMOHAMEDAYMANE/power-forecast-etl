# Résultats

Protocole : [cadrage](cadrage.md). Chaque chiffre vient d'un run MLflow (`make train`, puis `make mlflow-ui`, expérience `prevision_j1`).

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
- **La cause du biais n'est pas établie** : différence de périmètre entre la consommation publiée et la prévision, ou effet d'usages récents (autoconsommation solaire, recharge, heures creuses). À documenter avant de conclure.

### Ce que ces chiffres ne disent pas encore

- C'est la **validation** : elle a servi à choisir les variables et le nombre d'arbres. Le chiffre qui compte est celui du **test 2026**, calculé une seule fois, à la fin, après réentraînement sur 2022-2025.
- L'heure de publication de la prévision RTE n'est pas mesurée (cadrage, section 5).
