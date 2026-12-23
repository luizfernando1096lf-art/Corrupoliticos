"""Preços de referência de compras públicas (Compras.gov.br Dados Abertos).

As notas da CEAP/CEAPS não informam quantidade nem código de catálogo. Por
isso a comparação com preços públicos é feita com honestidade estatística:

1. a nota é comparada, pela regra ``sobrepreco``, com a mediana das notas da
   mesma categoria e UF;
2. quando existe uma referência pública em cache, calcula-se a **quantidade
   implícita** (valor da nota dividido pela mediana unitária) apenas para dar
   ordem de grandeza;
3. a quantidade implícita não é uma quantidade comprovada nem uma acusação:
   é quanto a nota compraria pelo preço mediano de compras públicas
   semelhantes.

As referências são coletadas sob demanda na API de Dados Abertos do
Compras.gov.br e gravadas na tabela ``precos_referencia``. A auditoria nunca
acessa a rede: ela usa somente o cache local.
"""
from __future__ import annotations

import datetime as dt
import math
import statistics
import threading
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from src.api.http import HttpClient
from src.utils.formatting import brl
from src.utils.logging_setup import get_logger

logger = get_logger("corrupoliticos.precos")

BASE_URL = "https://dadosabertos.compras.gov.br"
FONTE_NOME = "Compras.gov.br — Dados Abertos"
FONTE_URL = "https://www.gov.br/compras/pt-br/cidadao/compras-publicas-dados-abertos"

ENDPOINT_MATERIAL = "/modulo-pesquisa-preco/1_consultarMaterial"
ENDPOINT_SERVICO = "/modulo-pesquisa-preco/3_consultarServico"

TAMANHO_PAGINA = 500
MAX_PAGINAS = 20
MAX_OBSERVACOES = 5_000
PERIODO_PADRAO_MESES = 24
AMOSTRA_MINIMA = 8
UNIDADES_IGNORADAS = {"", "?", "-", "S/N", "NA", "N/A"}


@dataclass(frozen=True)
class Referencia:
    """Mapeamento entre uma categoria de gasto e um item do Compras.gov.br."""

    categoria: str
    tipo: str  # "material" | "servico"
    codigo: int
    nome: str
    unidade_esperada: str = ""
    observacao: str = ""

    @property
    def endpoint(self) -> str:
        return ENDPOINT_MATERIAL if self.tipo == "material" else ENDPOINT_SERVICO

    @property
    def rotulo_tipo(self) -> str:
        return "Material (CATMAT)" if self.tipo == "material" else "Serviço (CATSER)"

    @property
    def url_consulta(self) -> str:
        if self.tipo == "material":
            parametros = f"tipo=codigoPdm&codigo={self.codigo}"
        else:
            parametros = f"codigoItemCatalogo={self.codigo}"
        return f"{BASE_URL}{self.endpoint}?{parametros}"


# Somente referências com amostra suficiente e unidade comparável. Categorias
# agregadas ou sem item equivalente ficam de fora de propósito: comparar
# "Locomoção, Hospedagem e Alimentação" com um único item seria enganoso.
REFERENCIAS: tuple[Referencia, ...] = (
    Referencia(
        "Passagens Aéreas",
        "servico",
        25828,
        "Contratação de passagem aérea junto a companhia credenciada",
    ),
    Referencia(
        "Passagens Terrestres, Marítimas e Fluviais",
        "servico",
        25763,
        "Fornecimento de passagem rodoviária",
    ),
    Referencia(
        "Locação de Veículos e Aeronaves",
        "servico",
        4014,
        "Locação de veículos leves/pesados sem motorista",
    ),
    Referencia(
        "Táxi, Pedágio e Estacionamento",
        "servico",
        14630,
        "Estacionamento de veículos automotores — gerência/controle",
    ),
    Referencia(
        "Alimentação",
        "servico",
        3697,
        "Fornecimento de refeições, lanches, salgados e doces",
    ),
    Referencia(
        "Hospedagem",
        "servico",
        9946,
        "Reserva em hotéis nacionais e internacionais",
    ),
    Referencia(
        "Aluguel de Escritório",
        "servico",
        4316,
        "Locação de imóvel",
    ),
    Referencia(
        "Divulgação",
        "servico",
        892,
        "Propaganda e publicidade",
    ),
    Referencia(
        "Consultoria e Assessoria",
        "servico",
        15881,
        "Consultoria e assessoria — setor público/privado",
    ),
    Referencia(
        "Segurança",
        "servico",
        30136,
        "Prestação de serviço de vigilância patrimonial",
    ),
    Referencia(
        "Cursos e Eventos",
        "servico",
        17663,
        "Curso de aperfeiçoamento/especialização profissional",
    ),
)

MAPA_CATEGORIAS: dict[str, Referencia] = {ref.categoria: ref for ref in REFERENCIAS}

# Categorias sem referência externa confiável, com o motivo exibido na UI.
SEM_REFERENCIA: dict[str, str] = {
    "Combustíveis e Lubrificantes": (
        "A base de preços praticados não publica amostra comparável por PDM de "
        "combustível. Conferir a bomba/nota e a cotação do posto."
    ),
    "Locomoção, Hospedagem e Alimentação": (
        "A rubrica da CEAPS agrega naturezas diferentes (transporte, hotel e "
        "comida) em uma única nota. Comparar com um item isolado distorceria."
    ),
    "Manutenção de Escritório": (
        "A categoria mistura condomínio, energia, água e reparos, sem item "
        "único comparável na base pública."
    ),
    "Material de Escritório e Serviços Postais": (
        "A categoria mistura papel, postagem e publicações. A amostra pública "
        "de papel A4 ainda é pequena para uma mediana estável."
    ),
    "Telefonia e Internet": (
        "Planos e contratos variam por velocidade, franquia e fidelidade; a "
        "unidade publicada não é comparável à da nota."
    ),
    "Auxílio-Moradia": (
        "É um auxílio fixo, não uma compra de bem ou serviço comparável."
    ),
    "Outros": "Categoria residual, sem natureza de gasto definida.",
}


def referencia_da_categoria(categoria: str | None) -> Referencia | None:
    return MAPA_CATEGORIAS.get(str(categoria or "").strip())


def catalogo_referencias() -> list[dict[str, Any]]:
    """Metadados das referências para UI, API e documentação."""
    itens = []
    for ref in REFERENCIAS:
        itens.append(
            {
                "categoria": ref.categoria,
                "tipo": ref.tipo,
                "rotulo_tipo": ref.rotulo_tipo,
                "codigo": str(ref.codigo),
                "nome": ref.nome,
                "unidade_esperada": ref.unidade_esperada,
                "observacao": ref.observacao,
                "fonte": FONTE_NOME,
                "url": ref.url_consulta,
            }
        )
    return itens


def categorias_sem_referencia() -> list[dict[str, str]]:
    return [
        {"categoria": categoria, "motivo": motivo}
        for categoria, motivo in SEM_REFERENCIA.items()
    ]


# ------------------------------------------------------------------ utilidades
def _texto(valor: Any) -> str:
    return str(valor or "").strip()


def _numero(valor: Any) -> float:
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(numero):
        return 0.0
    return numero


def _data(valor: Any) -> dt.date | None:
    texto = _texto(valor)
    if not texto:
        return None
    try:
        return dt.date.fromisoformat(texto[:10])
    except ValueError:
        return None


def _unidade(row: dict[str, Any]) -> str:
    for chave in (
        "siglaUnidadeMedida",
        "siglaUnidadeFornecimento",
        "nomeUnidadeMedida",
        "nomeUnidadeFornecimento",
    ):
        valor = _texto(row.get(chave)).upper()
        if valor not in UNIDADES_IGNORADAS:
            return valor[:40]
    return "UN"


def parse_observacoes(resultado: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normaliza as linhas devolvidas pela API de preços praticados."""
    observacoes: list[dict[str, Any]] = []
    for row in resultado or []:
        if not isinstance(row, dict):
            continue
        preco = _numero(row.get("precoUnitario"))
        if preco <= 0:
            continue
        observacoes.append(
            {
                "preco": preco,
                "quantidade": _numero(row.get("quantidade")),
                "unidade": _unidade(row),
                "data": _data(row.get("dataCompra")),
                "estado": _texto(row.get("estado")).upper()[:2] or None,
                "orgao": _texto(row.get("nomeOrgao"))[:255] or None,
            }
        )
    return observacoes


def _percentil(ordenados: list[float], p: float) -> float:
    if not ordenados:
        raise ValueError("lista vazia")
    if len(ordenados) == 1:
        return ordenados[0]
    posicao = (len(ordenados) - 1) * p
    baixo = int(math.floor(posicao))
    alto = int(math.ceil(posicao))
    if baixo == alto:
        return ordenados[baixo]
    fracao = posicao - baixo
    return ordenados[baixo] + (ordenados[alto] - ordenados[baixo]) * fracao


def estatisticas_robustas(
    observacoes: Iterable[dict[str, Any]], *, amostra_minima: int = AMOSTRA_MINIMA
) -> dict[str, Any]:
    """Resume preços com mediana, quartis e winsorização p10–p90.

    A unidade mais frequente é usada para não misturar metros, diárias e
    contratos inteiros na mesma mediana. O resultado informa a amostra para
    que o leitor julgue a estabilidade da referência.
    """
    por_unidade: dict[str, list[dict[str, Any]]] = {}
    for item in observacoes or []:
        preco = _numero(item.get("preco"))
        if preco <= 0:
            continue
        unidade = _texto(item.get("unidade")).upper() or "UN"
        por_unidade.setdefault(unidade, []).append(item)

    if not por_unidade:
        return {
            "amostra": 0,
            "unidade": "",
            "mediana": None,
            "p25": None,
            "p75": None,
            "minimo": None,
            "maximo": None,
            "periodo_inicio": None,
            "periodo_fim": None,
            "confiavel": False,
        }

    unidade, itens = max(
        por_unidade.items(), key=lambda par: (len(par[1]), par[0] != "")
    )
    precos = sorted(_numero(item.get("preco")) for item in itens)
    p10 = _percentil(precos, 0.10)
    p90 = _percentil(precos, 0.90)
    winsorizados = sorted(min(p90, max(p10, preco)) for preco in precos)
    datas = [item.get("data") for item in itens if item.get("data")]
    return {
        "amostra": len(itens),
        "unidade": unidade,
        "mediana": round(statistics.median(winsorizados), 4),
        "p25": round(_percentil(winsorizados, 0.25), 4),
        "p75": round(_percentil(winsorizados, 0.75), 4),
        "minimo": round(precos[0], 4),
        "maximo": round(precos[-1], 4),
        "periodo_inicio": min(datas) if datas else None,
        "periodo_fim": max(datas) if datas else None,
        "confiavel": len(itens) >= max(3, int(amostra_minima)),
    }


def quantidade_implicita(valor: float, mediana: float | None) -> float | None:
    """Quantidade que o valor da nota compraria pela mediana unitária."""
    valor_num = _numero(valor)
    mediana_num = _numero(mediana)
    if valor_num <= 0 or mediana_num <= 0:
        return None
    return round(valor_num / mediana_num, 2)


def detalhe_referencia(
    referencia: dict[str, Any] | None, valor: float
) -> dict[str, Any] | None:
    """Estrutura pronta para o indício e para a API."""
    if not referencia:
        return None
    mediana = _numero(referencia.get("mediana"))
    if mediana <= 0:
        return None
    quantidade = quantidade_implicita(valor, mediana)
    inicio = referencia.get("periodo_inicio")
    fim = referencia.get("periodo_fim")
    return {
        "categoria": _texto(referencia.get("categoria")),
        "nome": _texto(referencia.get("nome")),
        "tipo": _texto(referencia.get("tipo")),
        "codigo": _texto(referencia.get("codigo")),
        "unidade": _texto(referencia.get("unidade")) or "UN",
        "mediana": mediana,
        "p25": _numero(referencia.get("p25")) or None,
        "p75": _numero(referencia.get("p75")) or None,
        "amostra": int(_numero(referencia.get("amostra"))),
        "periodo_inicio": inicio.isoformat() if isinstance(inicio, dt.date) else _texto(inicio) or None,
        "periodo_fim": fim.isoformat() if isinstance(fim, dt.date) else _texto(fim) or None,
        "quantidade_implicita": quantidade,
        "fonte": _texto(referencia.get("fonte")) or FONTE_NOME,
        "url": _texto(referencia.get("url")) or FONTE_URL,
        "consultado_em": referencia.get("consultado_em"),
    }


def evidencia_referencia(
    referencia: dict[str, Any] | None, valor: float
) -> str:
    """Frase de evidência com a referência pública, sem afirmar sobrepreço."""
    detalhe = detalhe_referencia(referencia, valor)
    if not detalhe:
        return ""
    periodo = ""
    if detalhe["periodo_inicio"] and detalhe["periodo_fim"]:
        periodo = (
            f" entre {_data_br(detalhe['periodo_inicio'])} e "
            f"{_data_br(detalhe['periodo_fim'])}"
        )
    texto = (
        f"Referência pública ({detalhe['fonte']}): mediana de "
        f"{brl(detalhe['mediana'])} por {detalhe['unidade']} em "
        f"{detalhe['amostra']} compra(s){periodo} do item "
        f"“{detalhe['nome']}”."
    )
    if detalhe["quantidade_implicita"]:
        texto += (
            f" O valor da nota equivale a cerca de "
            f"{_numero_br(detalhe['quantidade_implicita'])} "
            f"unidade(s) de referência."
        )
    return texto


def _numero_br(valor: float) -> str:
    return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _data_br(valor: Any) -> str:
    data = _data(valor)
    return data.strftime("%d/%m/%Y") if data else _texto(valor)


def aplicar_referencia(
    indicio: dict[str, Any], referencia: dict[str, Any] | None
) -> dict[str, Any]:
    """Anexa a referência pública a um indício já criado.

    A referência só é usada quando a amostra atinge o mínimo. Ela não altera
    a severidade: a regra continua sendo a comparação com a mediana interna
    da categoria/UF.
    """
    if not referencia:
        return indicio
    if int(_numero(referencia.get("amostra"))) < AMOSTRA_MINIMA:
        return indicio
    detalhe = detalhe_referencia(referencia, _numero(indicio.get("valor")))
    if not detalhe or not detalhe.get("mediana"):
        return indicio
    detalhe["confiavel"] = True
    indicio["referencia_preco"] = detalhe
    indicio["quantidade_implicita"] = detalhe.get("quantidade_implicita")
    texto = evidencia_referencia(referencia, _numero(indicio.get("valor")))
    if texto:
        base = _texto(indicio.get("evidencia")).rstrip()
        indicio["evidencia"] = f"{base} {texto}".strip()
    return indicio


# --------------------------------------------------------------------- coleta
def periodo_coleta(meses: int = PERIODO_PADRAO_MESES) -> tuple[str, str]:
    hoje = dt.date.today()
    meses = max(1, min(int(meses or PERIODO_PADRAO_MESES), 120))
    inicio = hoje - dt.timedelta(days=meses * 30)
    return inicio.isoformat(), hoje.isoformat()


def _consulta(ref: Referencia, inicio: str, fim: str) -> dict[str, Any]:
    if ref.tipo == "material":
        return {
            "tipo": "codigoPdm",
            "codigo": ref.codigo,
            "dataCompraInicio": inicio,
            "dataCompraFim": fim,
        }
    return {
        "codigoItemCatalogo": ref.codigo,
        "dataCompraInicio": inicio,
        "dataCompraFim": fim,
    }


def coletar_referencia(
    ref: Referencia,
    *,
    client: HttpClient | None = None,
    meses: int = PERIODO_PADRAO_MESES,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Consulta uma referência e devolve a linha pronta para o banco."""
    cliente = client or HttpClient(
        BASE_URL, timeout=60, min_interval=0.25, cancel_event=cancel_event
    )
    inicio, fim = periodo_coleta(meses)
    observacoes: list[dict[str, Any]] = []
    erro = ""
    for pagina in range(1, MAX_PAGINAS + 1):
        if cancel_event is not None and cancel_event.is_set():
            erro = "coleta cancelada"
            break
        parametros = {
            "pagina": pagina,
            "tamanhoPagina": TAMANHO_PAGINA,
            **_consulta(ref, inicio, fim),
        }
        try:
            payload = cliente.get_json(ref.endpoint, params=parametros)
        except Exception as exc:  # noqa: BLE001 - falha de rede vira erro da linha
            logger.warning("Falha ao consultar %s: %s", ref.categoria, exc)
            erro = str(exc)[:240]
            break
        if not isinstance(payload, dict):
            erro = "resposta em formato inesperado"
            break
        linhas = payload.get("resultado") or []
        if not isinstance(linhas, list):
            linhas = []
        observacoes.extend(parse_observacoes(linhas))
        if len(linhas) < TAMANHO_PAGINA or len(observacoes) >= MAX_OBSERVACOES:
            break
    stats = estatisticas_robustas(observacoes)
    if stats["amostra"] < AMOSTRA_MINIMA and not erro:
        erro = (
            f"amostra insuficiente ({stats['amostra']} observação(ões); "
            f"mínimo {AMOSTRA_MINIMA})"
        )
    return {
        "categoria": ref.categoria,
        "tipo": ref.tipo,
        "codigo": str(ref.codigo),
        "nome": ref.nome,
        "unidade": stats["unidade"] or None,
        "mediana": stats["mediana"],
        "p25": stats["p25"],
        "p75": stats["p75"],
        "minimo": stats["minimo"],
        "maximo": stats["maximo"],
        "amostra": stats["amostra"],
        "periodo_inicio": stats["periodo_inicio"],
        "periodo_fim": stats["periodo_fim"],
        "fonte": FONTE_NOME,
        "url": ref.url_consulta,
        "erro": erro or None,
    }


def atualizar_referencias(
    repo: Any,
    *,
    categorias: Iterable[str] | None = None,
    meses: int = PERIODO_PADRAO_MESES,
    client: HttpClient | None = None,
    progresso: Callable[[int, int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Atualiza o cache de preços de referência no banco.

    ``progresso`` recebe ``(atual, total, mensagem)``. O retorno resume o que
    foi gravado, o que falhou e o que não tem referência confiável.
    """
    alvo = set(str(c or "").strip() for c in categorias or [] if str(c or "").strip())
    refs = [ref for ref in REFERENCIAS if not alvo or ref.categoria in alvo]
    total = len(refs)
    linhas: list[dict[str, Any]] = []
    falhas: list[str] = []
    cliente = client or HttpClient(
        BASE_URL, timeout=60, min_interval=0.25, cancel_event=cancel_event
    )
    for indice, ref in enumerate(refs, start=1):
        if progresso:
            progresso(indice - 1, total, f"Consultando {ref.categoria}…")
        if cancel_event is not None and cancel_event.is_set():
            falhas.append("coleta cancelada pelo usuário")
            break
        linha = coletar_referencia(
            ref, client=cliente, meses=meses, cancel_event=cancel_event
        )
        linhas.append(linha)
        if linha.get("erro"):
            falhas.append(f"{ref.categoria}: {linha['erro']}")
        if progresso:
            progresso(indice, total, f"{ref.categoria} concluída")
    gravadas = 0
    if linhas:
        try:
            gravadas = int(repo.upsert_precos_referencia(linhas) or 0)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Falha ao gravar preços de referência")
            falhas.append(f"gravação: {exc}")
    return {
        "atualizadas": gravadas,
        "consultadas": len(linhas),
        "falhas": falhas,
        "sem_referencia": [
            {"categoria": categoria, "motivo": motivo}
            for categoria, motivo in SEM_REFERENCIA.items()
            if not alvo or categoria in alvo
        ],
        "itens": linhas,
        "consultado_em": dt.datetime.now(),
    }


def mapa_referencias(repo: Any, *, categorias: Iterable[str] | None = None) -> dict[str, dict[str, Any]]:
    """Lê o cache do repositório como dicionário categoria → referência."""
    try:
        linhas = repo.precos_referencia(categorias=list(categorias) if categorias else None)
    except TypeError:
        linhas = repo.precos_referencia()
    except Exception:  # noqa: BLE001 - auditoria segue sem referência
        logger.exception("Falha ao ler preços de referência")
        return {}
    return {
        _texto(linha.get("categoria")): linha
        for linha in linhas or []
        if _texto(linha.get("categoria"))
    }


def resumo_cache(linhas: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Resumo do cache para a tela de sincronização e a API."""
    itens = list(linhas or [])
    confiaveis = [
        item
        for item in itens
        if _numero(item.get("mediana")) > 0
        and int(_numero(item.get("amostra"))) >= AMOSTRA_MINIMA
    ]
    atualizado = max(
        (
            item.get("consultado_em")
            for item in itens
            if isinstance(item.get("consultado_em"), (dt.date, dt.datetime))
        ),
        default=None,
    )
    return {
        "total": len(itens),
        "confiaveis": len(confiaveis),
        "sem_referencia": len(SEM_REFERENCIA),
        "atualizado_em": atualizado,
        "amostra_minima": AMOSTRA_MINIMA,
    }
