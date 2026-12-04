"""Conexão com PostgreSQL e carregamento via COPY + UPSERT."""

from __future__ import annotations

import io
import json
from collections.abc import Sequence
from typing import Any

import pandas as pd
from psycopg2 import sql as pg_sql
from sqlalchemy import Engine, create_engine, text

from climate_db.config import DatabaseConfig


def create_db_engine(cfg: DatabaseConfig) -> Engine:
    return create_engine(cfg.to_sqlalchemy_url(), pool_pre_ping=True)


def copy_upsert_dataframe(
    engine: Engine,
    df: pd.DataFrame,
    target_table: str,
    columns: Sequence[str],
    conflict_columns: Sequence[str],
    chunk_size: int = 100_000,
) -> int:
    """Carrega um DataFrame via COPY para staging temporária + ON CONFLICT DO UPDATE."""
    if df.empty:
        return 0

    col_list = list(columns)
    conflict_list = list(conflict_columns)
    update_list = [c for c in col_list if c not in conflict_list]

    stg_name = f"_stg_{target_table}"
    raw_conn = engine.raw_connection()
    total_loaded = 0
    try:
        with raw_conn.cursor() as cur:
            # Cria tabela temporária espelhando apenas as colunas enviadas
            cur.execute(
                pg_sql.SQL(
                    "CREATE TEMP TABLE {stg} ON COMMIT DROP AS "
                    "SELECT {cols} FROM {target} WITH NO DATA"
                ).format(
                    stg=pg_sql.Identifier(stg_name),
                    cols=pg_sql.SQL(", ").join(pg_sql.Identifier(c) for c in col_list),
                    target=pg_sql.Identifier(target_table),
                )
            )

            copy_sql = pg_sql.SQL(
                "COPY {stg} ({cols}) FROM STDIN WITH (FORMAT CSV, NULL '\\N')"
            ).format(
                stg=pg_sql.Identifier(stg_name),
                cols=pg_sql.SQL(", ").join(pg_sql.Identifier(c) for c in col_list),
            ).as_string(cur)

            for start in range(0, len(df), chunk_size):
                chunk = df.iloc[start : start + chunk_size][col_list]
                buf = io.StringIO()
                chunk.to_csv(buf, index=False, header=False, na_rep="\\N")
                buf.seek(0)
                cur.copy_expert(copy_sql, buf)
                total_loaded += len(chunk)

            if update_list:
                action = pg_sql.SQL("DO UPDATE SET {sets}").format(
                    sets=pg_sql.SQL(", ").join(
                        pg_sql.SQL("{c} = EXCLUDED.{c}").format(c=pg_sql.Identifier(c))
                        for c in update_list
                    )
                )
            else:
                action = pg_sql.SQL("DO NOTHING")

            cur.execute(
                pg_sql.SQL(
                    "INSERT INTO {target} ({cols}) "
                    "SELECT {cols} FROM {stg} "
                    "ON CONFLICT ({conflict}) {action}"
                ).format(
                    target=pg_sql.Identifier(target_table),
                    stg=pg_sql.Identifier(stg_name),
                    cols=pg_sql.SQL(", ").join(pg_sql.Identifier(c) for c in col_list),
                    conflict=pg_sql.SQL(", ").join(pg_sql.Identifier(c) for c in conflict_list),
                    action=action,
                )
            )
        raw_conn.commit()
        return total_loaded
    except Exception:
        raw_conn.rollback()
        raise
    finally:
        raw_conn.close()

def record_ingestion_log(
    engine: Engine,
    *,
    dataset_codigo: str,
    modo: str,
    arquivo_origem: str,
    linhas_lidas: int,
    linhas_descartadas_nulas: int,
    linhas_carregadas: int,
    alertas_validacao: int,
    status: str,
    detalhes: dict[str, Any],
    duracao_segundos: float,
) -> None:
    """Grava auditoria da ingestão de cada arquivo em `log_ingestao`."""
    stmt = text(
        """
        INSERT INTO log_ingestao (
            dataset_codigo, modo, arquivo_origem,
            linhas_lidas, linhas_descartadas_nulas, linhas_carregadas,
            alertas_validacao, status, detalhes, duracao_segundos
        )
        VALUES (
            :dataset_codigo, :modo, :arquivo_origem,
            :linhas_lidas, :linhas_descartadas_nulas, :linhas_carregadas,
            :alertas_validacao, :status, CAST(:detalhes AS JSONB), :duracao_segundos
        )
        """
    )
    with engine.begin() as conn:
        conn.execute(
            stmt,
            {
                "dataset_codigo": dataset_codigo,
                "modo": modo,
                "arquivo_origem": arquivo_origem,
                "linhas_lidas": linhas_lidas,
                "linhas_descartadas_nulas": linhas_descartadas_nulas,
                "linhas_carregadas": linhas_carregadas,
                "alertas_validacao": alertas_validacao,
                "status": status,
                "detalhes": json.dumps(detalhes, ensure_ascii=False),
                "duracao_segundos": round(duracao_segundos, 3),
            },
        )