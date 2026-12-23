"""Conector dos Dados Abertos do Senado Federal.

A lista de senadores em exercício é consumida em JSON
(``/senador/lista/atual.json``). As despesas da CEAPS não possuem endpoint
JSON por parlamentar: o portal publica um CSV oficial por ano, que é a fonte
usada aqui (``despesa_ceaps_AAAA.csv``, separado por ';', codificação
latin-1). O download tolera conexões interrompidas.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import threading
from typing import Callable

from src.api.http import ApiError, CancelledError, HttpClient
from src.api.models import (
    CARGO_SENADOR,
    FONTE_SENADO,
    DespesaDTO,
    ParlamentarDTO,
)
from src.services.voos import parse_detalhamento_senado
from src.utils.logging_setup import get_logger
from src.utils.text import clean_text, normalize_key, only_digits, parse_date, parse_money

logger = get_logger("corrupoliticos.senado")

BASE_URL = "https://legis.senado.leg.br/dadosabertos"
CSV_URL = "https://www.senado.gov.br/transparencia/LAI/verba/despesa_ceaps_{ano}.csv"
CSV_URL_ALT = "https://www.senado.leg.br/transparencia/LAI/verba/despesa_ceaps_{ano}.csv"

# O CSV da CEAPS não traz a URL do comprovante, apenas o COD_DOCUMENTO. O
# portal do Senado numera cada comprovante com esse código menos 2.000.000
# (ex.: 2221244 -> 221244). O endereço abaixo devolve o PDF; quando o
# documento não foi digitalizado, a resposta é HTTP 204 (sem conteúdo).
URL_DOCUMENTO_CEAPS = "https://www6g.senado.leg.br/transparencia/sen/download/ceaps/documento/{id}"
COD_DOCUMENTO_BASE = 2_000_000


def url_documento_ceaps(cod_documento: str | None) -> str | None:
    """Monta a URL oficial do comprovante a partir do ``COD_DOCUMENTO``.

    Devolve ``None`` quando o código não é numérico ou está fora da faixa
    usada pelo portal. A indisponibilidade do PDF (HTTP 204) só pode ser
    verificada no momento do acesso.
    """
    codigo = (cod_documento or "").strip()
    if not codigo or not codigo.isascii() or not codigo.isdigit():
        return None
    identificador = int(codigo) - COD_DOCUMENTO_BASE
    if identificador <= 0:
        return None
    return URL_DOCUMENTO_CEAPS.format(id=identificador)


class SenadoClient:
    def __init__(
        self,
        *,
        timeout: int = 90,
        min_interval: float = 0.3,
        cancel_event: threading.Event | None = None,
    ) -> None:
        self.http = HttpClient(
            BASE_URL,
            timeout=timeout,
            min_interval=min_interval,
            cancel_event=cancel_event,
        )

    # -------------------------------------------------------- parlamentares
    def listar_senadores(self) -> list[ParlamentarDTO]:
        payload = self.http.get_json("/senador/lista/atual.json")
        raiz = payload.get("ListaParlamentarEmExercicio", payload) if isinstance(payload, dict) else {}
        parlamentares = raiz.get("Parlamentares", {}) if isinstance(raiz, dict) else {}
        itens = parlamentares.get("Parlamentar", []) if isinstance(parlamentares, dict) else []
        if isinstance(itens, dict):
            itens = [itens]

        senadores: list[ParlamentarDTO] = []
        vistos: set[str] = set()
        for item in itens:
            if not isinstance(item, dict):
                continue
            ident = item.get("IdentificacaoParlamentar") or {}
            codigo = clean_text(ident.get("CodigoParlamentar"))
            nome = clean_text(ident.get("NomeParlamentar")) or clean_text(
                ident.get("NomeCompletoParlamentar")
            )
            if not codigo or not nome or codigo in vistos:
                continue
            vistos.add(codigo)
            foto = clean_text(ident.get("UrlFotoParlamentar")) or None
            if foto and foto.startswith("http://"):
                foto = "https://" + foto[len("http://"):]
            senadores.append(
                ParlamentarDTO(
                    fonte=FONTE_SENADO,
                    id_externo=codigo,
                    nome=nome,
                    cargo=CARGO_SENADOR,
                    partido=clean_text(ident.get("SiglaPartidoParlamentar")) or None,
                    uf=(clean_text(ident.get("UfParlamentar")) or None),
                    url_foto=foto,
                    email=clean_text(ident.get("EmailParlamentar")) or None,
                    nome_civil=clean_text(ident.get("NomeCompletoParlamentar")) or None,
                )
            )
        logger.info("Senado: %d senadores em exercício", len(senadores))
        if not senadores:
            raise ApiError("A lista de senadores em exercício veio vazia.")
        return senadores

    # ------------------------------------------------------------- despesas
    def baixar_despesas_ano(
        self,
        ano: int,
        *,
        progress: Callable[[int, int], None] | None = None,
    ) -> list[DespesaDTO]:
        """Baixa e converte o CSV oficial da CEAPS do ano informado."""
        erros: list[str] = []
        for template in (CSV_URL, CSV_URL_ALT):
            url = template.format(ano=ano)
            try:
                raw = self.http.get_bytes(url, progress=progress)
            except CancelledError:
                raise
            except ApiError as exc:
                erros.append(str(exc))
                logger.warning("Falha ao baixar CEAPS %s: %s", ano, exc)
                continue
            if not raw:
                erros.append(f"arquivo vazio em {url}")
                continue
            texto = raw.decode("latin-1", errors="replace")
            despesas = self.parse_csv(texto, ano)
            logger.info("Senado: %d despesas da CEAPS em %s", len(despesas), ano)
            return despesas
        raise ApiError(
            f"Não foi possível obter a CEAPS de {ano}. O arquivo oficial pode ainda "
            f"não ter sido publicado. Detalhes: {' | '.join(erros)}"
        )

    @staticmethod
    def parse_csv(texto: str, ano_padrao: int) -> list[DespesaDTO]:
        """Interpreta o CSV da CEAPS (cabeçalho na segunda linha)."""
        if not texto:
            return []
        linhas = texto.splitlines()
        header_index = None
        for idx, linha in enumerate(linhas[:5]):
            primeira = linha.split(";", 1)[0].strip().strip('"').upper()
            if primeira == "ANO":
                header_index = idx
                break
        if header_index is None:
            return []

        reader = csv.reader(io.StringIO("\n".join(linhas[header_index:])), delimiter=";", quotechar='"')
        try:
            header = [h.strip().strip('"').upper() for h in next(reader)]
        except StopIteration:
            return []

        indice = {nome: pos for pos, nome in enumerate(header)}

        def campo(row: list[str], nome: str) -> str:
            pos = indice.get(nome)
            if pos is None or pos >= len(row):
                return ""
            return row[pos]

        despesas: list[DespesaDTO] = []
        for row in reader:
            if not row or not any(cell.strip() for cell in row):
                continue
            try:
                ano = int(campo(row, "ANO") or ano_padrao)
            except ValueError:
                ano = ano_padrao
            try:
                mes = int(campo(row, "MES") or 0)
            except ValueError:
                mes = 0
            if not 1 <= mes <= 12:
                continue

            senador = clean_text(campo(row, "SENADOR"))
            if not senador:
                continue

            descricao = clean_text(campo(row, "TIPO_DESPESA")) or "Despesa sem descrição"
            fornecedor = clean_text(campo(row, "FORNECEDOR"))
            documento = clean_text(campo(row, "DOCUMENTO"))[:80]
            cod_original = campo(row, "COD_DOCUMENTO")
            cod_documento = clean_text(cod_original)[:80]
            cnpj = only_digits(campo(row, "CNPJ_CPF"))[:20]
            data = parse_date(campo(row, "DATA"))
            valor = parse_money(campo(row, "VALOR_REEMBOLSADO"))
            detalhamento = campo(row, "DETALHAMENTO")
            voo = parse_detalhamento_senado(detalhamento)

            if not cod_documento:
                cod_documento = f"{documento}-{data.isoformat() if data else ''}-{valor:.2f}-{cnpj}"

            despesas.append(
                DespesaDTO(
                    fonte=FONTE_SENADO,
                    id_externo_parlamentar="",
                    nome_parlamentar=senador,
                    ano=ano,
                    mes=mes,
                    descricao_original=descricao[:255],
                    fornecedor=fornecedor[:255],
                    cnpj_cpf=cnpj,
                    documento=documento,
                    cod_documento=cod_documento,
                    data_documento=data,
                    valor_documento=valor,
                    valor_liquido=valor,
                    # O CSV do Senado só publica o valor reembolsado: não há
                    # como saber se houve glosa. Fica NULL (não informado), e
                    # não 0, para não afirmar que não houve glosa.
                    valor_glosa=None,
                    url_documento=url_documento_ceaps(cod_original),
                    passageiro=voo.passageiro,
                    trecho=voo.trecho,
                    localizador=voo.localizador,
                    voo=voo.voo,
                    data_voo=voo.data_voo,
                    detalhe_voo=voo.detalhe,
                )
            )
        return despesas

    def ultima_atualizacao(self) -> dt.datetime | None:
        """Data de atualização divulgada no próprio CSV (quando disponível)."""
        try:
            raw = self.http.get_bytes(CSV_URL.format(ano=dt.date.today().year))
        except ApiError:
            return None
        texto = raw.decode("latin-1", errors="replace")
        primeira = texto.splitlines()[0] if texto else ""
        partes = [p.strip().strip('"') for p in primeira.split(";")]
        if len(partes) >= 2:
            try:
                return dt.datetime.strptime(partes[1], "%d/%m/%Y %H:%M")
            except ValueError:
                return None
        return None


def chave_nome(nome: str | None) -> str:
    return normalize_key(nome)
