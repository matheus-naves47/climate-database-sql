INSERT INTO dataset_climatico (
    codigo,
    nome,
    tipo_fonte,
    modelo_climatico,
    cenario,
    resolucao_espacial,
    resolucao_temporal,
    versao,
    instituicao_origem,
    data_inicio,
    data_fim,
    metadados
)
VALUES (
    'br-dwgd',
    'BR-DWGD (Brazilian Daily Weather Gridded Data)',
    'observacional',
    'BR-DWGD',
    'historico',
    '0.1 deg (~10 km)',
    'diaria',
    '3.2',
    'UFES / Xavier et al.',
    '1961-01-01',
    '2024-03-20',
    '{"poligonos": "geobr", "agregacao_espacial": "media ponderada (exactextract)"}'::jsonb
)
ON CONFLICT (codigo) DO UPDATE
SET nome               = EXCLUDED.nome,
    resolucao_espacial = EXCLUDED.resolucao_espacial,
    versao             = EXCLUDED.versao,
    data_inicio        = EXCLUDED.data_inicio,
    data_fim           = EXCLUDED.data_fim,
    metadados          = EXCLUDED.metadados;