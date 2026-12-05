"""Validação pré-carregamento de integridade e sanity check."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

import pandas as pd

from climate_db.config import CLIMATE_COLUMNS, PHYSICAL_BOUNDS, PhysicalBound

Severity = Literal["error", "warning"]


@dataclass
class ValidationIssue:
    rule: str
    severity: Severity
    count: int
    message: str
    column: str | None = None
    sample_values: list[Any] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "column": self.column,
            "severity": self.severity,
            "count": int(self.count),
            "message": self.message,
            "sample_values": [str(v) for v in self.sample_values[:5]],
        }


@dataclass
class ValidationReport:
    source: str
    total_rows: int
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def has_errors(self) -> bool:
        return len(self.errors) > 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "total_rows": int(self.total_rows),
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "issues": [i.to_dict() for i in self.issues],
        }

    def format_summary(self) -> str:
        header = (
            f"Validação [{self.source}] — {self.total_rows:,} linhas "
            f"({len(self.errors)} erros, {len(self.warnings)} avisos)"
        )
        lines = [header]
        for issue in self.issues:
            tag = "ERRO" if issue.severity == "error" else "AVISO"
            samples = f" | exemplos={issue.sample_values[:5]}" if issue.sample_values else ""
            lines.append(f"  [{tag}] {issue.rule}: {issue.message} ({issue.count} linhas){samples}")
        return "\n".join(lines)


class DataValidationError(ValueError):
    """Levantada no modo strict quando o lote viola regras críticas."""

    def __init__(self, report: ValidationReport) -> None:
        self.report = report
        super().__init__(report.format_summary())


def filter_all_null_climate_rows(df: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Remove linhas em que TODAS as 7 variáveis climáticas são nulas.

    Mantém linhas com nulos parciais (ex.: apenas u2_m_s nulo).
    Retorna (df_filtrado, quantidade_descartada).
    """
    present_cols = [c for c in CLIMATE_COLUMNS if c in df.columns]
    if not present_cols:
        return df, 0

    all_null_mask = df[present_cols].isna().all(axis=1)
    dropped = int(all_null_mask.sum())
    if dropped == 0:
        return df, 0
    return df.loc[~all_null_mask].copy(), dropped

def filter_non_gregorian_calendar_rows(
    df: pd.DataFrame,
    *,
    calendar_type: str | None = None,
) -> tuple[pd.DataFrame, int]:
    """Descarta dias inexistentes no calendário gregoriano (ex.: 02-29 não-bissexto e 02-30).

    Cobre dois formatos de saída de modelos com calendário 360_day (ex.: HadGEM3-GC31-MM):
    1. `data_calendario` preservando 'YYYY-02-29'/'YYYY-02-30' divergindo de `data_ref`.
    2. Rollover de '02-29'/'02-30' para '03-01'/'03-02' (quando `calendar_type == '360_day'`),
       descartando apenas a primeira ocorrência (rollover) e preservando os reais 01/mar e 02/mar.
    """
    dropped_total = 0
    out = df

    if "data_calendario" in out.columns:
        cal_str = out["data_calendario"].astype(str).str.slice(0, 10)
        non_gregorian_mask = out["data_calendario"].notna() & (cal_str != out["data_ref"])
        dropped_explicit = int(non_gregorian_mask.sum())
        if dropped_explicit > 0:
            out = out.loc[~non_gregorian_mask].copy()
            dropped_total += dropped_explicit

    if calendar_type == "360_day" and "codigo_ibge" in out.columns and "data_ref" in out.columns:
        mm_dd = out["data_ref"].astype(str).str.slice(5, 10)
        is_mar_rollover_window = mm_dd.isin(("03-01", "03-02"))
        # keep="last" descarta a primeira ocorrência (rollover de 02-29/02-30) e mantém o real 03-01/03-02
        dup_rollover = is_mar_rollover_window & out.duplicated(
            subset=["codigo_ibge", "data_ref"], keep="last"
        )
        dropped_rollover = int(dup_rollover.sum())
        if dropped_rollover > 0:
            out = out.loc[~dup_rollover].copy()
            dropped_total += dropped_rollover

    return out, dropped_total

def validate_municipal_dataframe(
    df: pd.DataFrame,
    source_name: str,
    *,
    valid_ibge_codes: set[int] | None = None,
    bounds: dict[str, PhysicalBound] = PHYSICAL_BOUNDS,
) -> ValidationReport:
    """Executa todas as validações estruturais e físicas antes do carregamento."""
    report = ValidationReport(source=source_name, total_rows=len(df))

    if df.empty:
        report.issues.append(
            ValidationIssue(
                rule="empty_batch",
                severity="warning",
                count=0,
                message="Lote vazio após filtragem.",
            )
        )
        return report

    # 1. Colunas de chave obrigatórias e sem nulos
    for key_col in ("codigo_ibge", "data_ref"):
        if key_col not in df.columns:
            report.issues.append(
                ValidationIssue(
                    rule="missing_required_column",
                    column=key_col,
                    severity="error",
                    count=len(df),
                    message=f"Coluna obrigatória ausente: '{key_col}'.",
                )
            )
            return report

        null_mask = df[key_col].isna()
        if null_mask.any():
            report.issues.append(
                ValidationIssue(
                    rule="null_key",
                    column=key_col,
                    severity="error",
                    count=int(null_mask.sum()),
                    message=f"Chave '{key_col}' contém valores nulos.",
                )
            )

    # 2. Integridade referencial prévia com a tabela municipio
    if valid_ibge_codes is not None:
        unknown_mask = ~df["codigo_ibge"].isin(valid_ibge_codes)
        if unknown_mask.any():
            report.issues.append(
                ValidationIssue(
                    rule="unknown_ibge_code",
                    column="codigo_ibge",
                    severity="error",
                    count=int(unknown_mask.sum()),
                    message="Códigos IBGE não encontrados na tabela municipio.",
                    sample_values=df.loc[unknown_mask, "codigo_ibge"].unique()[:5].tolist(),
                )
            )

    # 3. Datas válidas
    dates = pd.to_datetime(df["data_ref"], errors="coerce")
    invalid_dates = dates.isna() & df["data_ref"].notna()
    if invalid_dates.any():
        report.issues.append(
            ValidationIssue(
                rule="invalid_date",
                column="data_ref",
                severity="error",
                count=int(invalid_dates.sum()),
                message="Valores inválidos em 'data_ref'.",
                sample_values=df.loc[invalid_dates, "data_ref"].head(5).tolist(),
            )
        )
    else:
        out_of_range = (dates < pd.Timestamp("1900-01-01")) | (dates > pd.Timestamp("2150-12-31"))
        if out_of_range.any():
            report.issues.append(
                ValidationIssue(
                    rule="date_out_of_range",
                    column="data_ref",
                    severity="error",
                    count=int(out_of_range.sum()),
                    message="Datas fora do intervalo 1900-01-01 a 2150-12-31.",
                    sample_values=dates[out_of_range].dt.strftime("%Y-%m-%d").head(5).tolist(),
                )
            )

    # 4. Duplicidade de chave natural dentro do mesmo lote
    dup_mask = df.duplicated(subset=["codigo_ibge", "data_ref"], keep=False)
    if dup_mask.any():
        samples = (
            df.loc[dup_mask, ["codigo_ibge", "data_ref"]]
            .drop_duplicates()
            .head(5)
            .to_dict(orient="records")
        )
        report.issues.append(
            ValidationIssue(
                rule="duplicate_natural_key",
                column="codigo_ibge,data_ref",
                severity="error",
                count=int(dup_mask.sum()),
                message="Registros duplicados para (codigo_ibge, data_ref) no mesmo lote.",
                sample_values=samples,
            )
        )

    # 5. Faixas físicas das variáveis climáticas
    for col, bound in bounds.items():
        if col not in df.columns:
            continue
        series = pd.to_numeric(df[col], errors="coerce")

        below = series < bound.min_val
        if below.any():
            report.issues.append(
                ValidationIssue(
                    rule="below_physical_min",
                    column=col,
                    severity="error",
                    count=int(below.sum()),
                    message=f"'{col}' abaixo do mínimo físico ({bound.min_val} {bound.unit}).",
                    sample_values=series[below].nsmallest(5).round(2).tolist(),
                )
            )

        above = series > bound.max_val
        if above.any():
            hint = " (verifique se a extração usou SUM em vez de MEAN)" if col == "pr_mm" else ""
            report.issues.append(
                ValidationIssue(
                    rule="above_physical_max",
                    column=col,
                    severity="error",
                    count=int(above.sum()),
                    message=f"'{col}' acima do máximo físico ({bound.max_val} {bound.unit}){hint}.",
                    sample_values=series[above].nlargest(5).round(2).tolist(),
                )
            )

        if bound.warn_max is not None:
            extreme = (series > bound.warn_max) & (series <= bound.max_val)
            if extreme.any():
                report.issues.append(
                    ValidationIssue(
                        rule="extreme_value_warning",
                        column=col,
                        severity="warning",
                        count=int(extreme.sum()),
                        message=(
                            f"'{col}' em faixa extrema ({bound.warn_max} a "
                            f"{bound.max_val} {bound.unit})."
                        ),
                        sample_values=series[extreme].nlargest(5).round(2).tolist(),
                    )
                )

    # 6. Coerência térmica (tmax_c >= tmin_c)
    if "tmax_c" in df.columns and "tmin_c" in df.columns:
        tmax = pd.to_numeric(df["tmax_c"], errors="coerce")
        tmin = pd.to_numeric(df["tmin_c"], errors="coerce")
        inv = tmax.notna() & tmin.notna() & (tmax < tmin)
        if inv.any():
            samples = [
                f"tmax={a:.2f} < tmin={b:.2f}"
                for a, b in zip(tmax[inv].head(5), tmin[inv].head(5), strict=True)
            ]
            report.issues.append(
                ValidationIssue(
                    rule="tmax_less_than_tmin",
                    column="tmax_c,tmin_c",
                    severity="error",
                    count=int(inv.sum()),
                    message="Inconsistência térmica: tmax_c menor que tmin_c.",
                    sample_values=samples,
                )
            )

    return report