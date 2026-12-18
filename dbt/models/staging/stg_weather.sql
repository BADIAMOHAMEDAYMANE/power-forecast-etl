-- Météo horaire par ville et par source. Toutes les sources sont gardées : chaque modèle
-- choisit la sienne (fct_consumption_hourly : la prévision émise la veille, D15).
select
    ts_utc,
    city,
    source,
    temperature_c,
    shortwave_radiation_wm2,
    wind_speed_kmh,
    cloud_cover_pct
from {{ source('silver', 'weather_hourly') }}
