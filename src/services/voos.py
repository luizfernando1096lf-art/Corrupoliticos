"""Extração dos dados de voo publicados pelas duas casas legislativas.

As fontes oficiais publicam os dados do bilhete em formatos diferentes:

* o Senado inclui, no CSV da CEAPS, a coluna ``DETALHAMENTO`` com companhia,
  localizador, passageiro(s), voo, trecho e data de embarque;
* a Câmara inclui, no CSV anual da cota, ``txtPassageiro`` e ``txtTrecho``
  (além de ``urlDocumento`` quando o comprovante foi publicado).

Este módulo converte esses textos em campos estruturados. Nada é inferido: se
a fonte não publicou o dado, o campo fica vazio.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from typing import Any, Iterable

from src.utils.text import (
    clean_text,
    normalize_documento,
    normalize_key,
    parse_date,
    strip_accents,
    truncate,
)

# Limites iguais aos das colunas do banco.
_LIMITE_PASSAGEIRO = 255
_LIMITE_TRECHO = 255
_LIMITE_VOO = 160
_LIMITE_LOCALIZADOR = 80
_LIMITE_DETALHE = 4000

# A Câmara usa estes valores quando a nota não tem número de documento. Não
# servem como chave: aparecem em dezenas de notas de parlamentares diferentes.
_DOCUMENTOS_PLACEHOLDER = {"SN", "NS", "SEMNUMERO", "SEMNUMERACAO", "SEMDOCUMENTO", "NA"}


def documento_confiavel(chave: str) -> bool:
    """Diz se o documento identifica uma nota (e não um placeholder genérico)."""
    compacto = re.sub(r"[^A-Z0-9]", "", strip_accents(chave or "").upper())
    return len(compacto) >= 3 and compacto not in _DOCUMENTOS_PLACEHOLDER

_RE_LOCALIZADOR = re.compile(r"Localizador\s*:\s*([A-Z0-9]+)", re.IGNORECASE)
# O nome vem imediatamente antes de "(Matrícula ...)". O delimitador anterior
# costuma ser "Passageiros:" ou o ";" que separa dois trechos.
_RE_PASSAGEIRO = re.compile(
    r"(?P<nome>[^:;,]+?)\s*"
    r"\(Matr[ií]cula\s*(?P<matricula>[^,)]+)\s*,\s*(?P<vinculo>[^)]+)\)",
    re.IGNORECASE,
)
# Ex.: "Voo: 3000 - CGH/BSB - 03/03/2026"
_RE_VOO = re.compile(
    r"Voo\s*:\s*(?P<numero>[^\-;]+?)\s*-\s*(?P<trecho>[^\-;]+?)\s*-\s*"
    r"(?P<data>\d{2}/\d{2}/\d{4})",
    re.IGNORECASE,
)


@dataclass(slots=True)
class DetalheVoo:
    passageiro: str | None = None
    trecho: str | None = None
    localizador: str | None = None
    voo: str | None = None
    data_voo: dt.date | None = None
    detalhe: str | None = None

    def vazio(self) -> bool:
        return not any(
            (
                self.passageiro,
                self.trecho,
                self.localizador,
                self.voo,
                self.data_voo,
                self.detalhe,
            )
        )


def _adicionar_unico(destino: list[str], valor: str | None) -> None:
    texto = clean_text(valor)
    if texto and texto not in destino:
        destino.append(texto)


def _juntar(valores: Iterable[str], limite: int) -> str | None:
    itens: list[str] = []
    for bruto in valores:
        for parte in str(bruto or "").split(";"):
            _adicionar_unico(itens, parte)
    if not itens:
        return None
    return truncate("; ".join(itens), limite)


def parse_detalhamento_senado(texto: str | None) -> DetalheVoo:
    """Interpreta o campo ``DETALHAMENTO`` do CSV da CEAPS.

    O campo pode descrever vários trechos no mesmo bilhete, por exemplo::

        Companhia Aérea: LATAM, Localizador: HDVINK. Passageiros: JOSÉ
        ROBERTO OLIVEIRA FARO (Matrícula 397146, PARLAMENTAR), Voo: 3705 -
        BELÉM/BRASÍLIA - 07/01/2026; JOSÉ ROBERTO OLIVEIRA FARO (...),
        Voo: 3706 - BRASÍLIA/BELÉM - 08/01/2026;

    Passageiros, trechos e números de voo são deduplicados; a data do voo é a
    primeira data de embarque encontrada.
    """
    limpo = clean_text(texto)
    if not limpo:
        return DetalheVoo()
    # Só tratamos como detalhe de voo o texto que traz marcadores do bilhete.
    # O mesmo campo DETALHAMENTO é usado em outras rubricas da CEAPS.
    if not re.search(
        r"Companhia\s+A[ée]rea|Localizador|Passageiros?|Voo\s*:",
        limpo,
        re.IGNORECASE,
    ):
        return DetalheVoo()

    passageiros: list[str] = []
    for achado in _RE_PASSAGEIRO.finditer(limpo):
        _adicionar_unico(passageiros, achado.group("nome"))

    localizadores: list[str] = []
    for achado in _RE_LOCALIZADOR.finditer(limpo):
        _adicionar_unico(localizadores, achado.group(1))

    trechos: list[str] = []
    voos: list[str] = []
    datas: list[dt.date] = []
    for achado in _RE_VOO.finditer(limpo):
        _adicionar_unico(voos, achado.group("numero"))
        _adicionar_unico(trechos, achado.group("trecho"))
        data = parse_date(achado.group("data"))
        if data and data not in datas:
            datas.append(data)

    return DetalheVoo(
        passageiro=truncate("; ".join(passageiros), _LIMITE_PASSAGEIRO) or None,
        trecho=truncate("; ".join(trechos), _LIMITE_TRECHO) or None,
        localizador=truncate("; ".join(localizadores), _LIMITE_LOCALIZADOR) or None,
        voo=truncate("; ".join(voos), _LIMITE_VOO) or None,
        data_voo=min(datas) if datas else None,
        detalhe=truncate(limpo, _LIMITE_DETALHE),
    )


def consolidar_voos_camara(registros: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Agrupa os registros do CSV anual da Câmara por documento/bilhete.

    O CSV pode repetir o mesmo bilhete em mais de uma linha (parcelas ou
    reembolsos). Passageiros, trechos e URLs são unidos sem duplicar valores.
    O dicionário devolvido usa a chave normalizada do documento.

    Documentos genéricos (``SN``, ``S/N``, ``NS``, números muito curtos) e
    documentos usados por mais de um parlamentar são descartados: casá-los
    atribuiria a viagem de uma pessoa à nota de outra.
    """
    agregado: dict[str, dict[str, Any]] = {}
    for registro in registros:
        chave = normalize_documento(registro.get("documento"))
        if not chave or not documento_confiavel(chave):
            continue
        item = agregado.setdefault(
            chave,
            {
                "documento": clean_text(registro.get("documento")) or chave,
                "passageiros": [],
                "trechos": [],
                "urls": [],
                "nome_parlamentar": None,
                "nomes": set(),
            },
        )
        _adicionar_unico(item["passageiros"], registro.get("passageiro"))
        _adicionar_unico(item["trechos"], registro.get("trecho"))
        url = clean_text(registro.get("url_documento"))
        if url and url not in item["urls"]:
            item["urls"].append(url)
        nome = clean_text(registro.get("nome_parlamentar"))
        if nome:
            item["nomes"].add(normalize_key(nome))
            if not item["nome_parlamentar"]:
                item["nome_parlamentar"] = nome

    consolidado: dict[str, dict[str, Any]] = {}
    for chave, item in agregado.items():
        nomes = {n for n in item["nomes"] if n}
        if len(nomes) > 1:
            # Mesmo documento em parlamentares diferentes: não há como saber
            # a qual nota o bilhete pertence. Melhor não preencher do que
            # atribuir a viagem à pessoa errada.
            continue
        passageiro = _juntar(item["passageiros"], _LIMITE_PASSAGEIRO)
        trecho = _juntar(item["trechos"], _LIMITE_TRECHO)
        url = item["urls"][0] if item["urls"] else None
        if not any((passageiro, trecho, url)):
            continue
        consolidado[chave] = {
            "documento": item["documento"],
            "passageiro": passageiro,
            "trecho": trecho,
            "url_documento": url,
            "nome_parlamentar": item["nome_parlamentar"],
        }
    return consolidado
