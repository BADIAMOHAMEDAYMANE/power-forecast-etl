-- Table de faits : une ligne par heure UTC, avec consommation, prévision RTE,
-- température nationale pondérée et calendrier (jour local de Paris).

with weather_national as (
    -- Température « nationale » : moyenne des 8 villes pondérée par leur population.
    -- Si une ville manque à une heure, elle sort de la somme ET du dénominateur.
    select
        w.ts_utc,
        sum(w.temperature_c * c.weight) / sum(c.weight) as temperature_c,
        count(*) as n_cities
    from {{ ref('stg_weather') }} as w
    inner join {{ ref('dim_city') }} as c on c.city = w.city
    where w.temperature_c is not null
    group by w.ts_utc
)

select
    cons.ts_utc,
    (cons.ts_utc at time zone 'Europe/Paris')::date as date_local,
    extract(hour from cons.ts_utc at time zone 'Europe/Paris')::int as hour_local,
    cons.consumption_mw,
    cons.rte_forecast_d1_mw,
    cons.is_imputed,
    cons.nature_priority,
    weather.temperature_c,
    weather.n_cities,
    cal.day_of_week,
    cal.month,
    cal.is_weekend,
    cal.is_holiday,
    cal.is_bridge
from {{ ref('stg_consumption') }} as cons
left join weather_national as weather
    on weather.ts_utc = cons.ts_utc
left join {{ ref('dim_date') }} as cal
    on cal.date_day = (cons.ts_utc at time zone 'Europe/Paris')::date
