{{ config(materialized='table') }}

-- Variables du modèle de prévision J+1 : une ligne par cible, c'est-à-dire par heure UTC
-- t à prévoir (docs/cadrage.md).
--
-- Règle anti-fuite (D16) : les 24 heures UTC de J+1 sont prévues à J 12:00 UTC. Une
-- variable n'est autorisée que si elle est connue à ce moment :
--   - le calendrier de la cible, connu à l'avance ;
--   - la température de la cible prévue la veille (previous_day1, D15) ; pour la prévision
--     du jour, la dernière prévision GFS, qui est la seule disponible à midi (D23). Seule
--     variable météo : l'archive GFS n'a le rayonnement, le vent et les nuages prévus la
--     veille qu'à partir du 19/01/2024 (D18) ;
--   - la consommation publiée jusqu'à J 10:00 UTC : retards de 48 h et de 168 h, dernière
--     valeur connue, moyenne de J-1.
-- Interdites : la consommation à t - 24 h (connue pour une partie des cibles seulement) et
-- la prévision J-1 de RTE, gardée comme référence à battre, jamais comme variable.
-- Le rôle de chaque colonne est déclaré dans _ml.yml (meta.role).
-- Deux tests vérifient la règle : assert_ml_features_known_answers et
-- assert_ml_features_masked_history.

-- Découpage dans le temps (D17), sur la date UTC de la cible, bornes incluses.
{%- set train_start = '2022-01-08' %}  {#- 7 jours d'historique pour le retard de 168 h #}
{%- set validation_start = '2025-01-01' %}
{%- set test_start = '2026-01-01' %}
{%- set test_end = '2026-12-17' %}

-- Jours cibles retirés autour du trou de l'archive GFS (vars gfs_gap_* de dbt_project.yml) :
-- le trou de previous_day2 finit 24 h après celui de previous_day1, et la moyenne sur 24 h
-- reste incomplète d'autant. Une prévision = 24 cibles : on retire des jours entiers.
{%- set gap_first_day = "(timestamptz '" ~ var('gfs_gap_start') ~ "' at time zone 'UTC')::date" %}
{%- set gap_last_day = "((timestamptz '" ~ var('gfs_gap_end') ~ "' + interval '23 hours') at time zone 'UTC')::date" %}

with hourly as (
    select * from {{ ref('fct_consumption_hourly') }}
),

daily as (
    -- Consommation moyenne de chaque jour UTC, seulement s'il est complet (24 heures).
    select
        (ts_utc at time zone 'UTC')::date as day_utc,
        avg(consumption_mw) as mean_mw
    from hourly
    group by 1
    having count(consumption_mw) = 24
),

targets as (
    select
        *,
        (ts_utc at time zone 'UTC')::date as target_date,
        -- J 12:00 UTC, J étant la veille de la cible : minuit UTC de la cible moins 12 h.
        date_trunc('day', ts_utc, 'UTC') - interval '12 hours' as issued_at_utc,
        -- Inertie thermique des bâtiments : température prévue moyenne sur les 24 heures
        -- qui finissent à t. Vide s'il manque une de ces heures.
        case
            when count(temperature_c) over last_24h = 24
                then avg(temperature_c) over last_24h
        end as temperature_mean_24h_c
    from hourly
    window last_24h as (
        order by ts_utc range between interval '23 hours' preceding and current row
    )
)

select
    -- Clé et découpage
    t.ts_utc,
    t.target_date,
    t.issued_at_utc,
    case
        when t.target_date < '{{ train_start }}' then 'warmup'
        when t.target_date between {{ gap_first_day }} and {{ gap_last_day }} then 'gfs_gap'
        when t.target_date < '{{ validation_start }}' then 'train'
        when t.target_date < '{{ test_start }}' then 'validation'
        when t.target_date <= '{{ test_end }}' then 'test'
        else 'after_test'
    end as split,

    -- Cible
    t.consumption_mw as target_mw,
    t.is_imputed as target_is_imputed,
    t.nature_priority as target_nature_priority,

    -- Référence à battre : jamais une variable
    t.rte_forecast_d1_mw as rte_forecast_mw,

    -- Variables : calendrier de la cible (heure de Paris)
    t.hour_local,
    t.day_of_week,
    t.month,
    extract(doy from t.date_local)::int as day_of_year,
    t.is_weekend,
    t.is_holiday,
    t.is_bridge,

    -- Variables : température de la cible, prévue la veille (D15)
    t.temperature_c,
    t.temperature_mean_24h_c,
    -- Contrôle de l'échéance (cadrage, section 3) : remplace temperature_c le temps d'un essai.
    t.temperature_d2_c,
    -- Traçabilité : previous_day1, ou forecast pour les lignes à prévoir (jamais une variable).
    t.temperature_source,

    -- Variables : consommation publiée à J 10:00 UTC
    lag_48h.consumption_mw as lag_48h_mw,
    lag_168h.consumption_mw as lag_168h_mw,
    last_known.consumption_mw as last_known_mw,
    prev_day.mean_mw as prev_day_mean_mw
from targets as t
left join hourly as lag_48h
    on lag_48h.ts_utc = t.ts_utc - interval '48 hours'
left join hourly as lag_168h
    on lag_168h.ts_utc = t.ts_utc - interval '168 hours'
left join hourly as last_known  -- J 10:00 UTC
    on last_known.ts_utc = t.issued_at_utc - interval '2 hours'
left join daily as prev_day  -- J-1 : la veille du jour d'émission, en UTC
    on prev_day.day_utc = t.target_date - 2
