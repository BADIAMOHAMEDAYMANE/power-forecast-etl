-- Réponses connues, écrites À LA MAIN (cadrage, section 7) : pour quelques cibles choisies,
-- l'heure exacte où chaque retard doit lire la consommation. Les heures sont écrites en
-- dur, sans aucun calcul : une erreur de décalage dans ml_features ne peut pas se
-- recopier ici.
-- Cibles choisies : les bornes du découpage (D17), le trou GFS, les deux changements
-- d'heure de 2025, le 1er janvier, et une heure de 23:00 UTC (déjà minuit à Paris).
with expected (target, split, hour_local, ts_lag_48h, ts_lag_168h, ts_last_known, prev_day) as (
    values
        -- cible (UTC)         découpage     h. Paris  t - 48 h            t - 168 h           J 10:00 UTC         J-1
        ('2022-01-07 23:00+00'::timestamptz, 'warmup', 0, '2022-01-05 23:00+00'::timestamptz, '2021-12-31 23:00+00'::timestamptz, '2022-01-06 10:00+00'::timestamptz, '2022-01-05'::date),
        ('2022-01-08 00:00+00', 'train',      1, '2022-01-06 00:00+00', '2022-01-01 00:00+00', '2022-01-07 10:00+00', '2022-01-06'),
        ('2023-12-30 00:00+00', 'gfs_gap',    1, '2023-12-28 00:00+00', '2023-12-23 00:00+00', '2023-12-29 10:00+00', '2023-12-28'),
        ('2024-01-20 23:00+00', 'gfs_gap',    0, '2024-01-18 23:00+00', '2024-01-13 23:00+00', '2024-01-19 10:00+00', '2024-01-18'),
        ('2024-01-21 00:00+00', 'train',      1, '2024-01-19 00:00+00', '2024-01-14 00:00+00', '2024-01-20 10:00+00', '2024-01-19'),
        ('2024-12-31 23:00+00', 'train',      0, '2024-12-29 23:00+00', '2024-12-24 23:00+00', '2024-12-30 10:00+00', '2024-12-29'),
        ('2025-01-01 00:00+00', 'validation', 1, '2024-12-30 00:00+00', '2024-12-25 00:00+00', '2024-12-31 10:00+00', '2024-12-30'),
        -- passage à l'heure d'été : 01:00 UTC = 03:00 à Paris
        ('2025-03-30 01:00+00', 'validation', 3, '2025-03-28 01:00+00', '2025-03-23 01:00+00', '2025-03-29 10:00+00', '2025-03-28'),
        -- passage à l'heure d'hiver : 00:00 et 01:00 UTC sont toutes deux 02:00 à Paris
        ('2025-10-26 00:00+00', 'validation', 2, '2025-10-24 00:00+00', '2025-10-19 00:00+00', '2025-10-25 10:00+00', '2025-10-24'),
        ('2025-10-26 01:00+00', 'validation', 2, '2025-10-24 01:00+00', '2025-10-19 01:00+00', '2025-10-25 10:00+00', '2025-10-24'),
        ('2025-12-31 23:00+00', 'validation', 0, '2025-12-29 23:00+00', '2025-12-24 23:00+00', '2025-12-30 10:00+00', '2025-12-29'),
        ('2026-01-01 00:00+00', 'test',       1, '2025-12-30 00:00+00', '2025-12-25 00:00+00', '2025-12-31 10:00+00', '2025-12-30'),
        -- 23:00 UTC : la dernière consommation connue date de 37 heures
        ('2026-01-06 23:00+00', 'test',       0, '2026-01-04 23:00+00', '2025-12-30 23:00+00', '2026-01-05 10:00+00', '2026-01-04'),
        ('2026-12-17 23:00+00', 'test',       0, '2026-12-15 23:00+00', '2026-12-10 23:00+00', '2026-12-16 10:00+00', '2026-12-15'),
        ('2026-12-18 00:00+00', 'after_test', 1, '2026-12-16 00:00+00', '2026-12-11 00:00+00', '2026-12-17 10:00+00', '2026-12-16')
),

history as (
    select ts_utc, consumption_mw from {{ ref('fct_consumption_hourly') }}
),

daily as (
    select (ts_utc at time zone 'UTC')::date as day_utc, avg(consumption_mw) as mean_mw
    from history
    group by 1
    having count(consumption_mw) = 24
)

select e.target, c.check_name
from expected as e
left join {{ ref('ml_features') }} as ml on ml.ts_utc = e.target
left join history as h48 on h48.ts_utc = e.ts_lag_48h
left join history as h168 on h168.ts_utc = e.ts_lag_168h
left join history as known on known.ts_utc = e.ts_last_known
left join daily as prev on prev.day_utc = e.prev_day
cross join lateral (
    values
        ('cible absente', ml.ts_utc is null),
        ('split', ml.split is distinct from e.split),
        ('hour_local', ml.hour_local is distinct from e.hour_local),
        ('issued_at_utc', ml.issued_at_utc is distinct from e.ts_last_known + interval '2 hours'),
        ('lag_48h_mw', ml.lag_48h_mw is distinct from h48.consumption_mw),
        ('lag_168h_mw', ml.lag_168h_mw is distinct from h168.consumption_mw),
        ('last_known_mw', ml.last_known_mw is distinct from known.consumption_mw),
        ('prev_day_mean_mw',
            round(ml.prev_day_mean_mw::numeric, 3) is distinct from round(prev.mean_mw::numeric, 3))
) as c (check_name, failed)
where c.failed
