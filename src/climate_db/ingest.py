"""Pipeline parametrizado e idempotente de ingestão climática municipal."""

from __future__ import annotations

import argparse
import logging
import re
import sys
import time
from pathlib import Path
from typing import Literal

import pandas as pd
import pyarrow.parquet as pq
from sqlalchemy import Engine, text

from climate_db.config import (
    CLIMATE_COLUMNS,
    PARQUET_COLUMN_MAP,
    get_database_config,
    get_municipal_parquet_dir,
)
from climate_db.db import copy_upsert_dataframe, create_db_engine, record_ingestion_log
from climate_db.validation import (
    DataValidationError,
    filter_all_null_climate_rows,
    filter_non_gregorian_calendar_rows,
    validate_municipal_dataframe,
)

LOGGER = logging.getLogger("climate_db.ingest")


def _extract_year(path: Path) -> int | None:
    match = re.search(r"(19\d{2}|20\d{2})", path.name)
    return int(match.group(1)) if match else None


def _get_dataset_info(engine: Engine, dataset_codigo: str) -> tuple[int, str | None]:
    """Retorna (id_dataset, calendario_origem) a partir de dataset_climatico."""
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT id_dataset, metadados->>'calendario_origem' "
                "FROM dataset_climatico WHERE codigo = :c"
            ),
            {"c": dataset_codigo},
        ).fetchone()
    if row is None:
        raise ValueError(f"Dataset '{dataset_codigo}' não encontrado em dataset_climatico.")
    return int(row[0]), (str(row[1]) if row[1] is not None else None)


def _get_valid_ibge_codes(engine: Engine) -> set[int]:
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT codigo_ibge FROM municipio")).fetchall()
    return {int(r[0]) for r in rows}


def _get_loaded_files(engine: Engine, dataset_codigo: str) -> set[str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT DISTINCT arquivo_origem FROM log_ingestao "
                "WHERE dataset_codigo = :c AND status IN ('sucesso', 'sucesso_com_alertas')"
            ),
            {"c": dataset_codigo},
        ).fetchall()
    return {str(r[0]) for r in rows}


def ingest_parquet_file(
    engine: Engine,
    parquet_path: Path,
    *,
    id_dataset: int,
    dataset_codigo: str,
    valid_ibge_codes: set[int],
    mode: Literal["sample", "full"],
    calendar_type: str | None = None,
    on_validation_error: Literal["strict", "warn"] = "strict",
    chunk_size: int = 200_000,
) -> int:
    """Lê, limpa, valida e carrega um arquivo Parquet municipal via COPY + UPSERT."""
    started = time.perf_counter()

        # Lê dinamicamente apenas as colunas úteis presentes no arquivo (suporta todos os schemas)
    available_cols = pq.ParquetFile(parquet_path).schema_arrow.names
    cols_to_read = [c for c in available_cols if c in PARQUET_COLUMN_MAP]
    df = pd.read_parquet(parquet_path, columns=cols_to_read)
    rows_read = len(df)

    df = df.rename(columns=PARQUET_COLUMN_MAP)
    df["codigo_ibge"] = pd.to_numeric(df["codigo_ibge"], errors="coerce").astype("Int64")
    df["data_ref"] = pd.to_datetime(df["data_ref"], errors="coerce").dt.strftime("%Y-%m-%d")

    for col in CLIMATE_COLUMNS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").round(2)
        else:
            df[col] = pd.NA

    # 1. Remove dias inexistentes no calendário gregoriano (ex.: calendário 360_day)
    df, dropped_calendar = filter_non_gregorian_calendar_rows(df, calendar_type=calendar_type)

    # 2. Remove linhas onde TODAS as variáveis climáticas são NULL (ex.: Noronha/Bombinhas)
    df, dropped_nulls = filter_all_null_climate_rows(df)

    # 3. Validação pré-carga (pre-load gate)
    report = validate_municipal_dataframe(
        df,
        source_name=parquet_path.name,
        valid_ibge_codes=valid_ibge_codes,
    )
    if report.issues:
        LOGGER.warning("\n%s", report.format_summary())

    detalhes = report.to_dict()
    if dropped_calendar > 0:
        detalhes["linhas_descartadas_calendario"] = dropped_calendar

    if report.has_errors and on_validation_error == "strict":
        record_ingestion_log(
            engine,
            dataset_codigo=dataset_codigo,
            modo=mode,
            arquivo_origem=parquet_path.name,
            linhas_lidas=rows_read,
            linhas_descartadas_nulas=dropped_nulls,
            linhas_carregadas=0,
            alertas_validacao=len(report.issues),
            status="falha",
            detalhes=detalhes,
            duracao_segundos=time.perf_counter() - started,
        )
        raise DataValidationError(report)

    df["codigo_ibge"] = df["codigo_ibge"].astype("int64")
    df["id_dataset"] = id_dataset

    target_cols = ["id_dataset", "codigo_ibge", "data_ref", *CLIMATE_COLUMNS]
    loaded = copy_upsert_dataframe(
        engine,
        df,
        target_table="clima_diario_municipal",
        columns=target_cols,
        conflict_columns=["id_dataset", "codigo_ibge", "data_ref"],
        chunk_size=chunk_size,
    )

    elapsed = time.perf_counter() - started
    status = "sucesso_com_alertas" if report.issues else "sucesso"
    record_ingestion_log(
        engine,
        dataset_codigo=dataset_codigo,
        modo=mode,
        arquivo_origem=parquet_path.name,
        linhas_lidas=rows_read,
        linhas_descartadas_nulas=dropped_nulls,
        linhas_carregadas=loaded,
        alertas_validacao=len(report.issues),
        status=status,
        detalhes=detalhes,
        duracao_segundos=elapsed,
    )
    LOGGER.info(
        "%s | lidas=%d | descartadas_cal=%d | descartadas_nulas=%d | carregadas=%d | tempo=%.2fs",
        parquet_path.name,
        rows_read,
        dropped_calendar,
        dropped_nulls,
        loaded,
        elapsed,
    )
    return loaded


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pipeline de ingestão climática municipal.")
    parser.add_argument("--input-dir", type=Path, default=None)
    parser.add_argument("--mode", choices=["sample", "full"], default="sample")
    parser.add_argument("--dataset", default="br-dwgd")
    parser.add_argument("--year-start", type=int, default=None)
    parser.add_argument("--year-end", type=int, default=None)
    parser.add_argument("--skip-already-loaded", action="store_true")
    parser.add_argument("--on-validation-error", choices=["strict", "warn"], default="strict")
    parser.add_argument("--chunk-size", type=int, default=200_000)
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    cfg = get_database_config(mode=args.mode)
    parquet_dir = args.input_dir or get_municipal_parquet_dir(args.mode, args.dataset)
    arquivos = sorted(parquet_dir.glob("*.parquet"))
    if not arquivos:
        raise FileNotFoundError(f"Nenhum .parquet encontrado em {parquet_dir}")

    if args.year_start is not None or args.year_end is not None:
        filtrados = []
        for arq in arquivos:
            ano = _extract_year(arq)
            if ano is None:
                continue
            if args.year_start is not None and ano < args.year_start:
                continue
            if args.year_end is not None and ano > args.year_end:
                continue
            filtrados.append(arq)
        arquivos = filtrados

    LOGGER.info(
        "Iniciando ingestão | mode=%s | db=%s | arquivos=%d",
        args.mode,
        cfg.database,
        len(arquivos),
    )

    engine = create_db_engine(cfg)
    try:
        id_dataset, calendar_type = _get_dataset_info(engine, args.dataset)
        valid_codes = _get_valid_ibge_codes(engine)
        already_loaded = _get_loaded_files(engine, args.dataset) if args.skip_already_loaded else set()

        total_loaded = 0
        for idx, arq in enumerate(arquivos, start=1):
            if arq.name in already_loaded:
                LOGGER.info("[%d/%d] Pulando já carregado: %s", idx, len(arquivos), arq.name)
                continue
            LOGGER.info("[%d/%d] Processando %s...", idx, len(arquivos), arq.name)
            total_loaded += ingest_parquet_file(
                engine,
                arq,
                id_dataset=id_dataset,
                dataset_codigo=args.dataset,
                valid_ibge_codes=valid_codes,
                mode=args.mode,
                calendar_type=calendar_type,
                on_validation_error=args.on_validation_error,
                chunk_size=args.chunk_size,
            )

        LOGGER.info("Pipeline concluído! Total carregado nesta execução: %d linhas.", total_loaded)
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())