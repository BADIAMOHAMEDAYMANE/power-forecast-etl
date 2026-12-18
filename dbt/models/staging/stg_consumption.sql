-- Consommation horaire, telle que chargée par le pipeline Python.
select
    ts_utc,
    consumption_mw,
    rte_forecast_d1_mw,
    n_points,
    nature_priority,
    is_imputed
from {{ source('silver', 'consumption_hourly') }}