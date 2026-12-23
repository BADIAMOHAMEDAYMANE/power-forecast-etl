"""Données du tableau de bord : requêtes et calculs, sans Streamlit (testés sans lui).

Le tableau de bord ne calcule jamais le modèle (D25). Il lit :
- la base : le réel et la prévision RTE (gold), les prévisions émises chaque jour
  (ml.predictions), la qualité du silver ;
- models/champion : les prévisions du test, figées lors de l'évaluation unique (D21) ;
- dbt/target/run_results.json : le résultat de la dernière exécution de dbt.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
from sqlalchemy import Engine, text

from power_forecast.config import ROOT
from power_forecast.model.metrics import day_type, mae, mape

MODEL_DIR = ROOT / "models" / "champion"
DBT_RESULTS = ROOT / "dbt" / "target" / "run_results.json"
PARIS = "Europe/Paris"
NATURES = {1: "temps réel", 2: "consolidée", 3: "définitive"}  # transform.clean.NATURE_PRIORITY
# Nom affiché de chaque prévision -> colonne du tableau horaire
FORECASTS = {"LightGBM": "lightgbm_mw", "RTE": "rte_mw", "Naïf J-7": "naif_mw"}
# Au-delà de ce délai après J 12:00 UTC, une prévision est « en retard » : elle a profité
# d'une météo plus récente. Le DAG réessaie jusqu'à 13:00 UTC, il reste donc à l'heure.
ON_TIME = pd.Timedelta(hours=2)
TEST_COLUMNS = {"pred_lightgbm": "lightgbm_mw", "pred_rte": "rte_mw", "pred_naif_j-7": "naif_mw"}


def _read(engine: Engine, sql: str, **params) -> pd.DataFrame:
    with engine.connect() as conn:
        return pd.read_sql(text(sql), conn, params=params)


# --- lecture -------------------------------------------------------------------------


def load_hourly(engine: Engine, start: date, end: date) -> pd.DataFrame:
    """Réel, prévision RTE et nature de la mesure, des jours UTC [start - 7, end].

    Les 7 jours en plus servent au naïf (même heure, une semaine avant).
    """
    lo = pd.Timestamp(start, tz="UTC") - pd.Timedelta(days=7)
    hi = pd.Timestamp(end, tz="UTC") + pd.Timedelta(days=1)
    return _read(
        engine,
        "select ts_utc, consumption_mw as reel_mw, rte_forecast_d1_mw as rte_mw, "
        "nature_priority from gold.fct_consumption_hourly "
        "where ts_utc >= :lo and ts_utc < :hi order by ts_utc",
        lo=lo,
        hi=hi,
    )


def load_live_predictions(engine: Engine) -> pd.DataFrame:
    """Prévisions émises chaque jour (D23). Une heure prévue deux fois : la plus récente."""
    return _read(
        engine,
        "select distinct on (ts_utc) ts_utc, target_date, issued_at_utc, predicted_at, "
        "model_name, model_version, prediction_mw, rte_forecast_at_issue_mw "
        "from ml.predictions order by ts_utc, predicted_at desc",
    )


def load_test_predictions(model_dir: Path = MODEL_DIR) -> pd.DataFrame | None:
    """Prévisions du test 2026, figées lors de l'évaluation (make export-model les copie)."""
    path = model_dir / "predictions_test.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    df["ts_utc"] = pd.to_datetime(df["ts_utc"], utc=True)
    return df.rename(columns={"target_mw": "reel_mw", **TEST_COLUMNS})


def load_model_files(model_dir: Path = MODEL_DIR) -> dict:
    """Métadonnées du modèle en production et résultats de son test, s'ils existent."""
    files = {"meta": None, "par_nature": None, "par_jour": None}
    if (model_dir / "meta.json").exists():
        files["meta"] = json.loads((model_dir / "meta.json").read_text(encoding="utf-8"))
    if (model_dir / "scores_par_nature.csv").exists():
        files["par_nature"] = pd.read_csv(model_dir / "scores_par_nature.csv")
    if (model_dir / "erreurs_par_jour.csv").exists():
        files["par_jour"] = pd.read_csv(
            model_dir / "erreurs_par_jour.csv", parse_dates=["target_date"]
        )
    return files


def load_test_calendar(engine: Engine) -> pd.DataFrame:
    """Type de jour de chaque heure du test (le calendrier ne change pas après coup)."""
    df = _read(
        engine,
        "select ts_utc, is_holiday, is_bridge, is_weekend from gold.ml_features "
        "where split = 'test'",
    )
    return df.assign(day_type=day_type(df))[["ts_utc", "day_type"]]


def load_freshness(engine: Engine) -> dict:
    """Ce que la base sait de plus récent, et quand elle l'a appris."""
    row = _read(
        engine,
        """
        select
            (select max(ts_utc) from silver.consumption_hourly
                where consumption_mw is not null) as derniere_mesure,
            (select nature_priority from silver.consumption_hourly
                where consumption_mw is not null order by ts_utc desc limit 1) as nature,
            (select max(loaded_at) from silver.consumption_hourly) as charge_conso,
            (select max(loaded_at) from silver.weather_hourly) as charge_meteo,
            (select max(predicted_at) from ml.predictions) as derniere_prevision,
            (select max(target_date) from ml.predictions) as dernier_jour_prevu
        """,
    ).iloc[0]
    return row.to_dict()


def load_quality_by_month(engine: Engine) -> pd.DataFrame:
    """Heures mesurées, imputées, et nature de la mesure, mois par mois (silver).

    Seules les heures mesurées comptent : les heures à venir, que RTE a déjà prévues,
    ont une ligne mais pas encore de consommation.
    """
    return _read(
        engine,
        """
        select date_trunc('month', ts_utc at time zone 'Europe/Paris')::date as mois,
               count(consumption_mw) as heures,
               count(*) filter (where is_imputed) as imputees,
               count(consumption_mw) filter (where nature_priority = 3) as definitive,
               count(consumption_mw) filter (where nature_priority = 2) as consolidee,
               count(consumption_mw) filter (where nature_priority = 1) as temps_reel
        from silver.consumption_hourly
        group by 1 order by 1
        """,
    )


def load_dbt_results(path: Path = DBT_RESULTS) -> tuple[pd.Timestamp | None, pd.DataFrame]:
    """Dernière exécution de dbt : une ligne par modèle, seed ou test, avec son statut."""
    if not path.exists():
        return None, pd.DataFrame(columns=["type", "nom", "statut", "echecs", "duree_s"])
    raw = json.loads(path.read_text(encoding="utf-8"))
    rows = []
    for r in raw["results"]:
        kind, _, name = r["unique_id"].split(".", 2)
        rows.append(
            {
                "type": kind,
                "nom": name.split(".")[-1] if kind != "test" else name.split(".")[0],
                "statut": r["status"],
                "echecs": r.get("failures") or 0,
                "duree_s": round(r.get("execution_time") or 0.0, 2),
            }
        )
    return pd.Timestamp(raw["metadata"]["generated_at"]), pd.DataFrame(rows)


# --- calculs -------------------------------------------------------------------------


def is_late(live: pd.DataFrame) -> pd.Series:
    """Vrai si la prévision a été calculée plus de 2 h après son heure d'émission."""
    return live["predicted_at"] > live["issued_at_utc"] + ON_TIME


def assemble(
    hourly: pd.DataFrame,
    test: pd.DataFrame | None,
    live: pd.DataFrame | None,
    start: date,
    end: date,
) -> pd.DataFrame:
    """Une ligne par heure de [start, end] : réel, LightGBM, RTE, naïf, et l'origine de
    notre prévision : « test » (rétrospective figée), « production » (émise à l'heure,
    vers J 12:00 UTC) ou « en retard » (calculée après coup, voir ON_TIME).

    Le naïf est le réel 168 heures avant. Sur une heure présente dans les deux sources,
    la table des prévisions l'emporte sur le test.
    """
    df = hourly.copy()
    week_before = df[["ts_utc", "reel_mw"]].assign(
        ts_utc=lambda d: d["ts_utc"] + pd.Timedelta(days=7)
    )
    df = df.merge(week_before.rename(columns={"reel_mw": "naif_mw"}), on="ts_utc", how="left")

    ours = []
    if test is not None:
        ours.append(test[["ts_utc", "lightgbm_mw"]].assign(origine="test"))
    if live is not None and len(live):
        ours.append(
            live[["ts_utc", "prediction_mw"]]
            .rename(columns={"prediction_mw": "lightgbm_mw"})
            .assign(origine=is_late(live).map({True: "en retard", False: "production"}))
        )
    if ours:
        both = pd.concat(ours).drop_duplicates("ts_utc", keep="last")  # le test est en premier
        df = df.merge(both, on="ts_utc", how="left")
    else:
        df = df.assign(lightgbm_mw=float("nan"), origine=None)

    lo = pd.Timestamp(start, tz="UTC")
    hi = pd.Timestamp(end, tz="UTC") + pd.Timedelta(days=1)
    df = df[(df["ts_utc"] >= lo) & (df["ts_utc"] < hi)].reset_index(drop=True)
    df["heure_paris"] = df["ts_utc"].dt.tz_convert(PARIS).dt.tz_localize(None)
    df["nature"] = df["nature_priority"].map(NATURES)
    return df


def scores_same_hours(df: pd.DataFrame, forecasts: dict[str, str] = FORECASTS) -> pd.DataFrame:
    """MAPE (%) et MAE (MW) de chaque prévision, sur les mêmes heures : celles où le réel
    et toutes les prévisions sont connus. Sinon, un modèle serait jugé sur des heures
    plus faciles qu'un autre."""
    cols = ["reel_mw", *forecasts.values()]
    known = df.dropna(subset=cols)
    rows = [
        {
            "prévision": name,
            "MAPE (%)": mape(known["reel_mw"], known[col]) if len(known) else float("nan"),
            "MAE (MW)": mae(known["reel_mw"], known[col]) if len(known) else float("nan"),
            "heures": len(known),
        }
        for name, col in forecasts.items()
    ]
    return pd.DataFrame(rows)


def mape_by(test: pd.DataFrame, by: str) -> pd.DataFrame:
    """MAPE du test par mois ou par heure de Paris (comme dans docs/resultats.md)."""
    local = test["ts_utc"].dt.tz_convert(PARIS)
    keys = {"mois": local.dt.month, "heure": local.dt.hour}
    if by not in keys and by not in test.columns:
        raise ValueError(f"Découpage inconnu : {by}")
    group = keys.get(by, test.get(by))
    out = {
        name: test.groupby(group).apply(lambda g, c=col: mape(g["reel_mw"], g[c]))
        for name, col in FORECASTS.items()
    }
    return pd.DataFrame(out).rename_axis(by)


def latest_forecast(live: pd.DataFrame | None) -> pd.DataFrame | None:
    """Les 24 heures du dernier jour prévu, ou None s'il n'y a encore aucune prévision."""
    if live is None or live.empty:
        return None
    last = live["target_date"].max()
    day = live[live["target_date"] == last].sort_values("ts_utc").reset_index(drop=True)
    day["heure_paris"] = day["ts_utc"].dt.tz_convert(PARIS).dt.tz_localize(None)
    return day


def to_long(df: pd.DataFrame, series: dict[str, str]) -> pd.DataFrame:
    """Format long pour les graphiques : heure_paris, série, MW.

    Les heures sans valeur sont gardées (MW vide) : le graphique coupe la courbe au lieu
    de relier les deux bords d'un trou par une droite inventée.
    """
    long = df.melt(
        id_vars=["heure_paris"], value_vars=list(series.values()), var_name="col", value_name="MW"
    )
    names = {col: name for name, col in series.items()}
    return long.assign(série=long["col"].map(names)).drop(columns="col")
