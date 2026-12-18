-- Test singulier : chaque année du calendrier doit compter 11 jours fériés (métropole).
-- Un test dbt échoue s'il renvoie au moins une ligne : ici, les années en défaut.
select year, count(*) filter (where is_holiday) as n_holidays
from {{ ref('dim_date') }}
group by year
having count(*) filter (where is_holiday) <> 11