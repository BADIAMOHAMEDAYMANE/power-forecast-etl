"""Ce que les trois vues partagent : connexion, lectures en cache, graphiques et couleurs.

Les calculs sont dans power_forecast.dashboard.data, testés sans Streamlit.
"""

from __future__ import annotations

from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

from power_forecast.dashboard import data
from power_forecast.load.postgres import get_engine

# Couleurs : les trois premiers emplacements de la palette catégorielle de référence,
# dans un ordre fixe (validés pour le daltonisme) ; le réel, la vérité, en gris neutre.
COLORS = {"Réel": "#7a7a7a", "LightGBM": "#257de0", "RTE": "#f47230", "Naïf J-7": "#00b894"}
SERIES = {"Réel": "reel_mw", **data.FORECASTS}

# Nombres et dates à la française dans les graphiques (format d3).
FR_LOCALE = {
    "number": {"decimal": ",", "thousands": "\u202f", "grouping": [3], "currency": ["", " €"]},
    "time": {
        "dateTime": "%A %e %B %Y à %X",
        "date": "%d/%m/%Y",
        "time": "%H:%M:%S",
        "periods": ["", ""],
        "days": ["dimanche", "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi"],
        "shortDays": ["dim.", "lun.", "mar.", "mer.", "jeu.", "ven.", "sam."],
        "months": [
            "janvier",
            "février",
            "mars",
            "avril",
            "mai",
            "juin",
            "juillet",
            "août",
            "septembre",
            "octobre",
            "novembre",
            "décembre",
        ],  # fmt: skip
        "shortMonths": [
            "janv.",
            "févr.",
            "mars",
            "avr.",
            "mai",
            "juin",
            "juil.",
            "août",
            "sept.",
            "oct.",
            "nov.",
            "déc.",
        ],  # fmt: skip
    },
}
MONTHS = FR_LOCALE["time"]["shortMonths"]


def mw(x: float) -> str:
    """12345.6 -> « 12 346 »."""
    return f"{x:,.0f}".replace(",", "\u202f")


def mw_signed(x: float) -> str:
    """-318.9 -> « −319 », 108 -> « +108 »."""
    return ("+" if x >= 0 else "−") + mw(abs(x))


def pct(x: float) -> str:
    return f"{x:.2f} %".replace(".", ",")


# --- lectures en cache (10 minutes : la base change deux fois par jour) ---------------


@st.cache_resource
def engine():
    return get_engine()


@st.cache_data(ttl=600)
def hourly(start: date, end: date) -> pd.DataFrame:
    return data.load_hourly(engine(), start, end)


@st.cache_data(ttl=600)
def live_predictions() -> pd.DataFrame:
    return data.load_live_predictions(engine())


@st.cache_data(ttl=600)
def test_predictions() -> pd.DataFrame | None:
    return data.load_test_predictions()


@st.cache_data(ttl=600)
def model_files() -> dict:
    return data.load_model_files()


@st.cache_data(ttl=600)
def test_calendar() -> pd.DataFrame:
    return data.load_test_calendar(engine())


@st.cache_data(ttl=600)
def freshness() -> dict:
    return data.load_freshness(engine())


@st.cache_data(ttl=600)
def quality_by_month() -> pd.DataFrame:
    return data.load_quality_by_month(engine())


@st.cache_data(ttl=60)
def dbt_results():
    return data.load_dbt_results()


# --- graphiques ------------------------------------------------------------------------


def _color(names) -> alt.Color:
    domain = [s for s in COLORS if s in set(names)]
    return alt.Color(
        "série:N",
        scale=alt.Scale(domain=domain, range=[COLORS[s] for s in domain]),
        legend=alt.Legend(title=None, orient="top"),
    )


def hourly_chart(long: pd.DataFrame, height: int = 380) -> alt.LayerChart:
    """Courbes horaires, avec une ligne verticale et une infobulle qui suivent la souris."""
    names = [s for s in COLORS if s in set(long["série"])]
    hover = alt.selection_point(
        fields=["heure_paris"], nearest=True, on="pointerover", empty=False, clear="pointerout"
    )
    base = alt.Chart(long).encode(
        x=alt.X("heure_paris:T", title="Heure de Paris", axis=alt.Axis(format="%a %d/%m %Hh")),
        y=alt.Y("MW:Q", title="MW", scale=alt.Scale(zero=False)),
        color=_color(names),
    )
    # Une heure sans valeur coupe la courbe (pas de droite inventée au-dessus d'un trou).
    lines = base.mark_line(strokeWidth=2, invalid="break-paths-filter-domains")
    points = base.mark_point(size=60, filled=True).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0))
    )
    # Infobulle : une ligne par série, « — » quand la valeur n'existe pas (encore).
    wide = long.pivot_table(
        index="heure_paris", columns="série", values="MW", dropna=False
    ).reset_index()
    tooltip = [alt.Tooltip("heure_paris:T", title="Heure de Paris", format="%A %d/%m %H:%M")]
    for s in names:
        values = wide[s] if s in wide.columns else pd.Series(float("nan"), index=wide.index)
        wide[f"{s} (MW)"] = values.map(lambda v: "—" if pd.isna(v) else mw(v))
        tooltip.append(alt.Tooltip(field=f"{s} (MW)", type="nominal"))
    rule = (
        alt.Chart(wide)
        .mark_rule(color="#9c9c9c")
        .encode(
            x="heure_paris:T",
            opacity=alt.condition(hover, alt.value(0.7), alt.value(0)),
            tooltip=tooltip,
        )
        .add_params(hover)
    )
    return (lines + points + rule).properties(height=height).configure(locale=FR_LOCALE)


def profile_chart(table: pd.DataFrame, x_title: str, labels: list[str] | None = None):
    """MAPE par mois ou par heure : une courbe par prévision, une infobulle par point."""
    long = table.reset_index().melt(id_vars=table.index.name, var_name="série", value_name="mape")
    key = table.index.name
    axis = alt.Axis(labelExpr=_label_expr(labels)) if labels else alt.Axis()
    base = alt.Chart(long).encode(
        x=alt.X(f"{key}:O", title=x_title, axis=axis),
        y=alt.Y("mape:Q", title="MAPE (%)", scale=alt.Scale(zero=True)),
        color=_color(long["série"]),
        tooltip=[
            alt.Tooltip("série:N", title="Prévision"),
            alt.Tooltip(f"{key}:O", title=x_title),
            alt.Tooltip("mape:Q", title="MAPE (%)", format=".2f"),
        ],
    )
    chart = base.mark_line(strokeWidth=2) + base.mark_point(size=60, filled=True)
    return chart.properties(height=300).configure(locale=FR_LOCALE)


def _label_expr(labels: list[str]) -> str:
    """Étiquettes d'axe 1..n -> noms (mois)."""
    return "[" + ", ".join(f"'{s}'" for s in ["", *labels]) + "][datum.value]"
