"""Vue 1 : le réel, notre prévision et celle de RTE, sur la période choisie."""

from datetime import date, timedelta

import commun as c
import pandas as pd
import streamlit as st

from power_forecast.dashboard import data
from power_forecast.model.metrics import WEEKDAYS

st.title("Consommation électrique française : réel, notre prévision, RTE")
st.caption(
    "Chaque jour à 12:00 UTC, le modèle prévoit les 24 heures UTC du lendemain, avec "
    "uniquement ce qui est connu à ce moment-là. Il est comparé à la prévision J-1 de RTE."
)

live = c.live_predictions()
test = c.test_predictions()

# --- la dernière prévision émise -------------------------------------------------------
day = data.latest_forecast(live)
if day is None:
    st.info(
        "Aucune prévision émise pour l'instant : le DAG `power_forecast_predict` tourne "
        "chaque jour à 12:00 UTC (ou `make predict`)."
    )
else:
    target = pd.Timestamp(day["target_date"].iloc[0])
    peak = day.loc[day["prediction_mw"].idxmax()]
    issued = pd.Timestamp(day["predicted_at"].max()).tz_convert(data.PARIS)
    st.subheader(f"Dernière prévision : {WEEKDAYS[target.day_of_week]} {target:%d/%m/%Y}")
    n_rte = int(day["rte_forecast_at_issue_mw"].notna().sum())
    cols = st.columns(3)
    cols[0].metric("Moyenne prévue (MW)", c.mw(day["prediction_mw"].mean()))
    cols[1].metric(
        "Pointe prévue (MW)",
        c.mw(peak["prediction_mw"]),
        f"à {peak['heure_paris']:%H} h, heure de Paris",
        "off",
        delta_arrow="off",
    )
    cols[2].metric(
        "RTE déjà publié",
        f"{n_rte} h / {len(day)}",
        help="Mesure, jour après jour, si RTE publie sa prévision J-1 avant nous (cadrage, §5).",
    )
    first = day.iloc[0]
    late = bool(data.is_late(day).any())
    st.caption(
        f"Calculée le {issued:%d/%m à %H:%M} (heure de Paris), modèle "
        f"{first['model_name']} v{first['model_version']}."
        + (" **En retard** : elle aurait dû l'être la veille à 12:00 UTC." if late else "")
    )

# --- période ---------------------------------------------------------------------------
last_day = date.today()
if day is not None:
    last_day = max(last_day, day["target_date"].iloc[0])
first_day = date(2026, 1, 1)  # début du test : aucune prévision avant
chosen = st.date_input(
    "Période (jours UTC)",
    value=(last_day - timedelta(days=13), last_day),
    min_value=first_day,
    max_value=last_day,
    format="DD/MM/YYYY",
)
if not isinstance(chosen, tuple) or len(chosen) != 2:
    st.stop()  # l'utilisateur n'a choisi que le premier jour
start, end = chosen

df = data.assemble(c.hourly(start, end), test, live, start, end)
scores = data.scores_same_hours(df)

# --- scores sur la période -----------------------------------------------------------
n = int(scores["heures"].iloc[0])
if n == 0:
    st.info("Pas encore de consommation mesurée sur cette période : rien à comparer.")
else:
    cols = st.columns(3)
    for col, row in zip(cols, scores.itertuples(index=False), strict=True):
        col.metric(
            f"MAPE {row[0]}", c.pct(row[1]), f"MAE {c.mw(row[2])} MW", "off", delta_arrow="off"
        )
    origins = df.dropna(subset=["lightgbm_mw"])["origine"].value_counts()
    real_time = int((df.dropna(subset=["reel_mw"])["nature"] == "temps réel").sum())
    notes = [f"Sur les **{n} heures** où le réel et les trois prévisions sont connus."]
    if origins.get("test", 0):
        notes.append(
            f"{origins['test']} h de notre prévision viennent du **test** : rétrospective figée "
            "lors de l'évaluation unique, avec le modèle final."
        )
    if origins.get("production", 0):
        notes.append(f"{origins['production']} h ont été **émises à l'heure**, vers 12:00 UTC.")
    if origins.get("en retard", 0):
        notes.append(
            f"{origins['en retard']} h ont été calculées **en retard**, avec une météo plus "
            "récente que celle de midi : ce ne sont pas de vraies prévisions de la veille."
        )
    if real_time:
        notes.append(
            f"Le réel est la mesure **temps réel** sur {real_time} h : la mesure consolidée, "
            "publiée plus tard, est plus haute d'environ 0,8 GW. RTE vise la mesure temps "
            "réel, notre modèle a appris sur la consolidée (D22)."
        )
    st.caption(" ".join(notes))

# --- graphique --------------------------------------------------------------------------
show_naive = st.toggle("Afficher le naïf (même heure, une semaine avant)", value=False)
series = {k: v for k, v in c.SERIES.items() if show_naive or k != "Naïf J-7"}
st.altair_chart(c.hourly_chart(data.to_long(df, series)), width="stretch")

with st.expander("Voir les données horaires"):
    table = df[["heure_paris", "reel_mw", "lightgbm_mw", "rte_mw", "naif_mw", "origine", "nature"]]
    st.dataframe(
        table.rename(
            columns={
                "heure_paris": "heure de Paris",
                "reel_mw": "réel (MW)",
                "lightgbm_mw": "LightGBM (MW)",
                "rte_mw": "RTE (MW)",
                "naif_mw": "naïf J-7 (MW)",
                "nature": "mesure du réel",
            }
        ),
        hide_index=True,
    )
