-- Extensão útil para gerar IDs únicos (já ativa por padrão no Supabase)
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ==============================================================================
-- 1. FORNECEDORES / FAVORECIDOS (Empresas e Pessoas Físicas)
-- ==============================================================================
CREATE TABLE fornecedores (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    documento       VARCHAR(18) UNIQUE NOT NULL, -- CNPJ ou CPF (salve só números)
    tipo_pessoa     VARCHAR(2) NOT NULL CHECK (tipo_pessoa IN ('PJ', 'PF')),
    razao_social    TEXT NOT NULL,
    nome_fantasia   TEXT,
    municipio       VARCHAR(100),
    uf              CHAR(2),
    atualizado_em   TIMESTAMPTZ DEFAULT NOW()
);

-- ==============================================================================
-- 2. ÓRGÃOS / UNIDADES GESTORAS (Prefeitura, Câmara, Fundos de Saúde/Educação)
-- ==============================================================================
CREATE TABLE orgaos (
    id              SERIAL PRIMARY KEY,
    codigo_orgao    VARCHAR(30) UNIQUE NOT NULL,
    nome            TEXT NOT NULL,               -- ex: "Secretaria Municipal de Saúde"
    poder           VARCHAR(20) NOT NULL CHECK (poder IN ('EXECUTIVO', 'LEGISLATIVO'))
);

-- ==============================================================================
-- 3. RECEITAS E TRANSFERÊNCIAS (FPM, Convênios, Impostos Próprios, etc.)
-- ==============================================================================
CREATE TABLE receitas (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    fonte_dados         VARCHAR(30) NOT NULL,    -- ex: 'PORTAL_FEDERAL', 'TCE_MG', 'PREFEITURA'
    ano                 INT NOT NULL,
    mes                 INT NOT NULL CHECK (mes BETWEEN 1 AND 12),
    orgao_repassador    TEXT,                    -- ex: 'Ministério da Saúde'
    programa            TEXT,                    -- ex: 'Atenção Primária'
    categoria_economica VARCHAR(100),            -- ex: 'Transferências Correntes'
    descricao           TEXT,
    valor_previsto      NUMERIC(15, 2) DEFAULT 0,
    valor_arrecadado    NUMERIC(15, 2) NOT NULL DEFAULT 0,
    data_registro       DATE,
    -- Chave para evitar duplicar a mesma linha quando o robô rodar de novo
    hash_origem         VARCHAR(64) UNIQUE NOT NULL,
    criado_em           TIMESTAMPTZ DEFAULT NOW()
);

-- ==============================================================================
-- 4. LICITAÇÕES E CONTRATOS
-- ==============================================================================
CREATE TABLE contratos (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    numero_contrato     VARCHAR(50) NOT NULL,
    ano                 INT NOT NULL,
    orgao_id            INT REFERENCES orgaos(id),
    fornecedor_id       UUID REFERENCES fornecedores(id),
    modalidade          VARCHAR(80),             -- ex: 'Pregão Eletrônico', 'Dispensa de Licitação'
    numero_processo     VARCHAR(50),
    objeto              TEXT NOT NULL,           -- Descrição do serviço/compra
    valor_inicial       NUMERIC(15, 2) NOT NULL DEFAULT 0,
    valor_atual         NUMERIC(15, 2) NOT NULL DEFAULT 0, -- Com aditivos somados
    data_assinatura     DATE,
    data_inicio         DATE,
    data_fim            DATE,
    status              VARCHAR(30) DEFAULT 'VIGENTE',
    url_documento       TEXT,                    -- Link para o PDF no portal
    hash_origem         VARCHAR(64) UNIQUE NOT NULL,
    atualizado_em       TIMESTAMPTZ DEFAULT NOW()
);

-- Aditivos de contrato (fundamental para detectar aumentos fora do normal)
CREATE TABLE aditivos_contrato (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    contrato_id         UUID NOT NULL REFERENCES contratos(id) ON DELETE CASCADE,
    numero_aditivo      VARCHAR(30) NOT NULL,
    tipo                VARCHAR(50),             -- ex: 'ACRESCIMO_VALOR', 'PRORROGACAO_PRAZO'
    valor_aditado       NUMERIC(15, 2) DEFAULT 0,
    data_assinatura     DATE,
    justificativa       TEXT,
    hash_origem         VARCHAR(64) UNIQUE NOT NULL
);

-- ==============================================================================
-- 5. EMPENHOS E DESPESAS (Coração da fiscalização)
-- ==============================================================================
CREATE TABLE empenhos (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    numero_empenho      VARCHAR(50) NOT NULL,
    ano                 INT NOT NULL,
    data_empenho        DATE NOT NULL,
    orgao_id            INT REFERENCES orgaos(id),
    fornecedor_id       UUID REFERENCES fornecedores(id),
    contrato_id         UUID REFERENCES contratos(id), -- Pode ser nulo (compras diretas)
    funcao              VARCHAR(100),            -- ex: 'Saúde', 'Educação', 'Urbanismo'
    elemento_despesa    VARCHAR(100),            -- ex: 'Material de Consumo', 'Diárias'
    modalidade_licitacao VARCHAR(80),            -- ex: 'Dispensa', 'Inexigibilidade'
    historico           TEXT,                    -- Descrição detalhada do gasto
    -- Separados em colunas para NUNCA somar os 3 como se fossem gastos diferentes
    valor_empenhado     NUMERIC(15, 2) NOT NULL DEFAULT 0,
    valor_liquidado     NUMERIC(15, 2) NOT NULL DEFAULT 0,
    valor_pago          NUMERIC(15, 2) NOT NULL DEFAULT 0,
    fonte_dados         VARCHAR(30) NOT NULL,    -- ex: 'TCE_MG', 'PREFEITURA', 'CAMARA'
    hash_origem         VARCHAR(64) UNIQUE NOT NULL,
    atualizado_em       TIMESTAMPTZ DEFAULT NOW()
);

-- Movimentações detalhadas (cada pagamento parcial ou liquidação com data exata)
CREATE TABLE movimentacoes_empenho (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    empenho_id          UUID NOT NULL REFERENCES empenhos(id) ON DELETE CASCADE,
    tipo                VARCHAR(20) NOT NULL CHECK (tipo IN ('LIQUIDACAO', 'PAGAMENTO', 'ANULACAO')),
    data_movimento      DATE NOT NULL,
    valor               NUMERIC(15, 2) NOT NULL,
    documento_fiscal    VARCHAR(80),             -- Número da Nota Fiscal, quando disponível
    hash_origem         VARCHAR(64) UNIQUE NOT NULL
);

-- ==============================================================================
-- 6. ALERTAS AUTOMÁTICOS (Para a aba de "Gastos em Destaque" do app)
-- ==============================================================================
CREATE TABLE alertas (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tipo_alerta         VARCHAR(60) NOT NULL,    -- ex: 'ADITIVO_ACIMA_25', 'DISPENSA_ALTA'
    severidade          VARCHAR(15) NOT NULL CHECK (severidade IN ('BAIXA', 'MEDIA', 'ALTA')),
    titulo              TEXT NOT NULL,
    descricao           TEXT NOT NULL,
    empenho_id          UUID REFERENCES empenhos(id),
    contrato_id         UUID REFERENCES contratos(id),
    fornecedor_id       UUID REFERENCES fornecedores(id),
    detectado_em        TIMESTAMPTZ DEFAULT NOW()
);

-- ==============================================================================
-- 7. ÍNDICES (Deixam as buscas e o painel rápidos)
-- ==============================================================================
CREATE INDEX idx_receitas_ano_mes ON receitas(ano, mes);
CREATE INDEX idx_empenhos_ano_data ON empenhos(ano, data_empenho);
CREATE INDEX idx_empenhos_fornecedor ON empenhos(fornecedor_id);
CREATE INDEX idx_empenhos_funcao ON empenhos(funcao);
CREATE INDEX idx_contratos_fornecedor ON contratos(fornecedor_id);
CREATE INDEX idx_alertas_severidade ON alertas(severidade, detectado_em DESC);
