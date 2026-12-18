"""Génère le seed dbt des villes météo : dbt/seeds/dim_city.csv.

Source unique : config/cities.yaml (coordonnées et poids INSEE), déjà lu par l'extraction
météo. À relancer après toute modification de ce fichier : ainsi Python et dbt utilisent
toujours les mêmes villes et les mêmes poids.
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import pandas as pd

from power_forecast.config import load_cities

OUT = Path(__file__).resolve().parents[1] / "dbt" / "seeds" / "dim_city.csv"


def main() -> None:
    df = pd.DataFrame([asdict(city) for city in load_cities()]).rename(columns={"name": "city"})
    df.to_csv(OUT, index=False)
    print(f"{OUT.name} : {len(df)} villes, poids total {df['weight'].sum():,}")


if __name__ == "__main__":
    main()
