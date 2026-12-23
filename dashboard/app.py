"""Tableau de bord du projet (D25) : streamlit run dashboard/app.py (ou make dashboard)."""

import streamlit as st
from sqlalchemy.exc import OperationalError

st.set_page_config(page_title="Prévision de consommation J+1", page_icon="⚡", layout="wide")

pages = [
    st.Page("vues/previsions.py", title="Prévisions", icon=":material/show_chart:", default=True),
    st.Page("vues/modele.py", title="Modèle : test 2026", icon=":material/model_training:"),
    st.Page("vues/qualite.py", title="Qualité des données", icon=":material/fact_check:"),
]
page = st.navigation(pages)
try:
    page.run()
except OperationalError as error:
    # Base éteinte ou injoignable : dire quoi faire, plutôt qu'une trace de cent lignes.
    st.error("**PostgreSQL ne répond pas.** Le tableau de bord n'a rien à afficher sans la base.")
    st.markdown(
        "1. Ouvre **Docker Desktop** et attends qu'il soit démarré.\n"
        "2. Lance `make db-up` dans un terminal.\n"
        "3. Recharge cette page."
    )
    with st.expander("Détail technique"):
        st.code(str(error.orig).splitlines()[0])
