"""Extrai amostra real (1961, 8 municípios) cobrindo os 3 schemas do CMIP6 historical."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

load_dotenv()
src_root = Path(os.environ["CMIP6_HISTORICAL_MUNICIPAL_DIR"])
dst_root = Path("data/sample/cmip6-historical")

# Mesmos 8 municípios da amostra BR-DWGD (inclui Fernando de Noronha = 100% nulo no CMIP6)
CODIGOS = [
    1100015,  # Alta Floresta d'Oeste (RO)
    2300200,  # Acaraú (CE)
    3170701,  # Varginha (MG)
    3516200,  # Franca (SP)
    4113700,  # Londrina (PR)
    5208707,  # Goiânia (GO)
    2605459,  # Fernando de Noronha (PE - 100% nulo)
    4202453,  # Bombinhas (SC)
]

# 3 modelos que exercitam os 3 schemas distintos do CMIP6 historical:
# - MM-ENSEMBLE: Schema 3 (pr_mm, tmax_c, tmin_c sem data_calendario)
# - HadGEM3-GC31-MM: Schema 1 + calendário 360_day (testa descarte de 02-29/02-30)
# - CMCC-CM2-SR5: Schema 2 (apenas pr_mm + data_calendario)
MODELOS_AMOSTRA = ("MM-ENSEMBLE", "HadGEM3-GC31-MM", "CMCC-CM2-SR5")

for modelo in MODELOS_AMOSTRA:
    src_file = src_root / modelo / f"cmip6_historical_{modelo}_1961_br_municipios_daily.parquet"
    df = pd.read_parquet(src_file)
    amostra = df[df["codigo_ibge"].astype("int64").isin(CODIGOS)].copy()

    out_dir = dst_root / modelo
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"cmip6_historical_{modelo}_1961_sample_daily.parquet"
    amostra.to_parquet(out_file, index=False)
    print(f"Gerado {out_file}: {len(amostra)} linhas | colunas={list(amostra.columns)}")
