"""Génère le seed dbt des jours fériés : dbt/seeds/holidays_fr.csv.

À relancer seulement pour étendre la période (YEARS). Le CSV produit est commité.
Source : bibliothèque `holidays`, France métropolitaine (11 jours fériés par an ;
l'Alsace-Moselle en a 2 de plus, ignorés ici car on prévoit une consommation nationale).
"""

from __future__ import annotations

from pathlib import Path

import holidays
import pandas as pd

YEARS = range(2022, 2028)
OUT = Path(__file__).resolve().parents[1] / "dbt" / "seeds" / "holidays_fr.csv"


def main() -> None:
    fr = holidays.FR(years=YEARS)
    df = pd.DataFrame(sorted(fr.items()), columns=["holiday_date", "holiday_name"])
    df.to_csv(OUT, index=False)
    print(f"{OUT.name} : {len(df)} jours fériés, {min(YEARS)} → {max(YEARS)}")


if __name__ == "__main__":
    main()
