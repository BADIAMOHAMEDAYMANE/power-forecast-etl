"""Tableau de bord du projet (D25) : streamlit run dashboard/app.py (ou make dashboard)."""

import streamlit as st

st.set_page_config(page_title="Prévision de consommation J+1", page_icon="⚡", layout="wide")

pages = [
    st.Page("vues/previsions.py", title="Prévisions", icon=":material/show_chart:", default=True),
    st.Page("vues/modele.py", title="Modèle : test 2026", icon=":material/model_training:"),
    st.Page("vues/qualite.py", title="Qualité des données", icon=":material/fact_check:"),
]
st.navigation(pages).run()
