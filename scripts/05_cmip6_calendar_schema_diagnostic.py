import os
from collections import defaultdict
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
from dotenv import load_dotenv

load_dotenv()
pasta = Path(os.environ["CMIP6_HISTORICAL_MUNICIPAL_DIR"])

# 1. Agrupa arquivos por schema exato
por_schema = defaultdict(list)
for arq in sorted(pasta.rglob("*.parquet")):
    pf = pq.ParquetFile(arq)
    sig = tuple((f.name, str(f.type)) for f in pf.schema_arrow)
    por_schema[sig].append(arq.parent.name)

print(f"=== {len(por_schema)} SCHEMAS ENCONTRADOS ===")
for i, (sig, modelos) in enumerate(por_schema.items(), 1):
    contagem = pd.Series(modelos).value_counts().to_dict()
    print(f"\nSchema {i} — modelos: {contagem}")
    for col, tipo in sig:
        print(f"  {col}: {tipo}")

# 2. Checa 1961 de HadGEM3-GC31-MM e MM-ENSEMBLE (calendário, nulos, duplicatas, tmax < tmin)
for modelo in ("HadGEM3-GC31-MM", "MM-ENSEMBLE"):
    arq = min((pasta / modelo).glob("*.parquet"))
    df = pd.read_parquet(arq)
    print(f"\n=== CHECK {modelo} ({arq.name}) ===")
    print(f"Linhas: {len(df):,} | data_ref nulos: {df['data_ref'].isna().sum()}")
    if "data_calendario" in df.columns and df["data_ref"].isna().any():
        print("Exemplos de data_calendario com data_ref NULL:",
              df.loc[df["data_ref"].isna(), "data_calendario"].unique()[:10])
    print("Duplicatas (codigo_ibge, data_ref):", df.duplicated(["codigo_ibge", "data_ref"]).sum())
    print("Casos tmax_c < tmin_c:", (df["tmax_c"] < df["tmin_c"]).sum())
    print("Municípios com pr_mm nulo:",
          df[df["pr_mm"].isna()][["codigo_ibge", "nome_municipio", "uf_sigla"]].drop_duplicates().to_dict("records"))