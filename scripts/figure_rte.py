"""Figure des deux README : la même prévision RTE, jugée sur deux mesures (D22).

Les quarts d'heure présents à la fois dans un instantané temps réel et dans le jeu consolidé
permettent de comparer, sans effet de saison : même prévision, mêmes heures, deux mesures.

    python scripts/figure_rte.py      -> docs/img/rte_deux_mesures.png et ..._en.png
"""

from __future__ import annotations

import matplotlib.pyplot as plt
import pandas as pd

from power_forecast.config import BRONZE_DIR, ROOT

FOLDER = ROOT / "docs" / "img"
COLORS = {"consolidée": "#f47230", "temps réel": "#4a4a4a"}
TEXTS = {
    "rte_deux_mesures.png": {
        "title": "La même prévision RTE, jugée sur deux mesures",
        "consolidée": "face à la mesure consolidée : MAPE {mape} %, biais {bias} MW",
        "temps réel": "face à la mesure temps réel : MAPE {mape} %, biais {bias} MW",
        "x": "Heure de Paris. Mêmes {n} mesures pour chaque courbe, du {a:%d/%m} au {b:%d/%m/%Y}",
        "y": "Prévision − mesure (MW)",
        "hour": "{h} h",
        "decimal": ",",
        "thousands": " ",
    },
    "rte_deux_mesures_en.png": {
        "title": "The same RTE forecast, scored against two measurements",
        "consolidée": "against the consolidated measurement: MAPE {mape}%, bias {bias} MW",
        "temps réel": "against the real-time measurement: MAPE {mape}%, bias {bias} MW",
        "x": "Hour in Paris. Same {n} readings for both lines, {a:%d %B} to {b:%d %B %Y}",
        "y": "Forecast − measurement (MW)",
        "hour": "{h}:00",
        "decimal": ".",
        "thousands": ",",
    },
}


def common_quarters() -> pd.DataFrame:
    """Quarts d'heure où les deux mesures existent, avec la prévision J-1 de RTE."""
    folder = BRONZE_DIR / "eco2mix"
    live = pd.concat(pd.read_parquet(f) for f in sorted((folder / "realtime").glob("*.parquet")))
    live = live.dropna(subset=["consommation"]).drop_duplicates("date_heure", keep="first")
    live = live[["date_heure", "consommation"]].rename(columns={"consommation": "temps réel"})

    files = sorted((folder / "definitive").glob("2026-*.parquet"))
    revised = pd.concat(pd.read_parquet(f) for f in files)
    revised = revised[revised["nature"] == "Données consolidées"].drop_duplicates("date_heure")
    revised = revised.rename(columns={"consommation": "consolidée"})

    both = live.merge(revised[["date_heure", "consolidée", "prevision_j1"]], on="date_heure")
    return both.dropna()


def draw(df: pd.DataFrame, name: str, words: dict[str, str]) -> None:
    paris = df["date_heure"].dt.tz_convert("Europe/Paris")
    fig, ax = plt.subplots(figsize=(9, 4.8), dpi=160)
    ax.axhline(0, color="#b5b5b5", linewidth=1)
    for measure, color in COLORS.items():
        error = df["prevision_j1"] - df[measure]
        mape = f"{(error.abs() / df[measure]).mean() * 100:.2f}".replace(".", words["decimal"])
        bias = f"{error.mean():+.0f}".replace("-", "−")
        label = words[measure].format(mape=mape, bias=bias)
        profile = error.groupby(paris.dt.hour).mean()
        ax.plot(profile.index, profile, color=color, linewidth=2, label=label)
        print(label)

    def thousands(value: float, _: int) -> str:
        return f"{value:,.0f}".replace(",", words["thousands"]).replace("-", "−")

    ax.set_title(words["title"], loc="left", fontsize=13, fontweight="bold", pad=46)
    ax.legend(loc="lower left", bbox_to_anchor=(-0.02, 1.0), frameon=False, fontsize=9.5)
    ax.set_xlabel(words["x"].format(n=len(df), a=paris.min(), b=paris.max()))
    ax.set_ylabel(words["y"])
    ax.set_xticks(range(0, 24, 3), [words["hour"].format(h=h) for h in range(0, 24, 3)])
    ax.set_xlim(0, 23)
    ax.yaxis.set_major_formatter(thousands)
    ax.grid(axis="y", color="#ececec", linewidth=0.8)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(length=0, colors="#666666")
    fig.tight_layout()
    fig.savefig(FOLDER / name)
    plt.close(fig)


def main() -> None:
    df = common_quarters()
    for name, words in TEXTS.items():
        draw(df, name, words)


if __name__ == "__main__":
    main()
