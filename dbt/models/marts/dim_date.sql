-- Calendrier : une ligne par jour LOCAL (heure de Paris), avec jours fériés et ponts.
-- Les jours fériés sont des jours locaux : la jointure avec les données horaires (UTC)
-- se fera sur (ts_utc at time zone 'Europe/Paris')::date.

with days as (
    select d::date as date_day
    from generate_series('2022-01-01'::date, '2027-12-31'::date, interval '1 day') as d
),

calendar as (
    select
        days.date_day,
        extract(year from days.date_day)::int as year,
        extract(month from days.date_day)::int as month,
        extract(isodow from days.date_day)::int as day_of_week,  -- ✅ 1 = lundi ... 7 = dimanche
        extract(isodow from days.date_day) in (6, 7) as is_weekend,
        holidays.holiday_date is not null as is_holiday,
        holidays.holiday_name
    from days
    left join {{ ref('holidays_fr') }} as holidays
        on holidays.holiday_date = days.date_day
)

select
    *,
    -- Pont : lundi avant un mardi férié, ou vendredi après un jeudi férié.
    not is_weekend
    and not is_holiday
    and (
        (day_of_week = 1 and coalesce(lead(is_holiday) over (order by date_day), false))
        or (day_of_week = 5 and coalesce(lag(is_holiday) over (order by date_day), false))
    ) as is_bridge
from calendar