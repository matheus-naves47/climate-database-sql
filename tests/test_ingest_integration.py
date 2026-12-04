"""Teste de integração no banco climate_db_sample (idempotência + views + nulos)."""

from __future__ import annotations

import os

import pytest
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from climate_db.config import get_database_config
from climate_db.db import create_db_engine
from climate_db.ingest import main as ingest_main


def _sample_engine():
    if not os.getenv("POSTGRES_PASSWORD"):
        pytest.skip("POSTGRES_PASSWORD não configurada.")
    cfg = get_database_config(mode="sample")
    engine = create_db_engine(cfg)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError) as exc:
        engine.dispose()
        pytest.skip(f"Banco '{cfg.database}' indisponível: {exc}")
    return engine


def test_sample_ingestion_is_idempotent_and_respects_null_policy() -> None:
    engine = _sample_engine()
    try:
        assert ingest_main(["--mode", "sample"]) == 0
        with engine.connect() as conn:
            count_1 = conn.execute(
                text("SELECT COUNT(*) FROM clima_diario_municipal")
            ).scalar_one()

        # Segunda execução prova idempotência
        assert ingest_main(["--mode", "sample"]) == 0
        with engine.connect() as conn:
            count_2 = conn.execute(
                text("SELECT COUNT(*) FROM clima_diario_municipal")
            ).scalar_one()

            # Fernando de Noronha (2605459) e Bombinhas (4202453) existem em municipio,
            # mas não possuem linhas 100% nulas em clima_diario_municipal
            mun_exists = conn.execute(
                text("SELECT COUNT(*) FROM municipio WHERE codigo_ibge IN (2605459, 4202453)")
            ).scalar_one()
            null_mun_facts = conn.execute(
                text(
                    "SELECT COUNT(*) FROM clima_diario_municipal "
                    "WHERE codigo_ibge IN (2605459, 4202453)"
                )
            ).scalar_one()

            # Acaraú/CE (2300200) mantém os 6 dias de 1961 com u2_m_s NULL (nulo parcial)
            acarau_u2_null = conn.execute(
                text(
                    "SELECT COUNT(*) FROM vw_clima_municipal "
                    "WHERE codigo_ibge = 2300200 "
                    "  AND data_ref BETWEEN '1961-01-01' AND '1961-12-31' "
                    "  AND u2_m_s IS NULL"
                )
            ).scalar_one()

            # View analítica responde corretamente com tmed_c derivada
            varginha_2024 = conn.execute(
                text(
                    "SELECT COUNT(*) FROM vw_clima_municipal "
                    "WHERE dataset_codigo = 'br-dwgd' "
                    "  AND municipio_normalizado = 'varginha' "
                    "  AND uf_sigla = 'MG' "
                    "  AND data_ref >= '2024-01-01' "
                    "  AND tmed_c IS NOT NULL"
                )
            ).scalar_one()

        assert count_1 == 2670
        assert count_2 == count_1
        assert mun_exists == 2
        assert null_mun_facts == 0
        assert acarau_u2_null == 6
        assert varginha_2024 == 80
    finally:
        engine.dispose()