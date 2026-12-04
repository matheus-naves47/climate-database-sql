"""Referência oficial IBGE (UFs e municípios) e verificação contra os Parquets."""

from __future__ import annotations

import argparse
import csv
import json
import re
import unicodedata
import urllib.request
from pathlib import Path

import pandas as pd
from sqlalchemy import Engine, text

from climate_db.config import (
    REFERENCE_DIR,
    get_database_config,
    get_municipal_parquet_dir,
)
from climate_db.db import copy_upsert_dataframe, create_db_engine

IBGE_UFS_URL = "https://servicodados.ibge.gov.br/api/v1/localidades/estados?orderBy=id"
IBGE_MUNICIPIOS_URL = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios?orderBy=id"

UFS_CSV = REFERENCE_DIR / "ufs_ibge.csv"
MUNICIPIOS_CSV = REFERENCE_DIR / "municipios_ibge.csv"


def normalize_name(name: str) -> str:
    nfkd = unicodedata.normalize("NFKD", str(name).strip())
    ascii_only = "".join(c for c in nfkd if not unicodedata.combining(c)).lower()
    ascii_only = re.sub(r"[-'’`´/]+", " ", ascii_only)
    ascii_only = re.sub(r"[^a-z0-9 ]+", " ", ascii_only)
    return re.sub(r"\s+", " ", ascii_only).strip()


def refresh_ibge_csvs() -> tuple[int, int]:
    """Baixa UFs e municípios da API oficial do IBGE para data/reference/."""
    REFERENCE_DIR.mkdir(parents=True, exist_ok=True)

    with urllib.request.urlopen(IBGE_UFS_URL, timeout=30) as resp:
        ufs_raw = json.loads(resp.read().decode("utf-8"))
    with urllib.request.urlopen(IBGE_MUNICIPIOS_URL, timeout=30) as resp:
        mun_raw = json.loads(resp.read().decode("utf-8"))

    ufs = sorted(
        (
            {
                "codigo_uf": int(u["id"]),
                "sigla": u["sigla"].strip().upper(),
                "nome": u["nome"].strip(),
                "regiao_ibge": u["regiao"]["nome"].strip(),
            }
            for u in ufs_raw
        ),
        key=lambda r: r["codigo_uf"],
    )
    with UFS_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["codigo_uf", "sigla", "nome", "regiao_ibge"])
        w.writeheader()
        w.writerows(ufs)

    municipios = sorted(
        (
            {
                "codigo_ibge": int(m["id"]),
                "nome": m["nome"].strip(),
                "nome_normalizado": normalize_name(m["nome"]),
                "codigo_uf": int(m["id"]) // 100000,
            }
            for m in mun_raw
        ),
        key=lambda r: r["codigo_ibge"],
    )
    with MUNICIPIOS_CSV.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["codigo_ibge", "nome", "nome_normalizado", "codigo_uf"])
        w.writeheader()
        w.writerows(municipios)

    return len(ufs), len(municipios)


def load_ibge_dimensions(engine: Engine) -> tuple[int, int]:
    """Popula as tabelas `uf` e `municipio` de forma idempotente."""
    df_ufs = pd.read_csv(UFS_CSV)
    n_ufs = copy_upsert_dataframe(
        engine,
        df_ufs,
        target_table="uf",
        columns=["codigo_uf", "sigla", "nome", "regiao_ibge"],
        conflict_columns=["codigo_uf"],
    )

    df_mun = pd.read_csv(MUNICIPIOS_CSV)
    n_mun = copy_upsert_dataframe(
        engine,
        df_mun,
        target_table="municipio",
        columns=["codigo_ibge", "nome", "nome_normalizado", "codigo_uf"],
        conflict_columns=["codigo_ibge"],
    )
    return n_ufs, n_mun


def verify_parquet_codes_against_db(engine: Engine, parquet_path: Path) -> None:
    """Confere se 100% dos MUNICIPALITY_CODE do Parquet existem na tabela municipio."""
    df = pd.read_parquet(parquet_path, columns=["MUNICIPALITY_CODE", "MUNICIPALITY", "UF_2"])
    df["codigo_ibge"] = df["MUNICIPALITY_CODE"].astype("int64")
    parquet_codes = set(df["codigo_ibge"].unique())

    with engine.connect() as conn:
        db_codes = {
            int(row[0])
            for row in conn.execute(text("SELECT codigo_ibge FROM municipio")).fetchall()
        }

    missing_in_db = sorted(parquet_codes - db_codes)
    missing_in_parquet = sorted(db_codes - parquet_codes)
    print(f"Códigos no Parquet ({parquet_path.name}): {len(parquet_codes)}")
    print(f"Códigos na tabela municipio:              {len(db_codes)}")
    print(f"No Parquet mas AUSENTES no banco:         {len(missing_in_db)}")
    print(f"No banco mas ausentes no Parquet:         {len(missing_in_parquet)}")
    if missing_in_db:
        print("Amostra ausentes no banco:", missing_in_db[:10])


def main() -> None:
    parser = argparse.ArgumentParser(description="Gerencia dimensões IBGE (uf e municipio).")
    parser.add_argument("--refresh", action="store_true", help="Baixa CSVs da API do IBGE.")
    parser.add_argument("--load", action="store_true", help="Carrega uf e municipio no PostgreSQL.")
    parser.add_argument("--verify-parquet", action="store_true", help="Bate códigos do Parquet 1961 com o banco.")
    parser.add_argument("--mode", choices=["sample", "full"], default="sample")
    args = parser.parse_args()

    if args.refresh:
        n_ufs, n_mun = refresh_ibge_csvs()
        print(f"CSVs IBGE atualizados: {n_ufs} UFs, {n_mun} municípios.")

    if args.load or args.verify_parquet:
        engine = create_db_engine(get_database_config(mode=args.mode))
        try:
            if args.load:
                n_ufs, n_mun = load_ibge_dimensions(engine)
                print(f"Dimensões carregadas em '{args.mode}': {n_ufs} UFs, {n_mun} municípios.")
            if args.verify_parquet:
                first_parquet = min(get_municipal_parquet_dir("full").glob("*.parquet"))[0]
                verify_parquet_codes_against_db(engine, first_parquet)
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()