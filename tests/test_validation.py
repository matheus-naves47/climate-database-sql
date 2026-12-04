"""Testes unitários das regras de filtragem de nulos e sanidade física."""

from __future__ import annotations

import pandas as pd

from climate_db.validation import (
    filter_all_null_climate_rows,
    validate_municipal_dataframe,
)


def _valid_df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "codigo_ibge": [1100015, 1100015],
            "data_ref": ["1961-01-01", "1961-01-02"],
            "pr_mm": [4.59, 0.0],
            "tmax_c": [30.98, 31.38],
            "tmin_c": [21.20, 21.33],
            "eto_mm": [3.03, 4.04],
            "rh_pct": [86.22, 82.87],
            "rs_mj_m2": [13.86, 19.03],
            "u2_m_s": [0.59, 0.89],
        }
    )


def test_valid_batch_passes() -> None:
    report = validate_municipal_dataframe(
        _valid_df(), "valid", valid_ibge_codes={1100015}
    )
    assert not report.has_errors
    assert report.issues == []


def test_filter_all_null_rows_keeps_partial_nulls() -> None:
    df = _valid_df()
    # Linha 0: 100% nula (caso Fernando de Noronha / Bombinhas) -> deve sair
    for col in ("pr_mm", "tmax_c", "tmin_c", "eto_mm", "rh_pct", "rs_mj_m2", "u2_m_s"):
        df.loc[0, col] = None
    # Linha 1: apenas u2_m_s nulo (caso CE 1961) -> deve permanecer
    df.loc[1, "u2_m_s"] = None

    filtered, dropped = filter_all_null_climate_rows(df)
    assert dropped == 1
    assert len(filtered) == 1
    assert pd.isna(filtered.iloc[0]["u2_m_s"])


def test_detects_pr_mm_above_limit_and_extreme_warning() -> None:
    df = _valid_df()
    df.loc[0, "pr_mm"] = 4600.0  # erro (acima de 600)
    df.loc[1, "pr_mm"] = 400.0   # aviso (entre 350 e 600)
    report = validate_municipal_dataframe(df, "pr_check")

    assert report.has_errors
    assert any(i.rule == "above_physical_max" and i.column == "pr_mm" for i in report.errors)
    assert any(i.rule == "extreme_value_warning" and i.column == "pr_mm" for i in report.warnings)


def test_detects_tmax_less_than_tmin_and_duplicate_key() -> None:
    df = _valid_df()
    df.loc[0, "tmax_c"] = 18.0
    df.loc[0, "tmin_c"] = 22.0
    df.loc[1, "data_ref"] = df.loc[0, "data_ref"]  # duplicata
    report = validate_municipal_dataframe(df, "thermal_dup")

    rules = {i.rule for i in report.errors}
    assert "tmax_less_than_tmin" in rules
    assert "duplicate_natural_key" in rules


def test_detects_unknown_ibge_code() -> None:
    df = _valid_df()
    df.loc[0, "codigo_ibge"] = 9999999
    report = validate_municipal_dataframe(df, "unknown_ibge", valid_ibge_codes={1100015})

    assert report.has_errors
    assert any(i.rule == "unknown_ibge_code" for i in report.errors)