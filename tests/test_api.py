"""Testes da API HTTP (servidor real em porta livre, repositorio falso)."""
from __future__ import annotations

import json
import threading
from datetime import date, datetime
from decimal import Decimal
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from src.api.server import _jsonify, criar_servidor, limpar_cache_auditorias


class RepoFalso:
    def __init__(self) -> None:
        self.chamadas: list[tuple[str, dict]] = []
        self.parlamentares = [
            {
                "id": i,
                "nome": f"Parlamentar {i}",
                "cargo": "Deputado Federal",
                "partido": "ABC",
                "uf": "SP",
                "total": Decimal("1000.50") + i,
                "notas": i,
                "ultima_despesa": date(2025, 1, i),
            }
            for i in range(1, 6)
        ]

    # ---------------------------------------------------------------- leitura
    def resumo(self, ano=None, mes=None):
        self.chamadas.append(("resumo", {"ano": ano, "mes": mes}))
        return {
            "total": Decimal("250000.75"),
            "notas": 120,
            "parlamentares": 12,
            "media_por_parlamentar": 20833.39,
            "maior": {"nome": "Parlamentar 1", "total": 90000},
        }

    def resumo_parlamentar(self, parlamentar_id, ano=None, mes=None):
        self.chamadas.append(
            ("resumo_parlamentar", {"parlamentar_id": parlamentar_id, "ano": ano, "mes": mes})
        )
        return {"total": Decimal("1001.50"), "notas": 1, "glosado": 0}

    def opcoes_filtros(self):
        return {
            "partidos": ["ABC"],
            "ufs": ["SP"],
            "categorias": ["Combustíveis e Lubrificantes"],
            "ano_min": 2024,
            "ano_max": 2025,
        }

    def anos_disponiveis(self):
        return [2025, 2024]

    def contar_alertas_nao_lidos(self):
        return 4

    def explorar(self, **kwargs):
        self.chamadas.append(("explorar", kwargs))
        return list(self.parlamentares)

    def parlamentar(self, parlamentar_id):
        for p in self.parlamentares:
            if p["id"] == int(parlamentar_id):
                return dict(p)
        return None

    def contar_despesas_parlamentar(self, parlamentar_id, ano=None, mes=None, categoria_nome=None):
        self.chamadas.append(
            (
                "contar_despesas_parlamentar",
                {
                    "parlamentar_id": parlamentar_id,
                    "ano": ano,
                    "mes": mes,
                    "categoria_nome": categoria_nome,
                },
            )
        )
        return 7

    def despesas_parlamentar(
        self, parlamentar_id, ano=None, mes=None, categoria_nome=None, *, limite=20000, offset=0
    ):
        self.chamadas.append(
            ("despesas_parlamentar", {"limite": limite, "offset": offset, "ano": ano})
        )
        return [
            {
                "id": 99,
                "data_documento": date(2025, 2, 3),
                "categoria": "Combustíveis e Lubrificantes",
                "fornecedor": "Posto Teste",
                "valor_documento": Decimal("120.00"),
                "valor_glosa": None,
                "valor_liquido": Decimal("100.00"),
            }
        ]

    def auditar(self, **kwargs):
        self.chamadas.append(("auditar", kwargs))
        return {
            "resumo": {
                "total_indicios": 2,
                "despesas_analisadas": 50,
                "valor_envolvido": Decimal("900.00"),
                "cruzamentos": 1,
                "notas_glosa_informada": 3,
            },
            "indicios": [
                {
                    "regra": "sobrepreco",
                    "regra_titulo": "Sobrepreço",
                    "severidade": "alta",
                    "parlamentar": "Parlamentar 1",
                    "fornecedor": "Posto Teste",
                    "valor": Decimal("500.00"),
                    "evidencia": "Mediana interna",
                }
            ],
            "cruzamentos": [],
        }

    def fornecedores_unicos(self, ano=None, mes=None, *, valor_min=None, limite=None):
        self.chamadas.append(
            (
                "fornecedores_unicos",
                {"ano": ano, "mes": mes, "valor_min": valor_min, "limite": limite},
            )
        )
        return [
            {
                "cnpj": f"0000000000000{i}",
                "fornecedor": f"Fornecedor {i}",
                "notas": i,
                "parlamentares": 1,
                "total": 1000.0 * i,
            }
            for i in range(1, 4)
        ]

    def fornecedores_mapa(self, cnpjs):
        return {
            str(c): {
                "cnpj": str(c),
                "razao_social": "Fornecedor Teste LTDA",
                "uf": "SP",
                "municipio": "São Paulo",
                "situacao": "ATIVA",
                "data_abertura": date(2010, 5, 2),
                "cnae": "4731800",
                "cnae_descricao": "Comércio varejista de combustíveis",
                "capital_social": Decimal("50000.00"),
            }
            for c in cnpjs
            if str(c).startswith("000")
        }

    def fornecedor_resumo(self, cnpj):
        return {
            "notas": 10,
            "total": 50000.0,
            "parlamentares": 3,
            "primeira": date(2024, 1, 1),
            "ultima": date(2025, 6, 30),
        }

    def listar_alertas(self, *, apenas_nao_lidos=False, limite=200):
        self.chamadas.append(
            ("listar_alertas", {"apenas_nao_lidos": apenas_nao_lidos, "limite": limite})
        )
        return [
            {
                "id": 1,
                "tipo": "novo_indicio",
                "titulo": "Novo indício",
                "descricao": "Teste",
                "lido": 0,
                "criado_em": datetime(2025, 1, 1, 12, 0),
            }
        ]

    def listar_conferencias(self, *, status=None, limite=500):
        self.chamadas.append(("listar_conferencias", {"status": status, "limite": limite}))
        return [
            {
                "id": 1,
                "regra": "sobrepreco",
                "status": "em_analise",
                "justificativa": "Conferir nota",
                "responsavel": "Equipe",
                "criado_em": datetime(2025, 1, 1),
                "atualizado_em": datetime(2025, 1, 2),
            }
        ]

    def precos_referencia(self, categoria=None):
        self.chamadas.append(("precos_referencia", {"categoria": categoria}))
        itens = [
            {
                "categoria": "Hospedagem",
                "tipo": "servico",
                "codigo": "9946",
                "nome": "Reserva em hotéis nacionais e internacionais",
                "unidade": "UN",
                "mediana": Decimal("320.00"),
                "p25": Decimal("180.00"),
                "p75": Decimal("580.00"),
                "minimo": Decimal("55.00"),
                "maximo": Decimal("4200.00"),
                "amostra": 1460,
                "periodo_inicio": date(2024, 11, 1),
                "periodo_fim": date(2026, 11, 1),
                "fonte": "Compras.gov.br — Dados Abertos",
                "url": "https://dadosabertos.compras.gov.br",
                "erro": None,
                "consultado_em": datetime(2026, 11, 16, 10, 0),
            }
        ]
        if categoria:
            return [item for item in itens if item["categoria"] == categoria]
        return itens


@pytest.fixture()
def servidor():
    limpar_cache_auditorias()
    repo = RepoFalso()
    httpd = criar_servidor(repo, "127.0.0.1", 0, "segredo")
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        yield base, repo
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


def _url(base: str, caminho: str, chave: str | None = "segredo") -> str:
    if chave is None:
        return base + caminho
    separador = "&" if "?" in caminho else "?"
    return f"{base}{caminho}{separador}key={chave}"


def _get(base: str, caminho: str, chave: str | None = "segredo", headers=None):
    requisicao = Request(_url(base, caminho, chave), headers=headers or {})
    try:
        with urlopen(requisicao, timeout=15) as resposta:
            corpo = resposta.read()
            tipo = resposta.headers.get("Content-Type", "")
            dados = json.loads(corpo.decode("utf-8")) if "json" in tipo else corpo.decode("utf-8")
            return resposta.status, dados, dict(resposta.headers)
    except HTTPError as erro:
        corpo = erro.read()
        dados = json.loads(corpo.decode("utf-8"))
        return erro.code, dados, dict(erro.headers)


def _post(base: str):
    requisicao = Request(_url(base, "/api/auditoria"), data=b"{}", method="POST")
    try:
        with urlopen(requisicao, timeout=15) as resposta:
            return resposta.status, json.loads(resposta.read().decode("utf-8"))
    except HTTPError as erro:
        return erro.code, json.loads(erro.read().decode("utf-8"))


def test_health_e_documentacao_sao_publicos(servidor):
    base, _ = servidor
    status, dados, headers = _get(base, "/health", chave=None)
    assert status == 200
    assert dados["status"] == "ok"
    assert dados["modo_demo"] is False
    assert headers["Access-Control-Allow-Origin"] == "*"

    status, docs, _ = _get(base, "/api/docs", chave=None)
    assert status == 200
    assert docs["somente_leitura"] is True
    assert len(docs["rotas"]) == 14
    assert "nao constituem prova" in docs["aviso"].lower()


def test_index_web_e_servido(servidor):
    base, _ = servidor
    status, html, headers = _get(base, "/", chave=None)
    assert status == 200
    assert "text/html" in headers["Content-Type"]
    assert "Corrupoliticos" in html
    assert "/api/auditoria" in html


def test_chave_de_api_obrigatoria(servidor):
    base, _ = servidor
    status, dados, _ = _get(base, "/api/estatisticas", chave=None)
    assert status == 401
    assert "Chave" in dados["erro"]

    status, dados, _ = _get(base, "/api/estatisticas", chave="errada")
    assert status == 401

    status, dados, _ = _get(base, "/api/estatisticas", chave=None, headers={"X-API-Key": "segredo"})
    assert status == 200
    assert dados["alertas_nao_lidos"] == 4
    assert dados["resumo"]["notas"] == 120


def test_catalogo_de_regras(servidor):
    base, _ = servidor
    status, dados, _ = _get(base, "/api/regras")
    assert status == 200
    assert dados["total"] == 31
    assert dados["cruzamentos"] == 16
    ids = {item["id"] for item in dados["itens"]}
    assert "sobrepreco" in ids
    assert "socio_parlamentar" in ids
    assert "socio_sancionado" in ids
    assert "documento_entre_parlamentares" in ids
    assert "passageiro_recorrente" in ids
    assert "fornecedor_situacao_irregular" in ids
    sobrepreco = next(item for item in dados["itens"] if item["id"] == "sobrepreco")
    assert sobrepreco["cruzamento"] is False
    assert sobrepreco["base_legal"]


def test_parlamentares_paginacao_e_filtros(servidor):
    base, repo = servidor
    status, dados, _ = _get(
        base,
        "/api/parlamentares?limite=2&offset=1&uf=SP&cargo=Deputado%20Federal&q=Silva",
    )
    assert status == 200
    assert dados["total"] == 5
    assert dados["limite"] == 2
    assert dados["offset"] == 1
    assert [item["id"] for item in dados["itens"]] == [2, 3]
    chamada = next(kwargs for nome, kwargs in repo.chamadas if nome == "explorar")
    assert chamada["limite"] is None
    assert chamada["uf"] == "SP"
    assert chamada["cargo"] == "Deputado Federal"
    assert chamada["nome"] == "Silva"


def test_ficha_despesas_e_indicios_do_parlamentar(servidor):
    base, _ = servidor
    status, ficha, _ = _get(base, "/api/parlamentares/1")
    assert status == 200
    assert ficha["nome"] == "Parlamentar 1"
    assert ficha["total"] == 1001.5
    assert ficha["resumo"]["notas"] == 1

    status, dados, _ = _get(base, "/api/parlamentares/1/despesas?limite=10&offset=2")
    assert status == 200
    assert dados["total"] == 7
    assert dados["limite"] == 10
    assert dados["offset"] == 2
    assert dados["itens"][0]["valor_glosa"] is None
    assert dados["itens"][0]["valor_liquido"] == 100.0

    status, rel, _ = _get(base, "/api/parlamentares/1/indicios?ano=2025")
    assert status == 200
    assert rel["indicios"][0]["regra"] == "sobrepreco"

    status, _, _ = _get(base, "/api/parlamentares/999")
    assert status == 404
    status, _, _ = _get(base, "/api/parlamentares/abc")
    assert status == 400


def test_fornecedores_agregados_e_detalhe(servidor):
    base, repo = servidor
    status, dados, _ = _get(base, "/api/fornecedores?ano=2025&valor_min=1500&limite=2")
    assert status == 200
    assert dados["total"] == 3
    assert len(dados["itens"]) == 2
    chamada = next(kwargs for nome, kwargs in repo.chamadas if nome == "fornecedores_unicos")
    assert chamada["valor_min"] == 1500.0
    assert chamada["ano"] == 2025
    assert chamada["limite"] is None

    status, item, _ = _get(base, "/api/fornecedores/00000000000001")
    assert status == 200
    assert item["razao_social"] == "Fornecedor Teste LTDA"
    assert item["resumo"]["notas"] == 10

    status, item, _ = _get(base, "/api/fornecedores?cnpj=00000000000001")
    assert status == 200
    assert item["cnpj"] == "00000000000001"


def test_fornecedor_sem_cadastro_usa_resumo_das_notas(servidor):
    base, _ = servidor
    status, item, _ = _get(base, "/api/fornecedores/99999999000199")
    assert status == 200
    assert item["cadastro"] is False
    assert item["resumo"]["notas"] == 10
    assert "nao enriquecido" in item["aviso"]

    status, erro, _ = _get(base, "/api/fornecedores/123")
    assert status == 400
    assert "14 digitos" in erro["erro"]


def test_auditoria_usa_cache_por_filtros(servidor):
    base, repo = servidor
    _get(base, "/api/auditoria?ano=2025&severidade=alta")
    _get(base, "/api/auditoria?ano=2025&severidade=alta")
    chamadas = [k for n, k in repo.chamadas if n == "auditar"]
    assert len(chamadas) == 1

    _get(base, "/api/auditoria?ano=2025&severidade=baixa")
    chamadas = [k for n, k in repo.chamadas if n == "auditar"]
    assert len(chamadas) == 2


def test_auditoria_repassa_filtros(servidor):
    base, repo = servidor
    status, dados, _ = _get(
        base,
        "/api/auditoria?ano=2025&severidade=alta&regra=sobrepreco&uf=SP&limite=10",
    )
    assert status == 200
    assert dados["resumo"]["total_indicios"] == 2
    assert dados["indicios"][0]["valor"] == 500.0
    chamada = next(kwargs for nome, kwargs in repo.chamadas if nome == "auditar")
    assert chamada["ano"] == 2025
    assert chamada["severidade"] == "alta"
    assert chamada["regra"] == "sobrepreco"
    assert chamada["uf"] == "SP"
    assert chamada["limite"] == 10
    assert all(valor is not None for valor in chamada.values())


def test_alertas_e_conferencias(servidor):
    base, repo = servidor
    status, dados, _ = _get(base, "/api/alertas?nao_lidos=1&limite=5")
    assert status == 200
    assert dados["total"] == 1
    assert dados["itens"][0]["lido"] == 0
    chamada = next(kwargs for nome, kwargs in repo.chamadas if nome == "listar_alertas")
    assert chamada == {"apenas_nao_lidos": True, "limite": 5}

    status, dados, _ = _get(base, "/api/conferencias?status=em_analise")
    assert status == 200
    assert dados["itens"][0]["status"] == "em_analise"


def test_precos_de_referencia(servidor):
    base, repo = servidor
    status, dados, _ = _get(base, "/api/precos")
    assert status == 200
    assert dados["total"] == 1
    assert dados["itens"][0]["categoria"] == "Hospedagem"
    assert dados["itens"][0]["mediana"] == 320.0
    assert dados["amostra_minima"] == 8
    assert any(item["categoria"] == "Hospedagem" for item in dados["catalogo"])
    assert any(item["categoria"] == "Combustíveis e Lubrificantes" for item in dados["sem_referencia"])
    assert dados["resumo"]["confiaveis"] == 1

    status, dados, _ = _get(base, "/api/precos?categoria=Hospedagem")
    assert status == 200
    chamadas = [kwargs for nome, kwargs in repo.chamadas if nome == "precos_referencia"]
    assert chamadas[-1] == {"categoria": "Hospedagem"}


def test_rota_inexistente_e_somente_leitura(servidor):
    base, _ = servidor
    status, dados, _ = _get(base, "/api/nao-existe")
    assert status == 404

    status, dados = _post(base)
    assert status == 405
    assert "somente leitura" in dados["erro"].lower()


def test_jsonify_serializa_tipos_do_banco():
    bruto = _jsonify(
        {
            "data": date(2025, 1, 2),
            "hora": datetime(2025, 1, 2, 3, 4, 5),
            "valor": Decimal("12.34"),
            "texto": "Combustíveis",
        }
    )
    dados = json.loads(bruto.decode("utf-8"))
    assert dados["data"] == "2025-01-02"
    assert dados["hora"] == "2025-01-02T03:04:05"
    assert dados["valor"] == 12.34
    assert dados["texto"] == "Combustíveis"
