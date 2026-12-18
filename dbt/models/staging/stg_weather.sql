-- Météo horaire par ville. On ne garde que les prévisions archivées (D6).
select
    ts_utc,
    city,
    temperature_c,
    shortwave_radiation_wm2,
    wind_speed_kmh,
    cloud_cover_pct
from {{ source('silver', 'weather_hourly') }}
where source = 'historical_forecast'
