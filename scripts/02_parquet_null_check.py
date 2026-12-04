import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

load_dotenv()
pasta = Path(os.environ["BR_DWGD_MUNICIPAL_DIR"])
df = pd.read_parquet(pasta / "BR_DWGD_1961_municipal_daily.parquet")

codes = df["MUNICIPALITY_CODE"].astype("int64")
print(f"Códigos únicos: {codes.nunique()}")
print(f"Duplicatas (MUNICIPALITY_CODE, DATE): {df.duplicated(['MUNICIPALITY_CODE', 'DATE']).sum()}")
print(f"Casos TMAX < TMIN: {(df['TMAX'] < df['TMIN']).sum()}")

print("\nMunicípios com PREC nulo em 1961:")
print(
    df[df["PREC"].isna()][["MUNICIPALITY_CODE", "MUNICIPALITY", "UF_2"]]
    .drop_duplicates()
    .to_string(index=False)
)

print("\nMunicípios com U2 nulo (e PREC não nulo) em 1961:")
print(
    df[df["U2"].isna() & df["PREC"].notna()][["MUNICIPALITY_CODE", "MUNICIPALITY", "UF_2"]]
    .value_counts()
    .head(10)
)

print("\nPossíveis polígonos especiais (terminando em 00001/00002 ou fora do padrão):")
especiais = df[codes.isin([4300001, 4300002])][["MUNICIPALITY_CODE", "MUNICIPALITY", "UF_2"]].drop_duplicates()
print(especiais if not especiais.empty else "Nenhum (4300001/4300002 não presentes).")
