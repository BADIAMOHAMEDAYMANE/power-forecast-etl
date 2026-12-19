"""Tests des métriques et du contrat des variables (sans base, sans LightGBM)."""

from __future__ import annotations

import pandas as pd
import pytest

from power_forecast.model.features import (
    BENCHMARK,
    FEATURES,
    TARGET,
    VARIANTS,
    check_features,
    column_roles,
    evaluable,
    trainable,
)
from power_forecast.model.metrics import daily_errors, day_type, mae, mape, months_won, scores

# --- métriques ---------------------------------------------------------------------------


def test_mape_and_mae():
    # 10 % d'erreur sur chaque heure, 10 et 20 MW d'écart
    assert mape([100, 200], [110, 180]) == pytest.approx(10.0)
    assert mae([100, 200], [110, 180]) == pytest.approx(15.0)


def test_day_type_holiday_wins_over_weekend():
    flags = pd.DataFrame(
        {
            "is_holiday": [True, False, False, False],
            "is_bridge": [False, True, False, False],
            "is_weekend": [True, False, True, False],
        }
    )
    assert day_type(flags).tolist() == ["ferie", "pont", "week-end", "ouvre"]


def test_scores_by_group():
    df = pd.DataFrame({"h": [0, 0, 1], "y": [100.0, 200.0, 50.0], "p": [110.0, 200.0, 40.0]})
    table = scores(df, "p", "y", by="h")
    assert table.loc[0, "mape"] == pytest.approx(5.0)
    assert table.loc[1, "mae"] == pytest.approx(10.0)
    assert table["n"].tolist() == [2, 1]


def test_months_won_counts_strictly_better_months():
    df = pd.DataFrame(
        {
            "month": [1, 1, 2, 3],
            "y": [100.0, 100.0, 100.0, 100.0],
            "a": [101.0, 101.0, 105.0, 102.0],  # mois 1 : 1 %, mois 2 : 5 %, mois 3 : 2 %
            "b": [102.0, 102.0, 103.0, 102.0],  # mois 1 : 2 %, mois 2 : 3 %, mois 3 : 2 %
        }
    )
    assert months_won(df, "a", "b", "y") == (1, 3)  # une égalité ne compte pas


def test_daily_errors_one_row_per_forecast_day():
    df = pd.DataFrame(
        {
            "target_date": pd.to_datetime(["2026-01-01"] * 2 + ["2026-01-02"] * 2),
            "day_type": ["ferie", "ferie", "ouvre", "ouvre"],
            "y": [100.0, 100.0, 100.0, 100.0],
            "model": [110.0, 120.0, 90.0, 100.0],
            "other": [100.0, 100.0, 100.0, 140.0],
            "t": [1.0, 3.0, 5.0, 5.0],
        }
    )
    daily = daily_errors(df, "y", {"model": "model", "other": "other"}, extra={"temp": "t"})
    first = daily.loc[pd.Timestamp("2026-01-01")]
    assert (first["jour"], first["type"]) == ("jeudi", "ferie")  # 1er janvier 2026 : jeudi
    assert first["mae_model"] == pytest.approx(15.0)
    assert first["biais_mw"] == pytest.approx(15.0)  # prévu − réel : surestimation
    assert first["temp"] == pytest.approx(2.0)
    second = daily.loc[pd.Timestamp("2026-01-02")]
    assert (second["mae_model"], second["mae_other"]) == (5.0, 20.0)
    assert second["biais_mw"] == pytest.approx(-5.0)
    assert daily.nlargest(1, "mae_model").index[0] == pd.Timestamp("2026-01-01")


# --- contrat des variables (règle anti-fuite, D16 et D18) --------------------------------


def test_reference_model_uses_exactly_the_feature_columns_of_dbt():
    roles = column_roles()
    assert set(FEATURES) == {col for col, role in roles.items() if role == "feature"}


@pytest.mark.parametrize(
    "forbidden", [BENCHMARK, TARGET, "split", "temperature_source", "colonne_inconnue"]
)
def test_forbidden_columns_are_refused(forbidden):
    with pytest.raises(ValueError, match=forbidden):
        check_features([*FEATURES, forbidden])


def test_every_variant_uses_allowed_columns_only():
    for variant in VARIANTS:
        check_features(variant.features)  # lève une erreur sinon
    assert len({v.name for v in VARIANTS}) == len(VARIANTS)


# --- heures retenues ---------------------------------------------------------------------


def test_imputed_hours_are_never_used_and_evaluation_needs_rte():
    df = pd.DataFrame(
        {
            TARGET: [50_000.0, 50_000.0, None, 50_000.0],
            "target_is_imputed": [False, True, False, False],
            BENCHMARK: [49_000.0, 49_000.0, 49_000.0, None],
        }
    )
    assert trainable(df).tolist() == [True, False, False, True]
    assert evaluable(df).tolist() == [True, False, False, False]
