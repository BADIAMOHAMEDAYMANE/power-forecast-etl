-- Nouvelles sources météo (D15) : la prévision émise 24 h et 48 h avant l'heure cible.
-- Script idempotent : on peut le relancer sans risque (make db-migrate).

ALTER TABLE silver.weather_hourly DROP CONSTRAINT IF EXISTS weather_hourly_source_check;
ALTER TABLE silver.weather_hourly ADD CONSTRAINT weather_hourly_source_check CHECK (
    source IN ('archive', 'historical_forecast', 'forecast', 'previous_day1', 'previous_day2')
);
