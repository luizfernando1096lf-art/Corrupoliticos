"""Valida o motor SQL de auditoria contra o MariaDB real.

Cria um banco temporário, insere notas sintéticas que disparam todas as regras,
executa ``Repository.auditar`` e confere os resultados e os índices. O banco é
removido no final.

Uso: python tools/smoke_auditoria.py
Requer o banco local em execução (python -m src.localdb start).
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import mysql.connector

from src.audit import regras as R
from src.config import DatabaseConfig, Settings
from src.database.connection import Database
from src.database.repository import Repository
from src.utils.text import normalize_key

BANCO = "corrupoliticos_audit_smoke"
ANO = 2025

CATEGORIAS = [
    "Passagens Aéreas",
    "Divulgação",
    "Consultoria e Assessoria",
    "Hospedagem",
    "Locação de Veículos e Aeronaves",
    "Alimentação",
    "Combustíveis e Lubrificantes",
    "Cursos e Eventos",
    "Segurança",
]

PARLAMENTARES = [
    (1, "Base Um"),
    (2, "Duplicado Dois"),
    (3, "Duplicado Três"),
    (4, "Mesmo Dia Quatro"),
    (5, "Recorrente Cinco"),
    (6, "Sem Documento Seis"),
    (7, "Sem CNPJ Sete"),
    (8, "Atípico Oito"),
    (9, "Concentrado Nove"),
    (10, "Compartilhado Dez"),
    (11, "Compartilhado Onze"),
    (12, "Compartilhado Doze"),
    (13, "Compartilhado Treze"),
    (14, "Compartilhado Quatorze"),
    (15, "Documento Quinze"),
    (16, "Documento Dezesseis"),
    (17, "Quase Duplicado Dezessete"),
    (18, "Fracionado Dezoito"),
    (19, "Deslocamento Dezenove"),
    (20, "Fornecedor Novo Vinte"),
    (21, "Glosa Parcial Vinte e Um"),
    (22, "Glosa Total Vinte e Dois"),
    (23, "Grupo Vinte e Três"),
    (24, "Reapresentado Vinte e Quatro"),
    (25, "CNAE Vinte e Cinco"),
    (26, "Voo Vinte e Seis"),
    (27, "Glosa Recorrente Vinte e Sete"),
    (28, "Salto Vinte e Oito"),
    (29, "Vinculo Vinte e Nove"),
    (30, "Passageiro Trinta"),
]

FORNECEDORES = [
    ("10101010000101", "EDITORA BRASIL LTDA", "DF", "BRASÍLIA", "2010-01-01", "", ""),
    ("20202020000102", "HOTEL CENTRAL", "SP", "SÃO PAULO", "2011-01-01", "", ""),
    ("30303030000103", "POSTO CENTRAL LTDA", "GO", "GOIÂNIA", "2012-01-01", "", ""),
    ("40404040000104", "AGÊNCIA SUL EVENTOS", "RS", "PORTO ALEGRE", "2013-01-01", "", ""),
    ("50505050000105", "PRODUÇÕES NORTE", "AM", "MANAUS", "2014-01-01", "", ""),
    ("70707070000107", "SERVIÇOS CENTRO-OESTE", "MT", "CUIABÁ", "2015-01-01", "", ""),
    ("60606060000106", "VIGILÂNCIA NOVA LTDA", "DF", "BRASÍLIA", "2025-07-06", "", ""),
    (
        "13131313000131",
        "RESTAURANTE FORA DO RAMO",
        "SP",
        "SÃO PAULO",
        "2010-01-01",
        "5611201",
        "Restaurantes e similares",
    ),
    (
        "16161616000161",
        "HOTEL FORA DO TRECHO",
        "RJ",
        "RIO DE JANEIRO",
        "2011-01-01",
        "",
        "",
    ),
    ("11111111000111", "FORNECEDOR VINCULO A", "DF", "BRASÍLIA", "2010-01-01", "", ""),
    ("22222222000122", "FORNECEDOR VINCULO B", "DF", "BRASÍLIA", "2010-01-01", "", ""),
    ("33333333000133", "FORNECEDOR CAPITAL BAIXO", "DF", "BRASÍLIA", "2010-01-01", "", ""),
]


def _hash(indice: int) -> str:
    return f"smoke{indice:059d}"


def main() -> int:
    cfg = Settings.load().db
    # Garante um banco temporário limpo mesmo se uma execução anterior falhou.
    conexao = mysql.connector.connect(
        host=cfg.host,
        port=cfg.port,
        user=cfg.user,
        password=cfg.password or "",
        use_pure=True,
    )
    try:
        with conexao.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS `{BANCO}`")
        conexao.commit()
    finally:
        conexao.close()

    teste = DatabaseConfig(
        host=cfg.host,
        port=cfg.port,
        user=cfg.user,
        password=cfg.password,
        database=BANCO,
    )

    db = Database(teste, pool_size=2)
    db.connect()
    repo = Repository(db)

    cat_ids: dict[str, int] = {}
    with db.cursor(commit=True) as cur:
        for nome in CATEGORIAS:
            cur.execute(
                "INSERT INTO categorias_gasto (descricao_original, categoria_normalizada) "
                "VALUES (%s, %s)",
                (nome, nome),
            )
            cat_ids[nome] = int(cur.lastrowid)

        for pid, nome in PARLAMENTARES:
            cur.execute(
                "INSERT INTO parlamentares "
                "(id, fonte, id_externo, nome, nome_normalizado, cargo, partido, uf) "
                "VALUES (%s, 'camara', %s, %s, %s, 'Deputado Federal', 'PT', 'SP')",
                (pid, f"smoke-{pid}", nome, normalize_key(nome)),
            )

        for cnpj, razao, uf, municipio, abertura, cnae, cnae_descricao in FORNECEDORES:
            cur.execute(
                "INSERT INTO fornecedores "
                "(cnpj, razao_social, uf, municipio, data_abertura, "
                " cnae, cnae_descricao) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (cnpj, razao, uf, municipio, abertura, cnae, cnae_descricao),
            )

    registros: list[tuple] = []
    sequencia = 0

    def adicionar(
        pid: int,
        categoria: str,
        fornecedor: str | None,
        cnpj: str | None,
        documento: str | None,
        data: dt.date,
        valor: float,
        *,
        glosa: float = 0.0,
        valor_documento: float | None = None,
        data_voo: dt.date | None = None,
        trecho: str | None = None,
        passageiro: str | None = None,
    ) -> None:
        nonlocal sequencia
        sequencia += 1
        face = valor_documento if valor_documento is not None else valor + glosa
        registros.append(
            (
                pid,
                cat_ids[categoria],
                "camara",
                data.year,
                data.month,
                data,
                documento,
                fornecedor,
                cnpj,
                face,
                glosa,
                valor,
                None,
                data_voo,
                trecho,
                passageiro,
                _hash(sequencia),
            )
        )

    # Amostra grande para a regra de valor atípico.
    for i in range(40):
        adicionar(
            1,
            "Passagens Aéreas",
            "FORNECEDOR BASE",
            f"1000000000{i:04d}",
            f"B{i:04d}",
            dt.date(ANO, (i % 12) + 1, 1),
            80.0 + i,
        )

    # Documento idêntico em dois parlamentares (severidade alta).
    for pid in (2, 3):
        adicionar(
            pid,
            "Divulgação",
            "AGÊNCIA DE VIAGENS BR",
            "11222333000144",
            "900001",
            dt.date(ANO, 3, 10),
            8500.0,
        )

    # Mesmo valor no mesmo dia, documentos diferentes.
    for doc in ("900002", "900003"):
        adicionar(
            4,
            "Divulgação",
            "GRÁFICA NACIONAL",
            "22333444000155",
            doc,
            dt.date(ANO, 4, 15),
            3000.0,
        )

    # Valor exato repetido por oito meses.
    for mes in range(1, 9):
        adicionar(
            5,
            "Consultoria e Assessoria",
            "CONSULTORIA POLÍTICA BR",
            "33444555000166",
            f"91{mes:04d}",
            dt.date(ANO, mes, 5),
            2500.0,
        )

    # Alto valor sem número de documento.
    adicionar(
        6,
        "Hospedagem",
        "REDE HOTÉIS BRASIL",
        "66777888000199",
        None,
        dt.date(ANO, 6, 20),
        6000.0,
    )

    # Alto valor sem CNPJ do fornecedor.
    adicionar(
        7,
        "Locação de Veículos e Aeronaves",
        "FRETAMENTO AÉREO BR",
        None,
        "900010",
        dt.date(ANO, 7, 8),
        4500.0,
    )

    # Valor muito acima do padrão da categoria.
    adicionar(
        8,
        "Passagens Aéreas",
        "LATAM AIRLINES",
        "77888999000100",
        "900011",
        dt.date(ANO, 8, 12),
        90000.0,
    )

    # Concentração em um fornecedor dominante.
    for i, mes in enumerate(range(1, 9)):
        adicionar(
            9,
            "Consultoria e Assessoria",
            "ASSESSORIA TÉCNICA",
            "88999000000111",
            f"93{i:04d}",
            dt.date(ANO, mes, 18),
            3000.0 + i,
        )
    adicionar(
        9,
        "Alimentação",
        "RESTAURANTE SABOR",
        "88999001000222",
        "939999",
        dt.date(ANO, 9, 2),
        500.0,
    )

    # Fornecedor compartilhado por cinco parlamentares.
    for pid in range(10, 15):
        for mes in (9, 10):
            adicionar(
                pid,
                "Consultoria e Assessoria",
                "INSTITUTO PESQUISA BR",
                "55666777000188",
                f"92{pid:02d}{mes:02d}",
                dt.date(ANO, mes, 9),
                2500.0,
            )

    # ------------------------------------------------------- cruzamentos
    # Mesmo documento com valores diferentes em dois parlamentares.
    for pid, valor in ((15, 4200.0), (16, 4650.0)):
        adicionar(
            pid,
            "Divulgação",
            "EDITORA BRASIL LTDA",
            "10101010000101",
            "950001",
            dt.date(ANO, 5, 9),
            valor,
        )

    # Notas quase idênticas no mesmo dia (diferença de 0,8%).
    for documento, valor in (("950002", 2500.0), ("950003", 2520.0)):
        adicionar(
            17,
            "Hospedagem",
            "HOTEL CENTRAL",
            "20202020000102",
            documento,
            dt.date(ANO, 6, 11),
            valor,
        )

    # Fracionamento: quatro notas no mesmo dia para o mesmo fornecedor.
    for documento, valor in (
        ("950004", 300.0),
        ("950005", 450.0),
        ("950006", 600.0),
        ("950007", 700.0),
    ):
        adicionar(
            18,
            "Combustíveis e Lubrificantes",
            "POSTO CENTRAL LTDA",
            "30303030000103",
            documento,
            dt.date(ANO, 6, 22),
            valor,
        )

    # Mesmo dia, fornecedores com sedes em três UFs.
    for cnpj, nome, documento, valor in (
        ("40404040000104", "AGÊNCIA SUL EVENTOS", "950008", 3000.0),
        ("50505050000105", "PRODUÇÕES NORTE", "950009", 2500.0),
        ("70707070000107", "SERVIÇOS CENTRO-OESTE", "950010", 2100.0),
    ):
        adicionar(
            19,
            "Cursos e Eventos",
            nome,
            cnpj,
            documento,
            dt.date(ANO, 7, 14),
            valor,
        )

    # Fornecedor aberto 45 dias antes da nota.
    adicionar(
        20,
        "Segurança",
        "VIGILÂNCIA NOVA LTDA",
        "60606060000106",
        "950011",
        dt.date(ANO, 8, 20),
        6000.0,
    )

    # Glosa parcial relevante: 30% de uma nota de R$ 6 mil.
    adicionar(
        21,
        "Hospedagem",
        "HOTEL GLOSA LTDA",
        "90909090000109",
        "960001",
        dt.date(ANO, 11, 12),
        4200.0,
        glosa=1800.0,
    )

    # Glosa integral: a nota existe, mas nada foi restituído.
    adicionar(
        22,
        "Cursos e Eventos",
        "EVENTOS GLOSA LTDA",
        "91919191000110",
        "960002",
        dt.date(ANO, 11, 19),
        0.0,
        glosa=7200.0,
        valor_documento=7200.0,
    )

    # ------------------------------------------- onda 1: novos cruzamentos
    # Grupo econômico: dois CNPJs da mesma raiz dominam o parlamentar.
    for indice, cnpj_grupo in enumerate(("12345678000190", "12345678000271")):
        for mes in (1, 2, 3, 4):
            adicionar(
                23,
                "Consultoria e Assessoria",
                "GRUPO ECONÔMICO TESTE",
                cnpj_grupo,
                f"97{indice}{mes:04d}",
                dt.date(ANO, mes, 10),
                3000.0,
            )

    # Documento reapresentado em outra data (mesmo CNPJ e valor).
    for mes in (2, 9):
        adicionar(
            24,
            "Divulgação",
            "GRÁFICA REAPRESENTADA",
            "12121212000121",
            "970001",
            dt.date(ANO, mes, 10),
            1500.0,
        )

    # CNAE principal incompatível com a categoria.
    adicionar(
        25,
        "Passagens Aéreas",
        "RESTAURANTE FORA DO RAMO",
        "13131313000131",
        "970002",
        dt.date(ANO, 6, 3),
        2500.0,
    )

    # Nota em UF fora do trecho do voo no mesmo dia.
    data_voo = dt.date(ANO, 10, 3)
    adicionar(
        26,
        "Passagens Aéreas",
        "AZUL LINHAS AÉREAS",
        "15151515000151",
        "970003",
        dt.date(ANO, 9, 20),
        1200.0,
        data_voo=data_voo,
        trecho="BSB/GRU/BSB",
    )
    adicionar(
        26,
        "Hospedagem",
        "HOTEL FORA DO TRECHO",
        "16161616000161",
        "970004",
        data_voo,
        900.0,
    )

    # Glosa recorrente no mesmo fornecedor (Câmara).
    for indice, mes in enumerate((1, 2, 3, 4)):
        adicionar(
            27,
            "Hospedagem",
            "HOTEL GLOSA RECORRENTE",
            "14141414000141",
            f"9601{indice:02d}",
            dt.date(ANO, mes, 25),
            720.0 if indice < 3 else 1200.0,
            glosa=480.0 if indice < 3 else 0.0,
        )

    # Salto de gasto: três meses estáveis e um mês com valor muito acima.
    for mes in (1, 2, 3):
        adicionar(
            28,
            "Hospedagem",
            "HOTEL SALTO SMOKE",
            "99999999000199",
            f"98{mes:04d}",
            dt.date(ANO, mes, 15),
            1000.0,
        )
    adicionar(
        28,
        "Hospedagem",
        "HOTEL SALTO SMOKE",
        "99999999000199",
        "980004",
        dt.date(ANO, 4, 15),
        8000.0,
    )

    # Rede de vínculos: dois CNPJs no mesmo endereço/telefone/e-mail/sócio.
    for cnpj, doc in (("11111111000111", "991001"), ("22222222000122", "991002")):
        adicionar(
            29,
            "Consultoria e Assessoria",
            "FORNECEDOR VINCULO",
            cnpj,
            doc,
            dt.date(ANO, 7, 10),
            5000.0,
        )
    adicionar(
        29,
        "Consultoria e Assessoria",
        "FORNECEDOR CAPITAL BAIXO",
        "33333333000133",
        "991003",
        dt.date(ANO, 8, 10),
        120000.0,
    )

    # Sobrepreço: doze notas estáveis e uma muito acima da mediana.
    for i in range(12):
        adicionar(
            29,
            "Hospedagem",
            "HOTEL PRECO NORMAL",
            "55555555000155",
            f"97{i:04d}",
            dt.date(ANO, (i % 12) + 1, 10),
            1000.0,
        )
    adicionar(
        29,
        "Hospedagem",
        "HOTEL PRECO ALTO",
        "55555555000155",
        "979999",
        dt.date(ANO, 7, 10),
        8000.0,
    )

    # Passageiro recorrente fora do nome do parlamentar.
    for mes in range(1, 7):
        adicionar(
            30,
            "Passagens Aéreas",
            "COMPANHIA AÉREA TESTE",
            "18181818000181",
            f"98{mes:04d}",
            dt.date(ANO, mes, 12),
            1200.0,
            passageiro="ASSESSOR RECORRENTE TESTE",
        )

    with db.cursor(commit=True) as cur:
        cur.executemany(
            "INSERT INTO despesas "
            "(parlamentar_id, categoria_id, fonte, ano, mes, data_documento, "
            " documento, fornecedor, cnpj_cpf_fornecedor, valor_documento, "
            " valor_glosa, valor_liquido, url_documento, data_voo, trecho, "
            " passageiro, hash_unico) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
            "        %s, %s, %s, %s)",
            registros,
        )

    print(f"Notas inseridas: {len(registros)}")

    # Sócios: um fornecedor compartilhado tem sócio com nome de parlamentar.
    with db.cursor(commit=True) as cur:
        cur.execute(
            "INSERT INTO fornecedores_socios (cnpj, nome, qualificacao) "
            "VALUES (%s, %s, %s)",
            ("10101010000101", "Documento Quinze", "sócio-administrador"),
        )
        # Sanção ativa no período da nota do restaurante fora do ramo.
        cur.execute(
            "INSERT INTO fornecedores_sancoes "
            "(cnpj, tipo, orgao, inicio, fim, motivo) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            ("13131313000131", "CEIS", "CGU", dt.date(ANO, 1, 1), None, "sanção de teste"),
        )
        for cnpj in ("11111111000111", "22222222000122"):
            cur.execute(
                "UPDATE fornecedores SET endereco=%s, telefone=%s, email=%s, "
                "capital_social=%s WHERE cnpj=%s",
                ("RUA X, 100", "6133334444", "contato@vinculo.test", 5000.0, cnpj),
            )
        cur.execute(
            "UPDATE fornecedores SET capital_social=%s WHERE cnpj=%s",
            (5000.0, "33333333000133"),
        )
        cur.execute(
            "INSERT INTO fornecedores_socios (cnpj, nome, qualificacao) VALUES (%s, %s, %s)",
            ("11111111000111", "Sócio Compartilhado", "sócio"),
        )
        cur.execute(
            "INSERT INTO fornecedores_socios (cnpj, nome, qualificacao) VALUES (%s, %s, %s)",
            ("22222222000122", "Sócio Compartilhado", "sócio"),
        )
        # Situação cadastral irregular em fornecedor com nota no período.
        cur.execute(
            "UPDATE fornecedores SET situacao=%s WHERE cnpj=%s",
            ("INAPTA", "40404040000104"),
        )
        # Pessoa física sancionada com o mesmo nome de um sócio.
        cur.execute(
            "INSERT INTO sancoes_pessoas "
            "(fonte, tipo_pessoa, nome, nome_chave, categoria, orgao, inicio, "
            " fim, processo) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                "CEIS",
                "F",
                "Sócio Compartilhado",
                normalize_key("Sócio Compartilhado"),
                "Sanção de teste",
                "CGU",
                dt.date(2024, 1, 1),
                None,
                "smoke-001",
            ),
        )

    # Índices de auditoria aplicados pelo Database.
    with db.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT INDEX_NAME AS nome FROM information_schema.statistics "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'despesas'"
        )
        indices = {row["nome"] for row in cur.fetchall()}
    esperados = {
        "ix_despesa_documento",
        "ix_despesa_fornecedor_nome",
        "ix_despesa_categoria_ano",
        "ix_despesa_parlamentar_fornecedor",
        "ix_despesa_fonte_ano",
    }
    faltando = esperados - indices
    assert not faltando, f"índices ausentes: {sorted(faltando)}"
    print("Índices de auditoria presentes.")

    relatorio = repo.auditar(ano=ANO)
    resumo = relatorio["resumo"]
    regras = {item["regra"] for item in relatorio["indicios"]}
    print("Indícios:", resumo["total_indicios"])
    print("Por regra:", {linha["regra"]: linha["total"] for linha in resumo["por_regra"]})
    print("Por severidade:", resumo["por_severidade"])
    print(
        "Prioridades:",
        [(p["parlamentar"], p["score"]) for p in relatorio["prioridades"][:3]],
    )
    print(
        "Fornecedores compartilhados:",
        [(f["fornecedor"], f["parlamentares"], f["notas"]) for f in relatorio["fornecedores"]],
    )

    assert regras == set(R.REGRAS), f"regras detectadas: {sorted(regras)}"
    print("ANALISADAS", resumo["despesas_analisadas"], "REGISTROS", len(registros))
    assert resumo["despesas_analisadas"] == len(registros)
    assert resumo["fornecedores_compartilhados"] >= 1
    assert resumo["parlamentares_sinalizados"] >= 5
    assert relatorio["prioridades"]
    assert resumo["por_severidade"]["alta"] >= 1
    assert resumo["por_severidade"]["media"] >= 1
    assert resumo["por_severidade"]["baixa"] >= 1

    # Cada indício carrega os IDs das notas que o comprovam.
    por_regra: dict[str, list[dict]] = {}
    for item in relatorio["indicios"]:
        por_regra.setdefault(item["regra"], []).append(item)
    assert all(item["despesas_ids"] for item in relatorio["indicios"])
    assert por_regra["documento_duplicado"][0]["despesas_ids"]
    assert len(por_regra["documento_duplicado"][0]["despesas_ids"]) == 2
    assert len(por_regra["duplicidade_mesmo_dia"][0]["despesas_ids"]) == 2
    assert len(por_regra["concentracao_fornecedor"][0]["despesas_ids"]) == 8
    assert len(por_regra["recorrencia_mensal"][0]["despesas_ids"]) == 8

    assert relatorio["cruzamentos"]
    assert resumo["cruzamentos"] == len(relatorio["cruzamentos"])
    assert set(R.CROSSAMENTOS) <= {item["regra"] for item in relatorio["cruzamentos"]}
    assert resumo["fornecedores_com_uf"] >= 4
    assert resumo["fornecedores_com_abertura"] >= 1
    assert len(por_regra["documento_valor_divergente"][0]["despesas_ids"]) == 2
    assert len(por_regra["duplicidade_semelhante"][0]["despesas_ids"]) == 2
    assert len(por_regra["fracionamento_suspeito"][0]["despesas_ids"]) == 4
    assert len(por_regra["deslocamento_incompativel"][0]["despesas_ids"]) == 3
    assert por_regra["fornecedor_recem_aberto"][0]["fornecedor_uf"] == "DF"

    # Onda 1: concentração por grupo, documento reapresentado, CNAE, voo e
    # glosa recorrente.
    grupo = por_regra["concentracao_grupo_economico"][0]
    assert grupo["cnpj_raiz"] == "12345678"
    assert grupo["valor"] == 24_000.0
    assert len(grupo["despesas_ids"]) == 8

    reapresentado = por_regra["documento_reapresentado"][0]
    assert reapresentado["documento"] == "970001"
    assert len(reapresentado["despesas_ids"]) == 2

    incompativel = por_regra["cnae_incompativel"][0]
    assert incompativel["fornecedor_cnae"] == "5611201"
    assert incompativel["severidade"] == "baixa"

    voo = por_regra["deslocamento_voo"][0]
    assert voo["parlamentar_id"] == 26
    assert "BSB/GRU/BSB" in voo["evidencia"]
    assert "RJ" in voo["evidencia"]

    recorrente = por_regra["glosa_recorrente"][0]
    assert recorrente["cnpj_cpf_fornecedor"] == "14141414000141"
    assert recorrente["valor_glosa"] == 1_440.0
    assert recorrente["valor_documento"] == 4_800.0
    assert len(recorrente["despesas_ids"]) == 4

    salto_pid28 = next(item for item in por_regra["salto_de_gasto"] if item["parlamentar_id"] == 28)
    assert salto_pid28["valor"] == 8_000.0
    assert len(salto_pid28["despesas_ids"]) == 1

    socio = por_regra["socio_parlamentar"][0]
    assert socio["cnpj_cpf_fornecedor"] == "10101010000101"
    assert "Documento Quinze" in socio["evidencia"]

    sancionado = por_regra["fornecedor_sancionado"][0]
    assert sancionado["cnpj_cpf_fornecedor"] == "13131313000131"
    assert "CEIS" in sancionado["evidencia"]

    assert "socio_compartilhado" in por_regra
    assert "endereco_compartilhado" in por_regra
    assert "telefone_compartilhado" in por_regra
    assert "email_compartilhado" in por_regra
    assert "capital_baixo_volume_alto" in por_regra
    assert "sobrepreco" in por_regra

    # Glosa: parcial (30%) e integral, com os três valores no indício.
    glosas = {item["documento"]: item for item in por_regra["glosa_elevada"]}
    assert set(glosas) == {"960001", "960002"}
    assert glosas["960001"]["valor"] == 1800.0
    assert glosas["960001"]["valor_documento"] == 6000.0
    assert glosas["960001"]["valor_restituido"] == 4200.0
    assert abs(glosas["960001"]["percentual_glosa"] - 0.30) < 1e-9
    assert glosas["960002"]["severidade"] == "alta"
    assert glosas["960002"]["valor_restituido"] == 0.0
    assert resumo["valor_glosado"] == 10_440.0
    assert resumo["notas_com_glosa"] == 5
    assert resumo["notas_glosa_informada"] == len(registros)
    assert (
        abs(
            resumo["valor_documento"]
            - (resumo["valor_analisado"] + resumo["valor_glosado"])
        )
        < 0.01
    )
    print("Glosa:", resumo["valor_glosado"], "em", resumo["notas_com_glosa"], "nota(s)")

    notas_cruzamento = repo.despesas_por_ids(
        por_regra["documento_valor_divergente"][0]["despesas_ids"]
    )
    assert len(notas_cruzamento) == 2
    assert {round(float(n["valor_liquido"]), 2) for n in notas_cruzamento} == {
        4200.0,
        4650.0,
    }
    print("Notas do cruzamento:", len(notas_cruzamento))

    achado = next(
        item for item in relatorio["indicios"] if len(item["despesas_ids"]) > 1
    )
    despesas = repo.despesas_parlamentar(achado["parlamentar_id"], ANO)
    destaque = R.destacar_despesas(despesas, relatorio["indicios"])
    assert destaque
    assert set(destaque) <= {int(item["id"]) for item in despesas}
    print("Destaque de notas:", len(destaque), "nota(s) mapeada(s) no perfil.")

    # Filtros pós-detecção.
    altos = repo.auditar(ano=ANO, severidade="alta")
    assert altos["indicios"]
    assert {item["severidade"] for item in altos["indicios"]} == {"alta"}

    concentracao = repo.auditar(ano=ANO, regra="concentracao_fornecedor")
    assert concentracao["indicios"]
    assert {item["regra"] for item in concentracao["indicios"]} == {
        "concentracao_fornecedor"
    }

    deslocamento = repo.auditar(ano=ANO, regra="deslocamento_incompativel")
    assert deslocamento["cruzamentos"]
    assert {item["regra"] for item in deslocamento["cruzamentos"]} == {
        "deslocamento_incompativel"
    }

    # Recorte por mês e por fonte.
    marco = repo.auditar(ano=ANO, mes=3)
    assert marco["resumo"]["despesas_analisadas"] > 0
    assert marco["resumo"]["despesas_analisadas"] < len(registros)

    senado = repo.auditar(ano=ANO, fonte="senado")
    assert senado["resumo"]["despesas_analisadas"] == 0
    assert senado["indicios"] == []

    db.close()
    conn = mysql.connector.connect(
        host=cfg.host,
        port=cfg.port,
        user=cfg.user,
        password=cfg.password,
        use_pure=True,
    )
    try:
        with conn.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS `{BANCO}`")
        conn.commit()
    finally:
        conn.close()
    print("Banco temporário removido. Auditoria validada com sucesso.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
