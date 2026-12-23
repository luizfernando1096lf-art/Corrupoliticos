-- =====================================================================
-- Corrupoliticos — Transparência Parlamentar
-- Esquema MySQL 8.x / MariaDB 10.5+ (utf8mb4)
-- Execute manualmente (o banco precisa existir antes do schema):
--   mysql -u root -p -e "CREATE DATABASE IF NOT EXISTS corrupoliticos CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
--   mysql -u root -p corrupoliticos < schema.sql
-- O aplicativo também cria o banco e estas tabelas automaticamente na inicialização.
-- =====================================================================

SET NAMES utf8mb4;

-- ---------------------------------------------------------------------
-- Parlamentares (deputados federais e senadores)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS parlamentares (
    id                  BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    fonte               VARCHAR(10)     NOT NULL COMMENT 'camara | senado',
    id_externo          VARCHAR(40)     NOT NULL COMMENT 'ID oficial na casa legislativa',
    nome                VARCHAR(180)    NOT NULL,
    nome_normalizado    VARCHAR(180)    NOT NULL COMMENT 'Nome sem acento, maiúsculo (usado no pareamento)',
    nome_civil          VARCHAR(180)    NULL     COMMENT 'Nome civil completo publicado pela casa',
    cargo               VARCHAR(30)     NOT NULL COMMENT 'Deputado Federal | Senador',
    partido             VARCHAR(80)     NULL,
    uf                  CHAR(2)         NULL,
    url_foto            VARCHAR(700)    NULL,
    email               VARCHAR(200)    NULL,
    ativo               TINYINT(1)      NOT NULL DEFAULT 1,
    ultima_atualizacao  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_parlamentar_fonte_externo (fonte, id_externo),
    KEY ix_parlamentar_nome (nome_normalizado),
    KEY ix_parlamentar_cargo (cargo),
    KEY ix_parlamentar_partido (partido),
    KEY ix_parlamentar_uf (uf),
    KEY ix_parlamentar_ativo (ativo)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- Categorias de gasto (descrição original -> categoria normalizada)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS categorias_gasto (
    id                      INT UNSIGNED NOT NULL AUTO_INCREMENT,
    descricao_original      VARCHAR(255) NOT NULL,
    categoria_normalizada   VARCHAR(120) NOT NULL,
    criado_em               DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_categoria_descricao (descricao_original),
    KEY ix_categoria_normalizada (categoria_normalizada)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- Despesas (CEAP da Câmara e CEAPS do Senado)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS despesas (
    id                   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    parlamentar_id       BIGINT UNSIGNED NOT NULL,
    categoria_id         INT UNSIGNED    NOT NULL,
    fonte                VARCHAR(10)     NOT NULL COMMENT 'camara | senado',
    ano                  SMALLINT UNSIGNED NOT NULL,
    mes                  TINYINT UNSIGNED  NOT NULL,
    data_documento       DATE            NULL,
    documento            VARCHAR(80)     NULL COMMENT 'Número do documento fiscal',
    fornecedor           VARCHAR(255)    NULL,
    cnpj_cpf_fornecedor  VARCHAR(20)     NULL COMMENT 'Somente dígitos',
    valor_documento      DECIMAL(15,2)   NOT NULL DEFAULT 0.00 COMMENT 'Valor de face da nota',
    valor_glosa          DECIMAL(15,2)   NULL     COMMENT 'Valor glosado (nao restituido). NULL = nao informado pela fonte',
    valor_liquido        DECIMAL(15,2)   NOT NULL DEFAULT 0.00 COMMENT 'Valor reembolsado/liquido (positivo)',
    url_documento        VARCHAR(700)    NULL,
    passageiro           VARCHAR(255)    NULL COMMENT 'Passageiro(s) do bilhete aéreo, como publicado pela fonte',
    trecho               VARCHAR(255)    NULL COMMENT 'Trecho(s) do voo (ex.: BSB/GRU/BSB)',
    localizador          VARCHAR(80)     NULL COMMENT 'Localizador do bilhete (quando publicado)',
    voo                  VARCHAR(160)    NULL COMMENT 'Número(s) do voo (quando publicado)',
    data_voo             DATE            NULL COMMENT 'Data de embarque mais antiga (quando publicada)',
    detalhe_voo          TEXT            NULL COMMENT 'Texto original do detalhamento de voo (Senado)',
    hash_unico           CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL COMMENT 'SHA-256 da nota fiscal',
    criado_em            DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em        DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_despesa_hash (hash_unico),
    KEY ix_despesa_parlamentar_ano_mes (parlamentar_id, ano, mes),
    KEY ix_despesa_ano_mes (ano, mes),
    KEY ix_despesa_categoria (categoria_id),
    KEY ix_despesa_fornecedor (cnpj_cpf_fornecedor),
    KEY ix_despesa_data (data_documento),
    KEY ix_despesa_documento (documento),
    KEY ix_despesa_fornecedor_nome (fornecedor(80)),
    KEY ix_despesa_categoria_ano (categoria_id, ano),
    KEY ix_despesa_parlamentar_fornecedor (parlamentar_id, cnpj_cpf_fornecedor),
    KEY ix_despesa_fonte_ano (fonte, ano),
    CONSTRAINT fk_despesa_parlamentar FOREIGN KEY (parlamentar_id)
        REFERENCES parlamentares (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_despesa_categoria FOREIGN KEY (categoria_id)
        REFERENCES categorias_gasto (id) ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- Cadastro complementar de fornecedores (enriquecido por CNPJ)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fornecedores (
    cnpj              VARCHAR(20)  NOT NULL COMMENT 'Somente dígitos (14 para CNPJ)',
    razao_social      VARCHAR(255) NULL,
    nome_fantasia     VARCHAR(255) NULL,
    uf                CHAR(2)      NULL,
    municipio         VARCHAR(120) NULL,
    situacao          VARCHAR(60)  NULL,
    data_abertura     DATE         NULL,
    cnae              VARCHAR(15)  NULL,
    cnae_descricao    VARCHAR(255) NULL,
    capital_social    DECIMAL(15,2) NULL,
    natureza_juridica VARCHAR(120) NULL,
    porte             VARCHAR(60)  NULL,
    endereco          VARCHAR(500) NULL,
    telefone          VARCHAR(80)  NULL,
    email             VARCHAR(160) NULL,
    fonte_dados       VARCHAR(40)  NOT NULL DEFAULT 'brasilapi',
    consultado_em     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    erro              VARCHAR(255) NULL,
    PRIMARY KEY (cnpj),
    KEY ix_fornecedor_uf (uf),
    KEY ix_fornecedor_municipio (municipio),
    KEY ix_fornecedor_abertura (data_abertura)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- Sócios (QSA) do fornecedor, importados do cadastro público (BrasilAPI).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fornecedores_socios (
    cnpj           VARCHAR(20)  NOT NULL,
    nome           VARCHAR(255) NOT NULL,
    documento      VARCHAR(20)  NULL,
    qualificacao   VARCHAR(120) NULL,
    desde          VARCHAR(20)  NULL,
    atualizado_em  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (cnpj, nome),
    KEY ix_socio_nome (nome),
    CONSTRAINT fk_socio_fornecedor
        FOREIGN KEY (cnpj) REFERENCES fornecedores (cnpj) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- Sanções públicas (CEIS/CNEP/CEPIM) do fornecedor, via Portal da
-- Transparência. Apenas sanções consultadas e gravadas. Não há chave
-- estrangeira para ``fornecedores``: a importação CEIS/CNEP cobre CNPJs que
-- ainda não foram enriquecidos pela BrasilAPI e a regra consulta o CNPJ da
-- própria despesa.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fornecedores_sancoes (
    id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    cnpj           VARCHAR(20)  NOT NULL,
    tipo           VARCHAR(80)  NULL,
    orgao          VARCHAR(255) NULL,
    inicio         DATE         NULL,
    fim            DATE         NULL,
    motivo         VARCHAR(500) NULL,
    fonte          VARCHAR(40)  NOT NULL DEFAULT 'portal_transparencia',
    consultado_em  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY ix_sancao_cnpj (cnpj),
    KEY ix_sancao_periodo (inicio, fim)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- Histórico das sincronizações (Central de Sincronização)
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sincronizacoes (
    id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    fonte          VARCHAR(20)     NOT NULL COMMENT 'camara | senado | ambos',
    ano            SMALLINT UNSIGNED NULL,
    iniciado_em    DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finalizado_em  DATETIME        NULL,
    status         VARCHAR(20)     NOT NULL DEFAULT 'em_andamento' COMMENT 'em_andamento | concluido | erro | cancelado',
    registros      INT UNSIGNED    NOT NULL DEFAULT 0,
    mensagem       TEXT            NULL,
    PRIMARY KEY (id),
    KEY ix_sincronizacao_inicio (iniciado_em)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
-- ---------------------------------------------------------------------
-- Conferências (workflow de fiscalização): status de cada indício/nota.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS conferencias (
    id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    parlamentar_id BIGINT UNSIGNED NULL,
    regra          VARCHAR(80)  NOT NULL,
    despesas_ids   VARCHAR(500) NULL,
    status         VARCHAR(20)  NOT NULL DEFAULT 'em_analise'
                   COMMENT 'em_analise | confirmado | descartado',
    justificativa  TEXT         NULL,
    responsavel    VARCHAR(120) NULL,
    criado_em      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    atualizado_em  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY ix_conf_parlamentar (parlamentar_id),
    KEY ix_conf_regra (regra),
    KEY ix_conf_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
-- ---------------------------------------------------------------------
-- Alertas proativos (novas notas, novos indícios, sincronizações).
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS alertas (
    id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    tipo           VARCHAR(40)  NOT NULL,
    chave          VARCHAR(255) NULL,
    titulo         VARCHAR(255) NOT NULL,
    descricao      TEXT         NULL,
    parlamentar_id BIGINT UNSIGNED NULL,
    fornecedor     VARCHAR(255) NULL,
    cnpj           VARCHAR(20)  NULL,
    despesa_id     BIGINT UNSIGNED NULL,
    regra          VARCHAR(80)  NULL,
    lido           TINYINT(1)   NOT NULL DEFAULT 0,
    criado_em      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY ix_alerta_lido (lido),
    KEY ix_alerta_criado (criado_em),
    KEY ix_alerta_chave (chave),
    KEY ix_alerta_parlamentar (parlamentar_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ---------------------------------------------------------------------
-- Preços de referência de compras públicas (Compras.gov.br).
-- Cache local: a auditoria nunca consulta a rede.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS precos_referencia (
    id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    categoria      VARCHAR(120) NOT NULL,
    tipo           VARCHAR(20)  NOT NULL COMMENT 'material | servico',
    codigo         VARCHAR(20)  NOT NULL COMMENT 'PDM (material) ou CATSER (serviço)',
    nome           VARCHAR(255) NOT NULL,
    unidade        VARCHAR(40)  NULL,
    mediana        DECIMAL(15,4) NULL,
    p25            DECIMAL(15,4) NULL,
    p75            DECIMAL(15,4) NULL,
    minimo         DECIMAL(15,4) NULL,
    maximo         DECIMAL(15,4) NULL,
    amostra        INT          NOT NULL DEFAULT 0,
    periodo_inicio DATE         NULL,
    periodo_fim    DATE         NULL,
    fonte          VARCHAR(255) NULL,
    url            VARCHAR(500) NULL,
    erro           VARCHAR(255) NULL,
    consultado_em  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_preco_categoria (categoria),
    KEY ix_preco_codigo (tipo, codigo)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
