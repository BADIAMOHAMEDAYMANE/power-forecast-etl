"""Chargement idempotent dans PostgreSQL (couche silver).

Idempotent = relancer le pipeline sur la même période ne crée ni doublon ni changement.
"""

from __future__ import annotations

import pandas as pd
from sqlalchemy import Engine, create_engine, text

from power_forecast.config import database_url


def get_engine(test: bool = False) -> Engine:
    return create_engine(database_url(test=test), future=True)


def upsert(
    df: pd.DataFrame,
    table: str,
    key_cols: list[str],
    engine: Engine,
    priority_col: str | None = None,
) -> int:
    """Insère ou met à jour `df` dans `table` (ex. 'silver.consumption_hourly').

    TODO (semaine 1, jour 5), spécifié par tests/test_load.py :
    1. dans une transaction `with engine.begin() as conn:`, créer une table temporaire
       `CREATE TEMP TABLE tmp (LIKE <table> INCLUDING DEFAULTS) ON COMMIT DROP`, puis y écrire
       `df` avec `df.to_sql("tmp", conn, if_exists="append", index=False, method="multi")` ;
    2. INSERT INTO table (...) SELECT ... FROM tmp
       ON CONFLICT (key_cols) DO UPDATE SET col = EXCLUDED.col, ..., loaded_at = now() ;
    3. si `priority_col` est donné, ajouter :
       WHERE t.priority_col IS NULL OR EXCLUDED.priority_col >= t.priority_col
       pour qu'une donnée temps réel n'écrase jamais une donnée définitive ;
    4. renvoyer le nombre de lignes insérées ou modifiées.

    Ne JAMAIS construire le SQL avec des valeurs venant des données (f-string sur des
    valeurs) : seuls les noms de colonnes, qui viennent du code, vont dans le texte SQL.
    """
    cols = list(df.columns)
    col_list = ", ".join(cols)
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in cols if c not in key_cols)
    sql = (
        f"INSERT INTO {table} AS t ({col_list}) SELECT {col_list} FROM tmp "
        f"ON CONFLICT ({', '.join(key_cols)}) DO UPDATE SET {updates}, loaded_at = now()"
    )
    if priority_col:
        sql += f" WHERE t.{priority_col} IS NULL OR EXCLUDED.{priority_col} >= t.{priority_col}"

    with engine.begin() as conn:
        conn.execute(
            text(f"CREATE TEMP TABLE tmp (LIKE {table} INCLUDING DEFAULTS) ON COMMIT DROP")
        )
        df.to_sql("tmp", conn, if_exists="append", index=False, method="multi", chunksize=1_000)
        result = conn.execute(text(sql))
    return result.rowcount
