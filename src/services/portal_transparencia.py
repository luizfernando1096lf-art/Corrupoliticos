"""Cliente do Portal da Transparência (sanções públicas).

A API exige uma chave gratuita (``PORTAL_TRANSPARENCIA_API_KEY``). Sem ela,
o serviço devolve uma lista vazia e o chamador trata o caso como "não
consultado". Apenas o CNPJ público do fornecedor é enviado.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import requests

from src.utils.text import only_digits

BASE_URL = "https://api.portaldatransparencia.gov.br/api-de-dados"
ENDPOINTS = ("ceis", "cnep", "cepim")


@dataclass(frozen=True)
class Sancao:
    tipo: str
    orgao: str
    inicio: date | None
    fim: date | None
    motivo: str
    fonte: str

    def ativa_em(self, referencia: date | None = None) -> bool:
        base = referencia or date.today()
        if self.inicio and base < self.inicio:
            return False
        if self.fim and base > self.fim:
            return False
        return True


class PortalTransparenciaError(RuntimeError):
    """Falha apresentável na consulta ao Portal da Transparência."""


class PortalTransparenciaClient:
    def __init__(
        self,
        api_key: str,
        *,
        timeout: int = 30,
        session: requests.Session | None = None,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.timeout = max(5, int(timeout))
        self.session = session or requests.Session()

    @property
    def disponivel(self) -> bool:
        return bool(self.api_key)

    def consultar_sancoes(self, cnpj: str) -> list[Sancao]:
        numero = only_digits(str(cnpj or ""))
        if len(numero) != 14:
            raise PortalTransparenciaError("CNPJ inválido (14 dígitos).")
        if not self.disponivel:
            return []
        saida: list[Sancao] = []
        for endpoint in ENDPOINTS:
            url = f"{BASE_URL}/{endpoint}"
            try:
                resposta = self.session.get(
                    url,
                    params={"cpfCnpj": numero, "pagina": 1},
                    headers={
                        "chave-api-dados": self.api_key,
                        "Accept": "application/json",
                        "User-Agent": "Corrupoliticos/1.0",
                    },
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                raise PortalTransparenciaError(f"Falha de rede: {exc}") from exc
            if resposta.status_code == 401:
                raise PortalTransparenciaError("Chave da API inválida ou sem permissão.")
            if resposta.status_code == 404:
                continue
            if resposta.status_code >= 400:
                raise PortalTransparenciaError(
                    f"Portal retornou HTTP {resposta.status_code}: {resposta.text[:200]}"
                )
            try:
                dados = resposta.json()
            except ValueError as exc:
                raise PortalTransparenciaError("Resposta em formato inesperado.") from exc
            if not isinstance(dados, list):
                dados = dados.get("data") if isinstance(dados, dict) else []
            if not isinstance(dados, list):
                dados = []
            for item in dados:
                if not isinstance(item, dict):
                    continue
                saida.append(_parse_sancao(item, endpoint))
        return saida


def _parse_data(valor: Any) -> date | None:
    texto = str(valor or "").strip()
    if not texto:
        return None
    for formato in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(texto[:10], formato).date()
        except ValueError:
            continue
    return None


def _parse_sancao(item: dict[str, Any], endpoint: str) -> Sancao:
    tipo = (
        item.get("tipoSancao")
        or item.get("tipo")
        or item.get("descricaoTipoSancao")
        or endpoint.upper()
    )
    orgao = (
        item.get("orgaoSancionador")
        or item.get("orgao")
        or item.get("nomeOrgao")
        or ""
    )
    motivo = (
        item.get("motivo")
        or item.get("fundamentacao")
        or item.get("descricaoMotivo")
        or ""
    )
    inicio = _parse_data(
        item.get("dataInicioSancao") or item.get("dataInicio") or item.get("inicio")
    )
    fim = _parse_data(
        item.get("dataFimSancao") or item.get("dataFim") or item.get("fim")
    )
    return Sancao(
        tipo=str(tipo).strip()[:80],
        orgao=str(orgao).strip()[:255],
        inicio=inicio,
        fim=fim,
        motivo=str(motivo).strip()[:500],
        fonte=endpoint,
    )


def sancoes_ativas(sancoes: Sequence[Sancao], referencia: date | None = None) -> list[Sancao]:
    return [s for s in sancoes if s.ativa_em(referencia)]