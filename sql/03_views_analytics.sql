-- =============================================================================
-- climate-database-sql — Views Analíticas
-- =============================================================================

CREATE OR REPLACE VIEW vw_municipio_detalhado AS
SELECT
    m.codigo_ibge,
    m.nome             AS nome_municipio,
    m.nome_normalizado AS municipio_normalizado,
    u.codigo_uf,
    u.sigla            AS uf_sigla,
    u.nome             AS uf_nome,
    u.regiao_ibge
FROM municipio m
JOIN uf u ON u.codigo_uf = m.codigo_uf;

COMMENT ON VIEW vw_municipio_detalhado IS 'Municípios brasileiros com sigla/nome da UF e Grande Região do IBGE.';

CREATE OR REPLACE VIEW vw_clima_municipal AS
SELECT
    d.codigo           AS dataset_codigo,
    d.modelo_climatico,
    d.cenario,
    m.codigo_ibge,
    m.nome             AS nome_municipio,
    m.nome_normalizado AS municipio_normalizado,
    u.sigla            AS uf_sigla,
    u.regiao_ibge,
    c.data_ref,
    c.pr_mm,
    c.tmax_c,
    c.tmin_c,
    ROUND(((c.tmax_c + c.tmin_c) / 2.0)::numeric, 2) AS tmed_c,
    c.eto_mm,
    c.rh_pct,
    c.rs_mj_m2,
    c.u2_m_s
FROM clima_diario_municipal c
JOIN dataset_climatico d ON d.id_dataset = c.id_dataset
JOIN municipio m         ON m.codigo_ibge = c.codigo_ibge
JOIN uf u                ON u.codigo_uf = m.codigo_uf;

COMMENT ON VIEW vw_clima_municipal IS 'Série climática diária municipal enriquecida com dataset, município, UF e tmed_c derivada.';