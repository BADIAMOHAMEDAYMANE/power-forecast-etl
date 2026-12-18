-- Chaque heure couverte par la météo doit avoir une température nationale.
-- Attrape une météo vide (mauvais filtre de source) ou une jointure de villes cassée.
-- Si stg_weather est vide, last_ts est NULL : toutes les heures remontent et le test échoue.
with last_weather as (
    select max(ts_utc) as last_ts from {{ ref('stg_weather') }}
)

select fct.ts_utc
from {{ ref('fct_consumption_hourly') }} as fct
cross join last_weather
where fct.temperature_c is null
    and (last_weather.last_ts is null or fct.ts_utc <= last_weather.last_ts)
