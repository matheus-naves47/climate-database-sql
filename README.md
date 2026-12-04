# Climate Database SQL (`climate-database-sql`)

Banco de dados analítico em **PostgreSQL** e pipeline de ingestão em **Python** para séries climáticas diárias municipais do Brasil, construído inicialmente sobre o conjunto **BR-DWGD (1961–2024)** extraído com polígonos oficiais do **`geobr`**.

Neste repositório está a reestruturação da versão inicial do banco de dados desenvolvida durante o projeto [***Cenários Futuros de Mudanças Climáticas em Regiões de Cafés Especiais no Brasil***](https://github.com/matheus-naves47/special-coffee-climate-change).

A primeira versão foi concebida apenas para atender às demandas daquele estudo, com estrutura simplificada e documentação mínima. O objetivo desta reestruturação é consolidar uma base bem modelada, documentada e reutilizável em novos projetos, além de organizar o pipeline de ingestão como um pacote Python.

Neste primeiro momento, o banco reúne séries diárias extraídas do **BR-DWGD** para todos os municípios oficiais do IBGE, cobrindo o período de 1961 a 2024. A modelagem já foi preparada para receber expansões futuras com outras bases climáticas amplamente utilizadas em pesquisa, como **ERA5** e **CMIP6**, que também serão incorporadas neste repositório.

Posteriormente, serão avaliadas formas de disponibilizar a base de dados para uso geral.

## Visão Geral e Números

- **Cobertura geográfica**: 27 UFs e **5.571 municípios oficiais do IBGE** (`codigo_ibge` de 7 dígitos).
- **Volume carregado (BR-DWGD 1961–2024)**: **128.588.210 registros diários** (~15,1 GB em disco, distribuídos em 7 partições por década).
- **Performance validada (`EXPLAIN ANALYZE`)**: agregação de 4 anos de um município via `vw_clima_municipal` em **~3,2 ms**, utilizando *partition pruning* por década + `Index Scan` na chave primária composta.
- **Qualidade e idempotência**:
  - Validação pré-carregamento vetorizada (chaves, existência no IBGE, duplicidade intra-lote, `tmax_c >= tmin_c` e faixas físicas por variável).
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
│   └── sample/                  # Amostra real reproduzível (1961 e 2024, 8 municípios)
├── scripts/
│   ├── 01_parquet_files_diagnostic.py  # Diagnóstico de volume, schema e estatísticas dos Parquets
│   ├── 02_parquet_null_check.py        # Verificação de nulos, duplicatas e códigos IBGE/geobr
│   └── 03_ingestion_sample.py          # Extração da amostra real reproduzível em data/sample/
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

## Carregamento Completo (BR-DWGD 1961–2024)

Com `BR_DWGD_MUNICIPAL_DIR` configurado no `.env` e o banco `climate_db` inicializado:

```bash
python -m climate_db.ibge --load --mode full
python -m climate_db.ingest --mode full --skip-already-loaded
```