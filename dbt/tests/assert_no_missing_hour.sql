-- Aucune heure ne manque entre la première et la dernière heure de la table.
with bounds as (
    select min(ts_utc) as first_ts, max(ts_utc) as last_ts
    from {{ ref('fct_consumption_hourly') }}
),

expected as (
    select generate_series(first_ts, last_ts, interval '1 hour') as ts_utc
    from bounds
)

select expected.ts_utc
from expected
left join {{ ref('fct_consumption_hourly') }} as fct on fct.ts_utc = expected.ts_utc
where fct.ts_utc is null
