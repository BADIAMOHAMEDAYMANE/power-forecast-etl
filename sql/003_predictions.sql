-- Prévisions émises chaque jour à J 12:00 UTC pour les 24 heures UTC de J+1 (D23).
-- Une ligne par heure prévue et par version du modèle : relancer la prévision du jour
-- remplace la précédente, changer de modèle en ajoute une nouvelle.
-- Script idempotent : on peut le relancer sans risque (make db-migrate).

CREATE SCHEMA IF NOT EXISTS ml;

CREATE TABLE IF NOT EXISTS ml.predictions (
    ts_utc          TIMESTAMPTZ      NOT NULL,  -- heure prévue
    target_date     DATE             NOT NULL,  -- J+1, en UTC
    issued_at_utc   TIMESTAMPTZ      NOT NULL,  -- J 12:00 UTC : moment prévu de l'émission
    predicted_at    TIMESTAMPTZ      NOT NULL,  -- moment réel du calcul (relance, retard)
    model_name      TEXT             NOT NULL,
    model_version   TEXT             NOT NULL,
    prediction_mw   DOUBLE PRECISION NOT NULL CHECK (prediction_mw BETWEEN 25000 AND 100000),
    -- Prévision J-1 de RTE si elle était déjà publiée au moment du calcul, sinon NULL :
    -- mesure, jour après jour, si RTE publie avant nous (cadrage, section 5).
    rte_forecast_at_issue_mw DOUBLE PRECISION,
    loaded_at       TIMESTAMPTZ      NOT NULL DEFAULT now(),
    PRIMARY KEY (ts_utc, model_name, model_version)
);
