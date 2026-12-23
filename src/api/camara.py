"""Conector da API de Dados Abertos da Câmara dos Deputados."""
from __future__ import annotations

import csv
import io
import threading
import zipfile
from decimal import Decimal
from typing import Any, Callable

from src.api.http import ApiError, CancelledError, HttpClient
from src.api.models import (
    CARGO_DEPUTADO,
    FONTE_CAMARA,
    DespesaDTO,
    ParlamentarDTO,
)
from src.utils.logging_setup import get_logger
from src.utils.text import clean_text, normalize_key, parse_date, parse_money, truncate

logger = get_logger("corrupoliticos.camara")

BASE_URL = "https://dadosabertos.camara.leg.br/api/v2"
CSV_COTAS_URL = "https://www.camara.leg.br/cotas/Ano-{ano}.csv.zip"


class CamaraClient:
    def __init__(
        self,
        *,
        timeout: int = 45,
        min_interval: float = 0.15,
        cancel_event: threading.Event | None = None,
    ) -> None:
        self.http = HttpClient(
            BASE_URL,
            timeout=timeout,
            min_interval=min_interval,
            cancel_event=cancel_event,
        )

    # -------------------------------------------------------- parlamentares
    def listar_deputados(self) -> list[ParlamentarDTO]:
        """Lista todos os deputados em exercício, seguindo a paginação oficial."""
        rows = self.http.paginate(
            "/deputados",
            params={"itens": 100, "ordem": "ASC", "ordenarPor": "nome"},
            page_size=100,
        )
        deputados: list[ParlamentarDTO] = []
        vistos: set[str] = set()
        for row in rows:
            id_externo = str(row.get("id") or "").strip()
            nome = clean_text(row.get("nome"))
            if not id_externo or not nome or id_externo in vistos:
                continue
            vistos.add(id_externo)
            foto = (row.get("urlFoto") or "").strip() or None
            if foto and foto.startswith("http://"):
                foto = "https://" + foto[len("http://"):]
            deputados.append(
                ParlamentarDTO(
                    fonte=FONTE_CAMARA,
                    id_externo=id_externo,
                    nome=nome,
                    cargo=CARGO_DEPUTADO,
                    partido=clean_text(row.get("siglaPartido")) or None,
                    uf=(clean_text(row.get("siglaUf")) or None),
                    url_foto=foto,
                    email=clean_text(row.get("email")) or None,
                )
            )
        logger.info("Câmara: %d deputados em exercício", len(deputados))
        return deputados

    def detalhe_deputado(self, id_deputado: str) -> dict[str, Any] | None:
        """Detalhe oficial de um deputado (inclui o nome civil completo)."""
        try:
            payload = self.http.get_json(f"/deputados/{id_deputado}")
        except ApiError as exc:
            if exc.status_code in (204, 404):
                return None
            raise
        dados = payload.get("dados") if isinstance(payload, dict) else None
        return dados if isinstance(dados, dict) else None

    def nome_civil_deputado(self, id_deputado: str) -> str | None:
        """Nome civil do deputado, ou ``None`` quando a API não o informa."""
        dados = self.detalhe_deputado(id_deputado)
        if not dados:
            return None
        return clean_text(dados.get("nomeCivil"))[:180] or None

    # ------------------------------------------------------------- despesas
    def despesas_deputado(
        self,
        id_deputado: str,
        ano: int,
        *,
        mes: int | None = None,
        on_page: Callable[[int, int], None] | None = None,
    ) -> list[DespesaDTO]:
        params: dict[str, Any] = {
            "ano": int(ano),
            "itens": 100,
            "ordem": "ASC",
            "ordenarPor": "mes",
        }
        if mes:
            params["mes"] = int(mes)
        try:
            rows = self.http.paginate(
                f"/deputados/{id_deputado}/despesas",
                params=params,
                page_size=100,
                on_page=on_page,
            )
        except CancelledError:
            raise
        except ApiError as exc:
            # 404/204: deputado sem despesas no ano solicitado.
            if exc.status_code in (204, 404):
                logger.debug("Sem despesas para o deputado %s em %s", id_deputado, ano)
                return []
            raise

        despesas: list[DespesaDTO] = []
        for row in rows:
            despesa = self._parse_despesa(row, id_deputado, ano)
            if despesa is not None:
                despesas.append(despesa)
        return despesas

    # ------------------------------------------------------- voos (CSV anual)
    def baixar_voos_ano(
        self,
        ano: int,
        *,
        progress: Callable[[int, int], None] | None = None,
    ) -> list[dict[str, Any]]:
        """Baixa o CSV anual da cota e extrai os bilhetes aéreos.

        A API por deputado não informa passageiro nem trecho; o CSV oficial
        anual publica ``txtPassageiro`` e ``txtTrecho`` para parte das notas.
        O arquivo é grande (dezenas de MB), então é baixado uma vez por ano.
        """
        url = CSV_COTAS_URL.format(ano=int(ano))
        raw = self.http.get_bytes(url, progress=progress)
        if not raw:
            raise ApiError(f"O CSV da cota de {ano} veio vazio ({url}).")
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as pacote:
                nomes = [n for n in pacote.namelist() if n.lower().endswith(".csv")]
                if not nomes:
                    raise ApiError(f"O arquivo de {ano} não contém CSV.")
                with pacote.open(nomes[0]) as arquivo:
                    texto = arquivo.read().decode("utf-8-sig", errors="replace")
        except zipfile.BadZipFile as exc:
            raise ApiError(f"O CSV da cota de {ano} está corrompido.") from exc
        return self.parse_csv_voos(texto)

    @staticmethod
    def parse_csv_voos(texto: str) -> list[dict[str, Any]]:
        """Interpreta o CSV anual e devolve apenas linhas de passagem aérea.

        Cada item mantém o documento como publicado (inclusive o prefixo
        ``Bilhete:``); o casamento com a base usa ``normalize_documento``.
        """
        if not texto:
            return []
        leitor = csv.DictReader(io.StringIO(texto), delimiter=";", quotechar='"')
        registros: list[dict[str, Any]] = []
        for linha in leitor:
            descricao = clean_text(linha.get("txtDescricao"))
            chave = normalize_key(descricao)
            if "PASSAGEM" not in chave and "AEREA" not in chave:
                continue
            documento = clean_text(linha.get("txtNumero"))
            passageiro = clean_text(linha.get("txtPassageiro")).strip("; ")
            trecho = clean_text(linha.get("txtTrecho")).strip("; ")
            url = clean_text(linha.get("urlDocumento")) or None
            if url and url.startswith("http://"):
                url = "https://" + url[len("http://"):]
            if not any((documento, passageiro, trecho, url)):
                continue
            try:
                ano = int(linha.get("numAno") or 0) or None
            except (TypeError, ValueError):
                ano = None
            try:
                mes = int(linha.get("numMes") or 0) or None
            except (TypeError, ValueError):
                mes = None
            registros.append(
                {
                    "ano": ano,
                    "mes": mes,
                    "documento": documento,
                    "passageiro": passageiro or None,
                    "trecho": trecho or None,
                    "url_documento": truncate(url, 700) if url else None,
                    "nome_parlamentar": clean_text(linha.get("txNomeParlamentar")) or None,
                    "data_documento": parse_date(linha.get("datEmissao")),
                }
            )
        logger.info("Câmara: %d linhas de passagens no CSV anual", len(registros))
        return registros

    @staticmethod
    def _parse_despesa(row: dict[str, Any], id_deputado: str, ano_padrao: int) -> DespesaDTO | None:
        try:
            ano = int(row.get("ano") or ano_padrao)
            mes = int(row.get("mes") or 0)
        except (TypeError, ValueError):
            return None
        if not 1 <= mes <= 12:
            return None

        valor_documento = abs(parse_money(row.get("valorDocumento")))
        valor_liquido = abs(parse_money(row.get("valorLiquido")))
        valor_glosa = _parse_glosa(
            row.get("valorGlosa"), valor_documento, valor_liquido
        )
        fornecedor = clean_text(row.get("nomeFornecedor"))
        descricao = clean_text(row.get("tipoDespesa"))
        if not descricao:
            descricao = "Despesa sem descrição"

        url = clean_text(row.get("urlDocumento")) or None
        if url and url.startswith("http://"):
            url = "https://" + url[len("http://"):]

        # codDocumento pode se repetir em parcelas; os complementos garantem
        # que a identidade da nota fiscal continue estável e única.
        cod_base = clean_text(row.get("codDocumento")) or clean_text(row.get("numDocumento"))
        partes_cod = [
            cod_base,
            clean_text(row.get("parcela")),
            clean_text(row.get("numRessarcimento")),
        ]
        cod_documento = "-".join(p for p in partes_cod if p)[:80]

        return DespesaDTO(
            fonte=FONTE_CAMARA,
            id_externo_parlamentar=str(id_deputado),
            ano=ano,
            mes=mes,
            descricao_original=descricao[:255],
            fornecedor=fornecedor[:255],
            cnpj_cpf=only_digits_safe(row.get("cnpjCpfFornecedor")),
            documento=clean_text(row.get("numDocumento"))[:80],
            cod_documento=cod_documento,
            data_documento=parse_date(row.get("dataDocumento")),
            valor_documento=valor_documento,
            valor_liquido=valor_liquido,
            valor_glosa=valor_glosa,
            url_documento=url[:700] if url else None,
        )


def _parse_glosa(
    bruto: Any, documento: Decimal, liquido: Decimal
) -> Decimal:
    """Valor glosado da nota.

    A CEAP define ``valorLiquido = valorDocumento - valorGlosa``. Quando o
    campo ``valorGlosa`` não vem na resposta, a diferença entre o valor de face
    e o líquido é a melhor aproximação disponível. A Câmara informa 0 quando não
    houve glosa, então o campo fica sempre preenchido para notas da Câmara.
    """
    if bruto is None or not str(bruto).strip():
        return max(documento - liquido, Decimal("0"))
    return abs(parse_money(bruto))


def only_digits_safe(value: Any) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    return digits[:20]
