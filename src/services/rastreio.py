"""Rastreio de uma nota fiscal em fontes públicas.

O módulo faz duas coisas, sem concluir nada sobre a despesa:

1. monta **consultas prontas** (Google, Portal da Transparência, Diário
   Oficial, Receita, notícias e menções públicas) a partir dos dados públicos
   da nota;
2. compara o **cadastro público do CNPJ** (BrasilAPI) com o que a nota informa
   e devolve divergências para conferência.

A única chamada de rede envia o CNPJ público do fornecedor. Nenhum dado do
parlamentar, valor pago ou documento fiscal sai do aplicativo. Um resultado
deste módulo é um roteiro de verificação, não uma prova de irregularidade.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Any, Iterable, Sequence
from urllib.parse import quote_plus

from src.audit import cnae as CNAE
from src.services.fornecedores import (
    BrasilApiClient,
    FornecedorError,
    FornecedorInfo,
)
from src.utils.formatting import brl
from src.utils.text import format_date_br, normalize_key, only_digits, parse_date

GRUPO_CADASTRO = "cadastro"
GRUPO_BUSCA = "busca"
GRUPO_SANCAO = "sancao"
GRUPO_DIARIO = "diario"
GRUPO_NOTICIA = "noticia"
GRUPO_JUDICIAL = "judicial"

ROTULO_GRUPO = {
    GRUPO_CADASTRO: "Cadastro e documentos",
    GRUPO_BUSCA: "Buscas na web",
    GRUPO_SANCAO: "Sanções e impedimentos",
    GRUPO_DIARIO: "Diário Oficial",
    GRUPO_NOTICIA: "Notícias e menções públicas",
    GRUPO_JUDICIAL: "Processos e menções judiciais",
}

# Palavras que não ajudam a distinguir um fornecedor de outro.
_GENERICOS = {
    "LTDA", "ME", "EPP", "EIRELI", "SA", "S", "A", "COMERCIO", "COMERCIAL",
    "SERVICOS", "SERVICO", "SERVICE", "EMPRESA", "GRUPO", "HOLDING", "DO", "DA",
    "DE", "DOS", "DAS", "E", "BRASIL", "BRASILIA", "NACIONAL", "CENTRAL",
}


@dataclass(frozen=True)
class Consulta:
    """Uma consulta externa pronta para abrir no navegador."""

    chave: str
    titulo: str
    descricao: str
    url: str
    grupo: str = GRUPO_BUSCA


@dataclass(frozen=True)
class Conferencia:
    """Resultado da comparação entre a nota e o cadastro público do CNPJ."""

    disponivel: bool
    info: FornecedorInfo | None = None
    divergencias: tuple[str, ...] = ()
    observacoes: tuple[str, ...] = ()
    erro: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.disponivel and not self.divergencias and not self.erro)


# --------------------------------------------------------------- utilidades
def _texto(valor: Any) -> str:
    return str(valor or "").strip()


def cnpj_da_nota(nota: dict[str, Any]) -> str:
    return only_digits(
        str(nota.get("cnpj_cpf_fornecedor") or nota.get("cnpj") or "")
    )


def _busca(termo: str) -> str:
    return f"https://www.google.com/search?q={quote_plus(termo)}"


def _tokens(nome: Any) -> set[str]:
    return {
        parte
        for parte in normalize_key(str(nome or "")).split()
        if len(parte) >= 4 and parte not in _GENERICOS
    }


def _nomes_parecidos(a: Any, b: Any) -> bool:
    """Comparação conservadora de nomes: igualdade ou tokens contidos."""
    na, nb = normalize_key(str(a or "")), normalize_key(str(b or ""))
    if not na or not nb:
        return False
    if na == nb:
        return True
    ta, tb = _tokens(na), _tokens(nb)
    if not ta or not tb:
        return False
    return ta <= tb or tb <= ta


def nota_com_cadastro(
    nota: dict[str, Any], cache: dict[str, Any] | None
) -> dict[str, Any]:
    """Copia a nota preenchendo UF, município e CNAE com o cadastro em cache."""
    dados = dict(nota)
    if not cache:
        return dados
    for destino, origem in (
        ("fornecedor_uf", "uf"),
        ("fornecedor_municipio", "municipio"),
        ("fornecedor_abertura", "data_abertura"),
        ("fornecedor_cnae", "cnae"),
        ("fornecedor_cnae_descricao", "cnae_descricao"),
    ):
        if not dados.get(destino) and cache.get(origem):
            dados[destino] = cache[origem]
    return dados


# ------------------------------------------------------------------ buscas
def montar_consultas(
    nota: dict[str, Any], *, ano_eleitoral: int | None = None
) -> list[Consulta]:
    """Monta o roteiro de consultas externas para a nota selecionada.

    As consultas são apenas termos de busca; nenhum scraper é executado.
    Campos ausentes são simplesmente ignorados.
    """
    fornecedor = _texto(nota.get("fornecedor"))
    cnpj = cnpj_da_nota(nota)
    documento = _texto(nota.get("documento"))
    municipio = _texto(nota.get("fornecedor_municipio"))
    uf = _texto(nota.get("fornecedor_uf")).upper()
    categoria = _texto(nota.get("categoria"))
    ano = nota.get("ano") or (ano_eleitoral if ano_eleitoral else None)

    consultas: list[Consulta] = []

    def adicionar(
        chave: str, titulo: str, descricao: str, url: str, grupo: str
    ) -> None:
        if not url:
            return
        if any(item.url == url for item in consultas):
            return
        consultas.append(Consulta(chave, titulo, descricao, url, grupo))

    identificacao = " ".join(parte for parte in (cnpj, f'"{fornecedor}"' if fornecedor else "") if parte)

    # --- cadastro oficial -------------------------------------------------
    if cnpj:
        adicionar(
            "brasilapi",
            "Cadastro do CNPJ (BrasilAPI)",
            "Situação, abertura, CNAE, capital social e sócios em formato JSON.",
            f"https://brasilapi.com.br/api/cnpj/v1/{cnpj}",
            GRUPO_CADASTRO,
        )
        adicionar(
            "receita",
            "Comprovante de inscrição (Receita Federal)",
            "Consulta oficial do CNPJ; o site pode pedir captcha.",
            "https://solucoes.receita.fazenda.gov.br/Servicos/cnpjreva/"
            "Cnpjreva_Solicitacao.asp",
            GRUPO_CADASTRO,
        )
        adicionar(
            "transparencia",
            "Portal da Transparência",
            "Busca por contratos, despesas, favores fiscais e sanções.",
            f"https://portaldatransparencia.gov.br/busca?termo={quote_plus(cnpj)}",
            GRUPO_SANCAO,
        )
        termo_dou = quote_plus(f'"{cnpj}"')
        adicionar(
            "dou",
            "Diário Oficial da União",
            "Publicações oficiais que citam o CNPJ.",
            "https://www.in.gov.br/consulta/-/buscar/dou?"
            f"q={termo_dou}&s=todos&exactDate=all&sortType=0",
            GRUPO_DIARIO,
        )

    # --- buscas na web ----------------------------------------------------
    if identificacao:
        adicionar(
            "google_identificacao",
            "Google: CNPJ + fornecedor",
            "Primeira varredura de menções públicas ao fornecedor.",
            _busca(identificacao),
            GRUPO_BUSCA,
        )
    if documento and fornecedor:
        adicionar(
            "google_documento",
            "Google: número do documento",
            "Procura o documento fiscal citado fora da base oficial.",
            _busca(f'"{documento}" "{fornecedor}"'),
            GRUPO_BUSCA,
        )
    if cnpj:
        adicionar(
            "google_gov",
            "Google: contratos em sites .gov.br",
            "Contratos, licitações, dispensas e empenhos publicados pelo poder público.",
            _busca(f'site:gov.br "{cnpj}"'),
            GRUPO_BUSCA,
        )
        adicionar(
            "google_contrato",
            "Google: contrato, licitação ou empenho",
            "Cruza o CNPJ com vocabulário de contratação pública.",
            _busca(f'"{cnpj}" (contrato OR licitação OR dispensa OR empenho)'),
            GRUPO_BUSCA,
        )
        adicionar(
            "google_sancao",
            "Google: sanção, CEIS ou CNEP",
            "Procura registros de impedimento, suspensão ou inidoneidade.",
            _busca(
                f'"{cnpj}" (sanção OR sancao OR CEIS OR CNEP OR impedimento '
                "OR inidoneidade)"
            ),
            GRUPO_SANCAO,
        )
        adicionar(
            "google_doacao",
            "Google: doação ou campanha eleitoral",
            "Verifica se o fornecedor aparece em prestações de contas eleitorais.",
            _busca(f'"{cnpj}" (doação OR eleição OR eleicao OR campanha)'),
            GRUPO_BUSCA,
        )
    if fornecedor and (municipio or uf):
        local = ", ".join(parte for parte in (municipio, uf) if parte)
        adicionar(
            "google_local",
            "Google: fornecedor + cidade",
            "Confere endereço, ponto comercial e atividade declarada.",
            _busca(f'"{fornecedor}" "{local}"'),
            GRUPO_BUSCA,
        )
    if categoria and fornecedor:
        adicionar(
            "google_categoria",
            "Google: fornecedor + ramo da despesa",
            "Compara o ramo declarado na nota com a atividade do fornecedor.",
            _busca(f'"{fornecedor}" "{categoria}"'),
            GRUPO_BUSCA,
        )
    if cnpj:
        adicionar(
            "noticias",
            "Google Notícias: CNPJ",
            "Menções jornalísticas ao CNPJ.",
            f"https://news.google.com/search?q={quote_plus(chr(34) + cnpj + chr(34))}",
            GRUPO_NOTICIA,
        )
        adicionar(
            "jusbrasil",
            "JusBrasil: CNPJ",
            "Menções em processos e publicações jurídicas (homônimos são comuns).",
            f"https://www.jusbrasil.com.br/busca?q={quote_plus(cnpj)}",
            GRUPO_JUDICIAL,
        )
    if fornecedor and not cnpj:
        adicionar(
            "noticias_nome",
            "Google Notícias: fornecedor",
            "Menções jornalísticas ao nome do fornecedor.",
            f"https://news.google.com/search?q={quote_plus(chr(34) + fornecedor + chr(34))}",
            GRUPO_NOTICIA,
        )

    if ano:
        adicionar(
            "google_ano",
            f"Google: fornecedor em {ano}",
            "Restringe as menções ao exercício da nota.",
            _busca(f'"{fornecedor or cnpj}" {ano}'),
            GRUPO_BUSCA,
        )
    return consultas


def consultas_por_grupo(consultas: Sequence[Consulta]) -> list[tuple[str, list[Consulta]]]:
    ordem = (
        GRUPO_CADASTRO,
        GRUPO_BUSCA,
        GRUPO_SANCAO,
        GRUPO_DIARIO,
        GRUPO_NOTICIA,
        GRUPO_JUDICIAL,
    )
    saida: list[tuple[str, list[Consulta]]] = []
    for grupo in ordem:
        itens = [item for item in consultas if item.grupo == grupo]
        if itens:
            saida.append((ROTULO_GRUPO.get(grupo, grupo), itens))
    return saida


def texto_consultas(consultas: Iterable[Consulta]) -> str:
    """Texto simples com todas as consultas, para copiar e colar."""
    linhas = []
    for item in consultas:
        linhas.append(f"{item.titulo}: {item.url}")
    return "\n".join(linhas)


# --------------------------------------------------------- conferência CNPJ
def divergencias_cadastro(
    nota: dict[str, Any],
    info: FornecedorInfo,
    *,
    total_recebido: float | None = None,
    parlamentar: str | None = None,
) -> tuple[list[str], list[str]]:
    """Compara a nota com o cadastro público. Devolve (divergências, avisos)."""
    divergencias: list[str] = []
    observacoes: list[str] = []

    situacao = _texto(info.situacao)
    if situacao and normalize_key(situacao) != "ATIVA":
        divergencias.append(
            f"Situação cadastral na Receita: {situacao}. Conferir se a nota é "
            "compatível com a situação na data do serviço."
        )

    abertura = info.data_abertura
    data_nota = parse_date(nota.get("data_documento"))
    if abertura and data_nota and abertura > data_nota:
        divergencias.append(
            f"CNPJ aberto em {format_date_br(abertura)}, depois da nota "
            f"({format_date_br(data_nota)})."
        )

    uf_nota = _texto(nota.get("fornecedor_uf")).upper()
    if info.uf and uf_nota and info.uf != uf_nota:
        divergencias.append(
            f"UF do cadastro ({info.uf}) difere da UF registrada na nota "
            f"({uf_nota})."
        )

    municipio_nota = _texto(nota.get("fornecedor_municipio"))
    if (
        info.municipio
        and municipio_nota
        and normalize_key(info.municipio) != normalize_key(municipio_nota)
    ):
        divergencias.append(
            f"Município do cadastro ({info.municipio}) difere do registrado na "
            f"nota ({municipio_nota})."
        )

    categoria = _texto(nota.get("categoria"))
    if info.cnae and CNAE.incompativel(categoria, info.cnae):
        descricao = f" ({info.cnae_descricao})" if info.cnae_descricao else ""
        divergencias.append(
            f"CNAE principal {info.cnae}{descricao} não corresponde à categoria "
            f"{categoria or '—'} (esperado: "
            f"{CNAE.descricao_esperada(categoria) or '—'})."
        )

    fornecedor_nota = _texto(nota.get("fornecedor"))
    if fornecedor_nota and info.razao_social:
        tokens_nota = _tokens(fornecedor_nota)
        tokens_razao = _tokens(info.razao_social)
        if tokens_nota and tokens_razao and not (tokens_nota & tokens_razao):
            divergencias.append(
                f"Razão social do cadastro (“{info.razao_social}”) não coincide "
                f"com o nome usado na nota (“{fornecedor_nota}”)."
            )

    if (
        total_recebido
        and total_recebido > 0
        and info.capital_social > 0
        and total_recebido >= 100_000
        and total_recebido >= info.capital_social * 20
    ):
        observacoes.append(
            f"Capital social de {brl(info.capital_social)} frente a "
            f"{brl(total_recebido)} recebidos em notas no período sincronizado. "
            "Capital baixo não é irregularidade, mas pede conferência de "
            "capacidade operacional."
        )

    if parlamentar and info.qsa:
        for socio in info.qsa:
            if _nomes_parecidos(parlamentar, socio.get("nome")):
                observacoes.append(
                    f"Sócio “{socio['nome']}” tem nome semelhante ao do "
                    "parlamentar da nota. Homônimo é comum; conferir CPF e "
                    "vínculo antes de qualquer conclusão."
                )

    if info.natureza_juridica or info.porte:
        detalhe = " · ".join(
            parte
            for parte in (
                info.natureza_juridica,
                f"porte {info.porte}" if info.porte else "",
            )
            if parte
        )
        observacoes.append(f"Natureza jurídica/porte: {detalhe}.")

    return divergencias, observacoes


def conferir_cadastro(
    nota: dict[str, Any],
    *,
    client: BrasilApiClient | None = None,
    total_recebido: float | None = None,
    parlamentar: str | None = None,
) -> Conferencia:
    """Consulta o CNPJ na BrasilAPI e compara com os dados da nota."""
    cnpj = cnpj_da_nota(nota)
    if len(cnpj) != 14:
        return Conferencia(
            False,
            erro=(
                "Fornecedor sem CNPJ de 14 dígitos; não há cadastro empresarial "
                "para conferir automaticamente."
            ),
        )

    cliente = client or BrasilApiClient(timeout=15, min_interval=0.0, max_tentativas=2)
    try:
        info = cliente.consultar(cnpj)
    except FornecedorError as exc:
        return Conferencia(False, erro=str(exc))
    if info is None:
        return Conferencia(
            False, erro="CNPJ não encontrado na base pública consultada (BrasilAPI)."
        )

    divergencias, observacoes = divergencias_cadastro(
        nota,
        info,
        total_recebido=total_recebido,
        parlamentar=parlamentar,
    )
    return Conferencia(
        True,
        info=info,
        divergencias=tuple(divergencias),
        observacoes=tuple(observacoes),
    )


# --------------------------------------------------------------- indícios
def _ids_do_indicio(indicio: dict[str, Any]) -> list[int]:
    candidatos = indicio.get("despesas_ids") or []
    if not candidatos and indicio.get("despesa_id"):
        candidatos = [indicio["despesa_id"]]
    ids: list[int] = []
    for bruto in candidatos:
        try:
            numero = int(bruto)
        except (TypeError, ValueError):
            continue
        if numero and numero not in ids:
            ids.append(numero)
    return ids


def indicios_da_nota(
    nota: dict[str, Any], indicios: Sequence[dict[str, Any]] | None
) -> list[dict[str, Any]]:
    """Indícios que citam a nota selecionada."""
    try:
        alvo = int(nota.get("id") or nota.get("despesa_id") or 0)
    except (TypeError, ValueError):
        return []
    if not alvo:
        return []
    return [
        dict(item)
        for item in (indicios or [])
        if alvo in _ids_do_indicio(item)
    ]


def idade_do_cadastro(info: FornecedorInfo, referencia: dt.date | None = None) -> int | None:
    """Dias entre a abertura do CNPJ e a data de referência (ou hoje)."""
    if not info.data_abertura:
        return None
    base = referencia or dt.date.today()
    return max(0, (base - info.data_abertura).days)
