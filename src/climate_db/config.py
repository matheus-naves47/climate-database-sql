"""Configurações da aplicação, mapeamento de colunas e faixas físicas."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from sqlalchemy import URL

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
REFERENCE_DIR = DATA_DIR / "reference"
SAMPLE_DIR = DATA_DIR / "sample"
SQL_DIR = PROJECT_ROOT / "sql"

# Carrega .env sem sobrescrever variáveis já exportadas no terminal
load_dotenv(PROJECT_ROOT / ".env", override=False)

CLIMATE_COLUMNS: tuple[str, ...] = (
    "pr_mm",
    "tmax_c",
    "tmin_c",
    "eto_mm",
    "rh_pct",
    "rs_mj_m2",
    "u2_m_s",
)

# Subpastas oficiais dos 11 modelos CMIP6 historical
CMIP6_HISTORICAL_MODELS: dict[str, str] = {
    "cmip6-historical-mm-ensemble": "MM-ENSEMBLE",
    "cmip6-historical-bcc-esm1": "BCC-ESM1",
    "cmip6-historical-cmcc-cm2-sr5": "CMCC-CM2-SR5",
    "cmip6-historical-cmcc-esm2": "CMCC-ESM2",
    "cmip6-historical-gfdl-esm4": "GFDL-ESM4",
    "cmip6-historical-hadgem3-gc31-mm": "HadGEM3-GC31-MM",
    "cmip6-historical-inm-cm4-8": "INM-CM4-8",
    "cmip6-historical-ipsl-cm6a-lr": "IPSL-CM6A-LR",
    "cmip6-historical-miroc6": "MIROC6",
    "cmip6-historical-mpi-esm1-2-hr": "MPI-ESM1-2-HR",
    "cmip6-historical-mri-esm2-0": "MRI-ESM2-0",
}

# Mapeamento unificado aceitando tanto schema BR-DWGD quanto schema CMIP6
PARQUET_COLUMN_MAP: dict[str, str] = {
    # BR-DWGD
    "MUNICIPALITY_CODE": "codigo_ibge",
    "DATE": "data_ref",
    "PREC": "pr_mm",
    "TMAX": "tmax_c",
    "TMIN": "tmin_c",
    "ETO": "eto_mm",
    "RH": "rh_pct",
    "RS": "rs_mj_m2",
    "U2": "u2_m_s",
    # CMIP6 (climate-gridded-pipelines)
    "codigo_ibge": "codigo_ibge",
    "data_ref": "data_ref",
    "data_calendario": "data_calendario",
    "pr_mm": "pr_mm",
    "tmax_c": "tmax_c",
    "tmin_c": "tmin_c",
    "eto_mm": "eto_mm",
    "rh_pct": "rh_pct",
    "rs_mj_m2": "rs_mj_m2",
    "u2_m_s": "u2_m_s",
}

@dataclass(frozen=True)
class PhysicalBound:
    min_val: float
    max_val: float
    warn_max: float | None = None
    unit: str = ""


PHYSICAL_BOUNDS: dict[str, PhysicalBound] = {
    "pr_mm": PhysicalBound(min_val=0.0, max_val=600.0, warn_max=350.0, unit="mm/dia"),
    "tmax_c": PhysicalBound(min_val=-15.0, max_val=50.0, unit="°C"),
    "tmin_c": PhysicalBound(min_val=-20.0, max_val=45.0, unit="°C"),
    "eto_mm": PhysicalBound(min_val=0.0, max_val=20.0, unit="mm/dia"),
    "rh_pct": PhysicalBound(min_val=0.0, max_val=100.0, unit="%"),
    "rs_mj_m2": PhysicalBound(min_val=0.0, max_val=42.0, unit="MJ/m²/dia"),
    "u2_m_s": PhysicalBound(min_val=0.0, max_val=40.0, unit="m/s"),
}

@dataclass(frozen=True)
class DatabaseConfig:
    host: str
    port: int
    user: str
    password: str
    database: str

    def to_sqlalchemy_url(self) -> URL:
        return URL.create(
            drivername="postgresql+psycopg2",
            username=self.user,
            password=self.password,
            host=self.host,
            port=self.port,
            database=self.database,
        )


def get_database_config(
    mode: Literal["sample", "full"] = "sample",
    database_override: str | None = None,
) -> DatabaseConfig:
    password = os.getenv("POSTGRES_PASSWORD")
    if not password:
        raise RuntimeError("Defina POSTGRES_PASSWORD no terminal ou no arquivo .env.")

    default_db = (
        os.getenv("PGDATABASE_SAMPLE", "climate_db_sample")
        if mode == "sample"
        else os.getenv("PGDATABASE", "climate_db")
    )
    return DatabaseConfig(
        host=os.getenv("PGHOST", "localhost"),
        port=int(os.getenv("PGPORT", "5432")),
        user=os.getenv("PGUSER", "naves"),
        password=password,
        database=database_override or default_db,
    )


def get_municipal_parquet_dir(
    mode: Literal["sample", "full"],
    dataset_codigo: str = "br-dwgd",
) -> Path:
    if dataset_codigo == "br-dwgd":
        if mode == "sample":
            return SAMPLE_DIR
        return Path(os.environ["BR_DWGD_MUNICIPAL_DIR"])

    if dataset_codigo in CMIP6_HISTORICAL_MODELS:
        subfolder = CMIP6_HISTORICAL_MODELS[dataset_codigo]
        if mode == "sample":
            return SAMPLE_DIR / "cmip6-historical" / subfolder
        return Path(os.environ["CMIP6_HISTORICAL_MUNICIPAL_DIR"]) / subfolder

    raise ValueError(
        f"Dataset '{dataset_codigo}' sem diretório configurado em config.py. "
        "Informe --input-dir manualmente ou cadastre-o em config.py."
    )