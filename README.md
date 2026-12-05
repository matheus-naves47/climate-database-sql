# Climate Database SQL (`climate-database-sql`)

Banco de dados analítico em **PostgreSQL** e pipeline de ingestão em **Python** para séries climáticas diárias municipais do Brasil, construído inicialmente sobre o conjunto **BR-DWGD (1961–2024)** extraído com polígonos oficiais do **`geobr`**.

Neste repositório está a reestruturação da versão inicial do banco de dados desenvolvida durante o projeto [***Cenários Futuros de Mudanças Climáticas em Regiões de Cafés Especiais no Brasil***](https://github.com/matheus-naves47/special-coffee-climate-change).

A primeira versão foi concebida apenas para atender às demandas daquele estudo, com estrutura simplificada e documentação mínima. O objetivo desta reestruturação é consolidar uma base bem modelada, documentada e reutilizável em novos projetos, além de organizar o pipeline de ingestão como um pacote Python.

Neste primeiro momento, o banco reúne séries diárias municipais para todos os municípios oficiais do IBGE extraídas do **BR-DWGD (1961–2024)** e do **CMIP6 Historical (`MM-ENSEMBLE`, 1961–2014)** — um ensemble multimodelo calculado a partir dos **10 GCMs catalogados** no repositório (`BCC-ESM1`, `CMCC-CM2-SR5`, `CMCC-ESM2`, `GFDL-ESM4`, `HadGEM3-GC31-MM`, `INM-CM4-8`, `IPSL-CM6A-LR`, `MIROC6`, `MPI-ESM1-2-HR` e `MRI-ESM2-0`). Os 10 modelos individuais já estão cadastrados em `dataset_climatico` e totalmente suportados pelo pipeline sob demanda, mas não foram carregados no banco local neste momento por questões de armazenamento local (os 10 GCMs somariam mais de 1 bilhão de registros adicionais). A modelagem também já prevê a incorporação futura de projeções **CMIP6 (SSP2-4.5 / SSP5-8.5)** e reanálises como o **ERA5**.

Posteriormente, serão avaliadas formas de disponibilizar a base de dados para uso geral.

## Visão Geral e Números

- **Cobertura geográfica**: 27 UFs e **5.571 municípios oficiais do IBGE** (`codigo_ibge` de 7 dígitos).
- **Volume carregado no `climate_db`**: **236.869.010 registros diários** (**~25,9 GB** em disco, distribuídos em 7 partições por década):
  - `br-dwgd` (`1961-01-01` a `2024-03-20`): **128.588.210** registros (`~15,1 GB`).
  - `cmip6-historical-mm-ensemble` (`1961-01-01` a `2014-12-26`): **108.280.800** registros (`~10,8 GB`) — ensemble dos 10 GCMs catalogados.
  - Os **10 GCMs individuais** permanecem cadastrados em `dataset_climatico` e prontos para carregamento sob demanda via `--dataset` (não carregados localmente por restrição de espaço em disco).
- **Performance validada (`EXPLAIN ANALYZE`)**:
  - Agregação de 4 anos de um município no `br-dwgd` via `vw_clima_municipal`: **~3,2 ms**.
  - Comparação **BR-DWGD vs. CMIP6 `MM-ENSEMBLE`** em 15 anos (`2000–2014`) para um município sobre **236,9 milhões de linhas**: **~16,7 ms** (*partition pruning* em apenas 2 décadas + `Index Scan` em 240 blocos).
- **Qualidade, calendários e idempotência**:
  - Validação pré-carregamento vetorizada (chaves, existência no IBGE, duplicidade intra-lote, `tmax_c >= tmin_c` e faixas físicas por variável).
  - Leitura dinâmica de schemas heterogêneos (ex.: 7 variáveis no BR-DWGD, 3 variáveis no CMIP6 e apenas `pr_mm` no `CMCC-CM2-SR5`).
  - Tratamento dirigido por metadados para modelos com calendário `360_day` (`HadGEM3-GC31-MM`), descartando dias inexistentes no calendário gregoriano e auditando o descarte em `log_ingestao`.
  - Descarte auditado de linhas 100% nulas (municípios fora da máscara da grade, como Fernando de Noronha/PE e Bombinhas/SC), preservando nulos parciais legítimos.
  - Carregamento via `COPY` para tabela temporária + `INSERT ... ON CONFLICT DO UPDATE` (100% idempotente) com trilha de auditoria em `log_ingestao`.

## Modelo Relacional

<img src="images/relational-model-diagram.svg" alt="relational_model"/>

## Estrutura do Repositório

```text
climate-database-sql/
├── sql/
│   ├── 01_schema.sql            # DDL, constraints físicas, partições por década e índices
│   ├── 02_seed_datasets.sql     # Seed idempotente do dataset br-dwgd
│   └── 03_views_analytics.sql   # Views vw_municipio_detalhado e vw_clima_municipal
├── data/
│   ├── reference/               # CSVs oficiais do IBGE (27 UFs e 5.571 municípios)
│   └── sample/                  # Amostras reais reproduzíveis (BR-DWGD e CMIP6 3 schemas)
├── scripts/
│   ├── 01_parquet_files_diagnostic.py        # Diagnóstico dos Parquets BR-DWGD
│   ├── 02_parquet_null_check.py              # Verificação de nulos e códigos IBGE/geobr
│   ├── 03_ingestion_sample.py                # Extração da amostra real BR-DWGD
│   ├── 04_cmip6_parquet_files_diagnostic.py   # Diagnóstico geral dos 594 Parquets CMIP6
│   ├── 04_cmip6_sample.py                    # Extração da amostra real CMIP6 (3 schemas)
│   └── 05_cmip6_calendar_schema_diagnostic.py # Diagnóstico de schemas e calendário 360_day
├── src/climate_db/
│   ├── config.py                # Configurações (.env), mapeamento de colunas e faixas físicas
│   ├── db.py                    # Engine SQLAlchemy, COPY + UPSERT e auditoria
│   ├── ibge.py                  # Download da API IBGE e carregamento das dimensões geográficas
│   ├── validation.py            # Filtragem de nulos totais e validação pré-carregamento
│   └── ingest.py                # Pipeline CLI parametrizado (--mode sample|full)
└── tests/
    ├── test_validation.py       # Testes unitários das regras físicas
    └── test_ingest_integration.py
```

## Como Reproduzir (Modo Amostra)

```bash
# 1. Ambiente Python
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
pip install pytest ruff

# 2. Variáveis de ambiente
cp .env.example .env
# Edite .env com suas credenciais PostgreSQL (ou exporte POSTGRES_PASSWORD)

# 3. Criar banco de amostra (uma única vez) e aplicar DDL + seeds + views
sudo -u postgres createdb -O "$USER" climate_db_sample
psql -h localhost -U "$USER" -d climate_db_sample -v ON_ERROR_STOP=1 -f sql/01_schema.sql
psql -h localhost -U "$USER" -d climate_db_sample -v ON_ERROR_STOP=1 -f sql/02_seed_datasets.sql
psql -h localhost -U "$USER" -d climate_db_sample -v ON_ERROR_STOP=1 -f sql/03_views_analytics.sql

# 4. Carregar dimensões IBGE e ingerir amostra real (1961 e 2024)
python -m climate_db.ibge --load --mode sample
python -m climate_db.ingest --mode sample

# 5. Validar linter e testes
ruff check src tests
pytest -v
```

## Carregamento Completo (BR-DWGD e CMIP6 Historical)

Com `BR_DWGD_MUNICIPAL_DIR` e `CMIP6_HISTORICAL_MUNICIPAL_DIR` configurados no `.env` e o banco `climate_db` inicializado:

```bash
# Dimensões IBGE (uma única vez)
python -m climate_db.ibge --load --mode full

# BR-DWGD (1961–2024)
python -m climate_db.ingest --mode full --dataset br-dwgd --skip-already-loaded

# CMIP6 Historical — Multi-Model Ensemble (1961–2014)
python -m climate_db.ingest --mode full --dataset cmip6-historical-mm-ensemble --skip-already-loaded

# Qualquer GCM individual sob demanda (ex.: MRI-ESM2-0, HadGEM3-GC31-MM, CMCC-CM2-SR5)
python -m climate_db.ingest --mode full --dataset cmip6-historical-mri-esm2-0 --skip-already-loaded
```