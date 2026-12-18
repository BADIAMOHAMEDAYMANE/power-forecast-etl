-- Moins de 0,1 % d'heures imputées : au-delà, l'interpolation cacherait un vrai problème
-- de collecte. Réel 2022-2026 : 5 heures sur 43 511 (0,01 %), une par passage à l'heure d'hiver.
select
    count(*) filter (where is_imputed) as n_imputed,
    count(*) as n_hours
from {{ ref('fct_consumption_hourly') }}
having count(*) filter (where is_imputed) > 0.001 * count(*)
