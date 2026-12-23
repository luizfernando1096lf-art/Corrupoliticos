"""Detecção em memória, usada no modo demonstração e nos testes.

As regras reproduzem os mesmos limiares do motor SQL. Isso permite testar a
lógica completa sem MySQL e manter o ``--demo`` funcional offline.
"""
from __future__ import annotations

import datetime as dt
import statistics
from collections import defaultdict
from typing import Any, Iterable, Sequence

from src.audit import cnae as CNAE
from src.audit import regras as R


def _texto(valor: Any) -> str:
    return str(valor or "").strip()


def _valor(linha: dict[str, Any]) -> float:
    try:
        return float(linha.get("valor") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _num(valor: Any) -> float:
    try:
        return float(valor or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _glosa_opt(linha: dict[str, Any]) -> float | None:
    """Glosa da nota; ``None`` quando a fonte não informa (ex.: Senado)."""
    bruto = linha.get("valor_glosa")
    if bruto is None or bruto == "":
        return None
    try:
        return round(float(bruto), 2)
    except (TypeError, ValueError):
        return None


def _glosa(linha: dict[str, Any]) -> float:
    return _glosa_opt(linha) or 0.0


def _valor_face(linha: dict[str, Any]) -> float:
    """Valor de face da nota, com fallback para restituído + glosa."""
    bruto = linha.get("valor_documento")
    if bruto is not None and bruto != "":
        try:
            return float(bruto)
        except (TypeError, ValueError):
            pass
    return _valor(linha) + _glosa(linha)


def _cnpj(linha: dict[str, Any]) -> str:
    return "".join(ch for ch in str(linha.get("cnpj_cpf_fornecedor") or "") if ch.isdigit())


def _cnpj_raiz(linha: dict[str, Any]) -> str:
    """Raiz de CNPJ (8 dígitos), apenas quando o documento tem 14 dígitos."""
    digitos = _cnpj(linha)
    return digitos[:8] if len(digitos) == 14 else ""


def _cnae(linha: dict[str, Any]) -> str:
    return _texto(linha.get("fornecedor_cnae") or linha.get("cnae"))


def _cnae_descricao(linha: dict[str, Any]) -> str:
    return _texto(
        linha.get("fornecedor_cnae_descricao") or linha.get("cnae_descricao")
    )


def _data_voo(linha: dict[str, Any]) -> Any:
    return _como_data(linha.get("data_voo"))


def _trecho(linha: dict[str, Any]) -> str:
    return _texto(linha.get("trecho"))


def _data(linha: dict[str, Any]) -> Any:
    return linha.get("data_documento")


def _como_data(valor: Any) -> Any:
    """Converte date/datetime/ISO em ``date`` para comparações locais."""
    if isinstance(valor, dt.datetime):
        return valor.date()
    if isinstance(valor, dt.date):
        return valor
    texto = _texto(valor)
    if not texto:
        return None
    try:
        return dt.date.fromisoformat(texto[:10])
    except ValueError:
        return None


def _uf_fornecedor(linha: dict[str, Any]) -> str:
    return _texto(
        linha.get("fornecedor_uf") or linha.get("uf_fornecedor") or ""
    ).upper()


def _abertura_fornecedor(linha: dict[str, Any]) -> Any:
    return _como_data(
        linha.get("fornecedor_abertura") or linha.get("data_abertura_fornecedor")
    )


def _municipio_fornecedor(linha: dict[str, Any]) -> str:
    return _texto(
        linha.get("fornecedor_municipio") or linha.get("municipio_fornecedor") or ""
    )


def _endereco_fornecedor(linha: dict[str, Any]) -> str:
    return _texto(linha.get("fornecedor_endereco") or linha.get("endereco_fornecedor") or "")


def _telefone_fornecedor(linha: dict[str, Any]) -> str:
    return _texto(linha.get("fornecedor_telefone") or linha.get("telefone_fornecedor") or "")


def _email_fornecedor(linha: dict[str, Any]) -> str:
    return _texto(linha.get("fornecedor_email") or linha.get("email_fornecedor") or "").lower()


def _capital_fornecedor(linha: dict[str, Any]) -> float:
    return _num(linha.get("fornecedor_capital_social") or linha.get("capital_social_fornecedor"))


def _situacao_fornecedor(linha: dict[str, Any]) -> str:
    return _texto(
        linha.get("fornecedor_situacao")
        or linha.get("situacao_fornecedor")
        or linha.get("situacao")
    ).upper()


def _dias_entre(inicio: Any, fim: Any) -> int | None:
    a, b = _como_data(inicio), _como_data(fim)
    if a is None or b is None:
        return None
    return (b - a).days


def _ids(itens: Iterable[dict[str, Any]]) -> list[int]:
    """IDs das notas de um grupo, sem duplicatas e na ordem original."""
    ids: list[int] = []
    for item in itens:
        bruto = item.get("despesa_id") or item.get("id")
        try:
            identificador = int(bruto)
        except (TypeError, ValueError):
            continue
        if identificador and identificador not in ids:
            ids.append(identificador)
    return ids


def _base(linha: dict[str, Any]) -> dict[str, Any]:
    return {
        "parlamentar_id": linha.get("parlamentar_id"),
        "parlamentar": linha.get("parlamentar") or "—",
        "partido": linha.get("partido"),
        "uf": linha.get("uf"),
        "cargo": linha.get("cargo"),
        "categoria": linha.get("categoria"),
        "fornecedor": linha.get("fornecedor"),
        "cnpj": _cnpj(linha) or None,
        "fornecedor_uf": _uf_fornecedor(linha) or None,
        "fornecedor_municipio": _municipio_fornecedor(linha) or None,
        "fornecedor_abertura": _abertura_fornecedor(linha),
        "fornecedor_cnae": _cnae(linha) or None,
        "fornecedor_cnae_descricao": _cnae_descricao(linha) or None,
        "fornecedor_capital_social": _capital_fornecedor(linha),
        "fornecedor_situacao": _situacao_fornecedor(linha) or None,
        "cnpj_raiz": _cnpj_raiz(linha) or None,
        "documento": linha.get("documento"),
        "data_documento": linha.get("data_documento"),
        "valor_documento": round(_valor_face(linha), 2),
        "valor_glosa": _glosa_opt(linha),
        "ano": linha.get("ano"),
        "mes": linha.get("mes"),
        "fonte": linha.get("fonte"),
        "despesa_id": linha.get("despesa_id") or linha.get("id"),
    }


def filtrar_linhas(
    linhas: Iterable[dict[str, Any]],
    *,
    ano: int | None = None,
    mes: int | None = None,
    fonte: str | None = None,
    categoria: str | None = None,
    partido: str | None = None,
    uf: str | None = None,
    parlamentar_id: int | None = None,
    fornecedor: str | None = None,
    valor_min: float | None = None,
) -> list[dict[str, Any]]:
    busca = _texto(fornecedor).lower()
    saida = []
    for linha in linhas:
        if _valor(linha) <= 0 and _glosa(linha) <= 0:
            continue
        if ano and int(linha.get("ano") or 0) != int(ano):
            continue
        if mes and int(linha.get("mes") or 0) != int(mes):
            continue
        if fonte and _texto(linha.get("fonte")) != fonte:
            continue
        if categoria and _texto(linha.get("categoria")) != categoria:
            continue
        if partido and _texto(linha.get("partido")) != partido:
            continue
        if uf and _texto(linha.get("uf")).upper() != uf.upper():
            continue
        if parlamentar_id and int(linha.get("parlamentar_id") or 0) != int(parlamentar_id):
            continue
        if busca and busca not in _texto(linha.get("fornecedor")).lower():
            continue
        if valor_min and _valor(linha) < float(valor_min):
            continue
        saida.append(linha)
    return saida


def _duplicados(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        doc = _texto(linha.get("documento"))
        cnpj = _cnpj(linha)
        data = _data(linha)
        if R.documento_util(doc) and cnpj and data:
            grupos[(doc, cnpj, data, round(_valor(linha), 2))].append(linha)
    saida = []
    for (doc, _cnpj_valor, data, valor), itens in grupos.items():
        if len(itens) < 2:
            continue
        parlamentos = {item.get("parlamentar_id") for item in itens}
        nomes = sorted({_texto(item.get("parlamentar")) for item in itens if _texto(item.get("parlamentar"))})
        ref = itens[0]
        saida.append(
            R.criar_indicio(
                regra="documento_duplicado",
                severidade="alta" if len(parlamentos) > 1 else "media",
                **_base(ref),
                valor=valor * len(itens),
                despesas_ids=_ids(itens),
                descricao=(
                    f"O documento {doc} do fornecedor {_texto(ref.get('fornecedor')) or '—'} "
                    f"aparece {len(itens)} vezes com a mesma data e o mesmo valor."
                ),
                evidencia=(
                    f"{len(itens)} notas iguais · {len(parlamentos)} parlamentar(es)"
                    + (f": {' | '.join(nomes)}" if nomes else "")
                ),
            )
        )
    return saida


def _documento_entre_parlamentares(
    linhas: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Mesmo documento em mais de um parlamentar: um indício para cada um."""
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        doc = _texto(linha.get("documento"))
        cnpj = _cnpj(linha)
        data = _data(linha)
        if R.documento_util(doc) and cnpj and data:
            grupos[(doc, cnpj, data, round(_valor(linha), 2))].append(linha)

    saida = []
    for (doc, _cnpj_valor, data, valor_nota), itens in grupos.items():
        parlamentares = {item.get("parlamentar_id") for item in itens}
        if len(parlamentares) < 2:
            continue
        nomes = sorted(
            {
                _texto(item.get("parlamentar"))
                for item in itens
                if _texto(item.get("parlamentar"))
            }
        )
        por_parlamentar: dict[Any, list[dict[str, Any]]] = defaultdict(list)
        for item in itens:
            por_parlamentar[item.get("parlamentar_id")].append(item)
        for pid, notas in por_parlamentar.items():
            ref = notas[0]
            saida.append(
                R.criar_indicio(
                    regra="documento_entre_parlamentares",
                    severidade="alta",
                    **_base(ref),
                    valor=valor_nota * len(notas),
                    valor_restituido=valor_nota,
                    despesas_ids=_ids(notas),
                    descricao=(
                        "O mesmo documento do mesmo fornecedor, na mesma data e "
                        "com o mesmo valor, foi reembolsado a mais de um "
                        "parlamentar."
                    ),
                    evidencia=(
                        f"Documento {doc} de {_texto(ref.get('fornecedor')) or '—'} "
                        f"em {R.data_br(data)}: {R.brl(valor_nota)} por nota, "
                        f"{len(parlamentares)} parlamentar(es)"
                        + (f": {' | '.join(nomes)}" if nomes else "")
                        + f". Neste perfil, {len(notas)} nota(s)."
                    ),
                )
            )
    return saida


def _mesmo_dia(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        cnpj = _cnpj(linha)
        data = _data(linha)
        if cnpj and data:
            grupos[
                (linha.get("parlamentar_id"), cnpj, data, round(_valor(linha), 2))
            ].append(linha)
    saida = []
    for itens in grupos.values():
        if len(itens) < 2:
            continue
        documentos = {_texto(item.get("documento")) for item in itens if _texto(item.get("documento"))}
        if len(documentos) < 2:
            continue
        ref = itens[0]
        docs = ", ".join(sorted(documentos))
        valor = _valor(ref)
        dados = _base(ref)
        dados["documento"] = docs
        saida.append(
            R.criar_indicio(
                regra="duplicidade_mesmo_dia",
                **dados,
                valor=valor * len(itens),
                despesas_ids=_ids(itens),
                descricao=(
                    "Mesmo fornecedor, mesma data e mesmo valor em notas com "
                    "documentos diferentes."
                ),
                evidencia=(
                    f"{len(itens)} notas no mesmo dia, com {len(documentos)} "
                    f"documento(s) distinto(s): {docs}"
                ),
            )
        )
    return saida


def _documento_divergente(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        doc = _texto(linha.get("documento"))
        cnpj = _cnpj(linha)
        data = _como_data(_data(linha))
        if R.documento_util(doc) and cnpj and data:
            grupos[(doc, cnpj, data)].append(linha)

    saida = []
    for (doc, _cnpj_valor, data), itens in grupos.items():
        valores = sorted({round(_valor(item), 2) for item in itens})
        if len(valores) < 2:
            continue
        parlamentares = {item.get("parlamentar_id") for item in itens}
        nomes = sorted(
            {_texto(item.get("parlamentar")) for item in itens if _texto(item.get("parlamentar"))}
        )
        ref = itens[0]
        total = sum(_valor(item) for item in itens)
        lista = ", ".join(R.brl(valor) for valor in valores)
        saida.append(
            R.criar_indicio(
                regra="documento_valor_divergente",
                severidade="alta" if len(parlamentares) > 1 else "media",
                **_base(ref),
                valor=total,
                despesas_ids=_ids(itens),
                descricao=(
                    f"O documento {doc} do fornecedor "
                    f"{_texto(ref.get('fornecedor')) or '—'} aparece {len(itens)} "
                    f"vezes na mesma data com {len(valores)} valores diferentes."
                ),
                evidencia=(
                    f"Valores: {lista}; {len(itens)} nota(s) e "
                    f"{len(parlamentares)} parlamentar(es)"
                    + (f": {' | '.join(nomes)}" if nomes else "")
                ),
            )
        )
    saida.sort(key=lambda item: -float(item.get("valor") or 0))
    return saida


def _duplicidade_semelhante(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        cnpj = _cnpj(linha)
        data = _como_data(_data(linha))
        if cnpj and data and _valor(linha) >= R.DUPLICIDADE_SEMELHANTE_VALOR_MINIMO:
            grupos[(linha.get("parlamentar_id"), cnpj, data)].append(linha)

    saida = []
    for itens in grupos.values():
        valores = sorted({round(_valor(item), 2) for item in itens})
        if len(valores) < 2:
            continue
        menor, maior = valores[0], valores[-1]
        if maior <= 0:
            continue
        variacao = (maior - menor) / maior
        if variacao > R.DUPLICIDADE_SEMELHANTE_TOLERANCIA:
            continue
        ref = itens[0]
        lista = ", ".join(R.brl(valor) for valor in valores)
        saida.append(
            R.criar_indicio(
                regra="duplicidade_semelhante",
                **_base(ref),
                valor=sum(_valor(item) for item in itens),
                despesas_ids=_ids(itens),
                descricao=(
                    "Duas ou mais notas do mesmo fornecedor no mesmo dia com "
                    "valores quase idênticos, mas não iguais."
                ),
                evidencia=(
                    f"{len(itens)} notas no mesmo dia; valores {lista} "
                    f"(variação de {variacao:.1%})."
                ),
            )
        )
    saida.sort(key=lambda item: -float(item.get("valor") or 0))
    return saida


def _fracionamento(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        cnpj = _cnpj(linha)
        data = _como_data(_data(linha))
        if cnpj and data:
            grupos[(linha.get("parlamentar_id"), cnpj, data)].append(linha)

    saida = []
    for itens in grupos.values():
        documentos = {
            _texto(item.get("documento"))
            for item in itens
            if _texto(item.get("documento"))
        }
        total = sum(_valor(item) for item in itens)
        if (
            len(itens) < R.FRACIONAMENTO_MIN_NOTAS
            or total < R.FRACIONAMENTO_VALOR_MINIMO
            or len(documentos) < R.FRACIONAMENTO_MIN_NOTAS
        ):
            continue
        ref = itens[0]
        docs = ", ".join(sorted(documentos))
        dados = _base(ref)
        dados["documento"] = docs
        saida.append(
            R.criar_indicio(
                regra="fracionamento_suspeito",
                severidade=(
                    "alta"
                    if total >= R.FRACIONAMENTO_SEVERIDADE_ALTA_VALOR
                    else "media"
                ),
                **dados,
                valor=total,
                despesas_ids=_ids(itens),
                descricao=(
                    f"{len(itens)} notas para o mesmo fornecedor no mesmo dia, "
                    "com documentos distintos e soma relevante."
                ),
                evidencia=(
                    f"{len(itens)} notas em {R.data_br(_data(ref))} somando "
                    f"{R.brl(total)} (documentos: {docs})."
                ),
            )
        )
    saida.sort(key=lambda item: -float(item.get("valor") or 0))
    return saida


def _deslocamento(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        data = _como_data(_data(linha))
        if data:
            grupos[(linha.get("parlamentar_id"), data)].append(linha)

    saida = []
    for itens in grupos.values():
        ufs = sorted({_uf_fornecedor(item) for item in itens if _uf_fornecedor(item)})
        if len(ufs) < R.DESLOCAMENTO_MIN_UFS or len(itens) < R.DESLOCAMENTO_MIN_NOTAS:
            continue
        total = sum(_valor(item) for item in itens)
        if total < R.DESLOCAMENTO_VALOR_MINIMO:
            continue
        ref = itens[0]
        locais = sorted(
            {
                f"{_uf_fornecedor(item)}: {_texto(item.get('fornecedor')) or '—'}"
                for item in itens
                if _uf_fornecedor(item)
            }
        )
        saida.append(
            R.criar_indicio(
                regra="deslocamento_incompativel",
                severidade="alta" if len(ufs) >= 3 else "media",
                **_base(ref),
                valor=total,
                despesas_ids=_ids(itens),
                descricao=(
                    "Notas no mesmo dia para fornecedores com sedes em UFs "
                    "diferentes. A UF é a do cadastro do fornecedor, não o local "
                    "da prestação do serviço."
                ),
                evidencia=(
                    f"{len(itens)} notas no mesmo dia em {len(ufs)} UFs "
                    f"({' | '.join(ufs)}): {'; '.join(locais)}. Total "
                    f"{R.brl(total)}."
                ),
            )
        )
    saida.sort(key=lambda item: -float(item.get("valor") or 0))
    return saida


def _recem_aberto(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    saida = []
    for linha in linhas:
        data = _como_data(_data(linha))
        abertura = _abertura_fornecedor(linha)
        dias = _dias_entre(abertura, data)
        valor = _valor(linha)
        if dias is None or not (0 <= dias <= R.RECEM_ABERTO_DIAS):
            continue
        if valor < R.RECEM_ABERTO_VALOR_MINIMO:
            continue
        severidade = (
            "alta"
            if dias <= R.RECEM_ABERTO_DIAS_CRITICO
            and valor >= R.RECEM_ABERTO_VALOR_CRITICO
            else "media"
        )
        dados = _base(linha)
        dados["data_documento"] = data
        saida.append(
            R.criar_indicio(
                regra="fornecedor_recem_aberto",
                severidade=severidade,
                **dados,
                valor=valor,
                descricao=(
                    "Nota relevante para fornecedor com atividade iniciada há "
                    "menos de seis meses. Empresa nova é legal; o alerta pede "
                    "conferência de idoneidade e capacidade."
                ),
                evidencia=(
                    f"Fornecedor aberto em {R.data_br(abertura)}, {dias} dia(s) "
                    f"antes da nota; valor {R.brl(valor)}."
                ),
            )
        )
    saida.sort(key=lambda item: (-float(item.get("valor") or 0), str(item.get("data_documento"))))
    return saida


def _fornecedor_situacao_irregular(
    linhas: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Fornecedor com situação cadastral BAIXADA/INAPTA/SUSPENSA/NULA."""
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        cnpj = _cnpj(linha)
        situacao = _situacao_fornecedor(linha)
        if cnpj and _valor(linha) > 0 and situacao in R.SITUACOES_IRREGULARES:
            grupos[(linha.get("parlamentar_id"), cnpj)].append(linha)

    saida = []
    for (_pid, _cnpj_valor), itens in grupos.items():
        total = round(sum(_valor(item) for item in itens), 2)
        if total < R.SITUACAO_VALOR_MINIMO:
            continue
        datas = [
            _como_data(item.get("data_documento"))
            for item in itens
            if _como_data(item.get("data_documento"))
        ]
        primeira = min(datas) if datas else None
        ultima = max(datas) if datas else None
        ref = itens[0]
        situacao = _situacao_fornecedor(ref)
        saida.append(
            R.criar_indicio(
                regra="fornecedor_situacao_irregular",
                severidade="media",
                **_base(ref),
                valor=total,
                despesas_ids=_ids(itens),
                descricao=(
                    f"O CNPJ do fornecedor está com situação cadastral "
                    f"{situacao or 'irregular'} no cadastro público. A situação "
                    "é a do momento da consulta: conferir a data e o motivo em "
                    "relação às notas."
                ),
                evidencia=(
                    f"Situação cadastral {situacao or '—'}; {len(itens)} nota(s) "
                    f"de {R.brl(total)} entre {R.data_br(primeira)} e "
                    f"{R.data_br(ultima)}."
                ),
            )
        )
    return saida


def _atipicos(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    por_categoria: dict[str, list[float]] = defaultdict(list)
    for linha in linhas:
        if _valor(linha) > 0:
            por_categoria[_texto(linha.get("categoria")) or "—"].append(_valor(linha))

    estatisticas: dict[str, tuple[float, float, int]] = {}
    for categoria, valores in por_categoria.items():
        if len(valores) < R.MIN_AMOSTRA_OUTLIER:
            continue
        media = statistics.fmean(valores)
        desvio = statistics.stdev(valores) if len(valores) > 1 else 0.0
        estatisticas[categoria] = (media, desvio, len(valores))

    saida = []
    for linha in linhas:
        categoria = _texto(linha.get("categoria")) or "—"
        if categoria not in estatisticas:
            continue
        media, desvio, amostra = estatisticas[categoria]
        valor = _valor(linha)
        if desvio <= 0 or valor < R.VALOR_MINIMO_OUTLIER:
            continue
        limite = media + R.DESVIOS_OUTLIER * desvio
        if valor <= limite:
            continue
        z = (valor - media) / desvio
        saida.append(
            R.criar_indicio(
                regra="valor_atipico",
                severidade="alta" if z >= 8 else "media",
                **_base(linha),
                valor=valor,
                descricao=(
                    "Nota muito acima do padrão histórico da categoria no "
                    "recorte analisado."
                ),
                evidencia=(
                    f"{R.brl(valor)} contra média de {R.brl(media)} "
                    f"(desvio {R.brl(desvio)}, amostra {R.format_int(amostra)} notas, "
                    f"z = {z:.1f})"
                ),
            )
        )
    return saida


def _concentracao(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    totais: dict[Any, float] = defaultdict(float)
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        pid = linha.get("parlamentar_id")
        totais[pid] += _valor(linha)
        cnpj = _cnpj(linha)
        if cnpj:
            grupos[(pid, cnpj)].append(linha)

    saida = []
    for (pid, _cnpj_valor), itens in grupos.items():
        notas = len(itens)
        total_fornecedor = sum(_valor(item) for item in itens)
        total_parlamentar = totais.get(pid) or 0
        participacao = total_fornecedor / total_parlamentar if total_parlamentar else 0
        if (
            notas < R.CONCENTRACAO_MIN_NOTAS
            or total_fornecedor < R.CONCENTRACAO_MIN_VALOR
            or participacao < R.CONCENTRACAO_MIN_PARTICIPACAO
        ):
            continue
        ref = itens[0]
        saida.append(
            R.criar_indicio(
                regra="concentracao_fornecedor",
                **_base(ref),
                valor=total_fornecedor,
                despesas_ids=_ids(itens),
                descricao=(
                    "Um único fornecedor concentra parcela relevante dos "
                    "gastos do parlamentar no recorte."
                ),
                evidencia=(
                    f"{participacao:.0%} dos gastos ({R.brl(total_fornecedor)} de "
                    f"{R.brl(total_parlamentar)}) em {notas} notas."
                ),
            )
        )
    return saida


def _recorrencia(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        cnpj = _cnpj(linha)
        if cnpj and _valor(linha) > 0:
            grupos[
                (linha.get("parlamentar_id"), cnpj, round(_valor(linha), 2))
            ].append(linha)

    saida = []
    for itens in grupos.values():
        meses = {(item.get("ano"), item.get("mes")) for item in itens}
        if len(meses) < R.RECORRENCIA_MIN_MESES:
            continue
        ref = itens[0]
        total = sum(_valor(item) for item in itens)
        lista = ", ".join(
            f"{ano}-{int(mes):02d}"
            for ano, mes in sorted(meses, key=lambda par: (par[0] or 0, par[1] or 0))
        )
        saida.append(
            R.criar_indicio(
                regra="recorrencia_mensal",
                **_base(ref),
                valor=total,
                despesas_ids=_ids(itens),
                descricao=(
                    "O mesmo valor exato se repete para o mesmo fornecedor "
                    "em vários meses distintos."
                ),
                evidencia=(
                    f"{R.brl(_valor(ref))} em {len(meses)} meses distintos "
                    f"({lista}); total {R.brl(total)} em {len(itens)} notas."
                ),
            )
        )
    return saida


def _documentacao_ausente(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    saida = []
    for linha in linhas:
        if _valor(linha) < R.DOCUMENTACAO_VALOR_MINIMO:
            continue
        if _texto(linha.get("documento")):
            continue
        dados = _base(linha)
        dados["documento"] = "—"
        saida.append(
            R.criar_indicio(
                regra="documentacao_ausente",
                **dados,
                valor=_valor(linha),
                descricao=(
                    "Nota de valor elevado sem o número do documento fiscal, "
                    "dificultando a conferência na fonte oficial."
                ),
                evidencia=(
                    f"{R.brl(_valor(linha))} sem número de documento; "
                    f"link oficial cadastrado: {'sim' if linha.get('url_documento') else 'não'}."
                ),
            )
        )
    return saida


def _fornecedor_sem_cnpj(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    saida = []
    for linha in linhas:
        if _valor(linha) < R.SEM_CNPJ_VALOR_MINIMO:
            continue
        if _cnpj(linha):
            continue
        dados = _base(linha)
        dados["cnpj"] = None
        saida.append(
            R.criar_indicio(
                regra="fornecedor_nao_identificado",
                **dados,
                valor=_valor(linha),
                descricao=(
                    "Nota relevante sem CNPJ/CPF do fornecedor, impedindo o "
                    "cruzamento com outras bases."
                ),
                evidencia=(
                    f"{R.brl(_valor(linha))} para "
                    f"{_texto(linha.get('fornecedor')) or 'fornecedor não informado'} "
                    "sem CNPJ/CPF."
                ),
            )
        )
    return saida


def _glosa_elevada(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    saida = []
    for linha in linhas:
        glosa = _glosa(linha)
        if glosa <= 0:
            continue
        face = _valor_face(linha)
        if face <= 0:
            continue
        restituido = _valor(linha)
        percentual = glosa / face
        integral = restituido <= 0
        elegivel = (
            glosa >= R.GLOSA_VALOR_MINIMO
            and percentual >= R.GLOSA_PERCENTUAL_MINIMO
        ) or (integral and glosa >= R.GLOSA_TOTAL_VALOR_MINIMO)
        if not elegivel:
            continue
        severidade = (
            "alta"
            if glosa >= R.GLOSA_SEVERIDADE_ALTA_VALOR
            and percentual >= R.GLOSA_SEVERIDADE_ALTA_PERCENTUAL
            else "media"
        )
        situacao = (
            "nota integralmente glosada (nada restituído)"
            if integral
            else f"{R.brl(restituido)} restituídos"
        )
        saida.append(
            R.criar_indicio(
                regra="glosa_elevada",
                severidade=severidade,
                **_base(linha),
                valor=glosa,
                valor_restituido=restituido,
                descricao=(
                    "A casa legislativa glosou parte relevante do valor de face "
                    "da nota. Glosa é o valor não aceito na conferência e não "
                    "restituído; o motivo e o comprovante precisam ser conferidos."
                ),
                evidencia=(
                    f"Valor de face {R.brl(face)}; glosa {R.brl(glosa)} "
                    f"({percentual:.1%}); {situacao}."
                ),
            )
        )
    saida.sort(key=lambda item: -float(item.get("valor") or 0))
    return saida


def _concentracao_grupo(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Concentração somando CNPJs da mesma raiz (matriz e filiais)."""
    totais: dict[Any, float] = defaultdict(float)
    for linha in linhas:
        totais[linha.get("parlamentar_id")] += _valor(linha)

    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        raiz = _cnpj_raiz(linha)
        if raiz and _valor(linha) > 0:
            grupos[(linha.get("parlamentar_id"), raiz)].append(linha)

    saida = []
    for (pid, raiz), itens in grupos.items():
        cnpjs = {_cnpj(item) for item in itens if _cnpj(item)}
        total_grupo = sum(_valor(item) for item in itens)
        total_parlamentar = totais.get(pid) or 0
        participacao = total_grupo / total_parlamentar if total_parlamentar else 0
        if (
            len(cnpjs) < R.GRUPO_MIN_CNPJS
            or len(itens) < R.GRUPO_MIN_NOTAS
            or total_grupo < R.GRUPO_MIN_VALOR
            or participacao < R.GRUPO_MIN_PARTICIPACAO
        ):
            continue
        ref = itens[0]
        fornecedores = sorted(
            {_texto(item.get("fornecedor")) for item in itens if _texto(item.get("fornecedor"))}
        )
        dados = _base(ref)
        dados["cnpj"] = None
        dados["fornecedor"] = fornecedores[0] if fornecedores else "—"
        dados["cnpj_raiz"] = raiz
        saida.append(
            R.criar_indicio(
                regra="concentracao_grupo_economico",
                **dados,
                valor=total_grupo,
                despesas_ids=_ids(itens),
                descricao=(
                    "CNPJs do mesmo grupo econômico (mesma raiz) concentram "
                    "parcela relevante dos gastos do parlamentar no recorte."
                ),
                evidencia=(
                    f"{participacao:.0%} dos gastos ({R.brl(total_grupo)} de "
                    f"{R.brl(total_parlamentar)}) em {len(itens)} notas de "
                    f"{len(cnpjs)} CNPJs com raiz {raiz}: "
                    f"{', '.join(sorted(cnpjs))}. Fornecedores: "
                    f"{' | '.join(fornecedores) or '—'}."
                ),
            )
        )
    saida.sort(key=lambda item: -float(item.get("valor") or 0))
    return saida


def _documento_reapresentado(
    linhas: Sequence[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Mesmo documento, CNPJ e valor em datas diferentes."""
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        doc = _texto(linha.get("documento"))
        cnpj = _cnpj(linha)
        data = _como_data(_data(linha))
        valor = round(_valor(linha), 2)
        if (
            R.documento_util(doc)
            and cnpj
            and data
            and valor >= R.REAPRESENTADO_VALOR_MINIMO
        ):
            grupos[(doc, cnpj, valor)].append(linha)

    saida = []
    for (doc, _cnpj_valor, valor), itens in grupos.items():
        datas = sorted(
            {
                _como_data(item.get("data_documento"))
                for item in itens
                if _como_data(item.get("data_documento"))
            }
        )
        if len(datas) < 2:
            continue
        anos = {data.year for data in datas}
        parlamentares = {item.get("parlamentar_id") for item in itens}
        nomes = sorted(
            {
                _texto(item.get("parlamentar"))
                for item in itens
                if _texto(item.get("parlamentar"))
            }
        )
        ref = itens[0]
        total = sum(_valor(item) for item in itens)
        lista = ", ".join(R.data_br(data) for data in datas)
        dados = _base(ref)
        dados["data_documento"] = datas[-1]
        saida.append(
            R.criar_indicio(
                regra="documento_reapresentado",
                severidade="alta" if len(anos) > 1 or len(parlamentares) > 1 else "media",
                **dados,
                valor=total,
                despesas_ids=_ids(itens),
                descricao=(
                    "O mesmo documento fiscal, do mesmo fornecedor e com o mesmo "
                    "valor aparece em datas diferentes."
                ),
                evidencia=(
                    f"Documento {doc} em {len(datas)} datas ({lista}); "
                    f"{len(itens)} nota(s), {len(parlamentares)} parlamentar(es)"
                    + (f": {' | '.join(nomes)}" if nomes else "")
                    + f". Total {R.brl(total)}."
                ),
            )
        )
    saida.sort(key=lambda item: -float(item.get("valor") or 0))
    return saida


def _cnae_incompativel(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """CNAE principal do fornecedor destoa da categoria da despesa."""
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        cnae = _cnae(linha)
        if not cnae or _valor(linha) <= 0:
            continue
        grupos[
            (
                linha.get("parlamentar_id"),
                _cnpj(linha),
                _texto(linha.get("categoria")),
                _texto(linha.get("fornecedor")),
                cnae,
            )
        ].append(linha)

    saida = []
    for (_pid, _cnpj_valor, categoria, _fornecedor, cnae), itens in grupos.items():
        if not CNAE.incompativel(categoria, cnae):
            continue
        total = sum(_valor(item) for item in itens)
        if total < R.CNAE_VALOR_MINIMO:
            continue
        ref = itens[0]
        descricao_cnae = _cnae_descricao(ref)
        saida.append(
            R.criar_indicio(
                regra="cnae_incompativel",
                severidade="media" if total >= R.CNAE_VALOR_ALTO else "baixa",
                **_base(ref),
                valor=total,
                despesas_ids=_ids(itens),
                descricao=(
                    "A atividade principal cadastrada do fornecedor não "
                    "corresponde à categoria da despesa."
                ),
                evidencia=(
                    f"CNAE principal {cnae}"
                    + (f" ({descricao_cnae})" if descricao_cnae else "")
                    + f" não está entre as atividades esperadas para {categoria} "
                    f"({CNAE.descricao_esperada(categoria) or '—'}). "
                    f"{len(itens)} nota(s), {R.brl(total)}."
                ),
            )
        )
    saida.sort(key=lambda item: -float(item.get("valor") or 0))
    return saida


def _deslocamento_voo(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Notas do dia do voo em UF fora dos aeroportos do trecho."""
    voos: dict[tuple, set[str]] = defaultdict(set)
    for linha in linhas:
        data_voo = _data_voo(linha)
        trecho = _trecho(linha)
        if data_voo and trecho:
            voos[(linha.get("parlamentar_id"), data_voo)].add(trecho)
    if not voos:
        return []

    categorias_ignoradas = {
        "Passagens Aéreas",
        "Locomoção, Hospedagem e Alimentação",
    }
    por_dia: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        data = _como_data(linha.get("data_documento"))
        chave = (linha.get("parlamentar_id"), data)
        if (
            data
            and chave in voos
            and _texto(linha.get("categoria")) not in categorias_ignoradas
            and _valor(linha) > 0
        ):
            por_dia[chave].append(linha)

    saida = []
    for chave, itens in por_dia.items():
        ufs_voo: set[str] = set()
        for trecho in voos[chave]:
            ufs_voo |= R.ufs_do_trecho(trecho)
        if not ufs_voo:
            continue
        divergentes = [
            item
            for item in itens
            if _uf_fornecedor(item) and _uf_fornecedor(item) not in ufs_voo
        ]
        if not divergentes:
            continue
        total = sum(_valor(item) for item in divergentes)
        if total < R.VOO_VALOR_MINIMO:
            continue
        ufs = sorted({_uf_fornecedor(item) for item in divergentes})
        fornecedores = sorted(
            {
                _texto(item.get("fornecedor")) or "—"
                for item in divergentes
            }
        )
        ref = divergentes[0]
        dados = _base(ref)
        dados["cnpj"] = None
        dados["cnpj_raiz"] = None
        dados["fornecedor_cnae"] = None
        dados["fornecedor_cnae_descricao"] = None
        dados["fornecedor"] = " | ".join(fornecedores)
        dados["data_documento"] = chave[1]
        trechos = " | ".join(sorted(voos[chave]))
        saida.append(
            R.criar_indicio(
                regra="deslocamento_voo",
                severidade=(
                    "alta"
                    if len(ufs) >= 2 or total >= R.VOO_VALOR_ALTO
                    else "media"
                ),
                **dados,
                valor=total,
                despesas_ids=_ids(divergentes),
                descricao=(
                    "No dia do voo, há notas para fornecedores com sede em UF que "
                    "não é a de origem nem a de destino do trecho."
                ),
                evidencia=(
                    f"Voo(s) {trechos} em {R.data_br(chave[1])}; "
                    f"{len(divergentes)} nota(s) de fornecedores com sede em "
                    f"{', '.join(ufs)}: {' | '.join(fornecedores)}. "
                    f"Total {R.brl(total)}."
                ),
            )
        )
    saida.sort(key=lambda item: -float(item.get("valor") or 0))
    return saida


def _passageiro_recorrente(
    linhas: Sequence[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Mesmo passageiro (nome diferente do parlamentar) em várias notas."""
    grupos: dict[tuple[Any, str], dict[str, Any]] = {}
    por_passageiro: dict[str, set[Any]] = defaultdict(set)
    for linha in linhas:
        passageiro = _texto(linha.get("passageiro"))
        tokens = R.tokens_nome(passageiro)
        if not tokens:
            continue
        nome_chave = " ".join(tokens)
        pid = linha.get("parlamentar_id")
        por_passageiro[nome_chave].add(pid)
        if _valor(linha) <= 0:
            continue
        if R.passageiro_do_parlamentar(
            linha.get("parlamentar"), passageiro, linha.get("nome_civil")
        ):
            continue
        grupo = grupos.setdefault(
            (pid, nome_chave),
            {
                "base": linha,
                "passageiro": passageiro,
                "itens": [],
                "fornecedores": set(),
                "categorias": set(),
            },
        )
        grupo["itens"].append(linha)
        fornecedor = _texto(linha.get("fornecedor"))
        if fornecedor:
            grupo["fornecedores"].add(fornecedor)
        categoria = _texto(linha.get("categoria"))
        if categoria:
            grupo["categorias"].add(categoria)

    saida = []
    for (_pid, nome_chave), grupo in grupos.items():
        itens = grupo["itens"]
        notas = len(itens)
        total = round(sum(_valor(item) for item in itens), 2)
        if notas < R.PASSAGEIRO_MIN_NOTAS or total < R.PASSAGEIRO_VALOR_MINIMO:
            continue
        datas = [
            _como_data(item.get("data_documento"))
            for item in itens
            if _como_data(item.get("data_documento"))
        ]
        primeira = min(datas) if datas else None
        ultima = max(datas) if datas else None
        compartilhado = len(por_passageiro.get(nome_chave, set())) > 1
        severidade = (
            "alta"
            if compartilhado
            or (
                notas >= R.PASSAGEIRO_ALTO_NOTAS
                and total >= R.PASSAGEIRO_ALTO_VALOR
            )
            else "media"
        )
        ref = grupo["base"]
        dados = _base(ref)
        dados["cnpj"] = None
        dados["cnpj_raiz"] = None
        dados["fornecedor_cnae"] = None
        dados["fornecedor_cnae_descricao"] = None
        dados["fornecedor"] = " | ".join(sorted(grupo["fornecedores"])) or "—"
        dados["data_documento"] = primeira
        complemento = (
            f" O mesmo nome aparece em notas de "
            f"{len(por_passageiro.get(nome_chave, set()))} parlamentares."
            if compartilhado
            else ""
        )
        saida.append(
            R.criar_indicio(
                regra="passageiro_recorrente",
                severidade=severidade,
                confianca="nome",
                **dados,
                valor=total,
                despesas_ids=_ids(itens),
                descricao=(
                    "O mesmo passageiro, com nome diferente do parlamentar, "
                    "aparece em várias passagens pagas pelo gabinete. Pode ser "
                    "assessor ou convidado; conferir autorização e vínculo."
                ),
                evidencia=(
                    f"Passageiro “{grupo['passageiro']}” em {notas} nota(s) de "
                    f"{R.brl(total)}, entre {R.data_br(primeira)} e "
                    f"{R.data_br(ultima)}; fornecedores: {dados['fornecedor']}. "
                    "Só o nome foi comparado, de forma aproximada; homônimo ou "
                    f"abreviação é possível.{complemento}"
                ),
            )
        )
    saida.sort(key=lambda item: -float(item.get("valor") or 0))
    return saida


def _glosa_recorrente(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Taxa de glosa do fornecedor acima do padrão da categoria (Câmara)."""
    base = [
        linha
        for linha in linhas
        if _texto(linha.get("fonte")) == "camara" and _valor_face(linha) > 0
    ]
    if not base:
        return []

    categorias: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for linha in base:
        categoria = _texto(linha.get("categoria")) or "—"
        categorias[categoria][0] += _glosa(linha)
        categorias[categoria][1] += _valor_face(linha)

    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in base:
        cnpj = _cnpj(linha)
        if cnpj:
            grupos[
                (
                    linha.get("parlamentar_id"),
                    cnpj,
                    _texto(linha.get("categoria")),
                    _texto(linha.get("fornecedor")),
                )
            ].append(linha)

    saida = []
    for (_pid, _cnpj_valor, categoria, _fornecedor), itens in grupos.items():
        face = sum(_valor_face(item) for item in itens)
        if face <= 0:
            continue
        glosado = sum(_glosa(item) for item in itens)
        glosadas = sum(1 for item in itens if _glosa(item) > 0)
        if (
            len(itens) < R.GLOSA_RECORRENTE_MIN_NOTAS
            or glosadas < R.GLOSA_RECORRENTE_MIN_GLOSADAS
            or glosado < R.GLOSA_RECORRENTE_VALOR_MINIMO
        ):
            continue
        taxa = glosado / face
        glosado_categoria, face_categoria = categorias.get(categoria, [0.0, 0.0])
        taxa_categoria = glosado_categoria / face_categoria if face_categoria else 0.0
        if (
            taxa < R.GLOSA_RECORRENTE_TAXA_MINIMA
            or taxa < taxa_categoria + R.GLOSA_RECORRENTE_DIFERENCA
        ):
            continue
        ref = itens[0]
        dados = _base(ref)
        dados["valor_documento"] = round(face, 2)
        dados["valor_glosa"] = round(glosado, 2)
        saida.append(
            R.criar_indicio(
                regra="glosa_recorrente",
                severidade=(
                    "alta"
                    if taxa >= R.GLOSA_RECORRENTE_SEVERIDADE_ALTA_TAXA
                    and glosado >= R.GLOSA_RECORRENTE_SEVERIDADE_ALTA_VALOR
                    else "media"
                ),
                **dados,
                valor=glosado,
                valor_restituido=round(face - glosado, 2),
                despesas_ids=_ids(itens),
                descricao=(
                    "O mesmo fornecedor tem glosa recorrente e acima do padrão "
                    "da categoria no recorte."
                ),
                evidencia=(
                    f"{glosadas} de {len(itens)} notas com glosa; taxa de "
                    f"{taxa:.1%} contra {taxa_categoria:.1%} da categoria "
                    f"{categoria}. Glosado {R.brl(glosado)} de {R.brl(face)}."
                ),
            )
        )
    saida.sort(key=lambda item: -float(item.get("valor") or 0))
    return saida


def _salto_de_gasto(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Salto de gasto em uma categoria em relação aos meses anteriores."""
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        if _valor(linha) <= 0:
            continue
        ano = linha.get("ano")
        mes = linha.get("mes")
        data = _como_data(linha.get("data_documento"))
        if not ano or not mes:
            if data:
                ano, mes = data.year, data.month
            else:
                continue
        try:
            ano_int, mes_int = int(ano), int(mes)
        except (TypeError, ValueError):
            continue
        grupos[(linha.get("parlamentar_id"), _texto(linha.get("categoria")), ano_int, mes_int)].append(linha)

    por_parlamentar_categoria: dict[tuple, list[tuple[int, int, list[dict[str, Any]]]]] = defaultdict(list)
    for (pid, categoria, ano, mes), itens in grupos.items():
        por_parlamentar_categoria[(pid, categoria)].append((ano, mes, itens))

    saida = []
    for (pid, categoria), meses in por_parlamentar_categoria.items():
        meses.sort(key=lambda item: (item[0], item[1]))
        historico: list[float] = []
        for ano, mes, itens in meses:
            total = sum(_valor(item) for item in itens)
            anteriores = historico[-3:]
            if len(anteriores) >= R.SALTO_MESES_MINIMOS:
                media = sum(anteriores) / len(anteriores)
                if (
                    media > 0
                    and total >= media * R.SALTO_FATOR
                    and total >= R.SALTO_VALOR_MINIMO
                ):
                    fator = total / media
                    severidade = (
                        "alta"
                        if fator >= R.SALTO_SEVERIDADE_ALTA_FATOR
                        or total >= R.SALTO_SEVERIDADE_ALTA_VALOR
                        else "media"
                    )
                    ref = itens[0]
                    dados = _base(ref)
                    dados["fornecedor"] = "—"
                    dados["cnpj"] = None
                    dados["cnpj_raiz"] = None
                    dados["fornecedor_cnae"] = None
                    dados["fornecedor_cnae_descricao"] = None
                    dados["ano"] = ano
                    dados["mes"] = mes
                    dados["data_documento"] = None
                    saida.append(
                        R.criar_indicio(
                            regra="salto_de_gasto",
                            severidade=severidade,
                            **dados,
                            valor=total,
                            despesas_ids=_ids(itens),
                            descricao=(
                                "O gasto do parlamentar em uma categoria, em um "
                                "mês, salta para o dobro ou mais da média dos "
                                "meses anteriores."
                            ),
                            evidencia=(
                                f"{categoria} em {mes:02d}/{ano}: {R.brl(total)} "
                                f"contra média anterior de {R.brl(media)} "
                                f"({fator:.1f}x) em "
                                f"{len(anteriores)} mês(es)."
                            ),
                        )
                    )
            historico.append(total)
    saida.sort(key=lambda item: -float(item.get("valor") or 0))
    return saida


def _nomes_parecidos(a: Any, b: Any) -> bool:
    return R.nomes_parecidos(a, b)


def _socio_parlamentar(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    from src.utils.text import normalize_key, parse_date

    todos_parlamentares = {
        _texto(item.get("parlamentar")): item.get("parlamentar_id")
        for item in linhas
        if _texto(item.get("parlamentar"))
    }
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        cnpj = _cnpj(linha)
        if cnpj and _valor(linha) > 0:
            grupos[(linha.get("parlamentar_id"), cnpj)].append(linha)

    saida = []
    vistos: set[tuple[int, str]] = set()
    for (pid, cnpj), itens in grupos.items():
        ref = itens[0]
        socios = None
        for item in itens:
            if item.get("fornecedor_socios"):
                socios = item.get("fornecedor_socios")
                break
        if not socios:
            continue
        for socio in socios:
            nome_socio = socio.get("nome") if isinstance(socio, dict) else str(socio)
            qualificacao = socio.get("qualificacao") if isinstance(socio, dict) else ""
            achado: tuple[str, str] | None = None
            # O nome do próprio parlamentar da nota vale sempre; para os
            # demais, só nomes completos com três ou mais tokens.
            for nome_parl, parl_id in todos_parlamentares.items():
                if int(parl_id or 0) == int(pid or 0) and _nomes_parecidos(
                    nome_socio, nome_parl
                ):
                    achado = (nome_parl, "alta")
                    break
            if achado is None:
                for nome_parl, parl_id in todos_parlamentares.items():
                    if int(parl_id or 0) == int(pid or 0):
                        continue
                    if len(R.tokens_nome(nome_parl)) >= 3 and _nomes_parecidos(
                        nome_socio, nome_parl
                    ):
                        achado = (nome_parl, "media")
                        break
            if achado is None:
                continue
            nome_parl, severidade = achado
            chave = (int(pid or 0), cnpj)
            if chave in vistos:
                continue
            vistos.add(chave)
            saida.append(
                R.criar_indicio(
                    regra="socio_parlamentar",
                    severidade=severidade,
                    **_base(ref),
                    valor=0.0,
                    despesas_ids=_ids(itens),
                    descricao=(
                        "Um sócio do fornecedor tem nome semelhante ao de um "
                        "parlamentar. Homônimo é comum; conferir CPF e vínculo."
                    ),
                    evidencia=(
                        f"Sócio “{nome_socio}” ({qualificacao or 'sócio'}) do CNPJ "
                        f"{cnpj} coincide com o parlamentar “{nome_parl}”. "
                        "Conferir CPF e vínculo antes de qualquer conclusão."
                    ),
                )
            )
            break
    saida.sort(key=lambda item: str(item.get("parlamentar") or ""))
    return saida


def _socio_sancionado(
    linhas: Sequence[dict[str, Any]],
    *,
    sancoes: Sequence[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    from src.utils.text import parse_date

    if not sancoes:
        return []
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        cnpj = _cnpj(linha)
        if cnpj and _valor(linha) > 0:
            grupos[(linha.get("parlamentar_id"), cnpj)].append(linha)

    # Índice por pares de tokens para não cruzar cada sócio com todas as
    # pessoas sancionadas.
    indice: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for bruto in sancoes:
        if str(bruto.get("tipo_pessoa") or "F").upper() != "F":
            continue
        tokens = R.tokens_nome(bruto.get("nome"))
        if len(tokens) < 2:
            continue
        sancao = dict(bruto)
        sancao["_tokens"] = tokens
        for posicao in range(len(tokens) - 1):
            indice.setdefault(tokens[posicao : posicao + 2], []).append(sancao)

    saida: list[dict[str, Any]] = []
    vistos: set[tuple[int, str, str]] = set()
    for (pid, cnpj), itens in grupos.items():
        ref = itens[0]
        socios = None
        for item in itens:
            if item.get("fornecedor_socios"):
                socios = item.get("fornecedor_socios")
                break
        if not socios:
            continue
        datas = [
            _como_data(item.get("data_documento"))
            for item in itens
            if _como_data(item.get("data_documento"))
        ]
        primeira = min(datas) if datas else None
        ultima = max(datas) if datas else None
        for socio in socios:
            nome_socio = socio.get("nome") if isinstance(socio, dict) else str(socio)
            qualificacao = socio.get("qualificacao") if isinstance(socio, dict) else ""
            tokens = R.tokens_nome(nome_socio)
            if len(tokens) < 2:
                continue
            candidatos: dict[int, dict[str, Any]] = {}
            for posicao in range(len(tokens) - 1):
                for sancao in indice.get(tokens[posicao : posicao + 2], ()):
                    candidatos[id(sancao)] = sancao
            achados = [
                sancao
                for sancao in candidatos.values()
                if tokens == sancao["_tokens"]
            ]
            if not achados:
                continue
            ativa = None
            historica = None
            for sancao in achados:
                inicio = parse_date(sancao.get("inicio"))
                fim = parse_date(sancao.get("fim"))
                if inicio and ultima and inicio > ultima:
                    continue
                if fim and primeira and fim < primeira:
                    historica = historica or sancao
                    continue
                ativa = sancao
                break
            sancao = ativa or historica
            if sancao is None:
                # Sanção posterior às notas não fundamenta indício no recorte.
                continue
            chave = (int(pid or 0), cnpj, " ".join(tokens))
            if chave in vistos:
                continue
            vistos.add(chave)
            # A identidade nunca é confirmada: o CPF do sócio não é usado.
            # Severidade sempre média e selo de confiança por nome.
            saida.append(
                R.criar_indicio(
                    regra="socio_sancionado",
                    severidade="media",
                    confianca="nome",
                    **_base(ref),
                    valor=0.0,
                    despesas_ids=_ids(itens),
                    descricao=(
                        "Um sócio do fornecedor tem nome igual ao de pessoa "
                        "física sancionada. A identidade não foi confirmada: "
                        "só o nome foi comparado."
                    ),
                    evidencia=(
                        f"Sócio “{nome_socio}” ({qualificacao or 'sócio'}) do "
                        f"CNPJ {cnpj} tem nome igual ao de pessoa sancionada no "
                        f"{sancao.get('fonte') or 'CEIS/CNEP'}: "
                        f"{sancao.get('categoria') or '—'} "
                        f"({sancao.get('orgao') or '—'}), de "
                        f"{sancao.get('inicio') or '—'} a "
                        f"{sancao.get('fim') or 'indeterminado'}. O CPF do "
                        "sócio não é comparado; homônimo é possível. Conferir "
                        "CPF, identidade e vínculo antes de qualquer conclusão."
                    ),
                )
            )
    saida.sort(key=lambda item: str(item.get("parlamentar") or ""))
    return saida


def _fornecedor_sancionado(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    from src.utils.text import parse_date

    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        cnpj = _cnpj(linha)
        if cnpj and _valor(linha) > 0:
            grupos[(linha.get("parlamentar_id"), cnpj)].append(linha)

    saida = []
    vistos: set[tuple[int, str]] = set()
    for (pid, cnpj), itens in grupos.items():
        ref = itens[0]
        sancoes = None
        for item in itens:
            if item.get("fornecedor_sancoes"):
                sancoes = item.get("fornecedor_sancoes")
                break
        if not sancoes:
            continue
        primeira = min((_como_data(i.get("data_documento")) for i in itens if _como_data(i.get("data_documento"))), default=None)
        ultima = max((_como_data(i.get("data_documento")) for i in itens if _como_data(i.get("data_documento"))), default=None)
        ativa = None
        historica = None
        for sancao in sancoes:
            inicio = parse_date(sancao.get("inicio")) if isinstance(sancao, dict) else None
            fim = parse_date(sancao.get("fim")) if isinstance(sancao, dict) else None
            if inicio and ultima and inicio > ultima:
                # Sanção posterior às notas: não fundamenta indício no recorte.
                continue
            if fim and primeira and fim < primeira:
                historica = historica or sancao
                continue
            ativa = sancao
            break
        if ativa is not None:
            sancao_ativa = ativa
            severidade = "alta"
            descricao = (
                "O fornecedor tem sanção pública registrada com vigência no "
                "período da nota."
            )
        elif historica is not None:
            sancao_ativa = historica
            severidade = "media"
            descricao = (
                "O fornecedor tem sanção pública registrada que terminou antes "
                "das notas do recorte (histórico). Conferir a vigência."
            )
        else:
            continue
        chave = (int(pid or 0), cnpj)
        if chave in vistos:
            continue
        vistos.add(chave)
        tipo = sancao_ativa.get("tipo") if isinstance(sancao_ativa, dict) else str(sancao_ativa)
        fonte = sancao_ativa.get("fonte") if isinstance(sancao_ativa, dict) else ""
        orgao = sancao_ativa.get("orgao") if isinstance(sancao_ativa, dict) else ""
        inicio = sancao_ativa.get("inicio") if isinstance(sancao_ativa, dict) else ""
        fim = sancao_ativa.get("fim") if isinstance(sancao_ativa, dict) else ""
        motivo = sancao_ativa.get("motivo") if isinstance(sancao_ativa, dict) else ""
        saida.append(
            R.criar_indicio(
                regra="fornecedor_sancionado",
                severidade=severidade,
                **_base(ref),
                valor=0.0,
                despesas_ids=_ids(itens),
                descricao=descricao,
                evidencia=(
                    f"Sanção {tipo or '—'} ({fonte or 'CEIS/CNEP'}; "
                    f"{orgao or '—'}) de {inicio or '—'} a "
                    f"{fim or 'indeterminado'}. Motivo: {motivo or '—'}."
                ),
            )
        )
    saida.sort(key=lambda item: str(item.get("parlamentar") or ""))
    return saida


def _socio_compartilhado(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    from src.utils.text import normalize_key

    todos_parlamentares = {
        _texto(item.get("parlamentar")): item.get("parlamentar_id")
        for item in linhas
        if _texto(item.get("parlamentar"))
    }
    grupos: dict[tuple, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        cnpj = _cnpj(linha)
        if cnpj and _valor(linha) > 0:
            grupos[(linha.get("parlamentar_id"), cnpj)].append(linha)

    mapa: dict[str, dict[str, Any]] = {}
    for (pid, cnpj), itens in grupos.items():
        socios = None
        for item in itens:
            if item.get("fornecedor_socios"):
                socios = item.get("fornecedor_socios")
                break
        if not socios:
            continue
        for socio in socios:
            nome = socio.get("nome") if isinstance(socio, dict) else str(socio)
            if not nome:
                continue
            chave = normalize_key(nome)
            entrada = mapa.setdefault(
                chave,
                {"nome": nome, "qualificacao": (socio.get("qualificacao") if isinstance(socio, dict) else ""), "cnpjs": set(), "parlamentares": set(), "ref": itens[0]},
            )
            entrada["cnpjs"].add(cnpj)
            entrada["parlamentares"].add(int(pid or 0))

    saida = []
    for entrada in mapa.values():
        if len(entrada["cnpjs"]) < R.VINCULO_MIN_FORNECEDORES:
            continue
        ref = entrada["ref"]
        parlamentares = len(entrada["parlamentares"])
        severidade = "alta" if (len(entrada["cnpjs"]) >= 3 or parlamentares >= R.VINCULO_MIN_PARLAMENTARES) else "media"
        dados = _base(ref)
        dados["cnpj"] = None
        saida.append(
            R.criar_indicio(
                regra="socio_compartilhado",
                severidade=severidade,
                **dados,
                valor=0.0,
                despesas_ids=_ids([linha for linha in linhas if _cnpj(linha) in entrada["cnpjs"]]),
                descricao="O mesmo sócio aparece no quadro societário de dois ou mais fornecedores do recorte.",
                evidencia=(
                    f"Sócio “{entrada['nome']}” ({entrada['qualificacao'] or 'sócio'}) em "
                    f"{len(entrada['cnpjs'])} CNPJs ({', '.join(sorted(entrada['cnpjs']))}) usados por "
                    f"{parlamentares} parlamentar(es)."
                ),
            )
        )
    saida.sort(key=lambda item: -float(item.get("valor") or 0))
    return saida


def _atributo_compartilhado_local(
    linhas: Sequence[dict[str, Any]],
    getter,
    regra: str,
    rotulo: str,
) -> list[dict[str, Any]]:
    grupos: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        if _valor(linha) <= 0:
            continue
        attr = getter(linha)
        if not attr:
            continue
        cnpj = _cnpj(linha)
        if not cnpj:
            continue
        grupos[attr].append(linha)

    saida = []
    for attr, itens in grupos.items():
        cnpjs = {_cnpj(i) for i in itens}
        if len(cnpjs) < R.VINCULO_MIN_FORNECEDORES:
            continue
        ref = itens[0]
        severidade = "alta" if len(cnpjs) >= 3 else "media"
        saida.append(
            R.criar_indicio(
                regra=regra,
                severidade=severidade,
                **_base(ref),
                valor=0.0,
                despesas_ids=_ids(itens),
                descricao=f"Dois ou mais CNPJs distintos compartilham o mesmo {rotulo.lower()} no recorte.",
                evidencia=f"{len(cnpjs)} CNPJs com {rotulo.lower()} “{attr}”: {', '.join(sorted(cnpjs))}.",
            )
        )
    saida.sort(key=lambda item: str(item.get("parlamentar") or ""))
    return saida


def _endereco_compartilhado(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    from src.utils.text import normalize_key

    def getter(linha):
        attr = _endereco_fornecedor(linha)
        return normalize_key(attr) if attr else ""

    # preserve original for evidence
    original: dict[str, str] = {}
    for linha in linhas:
        attr = _endereco_fornecedor(linha)
        if attr:
            original[normalize_key(attr)] = attr

    grupos: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        if _valor(linha) <= 0:
            continue
        attr = _endereco_fornecedor(linha)
        if not attr:
            continue
        if not _cnpj(linha):
            continue
        grupos[normalize_key(attr)].append(linha)

    saida = []
    for chave, itens in grupos.items():
        cnpjs = {_cnpj(i) for i in itens}
        if len(cnpjs) < R.VINCULO_MIN_FORNECEDORES:
            continue
        ref = itens[0]
        attr = original.get(chave, chave)
        severidade = "alta" if len(cnpjs) >= 3 else "media"
        saida.append(
            R.criar_indicio(
                regra="endereco_compartilhado",
                severidade=severidade,
                **_base(ref),
                valor=0.0,
                despesas_ids=_ids(itens),
                descricao="Dois ou mais CNPJs distintos compartilham o mesmo endereço no recorte.",
                evidencia=f"{len(cnpjs)} CNPJs com endereço “{attr}”: {', '.join(sorted(cnpjs))}.",
            )
        )
    saida.sort(key=lambda item: str(item.get("parlamentar") or ""))
    return saida


def _telefone_compartilhado(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    return _atributo_compartilhado_local(linhas, _telefone_fornecedor, "telefone_compartilhado", "Telefone")


def _email_compartilhado(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    return _atributo_compartilhado_local(linhas, _email_fornecedor, "email_compartilhado", "E-mail")


def _capital_baixo_volume_alto(linhas: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    grupos: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        if _valor(linha) <= 0:
            continue
        cnpj = _cnpj(linha)
        if not cnpj:
            continue
        if _capital_fornecedor(linha) <= 0 or _capital_fornecedor(linha) >= R.CAPITAL_BAIXO_LIMITE:
            continue
        grupos[cnpj].append(linha)

    saida = []
    for cnpj, itens in grupos.items():
        total = sum(_valor(i) for i in itens)
        if total < R.CAPITAL_BAIXO_VOLUME_MINIMO:
            continue
        ref = itens[0]
        capital = _capital_fornecedor(ref)
        saida.append(
            R.criar_indicio(
                regra="capital_baixo_volume_alto",
                severidade="baixa",
                **_base(ref),
                valor=total,
                despesas_ids=_ids(itens),
                descricao="Fornecedor com capital social baixo frente ao volume recebido no recorte.",
                evidencia=(
                    f"Capital social de {R.brl(capital)} e {len(itens)} nota(s) "
                    f"totalizando {R.brl(total)}."
                ),
            )
        )
    saida.sort(key=lambda item: -float(item.get("valor") or 0))
    return saida


def _sobrepreco(
    linhas: Sequence[dict[str, Any]],
    *,
    precos: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    import statistics

    from src.services import precos as P

    grupos: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        if _valor(linha) <= 0:
            continue
        chave = (_texto(linha.get("categoria")), _texto(linha.get("uf")))
        grupos[chave].append(linha)

    medianas: dict[tuple[str, str], float] = {}
    for chave, itens in grupos.items():
        valores = [_valor(i) for i in itens]
        if len(valores) >= R.SOBREPRECO_AMOSTRA_MINIMA:
            try:
                medianas[chave] = float(statistics.median(valores))
            except statistics.StatisticsError:
                medianas[chave] = 0.0

    saida = []
    vistos: set[int] = set()
    for linha in linhas:
        valor = _valor(linha)
        if valor < R.SOBREPRECO_VALOR_MINIMO:
            continue
        chave = (_texto(linha.get("categoria")), _texto(linha.get("uf")))
        mediana = medianas.get(chave, 0.0)
        if mediana <= 0:
            continue
        fator = valor / mediana
        if fator < R.SOBREPRECO_FATOR_MEDIO:
            continue
        did = linha.get("despesa_id") or linha.get("id")
        if did in vistos:
            continue
        vistos.add(did)
        severidade = "alta" if fator >= R.SOBREPRECO_FATOR_ALTO else "media"
        indicio = R.criar_indicio(
            regra="sobrepreco",
            severidade=severidade,
            **_base(linha),
            valor=valor,
            descricao="O valor da nota está muito acima da mediana dos gastos da mesma categoria na mesma UF.",
            evidencia=(
                f"{R.brl(valor)} contra mediana de {R.brl(mediana)} ({fator:.1f}x) "
                f"em {len(grupos[chave])} notas da categoria "
                f"“{chave[0]}” na UF {chave[1]}."
            ),
        )
        saida.append(P.aplicar_referencia(indicio, (precos or {}).get(chave[0])))
    saida.sort(key=lambda item: -float(item.get("valor") or 0))
    return saida[:200]


def _fornecedores_compartilhados(
    linhas: Sequence[dict[str, Any]]
) -> list[dict[str, Any]]:
    grupos: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for linha in linhas:
        cnpj = _cnpj(linha)
        if cnpj:
            grupos[cnpj].append(linha)

    saida = []
    for cnpj, itens in grupos.items():
        parlamentares = {item.get("parlamentar_id") for item in itens}
        if len(parlamentares) < R.FORNECEDOR_COMPARTILHADO_MIN_PARLAMENTARES:
            continue
        if len(itens) < R.FORNECEDOR_COMPARTILHADO_MIN_NOTAS:
            continue
        nomes = sorted(
            {_texto(item.get("parlamentar")) for item in itens if _texto(item.get("parlamentar"))}
        )
        fontes = sorted({_texto(item.get("fonte")) for item in itens if _texto(item.get("fonte"))})
        saida.append(
            {
                "cnpj_cpf_fornecedor": cnpj,
                "cnpj_fmt": R.cnpj_cpf(cnpj),
                "fornecedor": _texto(itens[0].get("fornecedor")) or "—",
                "parlamentares": len(parlamentares),
                "notas": len(itens),
                "total": round(sum(_valor(item) for item in itens), 2),
                "fontes": " + ".join(fontes) or "—",
                "nomes": " | ".join(nomes),
            }
        )
    saida.sort(key=lambda r: (-r["parlamentares"], -r["total"]))
    return saida


def _cobertura(linhas: Sequence[dict[str, Any]]) -> dict[str, int]:
    cnpjs = {_cnpj(linha) for linha in linhas if _cnpj(linha)}
    com_uf = {
        _cnpj(linha)
        for linha in linhas
        if _cnpj(linha) and _uf_fornecedor(linha)
    }
    com_abertura = {
        _cnpj(linha)
        for linha in linhas
        if _cnpj(linha) and _abertura_fornecedor(linha)
    }
    return {
        "total": len(cnpjs),
        "com_uf": len(com_uf),
        "com_abertura": len(com_abertura),
        "conhecidos": len(com_uf | com_abertura),
    }


def analisar_linhas(
    linhas: Sequence[dict[str, Any]],
    *,
    ano: int | None = None,
    mes: int | None = None,
    fonte: str | None = None,
    categoria: str | None = None,
    partido: str | None = None,
    uf: str | None = None,
    parlamentar_id: int | None = None,
    fornecedor: str | None = None,
    valor_min: float | None = None,
    severidade: str | None = None,
    regra: str | None = None,
    limite: int = R.LIMITE_INDICIOS,
    precos: dict[str, dict[str, Any]] | None = None,
    sancoes: Sequence[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    filtros = {
        "ano": ano,
        "mes": mes,
        "fonte": fonte,
        "categoria": categoria,
        "partido": partido,
        "uf": uf,
        "parlamentar_id": parlamentar_id,
        "fornecedor": fornecedor,
        "valor_min": valor_min,
        "severidade": severidade,
        "regra": regra,
    }
    recorte = filtrar_linhas(
        linhas,
        ano=ano,
        mes=mes,
        fonte=fonte,
        categoria=categoria,
        partido=partido,
        uf=uf,
        parlamentar_id=parlamentar_id,
        fornecedor=fornecedor,
        valor_min=valor_min,
    )
    # `documento_entre_parlamentares` e `passageiro_recorrente` comparam
    # perfis. No recorte de um parlamentar, usa-se a base sem esse filtro e o
    # resultado é reduzido ao perfil pedido.
    recorte_cruzado = recorte
    if parlamentar_id:
        recorte_cruzado = filtrar_linhas(
            linhas,
            ano=ano,
            mes=mes,
            fonte=fonte,
            categoria=categoria,
            partido=partido,
            uf=uf,
            parlamentar_id=None,
            fornecedor=fornecedor,
            valor_min=valor_min,
        )

    indicios: list[dict[str, Any]] = []
    for detector in (
        _duplicados,
        _documento_entre_parlamentares,
        _mesmo_dia,
        _documento_divergente,
        _duplicidade_semelhante,
        _fracionamento,
        _deslocamento,
        _recem_aberto,
        _fornecedor_situacao_irregular,
        _atipicos,
        _concentracao,
        _recorrencia,
        _documentacao_ausente,
        _fornecedor_sem_cnpj,
        _glosa_elevada,
        _concentracao_grupo,
        _documento_reapresentado,
        _cnae_incompativel,
        _deslocamento_voo,
        _passageiro_recorrente,
        _glosa_recorrente,
        _salto_de_gasto,
        _socio_parlamentar,
        _socio_sancionado,
        _fornecedor_sancionado,
        _socio_compartilhado,
        _endereco_compartilhado,
        _telefone_compartilhado,
        _email_compartilhado,
        _capital_baixo_volume_alto,
        _sobrepreco,
    ):
        if parlamentar_id and detector in (
            _documento_entre_parlamentares,
            _passageiro_recorrente,
        ):
            continue
        if detector is _sobrepreco:
            indicios.extend(detector(recorte, precos=precos))
        elif detector is _socio_sancionado:
            indicios.extend(detector(recorte, sancoes=sancoes))
        else:
            indicios.extend(detector(recorte))

    if parlamentar_id:
        for detector in (_documento_entre_parlamentares, _passageiro_recorrente):
            indicios.extend(
                item
                for item in detector(recorte_cruzado)
                if item.get("parlamentar_id") == parlamentar_id
            )

    fornecedores = _fornecedores_compartilhados(recorte)
    indicios = R.filtrar_indicios(indicios, severidade=severidade, regra=regra)
    relatorio = R.consolidar(
        indicios,
        fornecedores,
        despesas_analisadas=len(recorte),
        valor_analisado=sum(_valor(item) for item in recorte),
        valor_glosado=sum(_glosa(item) for item in recorte),
        notas_com_glosa=sum(1 for item in recorte if _glosa(item) > 0),
        notas_glosa_informada=sum(1 for item in recorte if _glosa_opt(item) is not None),
        valor_documento=sum(_valor_face(item) for item in recorte),
        filtros=R.descrever_filtros(filtros),
        limite=limite,
        cobertura=_cobertura(recorte),
    )
    try:
        from src.audit import scoring as SC

        # agregados por parlamentar
        agregados: dict[Any, dict[str, Any]] = {}
        totais: dict[Any, float] = {}
        maxshares: dict[Any, float] = {}
        for item in recorte:
            pid = item.get("parlamentar_id")
            totais[pid] = totais.get(pid, 0.0) + _valor(item)
        por_pid_cnpj: dict[tuple, float] = {}
        for item in recorte:
            pid = item.get("parlamentar_id")
            cnpj = _cnpj(item)
            por_pid_cnpj[(pid, cnpj)] = por_pid_cnpj.get((pid, cnpj), 0.0) + _valor(item)
        for (pid, cnpj), v in por_pid_cnpj.items():
            if pid not in totais or not totais[pid]:
                continue
            share = v / totais[pid]
            if share > maxshares.get(pid, 0.0):
                maxshares[pid] = share
        grupos: dict[Any, list[dict[str, Any]]] = defaultdict(list)
        for item in recorte:
            grupos[item.get("parlamentar_id")].append(item)
        for pid, itens in grupos.items():
            glosado = sum(_glosa(i) for i in itens)
            face = sum(_valor_face(i) for i in itens)
            agregados[pid] = {
                "total": sum(_valor(i) for i in itens),
                "notas": len(itens),
                "glosado": glosado,
                "face": face,
                "fornecedores_distintos": len({_cnpj(i) for i in itens if _cnpj(i)}),
                "max_share": maxshares.get(pid, 0.0),
            }
        despesas_por_parl: dict[Any, list[dict[str, Any]]] = {
            pid: list(itens) for pid, itens in grupos.items()
        }
        relatorio["scores_parlamentares"] = SC.calcular_scores_parlamentares(
            relatorio,
            despesas_por_parlamentar=despesas_por_parl,
            agregados_por_parlamentar=agregados,
        )
        relatorio["anomalias_notas"] = SC.anomalia_notas(recorte, relatorio.get("indicios") or [])
    except Exception:  # noqa: BLE001
        relatorio["scores_parlamentares"] = []
        relatorio["anomalias_notas"] = {}
    return relatorio
