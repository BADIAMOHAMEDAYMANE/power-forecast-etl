-- Consommation nationale plausible : entre 25 000 et 100 000 MW.
-- Réel 2022-2026 : minimum 29 916 MW (dimanche 4 juin 2023, 6 h), maximum 90 252 MW
-- (6 janvier 2026, 10 h). Les heures pas encore mesurées (NULL) ne sont pas testées.
select ts_utc, consumption_mw
from {{ ref('fct_consumption_hourly') }}
where consumption_mw not between 25000 and 100000
