"""Vue 2 : le modèle en production, et ses résultats sur le test 2026 (évaluation unique)."""

import commun as c
import pandas as pd
import streamlit as st

from power_forecast.dashboard import data
from power_forecast.model.metrics import WEEKDAYS

DAY_TYPES = {"ouvre": "ouvré", "week-end": "week-end", "ferie": "férié", "pont": "pont"}

st.title("Le modèle sur le test 2026")

files = c.model_files()
test = c.test_predictions()
meta = files["meta"]
if test is None or meta is None:
    st.warning("Aucun modèle exporté : lance `make export-model`.")
    st.stop()

st.caption(
    f"Modèle **{meta['model_name']} v{meta['version']}** (alias « {meta['alias']} »), "
    f"{meta['n_trees']} arbres, réentraîné sur 2022-2025, exporté le {meta['exported_at'][:10]}. "
    f"Test : **{len(test)} heures**, du 01/01 au 17/12/2026, évaluées **une seule fois** (D21). "
    "Ces résultats sont ceux enregistrés lors de cette évaluation : le tableau de bord ne "
    "recalcule jamais le modèle."
)

# --- les trois prévisions sur tout le test ----------------------------------------------
scores = data.scores_same_hours(test)
cols = st.columns(3)
for col, row in zip(cols, scores.itertuples(index=False), strict=True):
    col.metric(f"MAPE {row[0]}", c.pct(row[1]), f"MAE {c.mw(row[2])} MW", "off", delta_arrow="off")

by_month = data.mape_by(test, "mois")
won = int((by_month["LightGBM"] < by_month["Naïf J-7"]).sum())
verdict = "tenu" if won == len(by_month) else "non tenu"
(st.success if won == len(by_month) else st.error)(
    f"Critère fixé avant le test, battre le naïf chaque mois : **{verdict}** "
    f"({won} mois sur {len(by_month)})."
)

# --- la comparaison équitable avec RTE --------------------------------------------------
st.subheader("Battre RTE ? Pas sur la même mesure")
st.markdown(
    "RTE prévoit la consommation telle qu'il la **mesure en temps réel**. La mesure "
    "**consolidée**, publiée des semaines plus tard, est plus haute de 784 MW en moyenne. "
    "La cible du test est consolidée jusqu'au 31 octobre, puis temps réel :"
)
nature = files["par_nature"]
if nature is not None:
    st.dataframe(
        pd.DataFrame(
            {
                "mesure de la cible": nature["target_nature_priority"],
                "du": pd.to_datetime(nature["du"]).dt.strftime("%d/%m"),
                "au": pd.to_datetime(nature["au"]).dt.strftime("%d/%m"),
                "heures": nature["heures"].astype(int),
                "MAPE LightGBM": nature["mape_lightgbm"].map(c.pct),
                "MAPE RTE": nature["mape_rte"].map(c.pct),
                "biais LightGBM (MW)": nature["biais_lightgbm_mw"].map(c.mw_signed),
                "biais RTE (MW)": nature["biais_rte_mw"].map(c.mw_signed),
            }
        ),
        hide_index=True,
    )
st.markdown(
    "**Sur la même mesure, RTE fait mieux.** LightGBM divise l'erreur du naïf par plus de "
    "trois, mais son avantage apparent sur RTE vient surtout de la mesure (D22)."
)

# --- profils ----------------------------------------------------------------------------
left, right = st.columns(2)
with left:
    st.markdown("**MAPE par mois**")
    st.altair_chart(c.profile_chart(by_month, "mois", c.MONTHS), width="stretch")
with right:
    st.markdown("**MAPE par heure de Paris**")
    st.altair_chart(c.profile_chart(data.mape_by(test, "heure"), "heure"), width="stretch")

with_type = test.merge(c.test_calendar(), on="ts_utc", how="left")
by_type = data.mape_by(with_type, "day_type").reindex(list(DAY_TYPES))
by_type.index = list(DAY_TYPES.values())
st.markdown("**MAPE par type de jour (%)** : les jours fériés sont le point faible du modèle.")
st.dataframe(by_type.T.map(lambda v: f"{v:.2f}".replace(".", ",")))

# --- pires jours -------------------------------------------------------------------------
worst = files["par_jour"]
if worst is not None:
    st.subheader("Les 10 pires jours")
    top = worst.nlargest(10, "mae_lightgbm")
    st.dataframe(
        pd.DataFrame(
            {
                "jour": [f"{WEEKDAYS[d.day_of_week]} {d:%d/%m}" for d in top["target_date"]],
                "type": top["type"].map(DAY_TYPES),
                "MAE LightGBM (MW)": top["mae_lightgbm"].map(c.mw),
                "MAE RTE (MW)": top["mae_rte"].map(c.mw),
                "biais (MW)": top["biais_mw"].map(c.mw_signed),
                "erreur météo (°C)": top["erreur_meteo_c"].map(
                    lambda v: f"{v:+.1f}".replace(".", ",").replace("-", "−")
                ),
            }
        ),
        hide_index=True,
    )
    st.caption(
        "Biais = prévu − réel. Erreur météo = température prévue la veille − température "
        "proche de l'observé : positive, la prévision était trop douce. Les causes, jour "
        "par jour, sont analysées dans docs/resultats.md."
    )

with st.expander("Variables du modèle"):
    st.write(", ".join(f"`{f}`" for f in meta["features"]))
