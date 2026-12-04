import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

load_dotenv()
src = Path(os.environ["BR_DWGD_MUNICIPAL_DIR"])
dst = Path("data/sample")
dst.mkdir(parents=True, exist_ok=True)

# 6 municípios com dados reais nas 5 regiões + 2 municípios 100% nulos (Noronha e Bombinhas)
codigos = [
    1100015,  # Alta Floresta d'Oeste (RO - Norte)
    2300200,  # Acaraú (CE - Nordeste, tem 6 dias de U2 nulo em 1961)
    3170701,  # Varginha (MG - Sudeste)
    3516200,  # Franca (SP - Sudeste)
    4113700,  # Londrina (PR - Sul)
    5208707,  # Goiânia (GO - Centro-Oeste)
    2605459,  # Fernando de Noronha (PE - 100% nulo)
    4202453,  # Bombinhas (SC - 100% nulo)
]

for ano in (1961, 2024):
    df = pd.read_parquet(src / f"BR_DWGD_{ano}_municipal_daily.parquet")
    amostra = df[df["MUNICIPALITY_CODE"].astype("int64").isin(codigos)].copy()
    out = dst / f"BR_DWGD_{ano}_sample_municipal_daily.parquet"
    amostra.to_parquet(out, index=False)
    print(f"Gerado {out}: {len(amostra)} linhas")