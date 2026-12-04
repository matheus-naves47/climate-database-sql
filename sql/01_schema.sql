-- =============================================================================
-- climate-database-sql — DDL Principal (PostgreSQL 16+)
-- Escopo v1: séries climáticas diárias municipais (BR-DWGD / polígonos geobr),
-- com dimensão de datasets preparada para expansão posterior.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. DIMENSÕES GEOGRÁFICAS (IBGE)
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS uf (
    codigo_uf   SMALLINT    PRIMARY KEY,
    sigla       CHAR(2)     NOT NULL UNIQUE,
    nome        VARCHAR(60) NOT NULL UNIQUE,
    regiao_ibge VARCHAR(20) NOT NULL
        CHECK (regiao_ibge IN ('Norte', 'Nordeste', 'Centro-Oeste', 'Sudeste', 'Sul'))
);

COMMENT ON TABLE uf IS 'Unidades da Federação do Brasil conforme códigos oficiais do IBGE.';

CREATE TABLE IF NOT EXISTS municipio (
    codigo_ibge      INTEGER      PRIMARY KEY,
    nome             VARCHAR(120) NOT NULL,
    nome_normalizado VARCHAR(120) NOT NULL,
    codigo_uf        SMALLINT     NOT NULL REFERENCES uf (codigo_uf),
    CONSTRAINT uq_municipio_nome_uf UNIQUE (nome, codigo_uf)
);

CREATE INDEX IF NOT EXISTS idx_municipio_uf ON municipio (codigo_uf);
CREATE INDEX IF NOT EXISTS idx_municipio_nome_norm ON municipio (nome_normalizado);

COMMENT ON TABLE municipio IS 'Municípios brasileiros identificados pelo código oficial IBGE de 7 dígitos (compatível com geobr).';
COMMENT ON COLUMN municipio.nome_normalizado IS 'Nome sem acentos e em minúsculas para buscas tolerantes.';

-- -----------------------------------------------------------------------------
-- 2. DIMENSÃO DE DATASETS / FONTES CLIMÁTICAS
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS dataset_climatico (
    id_dataset          SMALLSERIAL  PRIMARY KEY,
    codigo              VARCHAR(80)  NOT NULL UNIQUE,
    nome                VARCHAR(150) NOT NULL,
    tipo_fonte          VARCHAR(30)  NOT NULL
        CHECK (tipo_fonte IN ('observacional', 'reanalise', 'projecao', 'satelite', 'estacao')),
    modelo_climatico    VARCHAR(80),
    cenario             VARCHAR(40)  NOT NULL DEFAULT 'historico',
    resolucao_espacial  VARCHAR(40),
    resolucao_temporal  VARCHAR(20)  NOT NULL DEFAULT 'diaria'
        CHECK (resolucao_temporal IN ('horaria', 'diaria', 'mensal', 'anual')),
    versao              VARCHAR(40),
    instituicao_origem  VARCHAR(120),
    data_inicio         DATE,
    data_fim            DATE,
    metadados           JSONB        NOT NULL DEFAULT '{}'::jsonb,
    criado_em           TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE dataset_climatico IS 'Catálogo de fontes, modelos e cenários climáticos.';

-- -----------------------------------------------------------------------------
-- 3. TABELA DE DADOS CLIMÁTICOS DIÁRIOS MUNICIPAIS (PARTICIONADA POR DÉCADA)
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS clima_diario_municipal (
    id_dataset  SMALLINT      NOT NULL REFERENCES dataset_climatico (id_dataset),
    codigo_ibge INTEGER       NOT NULL REFERENCES municipio (codigo_ibge),
    data_ref    DATE          NOT NULL,
    pr_mm       NUMERIC(7, 2),
    tmax_c      NUMERIC(5, 2),
    tmin_c      NUMERIC(5, 2),
    eto_mm      NUMERIC(6, 2),
    rh_pct      NUMERIC(5, 2),
    rs_mj_m2    NUMERIC(6, 2),
    u2_m_s      NUMERIC(5, 2),

    PRIMARY KEY (id_dataset, codigo_ibge, data_ref),

    CONSTRAINT chk_pr_mm        CHECK (pr_mm IS NULL OR (pr_mm >= 0 AND pr_mm <= 1000)),
    CONSTRAINT chk_tmax_c       CHECK (tmax_c IS NULL OR (tmax_c >= -30 AND tmax_c <= 60)),
    CONSTRAINT chk_tmin_c       CHECK (tmin_c IS NULL OR (tmin_c >= -30 AND tmin_c <= 60)),
    CONSTRAINT chk_tmax_ge_tmin CHECK (tmax_c IS NULL OR tmin_c IS NULL OR tmax_c >= tmin_c),
    CONSTRAINT chk_eto_mm       CHECK (eto_mm IS NULL OR (eto_mm >= 0 AND eto_mm <= 30)),
    CONSTRAINT chk_rh_pct       CHECK (rh_pct IS NULL OR (rh_pct >= 0 AND rh_pct <= 100)),
    CONSTRAINT chk_rs_mj_m2     CHECK (rs_mj_m2 IS NULL OR (rs_mj_m2 >= 0 AND rs_mj_m2 <= 50)),
    CONSTRAINT chk_u2_m_s       CHECK (u2_m_s IS NULL OR (u2_m_s >= 0 AND u2_m_s <= 60)),
    CONSTRAINT chk_ao_menos_uma_medicao CHECK (
        pr_mm IS NOT NULL OR tmax_c IS NOT NULL OR tmin_c IS NOT NULL
        OR eto_mm IS NOT NULL OR rh_pct IS NOT NULL OR rs_mj_m2 IS NOT NULL OR u2_m_s IS NOT NULL
    )
) PARTITION BY RANGE (data_ref);

-- Índice BRIN para consultas por intervalo de datas
CREATE INDEX IF NOT EXISTS idx_clima_mun_data_brin
    ON clima_diario_municipal USING BRIN (data_ref);

COMMENT ON TABLE clima_diario_municipal IS 'Séries climáticas diárias por município IBGE e dataset climático, particionadas por década.';
COMMENT ON COLUMN clima_diario_municipal.pr_mm IS 'Precipitação média diária no polígono do município (mm/dia).';
COMMENT ON COLUMN clima_diario_municipal.tmax_c IS 'Temperatura máxima diária do ar (°C).';
COMMENT ON COLUMN clima_diario_municipal.tmin_c IS 'Temperatura mínima diária do ar (°C).';
COMMENT ON COLUMN clima_diario_municipal.eto_mm IS 'Evapotranspiração de referência diária (mm/dia).';
COMMENT ON COLUMN clima_diario_municipal.rh_pct IS 'Umidade relativa média diária do ar (%).';
COMMENT ON COLUMN clima_diario_municipal.rs_mj_m2 IS 'Radiação solar global diária incidente (MJ/m²/dia).';
COMMENT ON COLUMN clima_diario_municipal.u2_m_s IS 'Velocidade média diária do vento a 2 metros (m/s).';

-- Partições por década cobrindo 1960–2029 + partição DEFAULT de segurança
DO $$
DECLARE
    decada   INT;
    data_ini DATE;
    data_fim DATE;
    nome_p   TEXT;
BEGIN
    FOR decada IN 1960..2020 BY 10 LOOP
        data_ini := make_date(decada, 1, 1);
        data_fim := make_date(decada + 10, 1, 1);
        nome_p   := format('clima_diario_municipal_%s_%s', decada, decada + 9);

        EXECUTE format(
            'CREATE TABLE IF NOT EXISTS %I PARTITION OF clima_diario_municipal FOR VALUES FROM (%L) TO (%L)',
            nome_p, data_ini, data_fim
        );
    END LOOP;

    EXECUTE 'CREATE TABLE IF NOT EXISTS clima_diario_municipal_default PARTITION OF clima_diario_municipal DEFAULT';
END $$;

-- -----------------------------------------------------------------------------
-- 4. AUDITORIA DE INGESTÃO
-- -----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS log_ingestao (
    id_execucao              BIGSERIAL     PRIMARY KEY,
    dataset_codigo           VARCHAR(80)   NOT NULL,
    modo                     VARCHAR(20)   NOT NULL,
    arquivo_origem           TEXT          NOT NULL,
    linhas_lidas             INTEGER       NOT NULL,
    linhas_descartadas_nulas INTEGER       NOT NULL DEFAULT 0,
    linhas_carregadas        INTEGER       NOT NULL,
    alertas_validacao        INTEGER       NOT NULL DEFAULT 0,
    status                   VARCHAR(25)   NOT NULL
        CHECK (status IN ('sucesso', 'sucesso_com_alertas', 'falha')),
    detalhes                 JSONB         NOT NULL DEFAULT '{}'::jsonb,
    duracao_segundos         NUMERIC(10, 3),
    executado_em             TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE log_ingestao IS 'Auditoria de execuções do pipeline: contagens, linhas nulas descartadas, alertas e duração.';