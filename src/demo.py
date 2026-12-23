"""Repositório fictício para o modo demonstração (--demo).

Permite avaliar a interface sem MySQL. Os nomes e valores são gerados
localmente e não representam dados reais.
"""
from __future__ import annotations

import datetime as dt
import random
from typing import Any
from collections import defaultdict

from src.api.categorias import CATEGORIAS
from src.utils.text import normalize_key

_PARTIDOS = ["PT", "PL", "UNIÃO", "PP", "MDB", "PSDB", "PDT", "PSB", "PSD", "NOVO", "PSOL", "REPUBLICANOS"]
_UFS = ["SP", "RJ", "MG", "RS", "BA", "PR", "SC", "PE", "CE", "PA", "GO", "MA", "PB", "ES", "AM", "RN", "MT", "MS", "DF", "SE"]
_PRENOMES = [
    "Ana", "Carlos", "Marina", "João", "Fernanda", "Ricardo", "Juliana", "Paulo",
    "Camila", "Rafael", "Luciana", "Bruno", "Patrícia", "Eduardo", "Sofia", "Marcos",
    "Beatriz", "André", "Cláudia", "Felipe", "Renata", "Gustavo", "Helena", "Thiago",
    "Isabela", "Vinícius", "Larissa", "Daniel", "Aline", "Rodrigo", "Tereza", "Hugo",
]
_SOBRENOMES = [
    "Silva", "Souza", "Oliveira", "Pereira", "Costa", "Almeida", "Ferreira", "Rodrigues",
    "Gomes", "Martins", "Araújo", "Barbosa", "Ribeiro", "Cardoso", "Moreira", "Nunes",
    "Mendes", "Carvalho", "Ramos", "Teixeira", "Freitas", "Pinheiro", "Monteiro", "Lima",
]

_FORNECEDORES = {
    "Passagens Aéreas": ["AZUL LINHAS AÉREAS", "GOL LINHAS AÉREAS", "LATAM AIRLINES", "VOEPASS"],
    "Combustíveis e Lubrificantes": ["POSTO CENTRAL LTDA", "AUTO POSTO BRASÍLIA", "REDE IPIRANGA", "SHELL SELECT"],
    "Divulgação": ["GRÁFICA NACIONAL", "AGÊNCIA COMUNICA", "MARKETING DIGITAL BR", "PUBLICIDADE SUL"],
    "Aluguel de Escritório": ["IMOBILIÁRIA CENTRO", "ADMINISTRADORA PREDIAL", "LOCAÇÕES URBANAS"],
    "Telefonia e Internet": ["CLARO S.A.", "VIVO TELEFONIA", "TIM CELULAR", "NET FIBRA"],
    "Consultoria e Assessoria": ["CONSULTORIA POLÍTICA BR", "INSTITUTO PESQUISA", "ASSESSORIA TÉCNICA"],
    "Manutenção de Escritório": ["CONDOMÍNIO EDIFÍCIO", "ENERGISA", "SABESP", "MANUTENÇÃO PREDIAL"],
    "Material de Escritório e Serviços Postais": ["PAPELARIA CENTRAL", "CORREIOS", "SUPRIMENTOS BR"],
    "Segurança": ["SEGURANÇA PRIVADA ALFA", "VIGILÂNCIA TOTAL"],
    "Hospedagem": ["REDE HOTÉIS BRASIL", "HOTEL CENTRAL", "POUSADA EXECUTIVA"],
    "Alimentação": ["RESTAURANTE SABOR", "BUFFET EXECUTIVO", "CANTINA CENTRAL"],
    "Táxi, Pedágio e Estacionamento": ["TÁXI COOPERATIVA", "ESTACIONAMENTO CENTRAL", "AUTOBAN"],
    "Locação de Veículos e Aeronaves": ["LOCADORA MOVER", "FRETAMENTO AÉREO BR", "UNIDAS"],
    "Passagens Terrestres, Marítimas e Fluviais": ["VIAÇÃO EXECUTIVA", "TRANSPORTE FLUVIAL AM"],
    "Locomoção, Hospedagem e Alimentação": ["AGÊNCIA DE VIAGENS BR", "REDE HOTÉIS BRASIL"],
    "Cursos e Eventos": ["CENTRO DE EVENTOS", "ESCOLA DE POLÍTICA"],
    "Auxílio-Moradia": ["AUXÍLIO MORADIA"],
    "Outros": ["SERVIÇOS GERAIS", "DIVERSOS FORNECEDORES"],
}


class _DemoDB:
    is_connected = True

    def connect(self) -> None:
        return None

    def close(self) -> None:
        return None


class DemoRepository:
    def __init__(self, *, parlamentares: int = 82, seed: int = 11) -> None:
        self.db = _DemoDB()
        self._rng = random.Random(seed)
        self._parlamentares: list[dict] = []
        self._despesas: list[dict] = []
        self._fornecedores_meta: dict[str, dict] = {}
        self._conferencias: list[dict] = []
        self._alertas: list[dict] = []
        self._precos_referencia: dict[str, dict] = {}
        self._sancoes_pessoas: list[dict] = []
        self._gerar(parlamentares)
        self._semear_precos()

    # --------------------------------------------------------- geração
    def _gerar(self, total: int) -> None:
        rng = self._rng
        nomes = set()
        while len(nomes) < total:
            nomes.add(f"{rng.choice(_PRENOMES)} {rng.choice(_SOBRENOMES)} {rng.choice(_SOBRENOMES)}")
        lista = sorted(nomes)

        for idx, nome in enumerate(lista, start=1):
            cargo = "Senador" if idx > total - 22 else "Deputado Federal"
            self._parlamentares.append(
                {
                    "id": idx,
                    "fonte": "senado" if cargo == "Senador" else "camara",
                    "id_externo": f"demo-{idx}",
                    "nome": nome,
                    "cargo": cargo,
                    "partido": _PARTIDOS[idx % len(_PARTIDOS)],
                    "uf": _UFS[idx % len(_UFS)],
                    "url_foto": None,
                    "email": f"demo{idx}@exemplo.leg.br",
                    "ativo": 1,
                }
            )

        categorias = [c.nome for c in CATEGORIAS if c.nome not in {"Outros"}]
        pesos = {
            "Passagens Aéreas": 14,
            "Divulgação": 10,
            "Combustíveis e Lubrificantes": 9,
            "Aluguel de Escritório": 8,
            "Consultoria e Assessoria": 7,
            "Telefonia e Internet": 7,
            "Manutenção de Escritório": 6,
            "Material de Escritório e Serviços Postais": 6,
            "Locação de Veículos e Aeronaves": 5,
            "Hospedagem": 5,
            "Alimentação": 4,
            "Táxi, Pedágio e Estacionamento": 4,
            "Passagens Terrestres, Marítimas e Fluviais": 3,
            "Segurança": 3,
            "Cursos e Eventos": 2,
            "Auxílio-Moradia": 2,
            "Locomoção, Hospedagem e Alimentação": 6,
        }
        populacao = [c for c in categorias for _ in range(pesos.get(c, 1))]
        faixas = {
            "Passagens Aéreas": (450, 5200),
            "Divulgação": (900, 18000),
            "Combustíveis e Lubrificantes": (120, 1900),
            "Aluguel de Escritório": (1500, 9500),
            "Consultoria e Assessoria": (1800, 14000),
            "Telefonia e Internet": (90, 1200),
            "Manutenção de Escritório": (200, 4200),
            "Material de Escritório e Serviços Postais": (80, 2600),
            "Locação de Veículos e Aeronaves": (700, 7800),
            "Hospedagem": (180, 2100),
            "Alimentação": (45, 700),
            "Táxi, Pedágio e Estacionamento": (25, 480),
            "Passagens Terrestres, Marítimas e Fluviais": (80, 900),
            "Segurança": (1200, 6500),
            "Cursos e Eventos": (200, 3500),
            "Auxílio-Moradia": (1800, 4200),
            "Locomoção, Hospedagem e Alimentação": (400, 5200),
        }

        hoje = dt.date.today()
        anos = [hoje.year - 3, hoje.year - 2, hoje.year - 1, hoje.year]
        sequencia = 1
        for parlamentar in self._parlamentares:
            fator = rng.uniform(0.55, 1.9)
            for ano in anos:
                # No início do ano, o ano corrente ainda não tem meses
                # suficientes para os casos-controlados da auditoria.
                if ano == hoje.year and hoje.month < 8:
                    continue
                meses = range(1, 13)
                if ano == hoje.year:
                    meses = range(1, hoje.month + 1)
                for mes in meses:
                    if rng.random() < 0.12:
                        continue
                    quantidade = rng.randint(3, 11)
                    for _ in range(quantidade):
                        categoria = rng.choice(populacao)
                        minimo, maximo = faixas.get(categoria, (50, 3000))
                        valor = round(rng.uniform(minimo, maximo) * fator, 2)
                        fornecedor = rng.choice(_FORNECEDORES.get(categoria, ["FORNECEDOR"]))
                        cnpj = "".join(str(rng.randint(0, 9)) for _ in range(14))
                        dia = rng.randint(1, 28)
                        # Glosa pequena e esporádica, só na Câmara (o Senado
                        # não publica glosa). Fica abaixo do limiar da regra.
                        glosa = (
                            round(valor * rng.uniform(0.02, 0.15), 2)
                            if parlamentar["fonte"] == "camara"
                            and rng.random() < 0.06
                            else (0.0 if parlamentar["fonte"] == "camara" else None)
                        )
                        self._despesas.append(
                            {
                                "id": sequencia,
                                "parlamentar_id": parlamentar["id"],
                                "fonte": parlamentar["fonte"],
                                "categoria": categoria,
                                "categoria_id": CATEGORIAS.index(next(c for c in CATEGORIAS if c.nome == categoria)) + 1,
                                "ano": ano,
                                "mes": mes,
                                "data_documento": dt.date(ano, mes, dia),
                                "documento": f"{rng.randint(1000, 999999)}",
                                "fornecedor": fornecedor,
                                "cnpj_cpf_fornecedor": cnpj,
                                "fornecedor_uf": parlamentar["uf"],
                                "fornecedor_municipio": None,
                                "fornecedor_abertura": dt.date(2012, 1, 1),
                                "valor_documento": valor,
                                "valor_glosa": glosa,
                                "valor_liquido": round(valor - (glosa or 0.0), 2),
                                "url_documento": None,
                                "descricao_original": categoria,
                                "passageiro": (
                                    parlamentar["nome"]
                                    if categoria == "Passagens Aéreas" and rng.random() < 0.75
                                    else None
                                ),
                                "trecho": (
                                    rng.choice(
                                        ["BSB/GRU/BSB", "BSB/RJ/BSB", "CGH/BSB", "BSB/SSA/BSB"]
                                    )
                                    if categoria == "Passagens Aéreas" and rng.random() < 0.75
                                    else None
                                ),
                                "localizador": None,
                                "voo": None,
                                "data_voo": None,
                                "detalhe_voo": None,
                            }
                        )
                        sequencia += 1
        sequencia = self._injetar_anomalias(sequencia)
        self._despesas.sort(key=lambda d: (d["ano"], d["mes"], d["data_documento"]), reverse=True)
        self._por_parlamentar = defaultdict(list)
        for despesa in self._despesas:
            self._por_parlamentar[despesa["parlamentar_id"]].append(despesa)

    def _injetar_anomalias(self, sequencia: int) -> int:
        """Insere casos-controlados para a auditoria ter o que mostrar no demo."""
        if len(self._parlamentares) < 12:
            return sequencia

        hoje = dt.date.today()
        ano = hoje.year if hoje.month >= 8 else hoje.year - 1
        meses_disponiveis = list(
            range(1, (hoje.month if ano == hoje.year else 12) + 1)
        )
        mapa = {p["id"]: p for p in self._parlamentares}
        ids = [p["id"] for p in self._parlamentares]
        camara_ids = [p["id"] for p in self._parlamentares if p["fonte"] == "camara"]

        def categoria_id(nome: str) -> int:
            return next(i for i, c in enumerate(CATEGORIAS, start=1) if c.nome == nome)

        def adicionar(
            pid: int,
            categoria: str,
            fornecedor: str,
            cnpj: str,
            documento: str,
            data: dt.date,
            valor: float,
            url: str | None = None,
            *,
            glosa: float = 0.0,
            fornecedor_uf: str | None = None,
            fornecedor_municipio: str | None = None,
            data_abertura: dt.date | None = None,
            fornecedor_cnae: str | None = None,
            cnae_descricao: str | None = None,
            fornecedor_socios: Any = None,
            fornecedor_sancoes: Any = None,
            fornecedor_endereco: str | None = None,
            fornecedor_telefone: str | None = None,
            fornecedor_email: str | None = None,
            fornecedor_capital_social: float | None = None,
            fornecedor_situacao: str | None = None,
            passageiro: str | None = None,
            trecho: str | None = None,
            localizador: str | None = None,
            voo: str | None = None,
            data_voo: dt.date | None = None,
            detalhe_voo: str | None = None,
        ) -> None:
            nonlocal sequencia
            uf_fornecedor = fornecedor_uf or mapa[pid]["uf"]
            abertura = data_abertura or dt.date(2012, 1, 1)
            self._despesas.append(
                {
                    "id": sequencia,
                    "parlamentar_id": pid,
                    "fonte": mapa[pid]["fonte"],
                    "categoria": categoria,
                    "categoria_id": categoria_id(categoria),
                    "ano": data.year,
                    "mes": data.month,
                    "data_documento": data,
                    "documento": documento,
                    "fornecedor": fornecedor,
                    "cnpj_cpf_fornecedor": cnpj,
                    "fornecedor_uf": uf_fornecedor,
                    "fornecedor_municipio": fornecedor_municipio,
                    "fornecedor_abertura": abertura,
                    "fornecedor_cnae": fornecedor_cnae,
                    "fornecedor_cnae_descricao": cnae_descricao,
                    "fornecedor_socios": fornecedor_socios,
                    "fornecedor_sancoes": fornecedor_sancoes,
                    "fornecedor_endereco": fornecedor_endereco,
                    "fornecedor_telefone": fornecedor_telefone,
                    "fornecedor_email": fornecedor_email,
                    "fornecedor_capital_social": fornecedor_capital_social,
                    "fornecedor_situacao": fornecedor_situacao or "ATIVA",
                    "valor_documento": valor,
                    "valor_glosa": round(glosa, 2),
                    "valor_liquido": round(valor - glosa, 2),
                    "url_documento": url,
                    "descricao_original": categoria,
                    "passageiro": passageiro,
                    "trecho": trecho,
                    "localizador": localizador,
                    "voo": voo,
                    "data_voo": data_voo,
                    "detalhe_voo": detalhe_voo,
                }
            )
            self._fornecedores_meta[cnpj] = {
                "cnpj": cnpj,
                "razao_social": fornecedor,
                "nome_fantasia": fornecedor,
                "uf": uf_fornecedor,
                "municipio": fornecedor_municipio or "",
                "situacao": fornecedor_situacao or "ATIVA",
                "data_abertura": abertura,
                "cnae": fornecedor_cnae or "",
                "cnae_descricao": cnae_descricao or "",
            }
            sequencia += 1

        # Documento idêntico em dois parlamentares (severidade alta).
        for pid in ids[:2]:
            adicionar(
                pid, "Passagens Aéreas", "AGÊNCIA DE VIAGENS BR",
                "11222333000144", "900001", dt.date(ano, 3, 10), 8500.0,
                passageiro=mapa[pid]["nome"], trecho="BSB/GRU/BSB",
            )

        # Mesmo valor no mesmo dia, documentos diferentes.
        for documento in ("900002", "900003"):
            adicionar(
                ids[2], "Divulgação", "GRÁFICA NACIONAL",
                "22333444000155", documento, dt.date(ano, 4, 15), 3000.0,
            )

        # Valor exato repetido por oito meses.
        for mes in meses_disponiveis[:8]:
            adicionar(
                ids[3], "Consultoria e Assessoria", "CONSULTORIA POLÍTICA BR",
                "33444555000166", f"91{mes:04d}", dt.date(ano, mes, 5), 2500.0,
            )

        # Alto valor sem número de documento.
        adicionar(
            ids[4], "Hospedagem", "REDE HOTÉIS BRASIL", "66777888000199", "",
            dt.date(ano, 6, 20), 6000.0, url="https://exemplo.invalid/nota",
        )

        # Alto valor sem CNPJ do fornecedor.
        adicionar(
            ids[5], "Locação de Veículos e Aeronaves", "FRETAMENTO AÉREO BR", "",
            "900010", dt.date(ano, 7, 8), 4500.0,
        )

        # Valor muito acima do padrão da categoria.
        adicionar(
            ids[0], "Passagens Aéreas", "LATAM AIRLINES", "77888999000100",
            "900011", dt.date(ano, 8, 12), 90000.0,
            passageiro=mapa[ids[0]]["nome"], trecho="BSB/MIA/BSB",
            localizador="FLYX9K", voo="8084",
            data_voo=dt.date(ano, 8, 20),
            detalhe_voo=(
                "Companhia Aérea: LATAM, Localizador: FLYX9K. Passageiros: "
                f"{mapa[ids[0]]['nome']} (Matrícula 000000, PARLAMENTAR), "
                f"Voo: 8084 - BSB/MIA - {dt.date(ano, 8, 20):%d/%m/%Y};"
            ),
        )

        # Fornecedor compartilhado por seis parlamentares.
        for pid in ids[:6]:
            for mes in meses_disponiveis[-2:]:
                adicionar(
                    pid, "Consultoria e Assessoria", "INSTITUTO PESQUISA BR",
                    "55666777000188", f"92{pid:02d}{mes:02d}",
                    dt.date(ano, mes, 9), 2500.0,
                )

        # Concentração: o parlamentar de menor gasto recebe um fornecedor
        # dominante, garantindo participação acima de 40%.
        totais: dict[int, float] = defaultdict(float)
        for despesa in self._despesas:
            if despesa["ano"] == ano:
                totais[despesa["parlamentar_id"]] += despesa["valor_liquido"]
        candidatos = [(total, pid) for pid, total in totais.items() if total > 5000]
        if candidatos:
            total, pid = min(candidatos)
            alvo = max(30000.0, total * 0.8)
            valor = round(alvo / 12, 2)
            for mes in meses_disponiveis:
                adicionar(
                    pid, "Consultoria e Assessoria", "ASSESSORIA TÉCNICA",
                    "88999000000111", f"93{mes:04d}", dt.date(ano, mes, 18), valor,
                )

        # -------------------------------------------------- cruzamentos
        # Mesmo documento com valores diferentes em dois parlamentares.
        for pid, valor_doc in ((ids[6], 4200.0), (ids[7], 4650.0)):
            adicionar(
                pid, "Divulgação", "EDITORA BRASIL LTDA",
                "10101010000101", "950001", dt.date(ano, 5, 9), valor_doc,
                fornecedor_uf="DF", fornecedor_municipio="BRASÍLIA",
            )

        # Notas quase idênticas no mesmo dia (diferença de 0,8%).
        for documento, valor_nota in (("950002", 2500.0), ("950003", 2520.0)):
            adicionar(
                ids[8], "Hospedagem", "HOTEL CENTRAL",
                "20202020000102", documento, dt.date(ano, 6, 11), valor_nota,
                fornecedor_uf="SP", fornecedor_municipio="SÃO PAULO",
            )

        # Fracionamento: quatro notas no mesmo dia para o mesmo fornecedor.
        for documento, valor_nota in (
            ("950004", 300.0),
            ("950005", 450.0),
            ("950006", 600.0),
            ("950007", 700.0),
        ):
            adicionar(
                ids[9], "Combustíveis e Lubrificantes", "POSTO CENTRAL LTDA",
                "30303030000103", documento, dt.date(ano, 6, 22), valor_nota,
                fornecedor_uf="GO", fornecedor_municipio="GOIÂNIA",
            )

        # Mesmo dia, fornecedores com sedes em UFs diferentes.
        for cnpj, nome, uf_fornecedor, municipio, documento, valor_nota in (
            ("40404040000104", "AGÊNCIA SUL EVENTOS", "RS", "PORTO ALEGRE", "950008", 3000.0),
            ("50505050000105", "PRODUÇÕES NORTE", "AM", "MANAUS", "950009", 2500.0),
            ("70707070000107", "SERVIÇOS CENTRO-OESTE", "MT", "CUIABÁ", "950010", 2100.0),
        ):
            adicionar(
                ids[10], "Cursos e Eventos", nome, cnpj, documento,
                dt.date(ano, 7, 14), valor_nota,
                fornecedor_uf=uf_fornecedor, fornecedor_municipio=municipio,
            )

        # Fornecedor aberto 45 dias antes da nota, com valor relevante.
        data_nota = dt.date(ano, 8, 20)
        adicionar(
            ids[11], "Segurança", "VIGILÂNCIA NOVA LTDA",
            "60606060000106", "950011", data_nota, 6000.0,
            fornecedor_uf="DF", fornecedor_municipio="BRASÍLIA",
            data_abertura=data_nota - dt.timedelta(days=45),
        )

        # ------------------------------------- concentração em grupo econômico
        # Dois CNPJs da mesma raiz (matriz e filial) dominam um parlamentar.
        ordenados = sorted(candidatos)
        if len(ordenados) >= 2:
            _, pid_grupo = ordenados[1]
            alvo = max(40_000.0, ordenados[1][0] * 0.9)
            valor_grupo = round(alvo / 8, 2)
            for indice, cnpj_grupo in enumerate(
                ("77887766000101", "77887766000292")
            ):
                for mes in meses_disponiveis[:4]:
                    adicionar(
                        pid_grupo, "Consultoria e Assessoria",
                        "GRUPO ECONÔMICO DEMO", cnpj_grupo,
                        f"97{indice}{mes:04d}", dt.date(ano, mes, 21),
                        valor_grupo,
                    )

        # Documento reapresentado em outra data.
        for mes in (2, 9):
            adicionar(
                ids[13], "Divulgação", "GRÁFICA REAPRESENTADA",
                "12121212000121", "970001", dt.date(ano, mes, 10), 1500.0,
            )

        # CNAE principal incompatível com a categoria.
        adicionar(
            ids[14], "Passagens Aéreas", "RESTAURANTE FORA DO RAMO",
            "13131313000131", "970002", dt.date(ano, 6, 3), 2500.0,
            fornecedor_cnae="5611201",
            cnae_descricao="Restaurantes e similares",
        )

        # Nota em UF fora do trecho do voo no mesmo dia.
        data_voo = dt.date(ano, 10, 3)
        adicionar(
            ids[15], "Passagens Aéreas", "AZUL LINHAS AÉREAS",
            "15151515000151", "970003", dt.date(ano, 9, 20), 1200.0,
            passageiro=mapa[ids[15]]["nome"], trecho="BSB/GRU/BSB",
            data_voo=data_voo,
        )
        adicionar(
            ids[15], "Hospedagem", "HOTEL FORA DO TRECHO",
            "16161616000161", "970004", data_voo, 900.0,
            fornecedor_uf="RJ", fornecedor_municipio="RIO DE JANEIRO",
        )

        # Glosa só existe para a Câmara; sem deputados no demo, não injeta.
        if camara_ids:
            # Glosa parcial relevante (30% de R$ 6 mil => R$ 1,8 mil).
            adicionar(
                camara_ids[0], "Hospedagem", "HOTEL GLOSA LTDA", "90909090000109",
                "960001", dt.date(ano, meses_disponiveis[-1], 12), 6000.0,
                glosa=1800.0,
            )

            # Glosa integral: a nota existe, mas nada foi restituído.
            adicionar(
                camara_ids[-1], "Cursos e Eventos", "EVENTOS GLOSA LTDA",
                "91919191000110", "960002",
                dt.date(ano, meses_disponiveis[-1], 19), 7200.0,
                glosa=7200.0,
            )

            # Glosa recorrente: 3 de 4 notas com 40% de glosa. O valor por
            # nota fica abaixo do limiar de glosa elevada (R$ 500).
            for indice, mes in enumerate(meses_disponiveis[:4]):
                adicionar(
                    camara_ids[-1], "Hospedagem", "HOTEL GLOSA RECORRENTE",
                    "14141414000141", f"96{indice}{mes:04d}",
                    dt.date(ano, mes, 25), 1200.0,
                    glosa=480.0 if indice < 3 else 0.0,
                )

        # Passagem do Senado com o detalhamento que a CEAPS publica.
        senado_ids = [p["id"] for p in self._parlamentares if p["fonte"] == "senado"]
        if senado_ids:
            data_voo = dt.date(ano, meses_disponiveis[-1], 15)
            adicionar(
                senado_ids[0], "Locomoção, Hospedagem e Alimentação",
                "AEROTUR SERVIÇOS", "05120923000109", "HDVINK",
                dt.date(ano, meses_disponiveis[-1], 6), 1641.54,
                passageiro=mapa[senado_ids[0]]["nome"],
                trecho="CGH/BSB", localizador="COKLPL", voo="3000",
                data_voo=data_voo,
                detalhe_voo=(
                    "Companhia Aérea: Aerotur Serviços, Localizador: COKLPL. "
                    f"Passageiros: {mapa[senado_ids[0]]['nome']} "
                    "(Matrícula 341487, PARLAMENTAR), "
                    f"Voo: 3000 - CGH/BSB - {data_voo:%d/%m/%Y};"
                ),
            )

        # Salto de gasto: três meses estáveis e um mês com valor muito acima.
        for mes in meses_disponiveis[:3]:
            adicionar(
                camara_ids[-1], "Hospedagem", "HOTEL SALTO DEMO",
                "99999999000199", f"98{mes:04d}",
                dt.date(ano, mes, 15), 1000.0,
            )
        adicionar(
            camara_ids[-1], "Hospedagem", "HOTEL SALTO DEMO",
            "99999999000199", "980004",
            dt.date(ano, meses_disponiveis[3], 15), 8000.0,
        )

        # Vínculo sócio-parlamentar: fornecedor cujo sócio tem nome de parlamentar.
        if len(camara_ids) >= 2:
            adicionar(
                camara_ids[1], "Consultoria e Assessoria",
                "FORNECEDOR COM SÓCIO PARLAMENTAR", "77777777000177", "990001",
                dt.date(ano, 5, 10), 6000.0,
                fornecedor_socios=[
                    {"nome": mapa[camara_ids[0]]["nome"], "qualificacao": "sócio-administrador"}
                ],
            )

        # Sócio com nome em cadastro público de sanções (CEIS/CNEP).
        if len(camara_ids) >= 2:
            adicionar(
                camara_ids[1], "Consultoria e Assessoria",
                "FORNECEDOR COM SÓCIO SANCIONADO DEMO", "66666666000166", "990003",
                dt.date(ano, 7, 10), 4500.0,
                fornecedor_socios=[
                    {"nome": "MARIA SANCIONADA DA SILVA", "qualificacao": "sócia"}
                ],
            )
            self._sancoes_pessoas.append(
                {
                    "fonte": "CEIS",
                    "tipo_pessoa": "F",
                    "documento": None,
                    "nome": "MARIA SANCIONADA DA SILVA",
                    "nome_chave": "MARIA SANCIONADA DA SILVA",
                    "categoria": "Impedimento/proibição de contratar",
                    "orgao": "CGU",
                    "inicio": dt.date(ano, 1, 1),
                    "fim": None,
                    "processo": "00000.000000/2024-00",
                    "fundamentacao": "Lei 8.429/92, art. 12",
                }
            )

        # Fornecedor com sanção pública ativa no período.
        if len(camara_ids) >= 1:
            adicionar(
                camara_ids[0], "Consultoria e Assessoria",
                "FORNECEDOR SANCIONADO DEMO", "88888888000188", "990002",
                dt.date(ano, 6, 10), 5000.0,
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

        # Rede de vínculos: dois CNPJs no mesmo endereço/telefone/e-mail/sócio.
        if len(camara_ids) >= 1:
            pid_vinculo = camara_ids[0]
            for cnpj, doc in (("11111111000111", "991001"), ("22222222000122", "991002")):
                adicionar(
                    pid_vinculo, "Consultoria e Assessoria",
                    "FORNECEDOR VÍNCULO", cnpj, doc,
                    dt.date(ano, 7, 10), 5000.0,
                    fornecedor_endereco="RUA X, 100",
                    fornecedor_telefone="6133334444",
                    fornecedor_email="contato@vinculo.test",
                    fornecedor_capital_social=5000.0,
                    fornecedor_socios=[{"nome": "Sócio Compartilhado", "qualificacao": "sócio"}],
                )
            # Capital social baixo frente ao volume recebido.
            adicionar(
                pid_vinculo, "Consultoria e Assessoria",
                "FORNECEDOR CAPITAL BAIXO", "33333333000133", "991003",
                dt.date(ano, 8, 10), 120000.0,
                fornecedor_capital_social=5000.0,
            )

        # Sobrepreço: doze notas estáveis e uma muito acima da mediana.
        if len(camara_ids) >= 1:
            pid_sp = camara_ids[0]
            for i in range(12):
                adicionar(
                    pid_sp, "Hospedagem", "HOTEL PRECO NORMAL",
                    "55555555000155", f"97{i:04d}",
                    dt.date(ano, (i % 12) + 1, 10), 1000.0,
                )
            adicionar(
                pid_sp, "Hospedagem", "HOTEL PRECO ALTO",
                "55555555000155", "979999",
                dt.date(ano, 7, 10), 8000.0,
            )

        # Passageiro recorrente fora do nome do parlamentar.
        for mes in range(1, 7):
            adicionar(
                ids[7], "Passagens Aéreas", "AGÊNCIA DE VIAGENS BR",
                "17171717000171", f"95{mes:04d}",
                dt.date(ano, mes, 12), 1200.0,
                passageiro="ASSESSOR RECORRENTE TESTE",
                trecho="BSB/GRU/BSB",
            )

        # Fornecedor com situação cadastral irregular.
        adicionar(
            ids[8], "Consultoria e Assessoria",
            "FORNECEDOR SITUAÇÃO IRREGULAR", "18181818000181", "951001",
            dt.date(ano, 5, 20), 4000.0,
            fornecedor_situacao="BAIXADA",
        )

        return sequencia

    # ------------------------------------------------------ auditoria
    def _semear_precos(self) -> None:
        """Referências fictícias, com ordens de grandeza reais de 2025/2026."""
        hoje = dt.date.today()
        inicio = hoje - dt.timedelta(days=730)
        dados = [
            ("Passagens Aéreas", "25828", "Contratação de passagem aérea junto a companhia credenciada", 1680.09, 805),
            ("Passagens Terrestres, Marítimas e Fluviais", "25763", "Fornecimento de passagem rodoviária", 251.00, 772),
            ("Locação de Veículos e Aeronaves", "4014", "Locação de veículos leves/pesados sem motorista", 4680.00, 4361),
            ("Táxi, Pedágio e Estacionamento", "14630", "Estacionamento de veículos automotores", 200.00, 140),
            ("Alimentação", "3697", "Fornecimento de refeições, lanches, salgados e doces", 18.90, 11160),
            ("Hospedagem", "9946", "Reserva em hotéis nacionais e internacionais", 320.00, 1460),
            ("Aluguel de Escritório", "4316", "Locação de imóvel", 8906.80, 3434),
            ("Divulgação", "892", "Propaganda e publicidade", 5000.00, 571),
            ("Consultoria e Assessoria", "15881", "Consultoria e assessoria — setor público/privado", 36680.00, 580),
            ("Segurança", "30136", "Prestação de serviço de vigilância patrimonial", 14106.40, 722),
            ("Cursos e Eventos", "17663", "Curso de aperfeiçoamento/especialização profissional", 3000.00, 7287),
        ]
        for categoria, codigo, nome, mediana, amostra in dados:
            self._precos_referencia[categoria] = {
                "categoria": categoria,
                "tipo": "servico",
                "codigo": codigo,
                "nome": nome,
                "unidade": "UN",
                "mediana": mediana,
                "p25": round(mediana * 0.6, 2),
                "p75": round(mediana * 1.8, 2),
                "minimo": round(mediana * 0.2, 2),
                "maximo": round(mediana * 8.0, 2),
                "amostra": amostra,
                "periodo_inicio": inicio,
                "periodo_fim": hoje,
                "fonte": "Compras.gov.br — Dados Abertos (demonstração)",
                "url": f"https://dadosabertos.compras.gov.br/modulo-pesquisa-preco/3_consultarServico?codigoItemCatalogo={codigo}",
                "erro": None,
                "consultado_em": dt.datetime.now(),
            }

    def upsert_precos_referencia(self, registros) -> int:
        total = 0
        for registro in registros or []:
            categoria = str(registro.get("categoria") or "").strip()
            if not categoria:
                continue
            item = dict(registro)
            item["consultado_em"] = dt.datetime.now()
            self._precos_referencia[categoria] = item
            total += 1
        return total

    def precos_referencia(self, categoria=None, *, categorias=None) -> list[dict]:
        itens = [dict(v) for v in self._precos_referencia.values()]
        if categoria:
            itens = [i for i in itens if i.get("categoria") == categoria]
        alvo = {str(c) for c in categorias or [] if str(c or "").strip()}
        if alvo:
            itens = [i for i in itens if i.get("categoria") in alvo]
        itens.sort(key=lambda i: str(i.get("categoria") or ""))
        return itens

    def preco_referencia(self, categoria: str) -> dict | None:
        item = self._precos_referencia.get(str(categoria or "").strip())
        return dict(item) if item else None

    def auditar(self, **filtros) -> dict:
        """Espelha ``Repository.auditar`` usando detecção em memória."""
        from src.audit.local import analisar_linhas

        mapa = {p["id"]: p for p in self._parlamentares}
        linhas = []
        for despesa in self._despesas:
            parlamentar = mapa.get(despesa["parlamentar_id"], {})
            linhas.append(
                {
                    "despesa_id": despesa["id"],
                    "parlamentar_id": despesa["parlamentar_id"],
                    "parlamentar": parlamentar.get("nome"),
                    "nome_civil": parlamentar.get("nome_civil"),
                    "partido": parlamentar.get("partido"),
                    "uf": parlamentar.get("uf"),
                    "cargo": parlamentar.get("cargo"),
                    "categoria": despesa["categoria"],
                    "fonte": despesa.get("fonte"),
                    "ano": despesa["ano"],
                    "mes": despesa["mes"],
                    "data_documento": despesa["data_documento"],
                    "documento": despesa.get("documento"),
                    "fornecedor": despesa.get("fornecedor"),
                    "cnpj_cpf_fornecedor": despesa.get("cnpj_cpf_fornecedor"),
                    "fornecedor_uf": despesa.get("fornecedor_uf"),
                    "fornecedor_municipio": despesa.get("fornecedor_municipio"),
                    "fornecedor_abertura": despesa.get("fornecedor_abertura"),
                    "fornecedor_cnae": despesa.get("fornecedor_cnae"),
                    "fornecedor_cnae_descricao": despesa.get(
                        "fornecedor_cnae_descricao"
                    ),
                    "fornecedor_socios": despesa.get("fornecedor_socios"),
                    "fornecedor_sancoes": despesa.get("fornecedor_sancoes"),
                    "fornecedor_endereco": despesa.get("fornecedor_endereco"),
                    "fornecedor_telefone": despesa.get("fornecedor_telefone"),
                    "fornecedor_email": despesa.get("fornecedor_email"),
                    "fornecedor_capital_social": despesa.get("fornecedor_capital_social"),
                    "fornecedor_situacao": despesa.get("fornecedor_situacao"),
                    "valor": despesa["valor_liquido"],
                    "valor_documento": despesa.get("valor_documento"),
                    "valor_glosa": despesa.get("valor_glosa"),
                    "url_documento": despesa.get("url_documento"),
                    "passageiro": despesa.get("passageiro"),
                    "data_voo": despesa.get("data_voo"),
                    "trecho": despesa.get("trecho"),
                }
            )
        return analisar_linhas(
            linhas,
            **filtros,
            precos={
                item.get("categoria"): item
                for item in self.precos_referencia()
                if item.get("categoria")
            },
            sancoes=self._sancoes_pessoas,
        )

    # ------------------------------------------------------ consultas
    def anos_disponiveis(self) -> list[int]:
        return sorted({d["ano"] for d in self._despesas}, reverse=True)

    def contar_despesas(self) -> int:
        return len(self._despesas)

    def contar_parlamentares(self) -> int:
        return len(self._parlamentares)

    def opcoes_filtros(self) -> dict:
        return {
            "partidos": sorted({p["partido"] for p in self._parlamentares}),
            "ufs": sorted({p["uf"] for p in self._parlamentares}),
            "categorias": sorted({c.nome for c in CATEGORIAS}),
            "ano_min": min(self.anos_disponiveis()),
            "ano_max": max(self.anos_disponiveis()),
        }

    @staticmethod
    def _filtrar(despesas, ano, mes, categoria_nome=None):
        return [
            d for d in despesas
            if (not ano or d["ano"] == ano)
            and (not mes or d["mes"] == mes)
            and (not categoria_nome or d["categoria"] == categoria_nome)
        ]

    def resumo(self, ano=None, mes=None) -> dict:
        filtradas = self._filtrar(self._despesas, ano, mes)
        total = sum(d["valor_liquido"] for d in filtradas)
        por_parlamentar = defaultdict(float)
        for d in filtradas:
            por_parlamentar[d["parlamentar_id"]] += d["valor_liquido"]
        maior_id = max(por_parlamentar, key=por_parlamentar.get) if por_parlamentar else None
        maior = None
        if maior_id:
            p = self.parlamentar(maior_id)
            maior = {**p, "total": por_parlamentar[maior_id]}
        n = len(por_parlamentar)
        return {
            "total": total,
            "notas": len(filtradas),
            "parlamentares": n,
            "media_por_parlamentar": total / n if n else 0.0,
            "maior": maior,
        }

    def _ranking(self, ano=None, mes=None, limite=10, categoria_nome=None) -> list[dict]:
        filtradas = self._filtrar(self._despesas, ano, mes, categoria_nome)
        agregado = defaultdict(lambda: [0.0, 0])
        for d in filtradas:
            agregado[d["parlamentar_id"]][0] += d["valor_liquido"]
            agregado[d["parlamentar_id"]][1] += 1
        linhas = []
        for pid, (total, notas) in agregado.items():
            p = self.parlamentar(pid)
            linhas.append({**p, "total": total, "notas": notas})
        linhas.sort(key=lambda r: r["total"], reverse=True)
        return linhas[:limite]

    def ranking(self, ano=None, mes=None, *, limite=10, categoria_nome=None, cargo=None) -> list[dict]:
        linhas = self._ranking(ano, mes, 10000, categoria_nome)
        if cargo:
            linhas = [l for l in linhas if l["cargo"] == cargo]
        return linhas[:limite]

    def distribuicao_categorias(self, ano=None, mes=None) -> list[dict]:
        filtradas = self._filtrar(self._despesas, ano, mes)
        agregado = defaultdict(lambda: [0.0, 0])
        for d in filtradas:
            agregado[d["categoria"]][0] += d["valor_liquido"]
            agregado[d["categoria"]][1] += 1
        linhas = [
            {"categoria": cat, "total": vals[0], "notas": vals[1]}
            for cat, vals in agregado.items()
        ]
        linhas.sort(key=lambda r: r["total"], reverse=True)
        return linhas

    def explorar(
        self, *, nome=None, cargo=None, partido=None, uf=None, ano=None, mes=None,
        categoria_nome=None, ordenacao="total_desc", limite=None, offset=0,
    ) -> list[dict]:
        selecionados = []
        chave_nome = normalize_key(nome) if nome else ""
        for p in self._parlamentares:
            if cargo and p["cargo"] != cargo:
                continue
            if partido and p["partido"] != partido:
                continue
            if uf and p["uf"] != uf.upper():
                continue
            if chave_nome and chave_nome not in normalize_key(p["nome"]):
                continue
            selecionados.append(p)

        filtradas = self._filtrar(self._despesas, ano, mes, categoria_nome)
        agregado = defaultdict(lambda: [0.0, 0])
        ultima = {}
        for d in filtradas:
            agregado[d["parlamentar_id"]][0] += d["valor_liquido"]
            agregado[d["parlamentar_id"]][1] += 1
            data = d["data_documento"]
            if d["parlamentar_id"] not in ultima or data > ultima[d["parlamentar_id"]]:
                ultima[d["parlamentar_id"]] = data

        linhas = []
        for p in selecionados:
            total, notas = agregado.get(p["id"], [0.0, 0])
            linhas.append({**p, "total": total, "notas": notas, "ultima_despesa": ultima.get(p["id"])})

        if ordenacao == "total_asc":
            linhas.sort(key=lambda r: (r["total"], r["nome"]))
        elif ordenacao == "nome_asc":
            linhas.sort(key=lambda r: r["nome"])
        elif ordenacao == "nome_desc":
            linhas.sort(key=lambda r: r["nome"], reverse=True)
        elif ordenacao == "notas_desc":
            linhas.sort(key=lambda r: (r["notas"], r["total"]), reverse=True)
        else:
            linhas.sort(key=lambda r: (r["total"], r["nome"]), reverse=True)
        inicio = max(0, int(offset or 0))
        if limite:
            return linhas[inicio:inicio + int(limite)]
        return linhas[inicio:]

    def parlamentar(self, parlamentar_id: int) -> dict | None:
        for p in self._parlamentares:
            if p["id"] == int(parlamentar_id):
                return dict(p)
        return None

    def resumo_parlamentar(self, parlamentar_id: int, ano=None, mes=None) -> dict:
        despesas = self._filtrar(self._por_parlamentar.get(int(parlamentar_id), []), ano, mes)
        total = sum(d["valor_liquido"] for d in despesas)
        glosado = sum(float(d.get("valor_glosa") or 0) for d in despesas)
        face = sum(
            float(d.get("valor_documento") or d["valor_liquido"] + float(d.get("valor_glosa") or 0))
            for d in despesas
        )
        informadas = sum(1 for d in despesas if d.get("valor_glosa") is not None)
        datas = [d["data_documento"] for d in despesas if d["data_documento"]]
        agregado = defaultdict(float)
        for d in despesas:
            agregado[d["categoria"]] += d["valor_liquido"]
        categorias = [
            {"categoria": cat, "total": valor}
            for cat, valor in sorted(agregado.items(), key=lambda kv: kv[1], reverse=True)
        ]
        return {
            "total": total,
            "valor_documento": face,
            "glosado": glosado,
            "notas_com_glosa": sum(
                1 for d in despesas if float(d.get("valor_glosa") or 0) > 0
            ),
            "notas_glosa_informada": informadas,
            "notas": len(despesas),
            "primeira": min(datas) if datas else None,
            "ultima": max(datas) if datas else None,
            "categorias": categorias,
        }

    def upsert_conferencia(self, *, parlamentar_id=None, regra="", despesas_ids=None, status="em_analise", justificativa=None, responsavel=None) -> int:
        ids = (despesas_ids or "").strip() or None
        for c in self._conferencias:
            if c["parlamentar_id"] == parlamentar_id and c["regra"] == regra and (c["despesas_ids"] or None) == ids:
                c["status"] = status
                c["justificativa"] = justificativa
                c["responsavel"] = responsavel
                return c["id"]
        novo = {
            "id": len(self._conferencias) + 1,
            "parlamentar_id": parlamentar_id,
            "regra": regra,
            "despesas_ids": ids,
            "status": status,
            "justificativa": justificativa,
            "responsavel": responsavel,
            "criado_em": dt.datetime.now(),
            "atualizado_em": dt.datetime.now(),
        }
        self._conferencias.append(novo)
        return novo["id"]

    def conferencias_por_despesa(self, despesa_id: int) -> list[dict]:
        saida = []
        for c in self._conferencias:
            ids = [x for x in str(c.get("despesas_ids") or "").split(",") if x]
            if ids and str(despesa_id) not in ids:
                continue
            saida.append(dict(c))
        return saida

    def listar_conferencias(self, *, status=None, limite=500) -> list[dict]:
        items = [dict(c) for c in self._conferencias]
        if status:
            items = [c for c in items if c["status"] == status]
        items.sort(key=lambda c: c["atualizado_em"], reverse=True)
        return items[:limite]

    def criar_alerta(self, *, tipo, titulo, descricao=None, chave=None, parlamentar_id=None, fornecedor=None, cnpj=None, despesa_id=None, regra=None) -> int:
        if chave and any(a.get("chave") == chave for a in self._alertas):
            return 0
        novo = {
            "id": len(self._alertas) + 1,
            "tipo": tipo,
            "chave": chave,
            "titulo": titulo,
            "descricao": descricao,
            "parlamentar_id": parlamentar_id,
            "fornecedor": fornecedor,
            "cnpj": cnpj,
            "despesa_id": despesa_id,
            "regra": regra,
            "lido": 0,
            "criado_em": dt.datetime.now(),
        }
        self._alertas.append(novo)
        return novo["id"]

    def listar_alertas(self, *, apenas_nao_lidos=False, limite=200) -> list[dict]:
        items = [dict(a) for a in self._alertas]
        if apenas_nao_lidos:
            items = [a for a in items if not a.get("lido")]
        items.sort(key=lambda a: a["criado_em"], reverse=True)
        return items[:limite]

    def contar_alertas_nao_lidos(self) -> int:
        return sum(1 for a in self._alertas if not a.get("lido"))

    def marcar_alerta_lido(self, alerta_id, lido=True) -> None:
        for a in self._alertas:
            if a["id"] == alerta_id:
                a["lido"] = 1 if lido else 0

    def marcar_todos_alertas_lidos(self) -> None:
        for a in self._alertas:
            a["lido"] = 1

    def fornecedor_resumo(self, cnpj: str) -> dict:
        digits = "".join(ch for ch in str(cnpj or "") if ch.isdigit())
        if len(digits) != 14:
            return {}
        despesas = [d for d in self._despesas if d.get("cnpj_cpf_fornecedor") == digits]
        if not despesas:
            return {"cnpj": digits, "notas": 0, "total": 0.0, "parlamentares": 0, "categorias": []}
        agregado = defaultdict(float)
        parlamentares = set()
        for d in despesas:
            agregado[d["categoria"]] += float(d.get("valor_liquido") or 0)
            parlamentares.add(d["parlamentar_id"])
        datas = [d["data_documento"] for d in despesas if d.get("data_documento")]
        categorias = [
            {"categoria": cat, "notas": sum(1 for d in despesas if d["categoria"] == cat), "total": valor}
            for cat, valor in sorted(agregado.items(), key=lambda kv: kv[1], reverse=True)[:5]
        ]
        return {
            "cnpj": digits,
            "notas": len(despesas),
            "total": sum(float(d.get("valor_liquido") or 0) for d in despesas),
            "parlamentares": len(parlamentares),
            "primeira": min(datas) if datas else None,
            "ultima": max(datas) if datas else None,
            "categorias": categorias,
        }

    def despesas_parlamentar(self, parlamentar_id: int, ano=None, mes=None, categoria_nome=None, *, limite=20000, offset=0) -> list[dict]:
        despesas = self._filtrar(self._por_parlamentar.get(int(parlamentar_id), []), ano, mes, categoria_nome)
        despesas = sorted(
            despesas,
            key=lambda d: (d["data_documento"] or dt.date.min, d["valor_liquido"]),
            reverse=True,
        )
        inicio = max(0, int(offset or 0))
        resultado = []
        for despesa in despesas[inicio:inicio + int(limite)]:
            linha = dict(despesa)
            meta = self._fornecedores_meta.get(str(linha.get("cnpj_cpf_fornecedor") or ""))
            if meta:
                linha.setdefault("fornecedor_situacao", meta.get("situacao"))
                linha.setdefault("fornecedor_abertura", meta.get("data_abertura"))
                linha.setdefault("fornecedor_capital_social", meta.get("capital_social"))
                linha.setdefault("fornecedor_cnae", meta.get("cnae"))
                linha.setdefault("fornecedor_cnae_descricao", meta.get("cnae_descricao"))
            resultado.append(linha)
        return resultado

    def contar_despesas_parlamentar(self, parlamentar_id: int, ano=None, mes=None, categoria_nome=None) -> int:
        return len(self._filtrar(self._por_parlamentar.get(int(parlamentar_id), []), ano, mes, categoria_nome))

    def resumo_categoria(self, categoria_nome: str, ano=None, mes=None) -> dict:
        filtradas = self._filtrar(self._despesas, ano, mes, categoria_nome)
        return {
            "total": sum(d["valor_liquido"] for d in filtradas),
            "notas": len(filtradas),
            "parlamentares": len({d["parlamentar_id"] for d in filtradas}),
            "fornecedores": len({d["cnpj_cpf_fornecedor"] for d in filtradas}),
        }

    def ranking_por_categoria(self, categoria_nome: str, ano=None, mes=None, *, limite=15) -> list[dict]:
        return self.ranking(ano, mes, limite=limite, categoria_nome=categoria_nome)

    def fornecedores_por_categoria(self, categoria_nome: str, ano=None, mes=None, *, limite=15) -> list[dict]:
        filtradas = self._filtrar(self._despesas, ano, mes, categoria_nome)
        agregado = defaultdict(lambda: {"total": 0.0, "notas": 0, "parlamentares": set(), "cnpj": ""})
        for d in filtradas:
            item = agregado[d["fornecedor"]]
            item["total"] += d["valor_liquido"]
            item["notas"] += 1
            item["parlamentares"].add(d["parlamentar_id"])
            item["cnpj"] = d["cnpj_cpf_fornecedor"]
        linhas = [
            {
                "fornecedor": nome,
                "cnpj_cpf_fornecedor": dados["cnpj"],
                "total": dados["total"],
                "notas": dados["notas"],
                "parlamentares": len(dados["parlamentares"]),
            }
            for nome, dados in agregado.items()
        ]
        linhas.sort(key=lambda r: r["total"], reverse=True)
        return linhas[:limite]

    def despesas_por_ids(self, ids, *, limite: int = 500) -> list[dict]:
        alvo = set()
        for bruto in ids:
            try:
                alvo.add(int(bruto))
            except (TypeError, ValueError):
                continue
        saida = [dict(d) for d in self._despesas if d["id"] in alvo]
        saida.sort(
            key=lambda d: (d.get("data_documento") or dt.date.min, d.get("valor_liquido") or 0),
            reverse=True,
        )
        return saida[:limite]

    # --------------------------------------------------------- fornecedores
    def fornecedores_unicos(self, ano=None, mes=None, *, valor_min=None, limite=None) -> list[dict]:
        filtradas = self._filtrar(self._despesas, ano, mes)
        agregado = defaultdict(lambda: {"notas": 0, "parlamentares": set(), "total": 0.0, "nome": ""})
        for despesa in filtradas:
            cnpj = despesa.get("cnpj_cpf_fornecedor")
            if not cnpj:
                continue
            item = agregado[cnpj]
            item["notas"] += 1
            item["parlamentares"].add(despesa["parlamentar_id"])
            item["total"] += despesa["valor_liquido"]
            item["nome"] = item["nome"] or despesa.get("fornecedor") or ""
        linhas = [
            {
                "cnpj": cnpj,
                "fornecedor": dados["nome"],
                "notas": dados["notas"],
                "parlamentares": len(dados["parlamentares"]),
                "total": dados["total"],
            }
            for cnpj, dados in agregado.items()
        ]
        linhas.sort(key=lambda r: r["total"], reverse=True)
        if valor_min is not None:
            linhas = [r for r in linhas if r["total"] >= float(valor_min)]
        return linhas[:limite] if limite else linhas

    def fornecedores_para_enriquecer(self, *args, **kwargs) -> list[dict]:
        return []

    def upsert_fornecedores(self, registros) -> int:
        for registro in registros:
            cnpj = str(registro.get("cnpj") or "")
            if cnpj:
                self._fornecedores_meta[cnpj] = dict(registro)
        return len(registros)

    def cobertura_fornecedores(self, ano=None, mes=None) -> dict:
        filtradas = self._filtrar(self._despesas, ano, mes)
        cnpjs = {d.get("cnpj_cpf_fornecedor") for d in filtradas if d.get("cnpj_cpf_fornecedor")}
        com_uf = {
            d.get("cnpj_cpf_fornecedor")
            for d in filtradas
            if d.get("cnpj_cpf_fornecedor") and d.get("fornecedor_uf")
        }
        com_abertura = {
            d.get("cnpj_cpf_fornecedor")
            for d in filtradas
            if d.get("cnpj_cpf_fornecedor") and d.get("fornecedor_abertura")
        }
        return {
            "total": len(cnpjs),
            "conhecidos": len(com_uf | com_abertura),
            "com_uf": len(com_uf),
            "com_abertura": len(com_abertura),
            "com_erro": 0,
        }

    def cobertura_sancoes(self) -> dict:
        cnpjs = {
            d.get("cnpj_cpf_fornecedor")
            for d in self._despesas
            if d.get("fornecedor_sancoes") and d.get("cnpj_cpf_fornecedor")
        }
        return {
            "total": len(self._sancoes_pessoas),
            "pessoas_fisicas": sum(
                1
                for item in self._sancoes_pessoas
                if str(item.get("tipo_pessoa") or "F").upper() == "F"
            ),
            "pessoas_juridicas": sum(
                1
                for item in self._sancoes_pessoas
                if str(item.get("tipo_pessoa") or "").upper() == "J"
            ),
            "fornecedores_marcados": len(cnpjs),
            "fontes": {"CEIS": len(self._sancoes_pessoas)}
            if self._sancoes_pessoas
            else {},
            "ultima_importacao": dt.datetime.now()
            if self._sancoes_pessoas
            else None,
        }

    def fornecedores_mapa(self, cnpjs) -> dict:
        return {
            str(c): self._fornecedores_meta[str(c)]
            for c in cnpjs
            if str(c) in self._fornecedores_meta
        }

    def categoria_por_nome(self, nome: str) -> int | None:
        for idx, info in enumerate(CATEGORIAS, start=1):
            if info.nome == nome:
                return idx
        return None

    def ultima_sincronizacao(self) -> dict | None:
        return {
            "fonte": "ambos",
            "ano": None,
            "iniciado_em": dt.datetime.now() - dt.timedelta(hours=3),
            "finalizado_em": dt.datetime.now() - dt.timedelta(hours=2, minutes=54),
            "status": "concluido",
            "registros": len(self._despesas),
            "mensagem": "Dados fictícios de demonstração",
        }

    def estatisticas_periodo(self, ano=None, mes=None) -> dict:
        return {
            "despesas": len(self._filtrar(self._despesas, ano, mes)),
            "gerado_em": dt.datetime.now(),
        }

    def finalizar_sincronizacao(self, *args, **kwargs) -> None:
        return None

    def iniciar_sincronizacao(self, *args, **kwargs) -> int:
        return 0
