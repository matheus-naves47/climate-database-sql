import os
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
from dotenv import load_dotenv

load_dotenv()
pasta = Path(os.environ["CMIP6_HISTORICAL_MUNICIPAL_DIR"])
arquivos = sorted(pasta.rglob("*.parquet"))

print(f"Diretório: {pasta}")
print(f"Total de arquivos .parquet: {len(arquivos)}")
if not arquivos:
    raise SystemExit("Nenhum .parquet encontrado! Verifique CMIP6_HISTORICAL_MUNICIPAL_DIR no .env.")

# Mostra subpastas/estrutura relativa (caso haja separação por modelo/cenário)
subpastas = sorted({str(a.parent.relative_to(pasta)) for a in arquivos})
print(f"Subpastas encontradas ({len(subpastas)}): {subpastas[:15]}")
print("Exemplos de arquivos:")
for arq in arquivos[:5]:
    print(f"  - {arq.relative_to(pasta)}")
if len(arquivos) > 5:
    print("  ...")
    for arq in arquivos[-3:]:
        print(f"  - {arq.relative_to(pasta)}")

total_linhas = 0
total_bytes = 0
schemas = set()
for arq in arquivos:
    pf = pq.ParquetFile(arq)
    total_linhas += pf.metadata.num_rows
    total_bytes += arq.stat().st_size
    schemas.add(tuple((f.name, str(f.type)) for f in pf.schema_arrow))

print(f"\nTotal de linhas (todos os arquivos): {total_linhas:,}")
print(f"Tamanho total em disco: {total_bytes / (1024**2):.1f} MB")
print(f"Quantidade de schemas distintos: {len(schemas)}")

print("\n=== SCHEMA DO PRIMEIRO ARQUIVO ===")
print(pq.read_schema(arquivos[0]))

for label, arq in [("PRIMEIRO", arquivos[0]), ("ÚLTIMO", arquivos[-1])]:
    print(f"\n=== INSPEÇÃO DETALHADA: {label} ({arq.relative_to(pasta)}) ===")
    df = pd.read_parquet(arq)
    print(f"Shape: {df.shape}")
    print("\nPrimeiras 3 linhas:")
    print(df.head(3).to_string())
    print("\nNulos por coluna:")
    print(df.isna().sum())

    num_cols = df.select_dtypes(include="number").columns
    if len(num_cols) > 0:
        print("\nResumo numérico (min / mediana / p99 / max):")
        stats = pd.DataFrame(
            {
                "min": df[num_cols].min(),
                "median": df[num_cols].median(),
                "p99": df[num_cols].quantile(0.99),
                "max": df[num_cols].max(),
            }
        )
        print(stats.round(3).to_string())

    # Checa coluna de data (qualquer nome comum)
    for date_col in ("DATE", "date", "data_ref", "time"):
        if date_col in df.columns:
            parsed = pd.to_datetime(df[date_col], errors="coerce")
            print(
                f"\nDatas ({date_col}): min={parsed.min()}, max={parsed.max()}, "
                f"invalidas={parsed.isna().sum()}"
            )
            break