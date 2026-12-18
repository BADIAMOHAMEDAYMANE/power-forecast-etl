-- Table de faits : une ligne par heure UTC, avec consommation, prévision RTE,
-- météo nationale pondérée et calendrier (jour local de Paris).
--
-- Météo (D15) : la prévision émise 24 h avant l'heure (previous_day1), comme celle dont
-- le modèle disposera en production. Deux températures en plus, pour l'analyse :
--   temperature_d2_c : prévue 48 h avant (contrôle de robustesse du cadrage) ;
--   temperature_hf_c : historical_forecast, presque de l'observé (mesure de l'optimisme).

with weather as (
    select
        w.ts_utc,
        w.source,
        w.temperature_c,
        w.shortwave_radiation_wm2,
        w.wind_speed_kmh,
        w.cloud_cover_pct,
        c.weight
    from {{ ref('stg_weather') }} as w
    inner join {{ ref('dim_city') }} as c on c.city = w.city
    where w.source in ('previous_day1', 'previous_day2', 'historical_forecast')
),

weather_national as (
    select
        ts_utc,
        {{ national_avg('temperature_c', 'previous_day1') }} as temperature_c,
        {{ national_avg('shortwave_radiation_wm2', 'previous_day1') }} as shortwave_radiation_wm2,
        {{ national_avg('wind_speed_kmh', 'previous_day1') }} as wind_speed_kmh,
        {{ national_avg('cloud_cover_pct', 'previous_day1') }} as cloud_cover_pct,
        count(*) filter (
            where source = 'previous_day1' and temperature_c is not null
        ) as n_cities,
        {{ national_avg('temperature_c', 'previous_day2') }} as temperature_d2_c,
        {{ national_avg('temperature_c', 'historical_forecast') }} as temperature_hf_c
    from weather
    group by ts_utc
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
    weather.shortwave_radiation_wm2,
    weather.wind_speed_kmh,
    weather.cloud_cover_pct,
    coalesce(weather.n_cities, 0) as n_cities,
    weather.temperature_d2_c,
    weather.temperature_hf_c,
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
