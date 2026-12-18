-- Chaque heure couverte par la météo doit avoir une température nationale (D15 :
-- prévision émise la veille). Attrape une météo vide (mauvaise source) ou une jointure de
-- villes cassée. Si previous_day1 est vide, last_ts est NULL : toutes les heures remontent.
--
-- Seule exception tolérée : le trou de l'archive GFS d'Open-Meteo, mesuré le 18/12/2026
-- (docs/sources.md). Tout autre trou fait échouer le test.
with last_weather as (
    select max(ts_utc) as last_ts
    from {{ ref('stg_weather') }}
    where source = 'previous_day1' and temperature_c is not null
)

select fct.ts_utc
from {{ ref('fct_consumption_hourly') }} as fct
cross join last_weather
where fct.temperature_c is null
    and (last_weather.last_ts is null or fct.ts_utc <= last_weather.last_ts)
    and not (
        fct.ts_utc >= '{{ var("gfs_gap_start") }}' and fct.ts_utc < '{{ var("gfs_gap_end") }}'
    )
