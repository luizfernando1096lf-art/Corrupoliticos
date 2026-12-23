"""Pontuação explicável de fornecedores para priorizar a conferência.

O módulo é puro: recebe as notas de um parlamentar e os indícios já gerados
pela auditoria e devolve um ranking. Nenhum fornecedor é acusado: a pontuação
apenas ordena quem merece conferência primeiro, e cada ponto traz o motivo.

A pontuação usa apenas dados que o aplicativo já possui (nota, cadastro do
fornecedor, sanções importadas e indícios). Quando um dado não existe, o fator
simplesmente não entra: a ausência de um fator não prova ausência de risco.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable, Sequence

from src.audit import regras as R
from src.utils.formatting import cnpj_cpf
from src.utils.text import only_digits

# Pesos máximos de cada fator (o total é limitado a 100).
PESOS = {
    "sancao_ativa": 30,
    "sancao_historica": 12,
    "situacao_inapta": 22,
    "situacao_baixada": 16,
    "documento_entre_parlamentares": 18,
    "documento_repetido": 12,
    "socio_parlamentar": 12,
    "socio_sancionado": 10,
    "situacao_recem_aberta": 10,
    "capital_baixo": 10,
    "glosa": 10,
    "sobrepreco": 10,
    "cnae_incompativel": 8,
    "concentracao": 8,
    "fracionamento": 8,
    "vinculo_compartilhado": 6,
    "valor_alto": 5,
}

VALOR_ALTO = 50_000.0
LIMITE_PADRAO = 12

_ROTULOS = {
    "sancao_ativa": "Sanção pública ativa no período",
    "sancao_historica": "Sanção pública histórica",
    "situacao_inapta": "Situação cadastral inapta/suspensa/nula",
    "situacao_baixada": "Situação cadastral baixada",
    "documento_entre_parlamentares": "Documento reembolsado a mais de um parlamentar",
    "documento_repetido": "Documento repetido, reapresentado ou divergente",
    "socio_parlamentar": "Sócio com nome de parlamentar",
    "socio_sancionado": "Sócio com nome em cadastro de sanções",
    "situacao_recem_aberta": "Fornecedor aberto há pouco tempo",
    "capital_baixo": "Capital social baixo para o volume recebido",
    "glosa": "Glosa elevada ou recorrente",
    "sobrepreco": "Valor muito acima do padrão da categoria",
    "cnae_incompativel": "CNAE incompatível com a categoria",
    "concentracao": "Concentração de gastos no fornecedor",
    "fracionamento": "Fracionamento em várias notas",
    "vinculo_compartilhado": "Endereço, telefone, e-mail ou sócio compartilhado",
    "valor_alto": "Volume recebido acima de R$ 50 mil",
}

_REGRAS_DOCUMENTO = {
    "documento_duplicado",
    "documento_reapresentado",
    "documento_valor_divergente",
    "duplicidade_mesmo_dia",
    "duplicidade_semelhante",
}
_REGRAS_VINCULO = {
    "socio_compartilhado",
    "endereco_compartilhado",
    "telefone_compartilhado",
    "email_compartilhado",
    "fornecedores_compartilhados",
}
_SITUACOES_INAPTAS = {"INAPTA", "SUSPENSA", "NULA"}


def _num(valor: Any) -> float:
    try:
        return float(valor or 0)
    except (TypeError, ValueError):
        return 0.0


def _texto(valor: Any) -> str:
    return str(valor or "").strip()


def _cnpj(linha: dict[str, Any]) -> str:
    return only_digits(str(linha.get("cnpj_cpf_fornecedor") or linha.get("cnpj") or ""))


def _indicios_por_cnpj(
    indicios: Sequence[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    mapa: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in indicios:
        cnpj = only_digits(str(item.get("cnpj_cpf_fornecedor") or ""))
        if cnpj:
            mapa[cnpj].append(item)
    return mapa


def _fator(chave: str, pontos: float, detalhe: str = "") -> dict[str, Any] | None:
    if pontos <= 0:
        return None
    return {
        "chave": chave,
        "rotulo": _ROTULOS.get(chave, chave),
        "pontos": round(float(pontos), 1),
        "detalhe": detalhe,
    }


def _avaliar_fornecedor(
    cnpj: str,
    despesas: Sequence[dict[str, Any]],
    indicios: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    total = round(sum(_num(item.get("valor_liquido") or item.get("valor")) for item in despesas), 2)
    notas = len(despesas)
    primeira = min(
        (str(item.get("data_documento")) for item in despesas if item.get("data_documento")),
        default="",
    )
    ultima = max(
        (str(item.get("data_documento")) for item in despesas if item.get("data_documento")),
        default="",
    )
    nome = next(
        (_texto(item.get("fornecedor")) for item in despesas if _texto(item.get("fornecedor"))),
        "—",
    )
    situacao = next(
        (
            _texto(item.get("fornecedor_situacao")).upper()
            for item in despesas
            if _texto(item.get("fornecedor_situacao"))
        ),
        "",
    )
    abertura = next(
        (item.get("fornecedor_abertura") for item in despesas if item.get("fornecedor_abertura")),
        None,
    )
    regras = {str(item.get("regra") or "") for item in indicios}
    severidades = {str(item.get("regra") or ""): str(item.get("severidade") or "") for item in indicios}
    fatores: list[dict[str, Any]] = []

    def adicionar(chave: str, detalhe: str = "") -> None:
        pontos = PESOS.get(chave, 0)
        if pontos:
            fator = _fator(chave, pontos, detalhe)
            if fator:
                fatores.append(fator)

    if "fornecedor_sancionado" in regras:
        if severidades.get("fornecedor_sancionado") == "alta":
            adicionar("sancao_ativa")
        else:
            adicionar("sancao_historica")

    if situacao in _SITUACOES_INAPTAS:
        adicionar("situacao_inapta", f"Situação {situacao}")
    elif situacao == "BAIXADA":
        adicionar("situacao_baixada", "Situação BAIXADA")

    if "documento_entre_parlamentares" in regras:
        adicionar("documento_entre_parlamentares")
    if regras & _REGRAS_DOCUMENTO:
        adicionar("documento_repetido")

    if "socio_parlamentar" in regras:
        adicionar("socio_parlamentar")
    if "socio_sancionado" in regras:
        adicionar("socio_sancionado")
    if "fornecedor_recem_aberto" in regras:
        adicionar("situacao_recem_aberta")
    if "capital_baixo_volume_alto" in regras:
        adicionar("capital_baixo")
    if regras & {"glosa_elevada", "glosa_recorrente"}:
        adicionar("glosa")
    if "sobrepreco" in regras:
        adicionar("sobrepreco")
    if "cnae_incompativel" in regras:
        adicionar("cnae_incompativel")
    if regras & {"concentracao_fornecedor", "concentracao_grupo_economico"}:
        adicionar("concentracao")
    if "fracionamento_suspeito" in regras:
        adicionar("fracionamento")
    if regras & _REGRAS_VINCULO:
        adicionar("vinculo_compartilhado")
    if total >= VALOR_ALTO:
        adicionar("valor_alto")

    pontos = min(100.0, sum(fator["pontos"] for fator in fatores))
    nivel, cor = R.nivel_prioridade(int(round(pontos)))
    return {
        "cnpj": cnpj,
        "cnpj_fmt": cnpj_cpf(cnpj) if cnpj else "—",
        "fornecedor": nome,
        "total": total,
        "notas": notas,
        "primeira": primeira,
        "ultima": ultima,
        "situacao": situacao or None,
        "abertura": abertura,
        "abertura_fmt": R.data_br(abertura),
        "score": int(round(pontos)),
        "nivel": nivel,
        "cor": cor,
        "fatores": fatores,
        "regras": sorted(regra for regra in regras if regra),
    }


def ranking_fornecedores(
    despesas: Sequence[dict[str, Any]],
    indicios: Sequence[dict[str, Any]] = (),
    *,
    limite: int = LIMITE_PADRAO,
) -> list[dict[str, Any]]:
    """Ranking de fornecedores do recorte, do mais prioritário ao menos.

    Fornecedores sem CNPJ ficam de fora (não há como cruzar cadastro, sanção ou
    rede de vínculos). O ranking nunca afirma irregularidade: cada fator é um
    motivo de conferência.
    """
    grupos: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for despesa in despesas:
        cnpj = _cnpj(despesa)
        if cnpj:
            grupos[cnpj].append(despesa)
    por_cnpj = _indicios_por_cnpj(indicios)

    ranking = [
        _avaliar_fornecedor(cnpj, itens, por_cnpj.get(cnpj, []))
        for cnpj, itens in grupos.items()
    ]
    ranking.sort(key=lambda item: (-int(item["score"]), -float(item["total"])))
    if limite and limite > 0:
        return ranking[: int(limite)]
    return ranking


def resumo_fatores(item: dict[str, Any], *, limite: int = 4) -> str:
    """Texto curto com os principais fatores, para tabela ou dossiê."""
    fatores = list(item.get("fatores") or [])[: int(limite)]
    if not fatores:
        return "Sem fator de prioridade; conferir por amostragem."
    return " · ".join(str(fator.get("rotulo") or "") for fator in fatores)


def contagem_por_nivel(ranking: Iterable[dict[str, Any]]) -> dict[str, int]:
    """Quantos fornecedores em cada nível de prioridade."""
    contagem = {"Crítico": 0, "Alto": 0, "Atenção": 0, "Baixo": 0}
    for item in ranking:
        nivel = str(item.get("nivel") or "Baixo")
        contagem[nivel] = contagem.get(nivel, 0) + 1
    return contagem
