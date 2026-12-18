-- Test de masquage (règle anti-fuite, D16), sur TOUTES les cibles utilisées : on recalcule
-- les variables de consommation en ne gardant, pour chaque jour cible, que les heures
-- publiées au moment de la prévision, jusqu'à J 10:00 UTC. Si ml_features lisait une heure
-- plus récente (t - 24 h, J 11:00...), on ne retrouverait pas sa valeur : le test échoue.
-- L'heure limite est recalculée ici depuis la seule cible, sans les colonnes de ml_features :
-- J 10:00 UTC = minuit UTC du jour cible moins 14 heures.
with targets as (
    select
        ts_utc,
        date_trunc('day', ts_utc, 'UTC') - interval '14 hours' as cutoff,
        lag_48h_mw,
        lag_168h_mw,
        last_known_mw,
        prev_day_mean_mw
    from {{ ref('ml_features') }}
    where split in ('train', 'validation', 'test')
),

history as (
    select ts_utc, consumption_mw from {{ ref('fct_consumption_hourly') }}
),

-- Pour chaque heure limite, ce qui était publié : de J-1 00:00 à J 10:00 UTC (35 heures).
visible as (
    select cutoffs.cutoff, history.ts_utc, history.consumption_mw
    from (select distinct cutoff from targets) as cutoffs
    cross join lateral generate_series(
        cutoffs.cutoff - interval '34 hours', cutoffs.cutoff, interval '1 hour'
    ) as hours (ts_utc)
    inner join history on history.ts_utc = hours.ts_utc
),

recomputed as (
    select
        cutoff,
        -- la dernière valeur publiée
        (array_agg(consumption_mw order by ts_utc desc)
            filter (where consumption_mw is not null))[1] as last_known_mw,
        -- la moyenne de J-1, seulement si ses 24 heures sont connues
        case
            when count(consumption_mw) filter (where ts_utc < date_trunc('day', cutoff, 'UTC')) = 24
                then avg(consumption_mw) filter (where ts_utc < date_trunc('day', cutoff, 'UTC'))
        end as prev_day_mean_mw
    from visible
    group by cutoff
)

select t.ts_utc
from targets as t
left join recomputed as r on r.cutoff = t.cutoff
left join history as h48
    on h48.ts_utc = t.ts_utc - interval '48 hours' and h48.ts_utc <= t.cutoff
left join history as h168
    on h168.ts_utc = t.ts_utc - interval '168 hours' and h168.ts_utc <= t.cutoff
where t.lag_48h_mw is distinct from h48.consumption_mw
    or t.lag_168h_mw is distinct from h168.consumption_mw
    or t.last_known_mw is distinct from r.last_known_mw
    or round(t.prev_day_mean_mw::numeric, 3) is distinct from round(r.prev_day_mean_mw::numeric, 3)
