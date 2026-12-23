"""Testes da auditoria: regras puras, detecção em memória e modo demo."""
from __future__ import annotations

import datetime as dt

import pytest

from src.audit import regras as R
from src.audit.local import analisar_linhas, filtrar_linhas
from src.demo import DemoRepository


# ------------------------------------------------------------------ regras
def test_criar_indicio_normaliza_campos():
    item = R.criar_indicio(
        regra="documentacao_ausente",
        parlamentar_id=7,
        parlamentar="Fulana de Tal",
        partido="PT",
        uf="sp",
        cnpj="12345678000199",
        valor=1234.567,
        data_documento=dt.date(2025, 3, 4),
    )
    assert item["regra_titulo"] == R.REGRAS["documentacao_ausente"].titulo
    assert item["severidade"] == "media"
    assert item["severidade_rotulo"] == "Média"
    assert item["partido_uf"] == "PT / SP"
    assert item["data_fmt"] == "04/03/2025"
    assert item["valor"] == 1234.57
    assert item["cnpj_fmt"] != "—"


def test_criar_indicio_severidade_invalida_usa_padrao_da_regra():
    item = R.criar_indicio(regra="documento_duplicado", severidade="gravíssima")
    assert item["severidade"] == "alta"


def test_niveis_de_prioridade():
    assert R.nivel_prioridade(0)[0] == "Baixo"
    assert R.nivel_prioridade(10)[0] == "Atenção"
    assert R.nivel_prioridade(30)[0] == "Alto"
    assert R.nivel_prioridade(60)[0] == "Crítico"
    assert R.nivel_prioridade(100)[0] == "Crítico"


def test_consolidar_soma_pesos_e_limita_em_100():
    indicios = [
        R.criar_indicio(regra="documento_duplicado", severidade="alta", parlamentar="A", valor=10),
        R.criar_indicio(regra="valor_atipico", severidade="media", parlamentar="A", valor=20),
        R.criar_indicio(regra="recorrencia_mensal", severidade="baixa", parlamentar="A", valor=30),
    ]
    prioridades = R.consolidar_prioridades(indicios)
    assert len(prioridades) == 1
    assert prioridades[0]["score"] == 34
    assert prioridades[0]["indicios"] == 3
    assert prioridades[0]["nivel"] == "Alto"

    muitos = [
        R.criar_indicio(regra="documento_duplicado", severidade="alta", parlamentar="B", valor=1)
        for _ in range(10)
    ]
    assert R.consolidar_prioridades(muitos)[0]["score"] == 100


def test_consolidar_relatorio_e_ordenacao():
    indicios = [
        R.criar_indicio(regra="recorrencia_mensal", parlamentar="B", valor=50),
        R.criar_indicio(regra="documento_duplicado", severidade="alta", parlamentar="A", valor=10),
        R.criar_indicio(
            regra="duplicidade_mesmo_dia", parlamentar="C", valor=99, severidade="media"
        ),
    ]
    relatorio = R.consolidar(
        indicios,
        [],
        despesas_analisadas=12,
        valor_analisado=1000.0,
        filtros={"rotulo": "teste"},
    )
    assert relatorio["resumo"]["total_indicios"] == 3
    assert relatorio["resumo"]["por_severidade"] == {"alta": 1, "media": 1, "baixa": 1}
    assert relatorio["resumo"]["valor_envolvido"] == 159.0
    assert [i["severidade"] for i in relatorio["indicios"]] == ["alta", "media", "baixa"]
    assert relatorio["filtros"]["rotulo"] == "teste"


def test_filtrar_indicios_por_severidade_e_regra():
    indicios = [
        R.criar_indicio(regra="documento_duplicado", severidade="alta"),
        R.criar_indicio(regra="valor_atipico", severidade="media"),
        R.criar_indicio(regra="recorrencia_mensal", severidade="baixa"),
    ]
    assert len(R.filtrar_indicios(indicios, severidade="alta")) == 1
    assert len(R.filtrar_indicios(indicios, regra="valor_atipico")) == 1
    assert R.filtrar_indicios(indicios, severidade="alta", regra="valor_atipico") == []


def test_narrativa_traz_limites_e_nao_afirma_crime():
    relatorio = R.consolidar(
        [R.criar_indicio(regra="documento_duplicado", parlamentar="A", valor=100)],
        [],
        despesas_analisadas=1,
        valor_analisado=100,
        filtros={"rotulo": "ano de 2025"},
    )
    texto = R.gerar_narrativa(relatorio)
    assert "ano de 2025" in texto
    assert "não é prova" in texto
    assert "não afirmam irregularidade" in texto
    assert "fora do permitido" in texto.lower()


def test_metodologia_lista_todas_as_regras():
    texto = R.metodologia_markdown()
    for regra in R.REGRAS.values():
        assert regra.titulo in texto
    assert "Pontuação" in texto
    assert "Fora do permitido" in texto


# --------------------------------------------------------- detecção local
def _linha(
    *,
    pid: int,
    nome: str,
    categoria: str,
    valor: float,
    ano: int,
    mes: int,
    dia: int,
    documento: str,
    fornecedor: str,
    cnpj: str,
    fonte: str = "camara",
    fornecedor_uf: str | None = None,
    fornecedor_municipio: str | None = None,
    fornecedor_abertura: dt.date | None = None,
    glosa: float | None = 0.0,
    valor_documento: float | None = None,
    fornecedor_cnae: str | None = None,
    cnae_descricao: str | None = None,
    trecho: str | None = None,
    data_voo: dt.date | None = None,
    fornecedor_socios: Any = None,
    fornecedor_sancoes: Any = None,
    fornecedor_endereco: str | None = None,
    fornecedor_telefone: str | None = None,
    fornecedor_email: str | None = None,
    fornecedor_capital_social: float | None = None,
    fornecedor_situacao: str | None = None,
    passageiro: str | None = None,
    nome_civil: str | None = None,
) -> dict:
    if valor_documento is None:
        valor_documento = valor + (glosa or 0.0)
    return {
        "despesa_id": hash((pid, documento, valor, mes, dia)) & 0xFFFFFF,
        "parlamentar_id": pid,
        "parlamentar": nome,
        "nome_civil": nome_civil,
        "partido": "PT",
        "uf": "SP",
        "cargo": "Deputado Federal",
        "categoria": categoria,
        "fonte": fonte,
        "ano": ano,
        "mes": mes,
        "data_documento": dt.date(ano, mes, dia),
        "documento": documento,
        "fornecedor": fornecedor,
        "cnpj_cpf_fornecedor": cnpj,
        "fornecedor_uf": fornecedor_uf,
        "fornecedor_municipio": fornecedor_municipio,
        "fornecedor_abertura": fornecedor_abertura,
        "fornecedor_cnae": fornecedor_cnae,
        "fornecedor_cnae_descricao": cnae_descricao,
        "valor": valor,
        "valor_documento": valor_documento,
        "valor_glosa": glosa,
        "url_documento": None,
        "trecho": trecho,
        "data_voo": data_voo,
        "fornecedor_socios": fornecedor_socios,
        "fornecedor_sancoes": fornecedor_sancoes,
        "fornecedor_endereco": fornecedor_endereco,
        "fornecedor_telefone": fornecedor_telefone,
        "fornecedor_email": fornecedor_email,
        "fornecedor_capital_social": fornecedor_capital_social,
        "fornecedor_situacao": fornecedor_situacao,
        "passageiro": passageiro,
    }


@pytest.fixture(scope="module")
def linhas():
    ano = 2025
    dados: list[dict] = []

    # Base com amostra grande para a regra de valor atípico.
    for i in range(40):
        dados.append(
            _linha(
                pid=1,
                nome="Base Um",
                categoria="Passagens Aéreas",
                valor=80.0 + i,
                ano=ano,
                mes=(i % 12) + 1,
                dia=1,
                documento=f"B{i:04d}",
                fornecedor="FORNECEDOR BASE",
                cnpj=f"1000000000{i:04d}",
            )
        )

    # Documento repetido entre dois parlamentares.
    for pid, nome in ((2, "Duplicado Dois"), (3, "Duplicado Três")):
        dados.append(
            _linha(
                pid=pid,
                nome=nome,
                categoria="Divulgação",
                valor=8500.0,
                ano=ano,
                mes=3,
                dia=10,
                documento="900001",
                fornecedor="AGÊNCIA DE VIAGENS BR",
                cnpj="11222333000144",
            )
        )

    # Mesmo dia, mesmo valor, documentos diferentes.
    for doc in ("900002", "900003"):
        dados.append(
            _linha(
                pid=4,
                nome="Mesmo Dia Quatro",
                categoria="Divulgação",
                valor=3000.0,
                ano=ano,
                mes=4,
                dia=15,
                documento=doc,
                fornecedor="GRÁFICA NACIONAL",
                cnpj="22333444000155",
            )
        )

    # Recorrência mensal do mesmo valor.
    for mes in range(1, 9):
        dados.append(
            _linha(
                pid=5,
                nome="Recorrente Cinco",
                categoria="Consultoria e Assessoria",
                valor=2500.0,
                ano=ano,
                mes=mes,
                dia=5,
                documento=f"91{mes:04d}",
                fornecedor="CONSULTORIA POLÍTICA BR",
                cnpj="33444555000166",
            )
        )

    # Alto valor sem documento.
    dados.append(
        _linha(
            pid=6,
            nome="Sem Documento Seis",
            categoria="Hospedagem",
            valor=6000.0,
            ano=ano,
            mes=6,
            dia=20,
            documento="",
            fornecedor="REDE HOTÉIS BRASIL",
            cnpj="66777888000199",
        )
    )

    # Alto valor sem CNPJ.
    dados.append(
        _linha(
            pid=7,
            nome="Sem CNPJ Sete",
            categoria="Locação de Veículos e Aeronaves",
            valor=4500.0,
            ano=ano,
            mes=7,
            dia=8,
            documento="900010",
            fornecedor="FRETAMENTO AÉREO BR",
            cnpj="",
        )
    )

    # Valor muito acima do padrão da categoria.
    dados.append(
        _linha(
            pid=8,
            nome="Atípico Oito",
            categoria="Passagens Aéreas",
            valor=90000.0,
            ano=ano,
            mes=8,
            dia=12,
            documento="900011",
            fornecedor="LATAM AIRLINES",
            cnpj="77888999000100",
        )
    )

    # Concentração: oito notas de 3 mil em um fornecedor dominante.
    for i, mes in enumerate(range(1, 9)):
        dados.append(
            _linha(
                pid=9,
                nome="Concentrado Nove",
                categoria="Consultoria e Assessoria",
                valor=3000.0 + i,
                ano=ano,
                mes=mes,
                dia=18,
                documento=f"93{i:04d}",
                fornecedor="ASSESSORIA TÉCNICA",
                cnpj="88999000000111",
            )
        )
    dados.append(
        _linha(
            pid=9,
            nome="Concentrado Nove",
            categoria="Alimentação",
            valor=500.0,
            ano=ano,
            mes=9,
            dia=2,
            documento="939999",
            fornecedor="RESTAURANTE SABOR",
            cnpj="88999001000222",
        )
    )

    # Fornecedor compartilhado por cinco parlamentares (dois meses cada).
    for pid in range(10, 15):
        for mes in (9, 10):
            dados.append(
                _linha(
                    pid=pid,
                    nome=f"Compartilhado {pid}",
                    categoria="Consultoria e Assessoria",
                    valor=2500.0,
                    ano=ano,
                    mes=mes,
                    dia=9,
                    documento=f"92{pid:02d}{mes:02d}",
                    fornecedor="INSTITUTO PESQUISA BR",
                    cnpj="55666777000188",
                    fornecedor_uf="DF",
                )
            )

    # ------------------------------------------------------- cruzamentos
    # Mesmo documento com valores diferentes em dois parlamentares.
    for pid, nome, valor_doc in (
        (15, "Documento Quinze", 4200.0),
        (16, "Documento Dezesseis", 4650.0),
    ):
        dados.append(
            _linha(
                pid=pid,
                nome=nome,
                categoria="Divulgação",
                valor=valor_doc,
                ano=ano,
                mes=5,
                dia=9,
                documento="950001",
                fornecedor="EDITORA BRASIL LTDA",
                cnpj="10101010000101",
                fornecedor_uf="DF",
                fornecedor_municipio="BRASÍLIA",
            )
        )

    # Notas quase idênticas no mesmo dia.
    for documento, valor_nota in (("950002", 2500.0), ("950003", 2520.0)):
        dados.append(
            _linha(
                pid=17,
                nome="Quase Duplicado Dezessete",
                categoria="Hospedagem",
                valor=valor_nota,
                ano=ano,
                mes=6,
                dia=11,
                documento=documento,
                fornecedor="HOTEL CENTRAL",
                cnpj="20202020000102",
                fornecedor_uf="SP",
                fornecedor_municipio="SÃO PAULO",
            )
        )

    # Fracionamento: quatro notas no mesmo dia para o mesmo fornecedor.
    for documento, valor_nota in (
        ("950004", 300.0),
        ("950005", 450.0),
        ("950006", 600.0),
        ("950007", 700.0),
    ):
        dados.append(
            _linha(
                pid=18,
                nome="Fracionado Dezoito",
                categoria="Combustíveis e Lubrificantes",
                valor=valor_nota,
                ano=ano,
                mes=6,
                dia=22,
                documento=documento,
                fornecedor="POSTO CENTRAL LTDA",
                cnpj="30303030000103",
                fornecedor_uf="GO",
                fornecedor_municipio="GOIÂNIA",
            )
        )

    # Mesmo dia, fornecedores com sedes em três UFs.
    for cnpj, fornecedor, uf_fornecedor, municipio, documento, valor_nota in (
        ("40404040000104", "AGÊNCIA SUL EVENTOS", "RS", "PORTO ALEGRE", "950008", 3000.0),
        ("50505050000105", "PRODUÇÕES NORTE", "AM", "MANAUS", "950009", 2500.0),
        ("70707070000107", "SERVIÇOS CENTRO-OESTE", "MT", "CUIABÁ", "950010", 2100.0),
    ):
        dados.append(
            _linha(
                pid=19,
                nome="Deslocamento Dezenove",
                categoria="Cursos e Eventos",
                valor=valor_nota,
                ano=ano,
                mes=7,
                dia=14,
                documento=documento,
                fornecedor=fornecedor,
                cnpj=cnpj,
                fornecedor_uf=uf_fornecedor,
                fornecedor_municipio=municipio,
            )
        )

    # Fornecedor aberto 45 dias antes da nota.
    data_nota = dt.date(ano, 8, 20)
    dados.append(
        _linha(
            pid=20,
            nome="Fornecedor Novo Vinte",
            categoria="Segurança",
            valor=6000.0,
            ano=ano,
            mes=8,
            dia=20,
            documento="950011",
            fornecedor="VIGILÂNCIA NOVA LTDA",
            cnpj="60606060000106",
            fornecedor_uf="DF",
            fornecedor_municipio="BRASÍLIA",
            fornecedor_abertura=data_nota - dt.timedelta(days=45),
        )
    )

    # Glosa parcial relevante: 30% de uma nota de R$ 6 mil.
    dados.append(
        _linha(
            pid=21,
            nome="Glosa Parcial Vinte e Um",
            categoria="Hospedagem",
            valor=4200.0,
            glosa=1800.0,
            ano=ano,
            mes=11,
            dia=12,
            documento="960001",
            fornecedor="HOTEL GLOSA LTDA",
            cnpj="90909090000109",
        )
    )

    # Glosa integral: a nota existe, mas nada foi restituído.
    dados.append(
        _linha(
            pid=22,
            nome="Glosa Total Vinte e Dois",
            categoria="Cursos e Eventos",
            valor=0.0,
            valor_documento=7200.0,
            glosa=7200.0,
            ano=ano,
            mes=11,
            dia=19,
            documento="960002",
            fornecedor="EVENTOS GLOSA LTDA",
            cnpj="91919191000110",
        )
    )

    # ------------------------------------------- onda 1: novos cruzamentos
    # Grupo econômico: dois CNPJs da mesma raiz dominam o parlamentar.
    for indice, cnpj_grupo in enumerate(("12345678000190", "12345678000271")):
        for mes in (1, 2, 3, 4):
            dados.append(
                _linha(
                    pid=23,
                    nome="Grupo Vinte e Três",
                    categoria="Consultoria e Assessoria",
                    valor=3000.0,
                    ano=ano,
                    mes=mes,
                    dia=10,
                    documento=f"97{indice}{mes:04d}",
                    fornecedor="GRUPO ECONÔMICO TESTE",
                    cnpj=cnpj_grupo,
                )
            )

    # Documento reapresentado em outra data (mesmo CNPJ e valor).
    for mes in (2, 9):
        dados.append(
            _linha(
                pid=24,
                nome="Reapresentado Vinte e Quatro",
                categoria="Divulgação",
                valor=1500.0,
                ano=ano,
                mes=mes,
                dia=10,
                documento="970001",
                fornecedor="GRÁFICA REAPRESENTADA",
                cnpj="12121212000121",
            )
        )

    # CNAE principal incompatível com a categoria.
    dados.append(
        _linha(
            pid=25,
            nome="CNAE Vinte e Cinco",
            categoria="Passagens Aéreas",
            valor=2500.0,
            ano=ano,
            mes=6,
            dia=3,
            documento="970002",
            fornecedor="RESTAURANTE FORA DO RAMO",
            cnpj="13131313000131",
            fornecedor_cnae="5611201",
            cnae_descricao="Restaurantes e similares",
        )
    )

    # Nota em UF fora do trecho do voo no mesmo dia.
    data_voo = dt.date(ano, 10, 3)
    dados.append(
        _linha(
            pid=26,
            nome="Voo Vinte e Seis",
            categoria="Passagens Aéreas",
            valor=1200.0,
            ano=ano,
            mes=9,
            dia=20,
            documento="970003",
            fornecedor="AZUL LINHAS AÉREAS",
            cnpj="15151515000151",
            trecho="BSB/GRU/BSB",
            data_voo=data_voo,
        )
    )
    dados.append(
        _linha(
            pid=26,
            nome="Voo Vinte e Seis",
            categoria="Hospedagem",
            valor=900.0,
            ano=ano,
            mes=10,
            dia=3,
            documento="970004",
            fornecedor="HOTEL FORA DO TRECHO",
            cnpj="16161616000161",
            fornecedor_uf="RJ",
            fornecedor_municipio="RIO DE JANEIRO",
        )
    )

    # Glosa recorrente no mesmo fornecedor (Câmara).
    for indice, mes in enumerate((1, 2, 3, 4)):
        dados.append(
            _linha(
                pid=27,
                nome="Glosa Recorrente Vinte e Sete",
                categoria="Hospedagem",
                valor=720.0 if indice < 3 else 1200.0,
                glosa=480.0 if indice < 3 else 0.0,
                ano=ano,
                mes=mes,
                dia=25,
                documento=f"9601{indice:02d}",
                fornecedor="HOTEL GLOSA RECORRENTE",
                cnpj="14141414000141",
            )
        )

    # Salto de gasto: três meses estáveis e um mês com valor muito acima.
    for mes in (1, 2, 3):
        dados.append(
            _linha(
                pid=28,
                nome="Salto Vinte e Oito",
                categoria="Hospedagem",
                valor=1000.0,
                ano=ano,
                mes=mes,
                dia=15,
                documento=f"98{mes:04d}",
                fornecedor="HOTEL SALTO TESTE",
                cnpj="99999999000199",
            )
        )
    dados.append(
        _linha(
            pid=28,
            nome="Salto Vinte e Oito",
            categoria="Hospedagem",
            valor=8000.0,
            ano=ano,
            mes=4,
            dia=15,
            documento="980004",
            fornecedor="HOTEL SALTO TESTE",
            cnpj="99999999000199",
        )
    )

    # Vínculo sócio-parlamentar.
    dados.append(
        _linha(
            pid=29,
            nome="Socio Vinte e Nove",
            categoria="Consultoria e Assessoria",
            valor=6000.0,
            ano=ano,
            mes=5,
            dia=10,
            documento="990001",
            fornecedor="FORNECEDOR COM SÓCIO PARLAMENTAR",
            cnpj="77777777000177",
            fornecedor_socios=[
                {"nome": "Grupo Vinte e Três", "qualificacao": "sócio-administrador"}
            ],
        )
    )

    # Fornecedor sancionado.
    dados.append(
        _linha(
            pid=30,
            nome="Sancionado Trinta",
            categoria="Consultoria e Assessoria",
            valor=5000.0,
            ano=ano,
            mes=6,
            dia=10,
            documento="990002",
            fornecedor="FORNECEDOR SANCIONADO TESTE",
            cnpj="88888888000188",
            fornecedor_sancoes=[
                {
                    "tipo": "CEIS",
                    "orgao": "CGU",
                    "inicio": dt.date(ano, 1, 1),
                    "fim": None,
                    "motivo": "sanção de teste",
                }
            ],
        )
    )

    # Sócio com nome em cadastro público de sanções.
    dados.append(
        _linha(
            pid=33,
            nome="Sócio Sancionado Trinta e Três",
            categoria="Consultoria e Assessoria",
            valor=4500.0,
            ano=ano,
            mes=7,
            dia=10,
            documento="990003",
            fornecedor="FORNECEDOR SÓCIO SANCIONADO TESTE",
            cnpj="44444444000144",
            fornecedor_socios=[
                {"nome": "Maria Sancionada da Silva", "qualificacao": "sócia"}
            ],
        )
    )

    # Rede de vínculos: dois CNPJs compartilhando endereço/telefone/e-mail/sócio.
    for cnpj, doc in (("11111111000111", "991001"), ("22222222000122", "991002")):
        dados.append(
            _linha(
                pid=31,
                nome="Vinculo Trinta e Um",
                categoria="Consultoria e Assessoria",
                valor=5000.0,
                ano=ano,
                mes=7,
                dia=10,
                documento=doc,
                fornecedor="FORNECEDOR VINCULO",
                cnpj=cnpj,
                fornecedor_endereco="RUA X, 100",
                fornecedor_telefone="6133334444",
                fornecedor_email="contato@vinculo.test",
                fornecedor_capital_social=5000.0,
                fornecedor_socios=[{"nome": "Sócio Compartilhado", "qualificacao": "sócio"}],
            )
        )
    # Capital social baixo frente ao volume recebido.
    dados.append(
        _linha(
            pid=31,
            nome="Vinculo Trinta e Um",
            categoria="Consultoria e Assessoria",
            valor=120000.0,
            ano=ano,
            mes=8,
            dia=10,
            documento="991003",
            fornecedor="FORNECEDOR CAPITAL BAIXO",
            cnpj="33333333000133",
            fornecedor_capital_social=5000.0,
        )
    )

    # Sobrepreço: doze notas estáveis e uma muito acima da mediana.
    for i in range(12):
        dados.append(
            _linha(
                pid=32,
                nome="Sobrepreco Trinta e Dois",
                categoria="Hospedagem",
                valor=1000.0,
                ano=ano,
                mes=(i % 12) + 1,
                dia=10,
                documento=f"97{i:04d}",
                fornecedor="HOTEL PRECO NORMAL",
                cnpj="55555555000155",
            )
        )
    dados.append(
        _linha(
            pid=32,
            nome="Sobrepreco Trinta e Dois",
            categoria="Hospedagem",
            valor=8000.0,
            ano=ano,
            mes=7,
            dia=10,
            documento="979999",
            fornecedor="HOTEL PRECO ALTO",
            cnpj="55555555000155",
        )
    )

    # Passageiro recorrente fora do nome do parlamentar.
    for mes in range(1, 7):
        dados.append(
            _linha(
                pid=34,
                nome="Passageiro Trinta e Quatro",
                categoria="Passagens Aéreas",
                valor=1200.0,
                ano=ano,
                mes=mes,
                dia=12,
                documento=f"94{mes:04d}",
                fornecedor="AGÊNCIA DE VIAGENS BR",
                cnpj="18181818000181",
                passageiro="ASSESSOR RECORRENTE TESTE",
            )
        )

    # Fornecedor com situação cadastral irregular.
    dados.append(
        _linha(
            pid=35,
            nome="Situacao Trinta e Cinco",
            categoria="Consultoria e Assessoria",
            valor=4000.0,
            ano=ano,
            mes=5,
            dia=20,
            documento="951001",
            fornecedor="FORNECEDOR SITUAÇÃO IRREGULAR",
            cnpj="19191919000191",
            fornecedor_situacao="BAIXADA",
        )
    )

    return dados


@pytest.fixture(scope="module")
def sancoes():
    return [
        {
            "fonte": "CEIS",
            "tipo_pessoa": "F",
            "documento": None,
            "nome": "Maria Sancionada da Silva",
            "nome_chave": "MARIA SANCIONADA DA SILVA",
            "categoria": "Impedimento/proibição de contratar",
            "orgao": "CGU",
            "inicio": dt.date(2025, 1, 1),
            "fim": None,
            "processo": "00000.000000/2024-00",
            "fundamentacao": "Lei 8.429/92, art. 12",
        }
    ]


def test_deteccao_local_cobre_todas_as_regras(linhas, sancoes):
    relatorio = analisar_linhas(linhas, ano=2025, sancoes=sancoes)
    regras = {item["regra"] for item in relatorio["indicios"]}
    assert regras == set(R.REGRAS)
    assert relatorio["resumo"]["total_indicios"] >= 12
    assert relatorio["resumo"]["fornecedores_compartilhados"] >= 1
    assert relatorio["resumo"]["parlamentares_sinalizados"] >= 5


def test_glosa_elevada_detecta_parcial_e_integral(linhas):
    relatorio = analisar_linhas(linhas, ano=2025)
    achados = [i for i in relatorio["indicios"] if i["regra"] == "glosa_elevada"]
    assert len(achados) == 2

    por_documento = {i["documento"]: i for i in achados}
    parcial = por_documento["960001"]
    assert parcial["valor"] == 1800.0
    assert parcial["valor_documento"] == 6000.0
    assert parcial["valor_restituido"] == 4200.0
    assert parcial["percentual_glosa"] == pytest.approx(0.30)
    assert parcial["severidade"] == "media"

    integral = por_documento["960002"]
    assert integral["valor_glosa"] == 7200.0
    assert integral["valor_restituido"] == 0.0
    assert integral["percentual_glosa"] == pytest.approx(1.0)
    assert integral["severidade"] == "alta"
    assert "integralmente glosada" in integral["evidencia"]

    resumo = relatorio["resumo"]
    assert resumo["valor_glosado"] == 10_440.0
    assert resumo["notas_com_glosa"] == 5
    assert resumo["valor_documento"] > resumo["valor_analisado"]
    assert "glosad" in R.gerar_narrativa(relatorio).lower()


def test_glosa_nao_informada_nao_vira_zero():
    item = R.criar_indicio(
        regra="documentacao_ausente",
        valor=100.0,
        valor_documento=100.0,
        valor_glosa=None,
        valor_restituido=100.0,
    )
    assert item["valor_glosa"] is None
    assert item["percentual_glosa"] is None


def test_cruzamentos_detectam_casos_controlados(linhas, sancoes):
    relatorio = analisar_linhas(linhas, ano=2025, sancoes=sancoes)
    por_regra = {}
    for item in relatorio["indicios"]:
        por_regra.setdefault(item["regra"], []).append(item)

    assert set(por_regra) >= set(R.CROSSAMENTOS)
    for regra in R.CROSSAMENTOS:
        assert por_regra[regra], f"regra {regra} não disparou"
        assert por_regra[regra][0]["base_legal"]

    divergente = por_regra["documento_valor_divergente"][0]
    assert divergente["severidade"] == "alta"
    assert len(divergente["despesas_ids"]) == 2
    assert divergente["documento"] == "950001"

    semelhante = por_regra["duplicidade_semelhante"][0]
    assert "quase" in semelhante["descricao"]
    assert len(semelhante["despesas_ids"]) == 2

    fracionado = por_regra["fracionamento_suspeito"][0]
    assert len(fracionado["despesas_ids"]) == 4
    assert fracionado["valor"] == 2050.0

    deslocamento = por_regra["deslocamento_incompativel"][0]
    assert deslocamento["severidade"] == "alta"
    assert len(deslocamento["despesas_ids"]) >= 3
    assert "RS" in deslocamento["evidencia"]

    recem_aberto = por_regra["fornecedor_recem_aberto"][0]
    assert recem_aberto["fornecedor_uf"] == "DF"
    assert recem_aberto["fornecedor_abertura"] is not None

    assert relatorio["cruzamentos"]
    assert relatorio["resumo"]["cruzamentos"] == len(relatorio["cruzamentos"])
    assert relatorio["cobertura"]["com_uf"] >= 4
    assert relatorio["cobertura"]["com_abertura"] >= 1


def test_concentracao_grupo_economico_soma_cnpjs_da_mesma_raiz(linhas):
    relatorio = analisar_linhas(linhas, ano=2025, regra="concentracao_grupo_economico")
    assert relatorio["indicios"]
    achado = relatorio["indicios"][0]
    assert achado["cnpj_raiz"] == "12345678"
    assert achado["valor"] == 24_000.0
    assert len(achado["despesas_ids"]) == 8
    assert "2 CNPJs" in achado["evidencia"]


def test_documento_reapresentado_exige_datas_diferentes(linhas):
    relatorio = analisar_linhas(linhas, ano=2025, regra="documento_reapresentado")
    assert relatorio["indicios"]
    achado = relatorio["indicios"][0]
    assert achado["documento"] == "970001"
    assert achado["severidade"] == "media"
    assert len(achado["despesas_ids"]) == 2
    assert "2 datas" in achado["evidencia"]


def test_cnae_incompativel_usa_catalogo_e_ignora_neutros(linhas):
    from src.audit import cnae as CNAE

    assert CNAE.incompativel("Passagens Aéreas", "5611201")
    assert not CNAE.incompativel("Passagens Aéreas", "5111100")
    assert not CNAE.incompativel("Hospedagem", "8219999")
    assert not CNAE.incompativel("Hospedagem", "")
    assert not CNAE.incompativel("Outros", "5611201")

    relatorio = analisar_linhas(linhas, ano=2025, regra="cnae_incompativel")
    assert relatorio["indicios"]
    achado = relatorio["indicios"][0]
    assert achado["fornecedor_cnae"] == "5611201"
    assert achado["severidade"] == "baixa"
    assert "Restaurantes" in achado["evidencia"]


def test_deslocamento_voo_cruza_trecho_e_notas_do_dia(linhas):
    relatorio = analisar_linhas(linhas, ano=2025, regra="deslocamento_voo")
    assert relatorio["indicios"]
    achado = relatorio["indicios"][0]
    assert achado["parlamentar_id"] == 26
    assert "BSB/GRU/BSB" in achado["evidencia"]
    assert "RJ" in achado["evidencia"]
    assert len(achado["despesas_ids"]) == 1


def test_glosa_recorrente_compara_com_categoria(linhas):
    relatorio = analisar_linhas(linhas, ano=2025, regra="glosa_recorrente")
    assert relatorio["indicios"]
    achado = relatorio["indicios"][0]
    assert achado["cnpj_cpf_fornecedor"] == "14141414000141"
    assert len(achado["despesas_ids"]) == 4
    assert achado["valor_glosa"] == 1440.0
    assert achado["valor_documento"] == 4800.0
    assert achado["percentual_glosa"] == pytest.approx(0.30)
    assert achado["severidade"] == "media"


def test_salto_de_gasto_detecta_quebra_de_padrao(linhas):
    relatorio = analisar_linhas(linhas, ano=2025, regra="salto_de_gasto")
    assert relatorio["indicios"]
    achado = next(item for item in relatorio["indicios"] if item["parlamentar_id"] == 28)
    assert achado["valor"] == 8000.0
    assert achado["valor"] == 8000.0
    assert achado["severidade"] == "alta"
    assert len(achado["despesas_ids"]) == 1


def test_socio_parlamentar_detecta_vinculo_por_nome(linhas):
    relatorio = analisar_linhas(linhas, ano=2025, regra="socio_parlamentar")
    assert relatorio["indicios"]
    achado = next(item for item in relatorio["indicios"] if item["parlamentar_id"] == 29)
    assert achado["cnpj_cpf_fornecedor"] == "77777777000177"
    assert "Grupo Vinte e Três" in achado["evidencia"]


def test_socio_parlamentar_nao_repete_homonimo_de_duas_palavras():
    linhas = [
        _linha(
            pid=101,
            nome="Júlio Cesar",
            categoria="Consultoria e Assessoria",
            valor=1000.0,
            ano=2025,
            mes=2,
            dia=3,
            documento="880001",
            fornecedor="FORNECEDOR DO PRÓPRIO PARLAMENTAR",
            cnpj="33333333000133",
            fornecedor_socios=[{"nome": "JULIO CESAR", "qualificacao": "sócio"}],
        ),
        _linha(
            pid=102,
            nome="Outro Deputado",
            categoria="Consultoria e Assessoria",
            valor=900.0,
            ano=2025,
            mes=2,
            dia=4,
            documento="880002",
            fornecedor="FORNECEDOR COM HOMÔNIMO",
            cnpj="44444444000144",
            fornecedor_socios=[{"nome": "JULIO CESAR", "qualificacao": "sócio"}],
        ),
    ]
    relatorio = analisar_linhas(linhas, ano=2025, regra="socio_parlamentar")
    proprio = [
        item for item in relatorio["indicios"] if item["parlamentar_id"] == 101
    ]
    assert proprio and proprio[0]["severidade"] == "alta"
    # O sócio homônimo de duas palavras não pode contaminar os demais
    # compradores do fornecedor, que não têm vínculo com o nome.
    assert not [
        item for item in relatorio["indicios"] if item["parlamentar_id"] == 102
    ]


def test_socio_parlamentar_avisa_outro_comprador_so_com_nome_completo():
    linhas = [
        _linha(
            pid=201,
            nome="Comprador Um",
            categoria="Consultoria e Assessoria",
            valor=1200.0,
            ano=2025,
            mes=3,
            dia=5,
            documento="990001",
            fornecedor="FORNECEDOR COMPARTILHADO",
            cnpj="55555555000155",
            fornecedor_socios=[
                {"nome": "JOSE SILVA NETO", "qualificacao": "sócio-administrador"}
            ],
        ),
        _linha(
            pid=202,
            nome="Jose Silva Neto",
            categoria="Consultoria e Assessoria",
            valor=800.0,
            ano=2025,
            mes=3,
            dia=6,
            documento="990002",
            fornecedor="OUTRO FORNECEDOR",
            cnpj="66666666000166",
        ),
    ]
    relatorio = analisar_linhas(linhas, ano=2025, regra="socio_parlamentar")
    cruzado = [
        item for item in relatorio["indicios"] if item["parlamentar_id"] == 201
    ]
    assert cruzado and cruzado[0]["severidade"] == "media"
    assert "Jose Silva Neto" in cruzado[0]["evidencia"]


def test_fornecedor_sancionado_detecta_sancao_ativa(linhas):
    relatorio = analisar_linhas(linhas, ano=2025, regra="fornecedor_sancionado")
    assert relatorio["indicios"]
    achado = next(item for item in relatorio["indicios"] if item["parlamentar_id"] == 30)
    assert achado["cnpj_cpf_fornecedor"] == "88888888000188"
    assert achado["severidade"] == "alta"
    assert "CEIS" in achado["evidencia"]


def test_fornecedor_sancionado_marca_historico_como_media():
    linha = _linha(
        pid=40,
        nome="Histórico Quarenta",
        categoria="Consultoria e Assessoria",
        valor=3000.0,
        ano=2025,
        mes=3,
        dia=10,
        documento="990004",
        fornecedor="FORNECEDOR SANÇÃO ANTIGA",
        cnpj="55555555000155",
        fornecedor_sancoes=[
            {
                "tipo": "CEIS",
                "fonte": "CEIS",
                "orgao": "CGU",
                "inicio": dt.date(2018, 1, 1),
                "fim": dt.date(2019, 1, 1),
                "motivo": "sanção encerrada",
            }
        ],
    )
    relatorio = analisar_linhas([linha], ano=2025, regra="fornecedor_sancionado")
    assert relatorio["indicios"]
    achado = relatorio["indicios"][0]
    assert achado["severidade"] == "media"
    assert "histórico" in achado["descricao"].lower()


def test_fornecedor_sancionado_ignora_sancao_posterior_as_notas():
    linha = _linha(
        pid=42,
        nome="Futuro Quarenta e Dois",
        categoria="Consultoria e Assessoria",
        valor=3000.0,
        ano=2025,
        mes=3,
        dia=10,
        documento="990006",
        fornecedor="FORNECEDOR SANÇÃO FUTURA",
        cnpj="55555555000157",
        fornecedor_sancoes=[
            {
                "tipo": "CEIS",
                "fonte": "CEIS",
                "orgao": "CGU",
                "inicio": dt.date(2026, 1, 1),
                "fim": dt.date(2027, 1, 1),
                "motivo": "sanção posterior",
            }
        ],
    )
    relatorio = analisar_linhas([linha], ano=2025, regra="fornecedor_sancionado")
    assert not relatorio["indicios"]


def test_socio_sancionado_exige_nome_completo_e_avisa_homonimo(linhas, sancoes):
    relatorio = analisar_linhas(
        linhas, ano=2025, regra="socio_sancionado", sancoes=sancoes
    )
    assert relatorio["indicios"]
    achado = relatorio["indicios"][0]
    assert achado["cnpj_cpf_fornecedor"] == "44444444000144"
    # A identidade não é confirmada (só o nome é comparado), então a
    # severidade fica sempre média, com selo de confiança explícito.
    assert achado["severidade"] == "media"
    assert achado["confianca"] == "nome"
    assert "homônimo" in achado["evidencia"].lower()
    assert "cpf" in achado["evidencia"].lower()
    assert "maria sancionada" in achado["evidencia"].lower()

    # Um sócio com apenas parte do nome não pode ser marcado.
    linha_parcial = _linha(
        pid=41,
        nome="Parcial Quarenta e Um",
        categoria="Consultoria e Assessoria",
        valor=1000.0,
        ano=2025,
        mes=3,
        dia=11,
        documento="990005",
        fornecedor="FORNECEDOR HOMÔNIMO PARCIAL",
        cnpj="55555555000156",
        fornecedor_socios=[{"nome": "Maria Silva", "qualificacao": "sócia"}],
    )
    vazio = analisar_linhas(
        [linha_parcial], ano=2025, regra="socio_sancionado", sancoes=sancoes
    )
    assert not vazio["indicios"]


def test_socio_sancionado_ignora_sancao_posterior_e_marca_historica():
    linha = _linha(
        pid=43,
        nome="Sócio Quarenta e Três",
        categoria="Consultoria e Assessoria",
        valor=2000.0,
        ano=2025,
        mes=4,
        dia=10,
        documento="990007",
        fornecedor="FORNECEDOR SÓCIO SANÇÃO FUTURA",
        cnpj="55555555000158",
        fornecedor_socios=[{"nome": "Joana Sancionada Pereira", "qualificacao": "sócia"}],
    )
    futura = [
        {
            "fonte": "CEIS",
            "tipo_pessoa": "F",
            "nome": "Joana Sancionada Pereira",
            "categoria": "Multa",
            "orgao": "CGU",
            "inicio": dt.date(2026, 1, 1),
            "fim": dt.date(2027, 1, 1),
        }
    ]
    assert not analisar_linhas(
        [linha], ano=2025, regra="socio_sancionado", sancoes=futura
    )["indicios"]

    historica = [{**futura[0], "inicio": dt.date(2018, 1, 1), "fim": dt.date(2019, 1, 1)}]
    achados = analisar_linhas(
        [linha], ano=2025, regra="socio_sancionado", sancoes=historica
    )["indicios"]
    assert achados
    assert achados[0]["severidade"] == "media"
    assert achados[0]["confianca"] == "nome"


def test_sobrepreco_detecta_valor_acima_da_mediana(linhas):
    relatorio = analisar_linhas(linhas, ano=2025, regra="sobrepreco")
    assert relatorio["indicios"]
    achado = next(item for item in relatorio["indicios"] if item["parlamentar_id"] == 32)
    assert achado["valor"] == 8000.0
    assert achado["severidade"] == "alta"


def test_cruzamentos_respeitam_filtro_de_regra(linhas):
    apenas = analisar_linhas(linhas, ano=2025, regra="deslocamento_incompativel")
    assert apenas["indicios"]
    assert {item["regra"] for item in apenas["indicios"]} == {
        "deslocamento_incompativel"
    }
    assert apenas["cruzamentos"]
    assert {item["regra"] for item in apenas["cruzamentos"]} == {
        "deslocamento_incompativel"
    }

def test_deteccao_local_filtros_de_saida(linhas):
    apenas_alta = analisar_linhas(linhas, ano=2025, severidade="alta")
    assert apenas_alta["indicios"]
    assert {i["severidade"] for i in apenas_alta["indicios"]} == {"alta"}

    apenas_regra = analisar_linhas(linhas, ano=2025, regra="recorrencia_mensal")
    assert apenas_regra["indicios"]
    assert {i["regra"] for i in apenas_regra["indicios"]} == {"recorrencia_mensal"}


def test_deteccao_local_inclui_todas_as_notas_do_grupo(linhas):
    relatorio = analisar_linhas(linhas, ano=2025)
    por_regra = {}
    for item in relatorio["indicios"]:
        por_regra.setdefault(item["regra"], []).append(item)

    duplicado = por_regra["documento_duplicado"][0]
    assert len(duplicado["despesas_ids"]) >= 2
    assert duplicado["despesa_id"] in duplicado["despesas_ids"]

    mesmo_dia = por_regra["duplicidade_mesmo_dia"][0]
    assert len(mesmo_dia["despesas_ids"]) == 2

    concentracao = por_regra["concentracao_fornecedor"][0]
    assert len(concentracao["despesas_ids"]) >= 8

    recorrencia = por_regra["recorrencia_mensal"][0]
    assert len(recorrencia["despesas_ids"]) >= 6


def test_destacar_despesas_inclui_regras_por_nota():
    despesas = [{"id": 1, "valor_liquido": 10.0}]
    indicios = [
        R.criar_indicio(
            regra="documento_duplicado",
            parlamentar="A",
            despesa_id=1,
            despesas_ids=[1],
        )
    ]
    mapa = R.destacar_despesas(despesas, indicios)
    assert mapa[1]["itens"]
    assert mapa[1]["itens"][0]["regra"] == "documento_duplicado"
    assert mapa[1]["itens"][0]["titulo"] == R.REGRAS["documento_duplicado"].titulo


def test_glosa_zero_e_nao_informada_sao_distintas_localmente():
    from src.audit.local import analisar_linhas

    linha_zero = _linha(
        pid=1, nome="Teste", categoria="Hospedagem", valor=100.0,
        glosa=0.0, ano=2025, mes=1, dia=1, documento="1", fornecedor="F", cnpj="11111111111111",
    )
    linha_desconhecida = _linha(
        pid=1, nome="Teste", categoria="Hospedagem", valor=100.0,
        glosa=None, ano=2025, mes=1, dia=2, documento="2", fornecedor="F", cnpj="11111111111111",
    )
    relatorio = analisar_linhas([linha_zero, linha_desconhecida], ano=2025)
    resumo = relatorio["resumo"]
    assert resumo["notas_glosa_informada"] == 1
    assert resumo["notas_com_glosa"] == 0
    assert resumo["valor_glosado"] == 0.0


def test_destacar_despesas_so_mapeia_notas_exibidas():
    despesas = [
        {"id": 1, "valor_liquido": 10.0},
        {"id": 2, "valor_liquido": 20.0},
        {"id": 3, "valor_liquido": 30.0},
    ]
    indicios = [
        R.criar_indicio(
            regra="documento_duplicado",
            parlamentar="A",
            despesas_ids=[1, 2, 99],
        ),
        R.criar_indicio(
            regra="recorrencia_mensal",
            despesas_ids=[2, 3],
        ),
    ]
    mapa = R.destacar_despesas(despesas, indicios)
    assert set(mapa) == {1, 2, 3}
    assert 99 not in mapa
    assert mapa[1]["regras_texto"] == "Documento fiscal repetido"
    assert mapa[2]["severidade"] == "alta"
    assert mapa[2]["indicio_resumo"] == "Alta · 2 regras"
    assert mapa[2]["fundo"] == R.FUNDO_INDICIO["alta"]
    assert mapa[3]["severidade"] == "baixa"


def test_criar_indicio_deduplica_ids_de_despesas():
    item = R.criar_indicio(
        regra="valor_atipico",
        despesa_id=3,
        despesas_ids=[3, 3, 4, "5", None],
    )
    assert item["despesas_ids"] == [3, 4, 5]


def test_demo_indicios_apontam_notas_reais():
    repo = DemoRepository(parlamentares=24, seed=7)
    ano = repo.anos_disponiveis()[0]
    relatorio = repo.auditar(ano=ano)
    achado = next(
        item for item in relatorio["indicios"] if len(item["despesas_ids"]) > 1
    )
    despesas = repo.despesas_parlamentar(achado["parlamentar_id"], ano)
    mapa = R.destacar_despesas(despesas, relatorio["indicios"])
    assert mapa
    ids = {int(item["id"]) for item in despesas}
    assert set(mapa) <= ids
    assert all(item["fundo"] for item in mapa.values())


def test_deteccao_local_respeita_recorte(linhas):
    vazio = analisar_linhas(linhas, ano=2020)
    assert vazio["resumo"]["despesas_analisadas"] == 0
    assert vazio["indicios"] == []

    recorte = filtrar_linhas(linhas, ano=2025, parlamentar_id=9)
    assert recorte
    assert {linha["parlamentar_id"] for linha in recorte} == {9}


def test_demo_auditoria_cobre_regras_e_filtros():
    repo = DemoRepository(parlamentares=24, seed=7)
    ano = repo.anos_disponiveis()[0]
    relatorio = repo.auditar(ano=ano)
    regras = {item["regra"] for item in relatorio["indicios"]}
    assert regras == set(R.REGRAS)
    assert relatorio["resumo"]["fornecedores_compartilhados"] >= 1
    assert relatorio["prioridades"]

    altos = repo.auditar(ano=ano, severidade="alta")
    assert altos["indicios"]
    assert {item["severidade"] for item in altos["indicios"]} == {"alta"}

    concentracao = repo.auditar(ano=ano, regra="concentracao_fornecedor")
    assert concentracao["indicios"]
    assert {item["regra"] for item in concentracao["indicios"]} == {
        "concentracao_fornecedor"
    }


# ------------------------------------------------------------ camada de IA
def test_config_ia_a_partir_das_settings():
    from types import SimpleNamespace

    from src.audit.ia import config_ia

    sem_chave = config_ia(SimpleNamespace(ai_api_key="", ai_base_url="", ai_model="", ai_timeout=5))
    assert not sem_chave.disponivel
    assert sem_chave.base_url == "https://api.openai.com/v1"
    assert sem_chave.modelo == "gpt-4o-mini"
    assert sem_chave.timeout == 10

    com_chave = config_ia(
        SimpleNamespace(
            ai_api_key=" sk-teste ",
            ai_base_url="https://ia.exemplo/v1",
            ai_model="modelo-x",
            ai_timeout=90,
        )
    )
    assert com_chave.disponivel
    assert com_chave.api_key == "sk-teste"
    assert com_chave.provedor == "ia.exemplo"
    assert "modelo-x" in com_chave.descricao


def test_ia_sem_chave_nao_chama_rede():
    from src.audit.ia import ConfigIA, IAError, gerar_analise

    relatorio = {"indicios": [{"regra": "valor_atipico"}], "fornecedores": []}
    with pytest.raises(IAError, match="AI_API_KEY"):
        gerar_analise(relatorio, ConfigIA(api_key=""))


def test_ia_sem_indicios_nao_chama_rede():
    from src.audit.ia import ConfigIA, IAError, gerar_analise

    with pytest.raises(IAError, match="Não há indícios"):
        gerar_analise({"indicios": [], "fornecedores": []}, ConfigIA(api_key="x"))


def test_documento_entre_parlamentares_gera_indicio_para_cada_perfil(linhas):
    relatorio = analisar_linhas(
        linhas, ano=2025, regra="documento_entre_parlamentares"
    )
    achados = relatorio["indicios"]
    assert {item["parlamentar_id"] for item in achados} >= {2, 3}
    assert all(item["severidade"] == "alta" for item in achados)
    assert all(item["documento"] == "900001" for item in achados)


def test_documento_entre_parlamentares_aparece_no_recorte_de_um_perfil(linhas):
    relatorio = analisar_linhas(
        linhas,
        ano=2025,
        parlamentar_id=3,
        regra="documento_entre_parlamentares",
    )
    achados = relatorio["indicios"]
    assert achados
    assert all(item["parlamentar_id"] == 3 for item in achados)
    assert any(item["documento"] == "900001" for item in achados)



def test_fornecedor_situacao_irregular_detecta_baixada(linhas):
    relatorio = analisar_linhas(
        linhas, ano=2025, regra="fornecedor_situacao_irregular"
    )
    assert relatorio["indicios"]
    achado = relatorio["indicios"][0]
    assert achado["parlamentar_id"] == 35
    assert achado["fornecedor_situacao"] == "BAIXADA"
    assert achado["severidade"] == "media"
    assert "BAIXADA" in achado["evidencia"]


def test_passageiro_recorrente_detecta_passageiro_diferente(linhas):
    relatorio = analisar_linhas(linhas, ano=2025, regra="passageiro_recorrente")
    achados = relatorio["indicios"]
    assert len(achados) == 1
    achado = achados[0]
    assert achado["parlamentar_id"] == 34
    assert achado["valor"] == 7200.0
    assert achado["confianca"] == "nome"
    assert "ASSESSOR RECORRENTE TESTE" in achado["evidencia"]


def test_passageiro_compativeis_tolera_nome_do_meio_e_titulo():
    assert R.tokens_passageiro_compativeis("Sergio Moro", "SERGIO FERNANDO MORO")
    assert R.tokens_passageiro_compativeis(
        "Dr. Victor Linhalis", "VICTOR GAROZI LINHALIS"
    )
    assert R.tokens_passageiro_compativeis(
        "Randolfe Rodrigues", "RANDOLPH FRIEDRICH RODRIGUES ALVES"
    )
    assert not R.tokens_passageiro_compativeis(
        "Sergio Moro", "DANILO DE SOUSA CARVALHO"
    )


def test_passageiro_compativeis_ignora_nome_civil_abreviado():
    # O bilhete do Senado publica o nome civil abreviado, com as iniciais dos
    # nomes do meio; o cadastro só tem o nome de urna. Sem o nome civil não há
    # como confirmar a identidade, então o caso não deve gerar alerta.
    assert R.tokens_passageiro_compativeis(
        "Lula da Fonte", "LUIZ E DE Q C DA F ALBUQUERQUE"
    )
    assert R.tokens_passageiro_compativeis(
        "Socorro Neri", "MARIA DO S N MEDEIROS DE SOUZA"
    )


def test_nome_civil_compativeis_resolve_abreviacao():
    assert R.nome_civil_compativeis(
        "LUIZ EDUARDO DE QUEIROZ CAMPOS DA FONTE ALBUQUERQUE",
        "LUIZ E DE Q C DA F ALBUQUERQUE",
    )
    assert R.nome_civil_compativeis(
        "MARIA DO SOCORRO NERI MEDEIROS DE SOUZA",
        "MARIA DO S N MEDEIROS DE SOUZA",
    )
    assert not R.nome_civil_compativeis(
        "CAROLINE DE TONI",
        "LUIZ E DE Q C DA F ALBUQUERQUE",
    )


def test_passageiro_do_parlamentar_usa_nome_civil_e_urna():
    civil = "LUIZ EDUARDO DE QUEIROZ CAMPOS DA FONTE ALBUQUERQUE"
    assert R.passageiro_do_parlamentar(
        "Lula da Fonte", "LUIZ E DE Q C DA F ALBUQUERQUE", civil
    )
    # O bilhete também pode trazer o nome de urna.
    assert R.passageiro_do_parlamentar("Lula da Fonte", "LULA DA FONTE", civil)
    assert not R.passageiro_do_parlamentar(
        "Caroline de Toni",
        "DEBORA T DE L F DE OLIVEIRA",
        "CAROLINE DE TONI RIBEIRO",
    )


def test_passageiro_recorrente_com_nome_civil_abreviado_nao_gera_alerta():
    linhas = [
        _linha(
            pid=90,
            nome="Lula da Fonte",
            nome_civil="LUIZ EDUARDO DE QUEIROZ CAMPOS DA FONTE ALBUQUERQUE",
            categoria="Passagens Aéreas",
            valor=1200.0,
            ano=2025,
            mes=mes,
            dia=12,
            documento=f"96{mes:04d}",
            fornecedor="COMPANHIA AÉREA TESTE",
            cnpj="28282828000182",
            passageiro="LUIZ E DE Q C DA F ALBUQUERQUE",
        )
        for mes in range(1, 7)
    ]
    relatorio = analisar_linhas(linhas, ano=2025, regra="passageiro_recorrente")
    assert relatorio["indicios"] == []


def test_passageiro_recorrente_com_iniciais_de_outra_pessoa_gera_alerta():
    linhas = [
        _linha(
            pid=91,
            nome="Caroline de Toni",
            nome_civil="CAROLINE DE TONI RIBEIRO",
            categoria="Passagens Aéreas",
            valor=1200.0,
            ano=2025,
            mes=mes,
            dia=12,
            documento=f"97{mes:04d}",
            fornecedor="COMPANHIA AÉREA TESTE",
            cnpj="29292929000192",
            passageiro="LUIZ E DE Q C DA F ALBUQUERQUE",
        )
        for mes in range(1, 7)
    ]
    relatorio = analisar_linhas(linhas, ano=2025, regra="passageiro_recorrente")
    assert len(relatorio["indicios"]) == 1
    assert relatorio["indicios"][0]["parlamentar_id"] == 91


def test_resumo_da_ia_e_exportacao_json():
    import json

    from src.audit.ia import resumo_para_exportacao

    relatorio = R.consolidar(
        [
            R.criar_indicio(
                regra="documento_duplicado",
                parlamentar="Fulana",
                valor=1234.5,
                evidencia="2 notas iguais",
            )
        ],
        [
            {
                "fornecedor": "Fornecedor X",
                "cnpj_fmt": "11.222.333/0001-44",
                "parlamentares": 6,
                "notas": 12,
                "total": 5000.0,
                "fontes": "camara",
            }
        ],
        despesas_analisadas=10,
        valor_analisado=9999.0,
    )
    dados = json.loads(resumo_para_exportacao(relatorio))
    assert dados["resumo"]["total_indicios"] == 1
    assert dados["fornecedores"][0]["fornecedor"] == "Fornecedor X"


def test_validar_indicio_pede_json_e_normaliza_resposta(monkeypatch):
    import json

    from src.audit import ia

    capturado = {}

    class Resposta:
        status_code = 200
        text = ""

        def json(self):
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "parecer": "Padrão que requer conferência.",
                                    "confianca": "media",
                                    "por_que": ["Mesmo documento com valores distintos"],
                                    "verificar": ["Conferir a via original"],
                                    "documentos": ["Nota fiscal e comprovante"],
                                    "base_legal": ["Regras de comprovação da CEAP/CEAPS"],
                                    "ressalva": "Indício não é prova.",
                                },
                                ensure_ascii=False,
                            )
                        }
                    }
                ]
            }

    def post(url, headers=None, json=None, timeout=None):  # noqa: A002
        capturado["url"] = url
        capturado["payload"] = json
        capturado["timeout"] = timeout
        return Resposta()

    monkeypatch.setattr(ia.requests, "post", post)
    indicio = R.criar_indicio(
        regra="documento_valor_divergente",
        parlamentar="Fulana",
        valor=4650.0,
        documento="950001",
        fornecedor_uf="DF",
        evidencia="Valores: R$ 4.200,00 | R$ 4.650,00",
    )
    parecer = ia.validar_indicio(
        indicio,
        ia.ConfigIA(api_key="sk-teste", base_url="https://ia.exemplo/v1"),
    )
    assert parecer["confianca"] == "media"
    assert parecer["formato_estruturado"] is True
    assert parecer["verificar"] == ["Conferir a via original"]
    assert parecer["ressalva"] == "Indício não é prova."
    assert capturado["payload"]["response_format"] == {"type": "json_object"}
    prompt = capturado["payload"]["messages"][1]["content"]
    assert "950001" in prompt
    assert "UF/município do fornecedor" in prompt
    assert "não informam hora nem local" in prompt


def test_validar_indicio_aceita_resposta_em_texto(monkeypatch):
    from src.audit import ia

    class Resposta:
        status_code = 200
        text = ""

        def json(self):
            return {
                "choices": [
                    {"message": {"content": "Parecer em texto livre, sem JSON."}}
                ]
            }

    monkeypatch.setattr(ia.requests, "post", lambda *a, **k: Resposta())
    parecer = ia.validar_indicio(
        R.criar_indicio(regra="duplicidade_semelhante", valor=100),
        ia.ConfigIA(api_key="x"),
    )
    assert parecer["formato_estruturado"] is False
    assert "texto livre" in parecer["parecer"]
    assert parecer["confianca"] == "baixa"
    assert "Não é prova" in parecer["ressalva"]


def test_validar_indicio_sem_chave_nao_chama_rede():
    from src.audit import ia

    with pytest.raises(ia.IAError, match="AI_API_KEY"):
        ia.validar_indicio(
            R.criar_indicio(regra="valor_atipico"), ia.ConfigIA(api_key="")
        )


def test_validar_indicios_nao_interrompe_no_primeiro_erro(monkeypatch):
    from src.audit import ia

    def fake(indicio, config, *, timeout=None):
        if indicio.get("valor") == 2:
            raise ia.IAError("falha simulada")
        return {"parecer": "ok", "confianca": "baixa"}

    monkeypatch.setattr(ia, "validar_indicio", fake)
    resultados = ia.validar_indicios(
        [{"valor": 1}, {"valor": 2}], ia.ConfigIA(api_key="x")
    )
    assert resultados[0]["parecer"] == "ok"
    assert "falha simulada" in resultados[1]["erro"]
