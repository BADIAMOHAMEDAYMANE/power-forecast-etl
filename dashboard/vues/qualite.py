"""Vue 3 : fraîcheur des données, tests dbt, heures imputées et nature des mesures."""

import commun as c
import pandas as pd
import streamlit as st

from power_forecast.dashboard import data

st.title("Qualité des données")

# --- fraîcheur ---------------------------------------------------------------------------
f = c.freshness()


def paris(ts) -> str:
    if ts is None or pd.isna(ts):
        return "—"
    return f"{pd.Timestamp(ts).tz_convert(data.PARIS):%d/%m à %H:%M}"


top, bottom = st.columns(2), st.columns(2)
top[0].metric(
    "Dernière consommation mesurée",
    paris(f["derniere_mesure"]),
    data.NATURES.get(f["nature"], "—"),
    "off",
    delta_arrow="off",
    help="Heure de Paris. RTE publie le temps réel avec 16 à 36 minutes de retard.",
)
top[1].metric(
    "Dernière prévision calculée",
    paris(f["derniere_prevision"]),
    f"pour le {f['dernier_jour_prevu']:%d/%m}" if f["dernier_jour_prevu"] else None,
    "off",
    delta_arrow="off",
)
bottom[0].metric("Dernier chargement : consommation", paris(f["charge_conso"]))
bottom[1].metric("Dernier chargement : météo", paris(f["charge_meteo"]))
st.caption(
    "Le DAG du matin (06:00 UTC) recharge les 120 derniers jours ; celui de midi "
    "(12:00 UTC) prévoit le lendemain. Heures de Paris."
)

# --- tests dbt -----------------------------------------------------------------------------
st.subheader("Tests dbt")
when, results = c.dbt_results()
if when is None:
    st.info("Aucune exécution de dbt trouvée (dbt/target/run_results.json).")
else:
    tests = results[results["type"] == "test"]
    bad = tests[~tests["statut"].isin(["pass"])]
    summary = (
        f"Dernière exécution : {paris(when)}, {len(results)} étapes dont **{len(tests)} tests**."
    )
    if bad.empty:
        st.success(f"{summary} Tous les tests passent.")
    else:
        st.error(f"{summary} {len(bad)} test(s) en échec :")
        st.dataframe(bad, hide_index=True)
    st.caption(
        "Les tests vérifient la plausibilité de la consommation, l'absence d'heure "
        "manquante, la température, et la règle anti-fuite des variables du modèle. Le "
        "DAG de midi ne rejoue que les tests des variables du modèle et de ce dont elles "
        "dépendent."
    )
    with st.expander("Toutes les étapes de la dernière exécution"):
        st.dataframe(results, hide_index=True)

# --- mois par mois -------------------------------------------------------------------------
st.subheader("Heures chargées, imputées, et nature de la mesure")
q = c.quality_by_month()
st.markdown(
    f"**{int(q['imputees'].sum())} heures imputées** sur {int(q['heures'].sum())} : "
    "seuls les trous de 3 heures au plus sont interpolés (D4), et une heure imputée ne "
    "sert jamais à entraîner ni à évaluer le modèle. La nature dit quelle mesure de RTE "
    "on a : définitive, consolidée, ou temps réel (la moins fiable, remplacée dès que la "
    "consolidée paraît)."
)
st.dataframe(
    q.assign(mois=pd.to_datetime(q["mois"]).dt.strftime("%Y-%m"))
    .sort_values("mois", ascending=False)
    .rename(
        columns={
            "imputees": "imputées",
            "definitive": "définitives",
            "consolidee": "consolidées",
            "temps_reel": "temps réel",
        }
    ),
    hide_index=True,
)
