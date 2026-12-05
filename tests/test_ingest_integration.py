"""Testes de integração no banco climate_db_sample (BR-DWGD + CMIP6 multi-dataset)."""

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


def test_br_dwgd_sample_ingestion_is_idempotent_and_respects_null_policy() -> None:
    engine = _sample_engine()
    try:
        assert ingest_main(["--mode", "sample", "--dataset", "br-dwgd"]) == 0
        with engine.connect() as conn:
            count_1 = conn.execute(
                text("SELECT COUNT(*) FROM vw_clima_municipal WHERE dataset_codigo = 'br-dwgd'")
            ).scalar_one()

        # Segunda execução prova idempotência
        assert ingest_main(["--mode", "sample", "--dataset", "br-dwgd"]) == 0
        with engine.connect() as conn:
            count_2 = conn.execute(
                text("SELECT COUNT(*) FROM vw_clima_municipal WHERE dataset_codigo = 'br-dwgd'")
            ).scalar_one()

            # Fernando de Noronha (2605459) e Bombinhas (4202453) existem em municipio,
            # mas não possuem linhas 100% nulas no BR-DWGD
            mun_exists = conn.execute(
                text("SELECT COUNT(*) FROM municipio WHERE codigo_ibge IN (2605459, 4202453)")
            ).scalar_one()
            null_mun_facts = conn.execute(
                text(
                    "SELECT COUNT(*) FROM vw_clima_municipal "
                    "WHERE dataset_codigo = 'br-dwgd' "
                    "  AND codigo_ibge IN (2605459, 4202453)"
                )
            ).scalar_one()

            # Acaraú/CE (2300200) mantém os 6 dias de 1961 com u2_m_s NULL (nulo parcial)
            acarau_u2_null = conn.execute(
                text(
                    "SELECT COUNT(*) FROM vw_clima_municipal "
                    "WHERE dataset_codigo = 'br-dwgd' "
                    "  AND codigo_ibge = 2300200 "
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


def test_cmip6_multi_schema_360_day_and_coexistence() -> None:
    engine = _sample_engine()
    try:
        # 1. Schema 3: MM-ENSEMBLE (sem data_calendario; 7 municípios válidos x 360 dias = 2520)
        assert ingest_main(["--mode", "sample", "--dataset", "cmip6-historical-mm-ensemble"]) == 0
        assert ingest_main(["--mode", "sample", "--dataset", "cmip6-historical-mm-ensemble"]) == 0

        # 2. Schema 1 + calendário 360_day: HadGEM3-GC31-MM (descarta 02-29 e 02-30 -> 358 dias x 7 = 2506)
        assert (
            ingest_main(["--mode", "sample", "--dataset", "cmip6-historical-hadgem3-gc31-mm"]) == 0
        )

        # 3. Schema 2: CMCC-CM2-SR5 (apenas pr_mm; 7 municípios válidos x 365 dias = 2555)
        assert ingest_main(["--mode", "sample", "--dataset", "cmip6-historical-cmcc-cm2-sr5"]) == 0

        with engine.connect() as conn:
            mm_count = conn.execute(
                text(
                    "SELECT COUNT(*) FROM vw_clima_municipal "
                    "WHERE dataset_codigo = 'cmip6-historical-mm-ensemble'"
                )
            ).scalar_one()

            hadgem_count = conn.execute(
                text(
                    "SELECT COUNT(*) FROM vw_clima_municipal "
                    "WHERE dataset_codigo = 'cmip6-historical-hadgem3-gc31-mm'"
                )
            ).scalar_one()

            hadgem_cal_dropped = conn.execute(
                text(
                    "SELECT (detalhes->>'linhas_descartadas_calendario')::int "
                    "FROM log_ingestao "
                    "WHERE dataset_codigo = 'cmip6-historical-hadgem3-gc31-mm' "
                    "ORDER BY id_execucao DESC LIMIT 1"
                )
            ).scalar_one()

            cmcc_count = conn.execute(
                text(
                    "SELECT COUNT(*) FROM vw_clima_municipal "
                    "WHERE dataset_codigo = 'cmip6-historical-cmcc-cm2-sr5' "
                    "  AND pr_mm IS NOT NULL AND tmax_c IS NULL"
                )
            ).scalar_one()

            # Coexistência multi-dataset: Varginha/MG em 1961-01-01 tem 4 datasets distintos
            varginha_datasets = conn.execute(
                text(
                    "SELECT COUNT(DISTINCT dataset_codigo) FROM vw_clima_municipal "
                    "WHERE codigo_ibge = 3170701 AND data_ref = '1961-01-01'"
                )
            ).scalar_one()

        assert mm_count == 2520
        assert hadgem_count == 2506
        assert hadgem_cal_dropped == 16  # 2 dias (02-29, 02-30) x 8 municípios na amostra
        assert cmcc_count == 2555
        assert varginha_datasets == 4
    finally:
        engine.dispose()
