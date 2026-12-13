-- Couche silver : données nettoyées, au pas horaire, en UTC.
-- Script idempotent (IF NOT EXISTS) : on peut le relancer sans risque.

CREATE SCHEMA IF NOT EXISTS silver;

-- Consommation nationale (éCO2mix), une ligne par heure UTC.
CREATE TABLE IF NOT EXISTS silver.consumption_hourly (
    ts_utc              timestamptz PRIMARY KEY,
    consumption_mw      double precision,          -- puissance moyenne sur l'heure (MW)
    rte_forecast_d1_mw  double precision,          -- prévision J-1 publiée par RTE (référence)
    n_points            smallint    NOT NULL,      -- nb de mesures infra-horaires utilisées
    nature_priority     smallint,                  -- 3 définitive, 2 consolidée, 1 temps réel
    is_imputed          boolean     NOT NULL DEFAULT false,
    loaded_at           timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT consumption_positive CHECK (consumption_mw IS NULL OR consumption_mw > 0)
);

-- Météo par ville (Open-Meteo), une ligne par heure UTC, ville et source.
CREATE TABLE IF NOT EXISTS silver.weather_hourly (
    ts_utc                   timestamptz NOT NULL,
    city                     text        NOT NULL,
    source                   text        NOT NULL
        CHECK (source IN ('archive', 'historical_forecast', 'forecast')),
    temperature_c            double precision,
    shortwave_radiation_wm2  double precision,
    wind_speed_kmh           double precision,
    cloud_cover_pct          double precision,
    loaded_at                timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (ts_utc, city, source)
);
