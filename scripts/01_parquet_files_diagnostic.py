import os
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
from dotenv import load_dotenv

load_dotenv()
pasta = Path(os.environ["BR_DWGD_MUNICIPAL_DIR"])
arquivos = sorted(pasta.glob("*.parquet"))

print(f"Diretório: {pasta}")
print(f"Total de arquivos .parquet: {len(arquivos)}")
if not arquivos:
    raise SystemExit("Nenhum .parquet encontrado! Verifique BR_DWGD_MUNICIPAL_DIR no .env.")

print(f"Primeiro arquivo: {arquivos[0].name}")
print(f"Último arquivo:   {arquivos[-1].name}")

total_linhas = 0
total_bytes = 0
schemas = set()
for arq in arquivos:
    pf = pq.ParquetFile(arq)
    total_linhas += pf.metadata.num_rows
    total_bytes += arq.stat().st_size
    schemas.add(tuple((f.name, str(f.type)) for f in pf.schema_arrow))

print(f"Total de linhas (todos os arquivos): {total_linhas:,}")
print(f"Tamanho total em disco: {total_bytes / (1024**2):.1f} MB")
print(f"Quantidade de schemas distintos entre arquivos: {len(schemas)}")

print("\n=== SCHEMA DO PRIMEIRO ARQUIVO ===")
print(pq.read_schema(arquivos[0]))

for label, arq in [("PRIMEIRO", arquivos[0]), ("ÚLTIMO", arquivos[-1])]:
    print(f"\n=== INSPEÇÃO DETALHADA: {label} ({arq.name}) ===")
    df = pd.read_parquet(arq)
    print(f"Shape: {df.shape}")
    print("\nPrimeiras 3 linhas:")
    print(df.head(3).to_string())
    print("\nNulos por coluna:")
    print(df.isna().sum())
    print("\nResumo numérico (min / mediana / p99 / max):")
    num_cols = df.select_dtypes(include="number").columns
    stats = pd.DataFrame({
        "min": df[num_cols].min(),
        "median": df[num_cols].median(),
        "p99": df[num_cols].quantile(0.99),
        "max": df[num_cols].max(),
    })
    print(stats.round(3).to_string())