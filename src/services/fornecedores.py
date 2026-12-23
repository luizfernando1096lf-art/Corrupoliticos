"""Enriquecimento do cadastro de fornecedores por CNPJ (BrasilAPI).

Os dados oficiais da Câmara e do Senado trazem apenas o CNPJ/CPF do
fornecedor. Para cruzar localização e data de abertura, este serviço consulta
a base pública de CNPJ da BrasilAPI e grava o resultado na tabela
``fornecedores``. A consulta é opcional, feita em lote e pode ser repetida.

Nenhuma despesa ou dado pessoal de parlamentar é enviado. Apenas o CNPJ
público do fornecedor é consultado.
"""
from __future__ import annotations

import datetime as dt
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Any, Callable, Iterable

import requests

from src.utils.text import only_digits

BASE_URL = "https://brasilapi.com.br/api/cnpj/v1"
USER_AGENT = "Corrupoliticos/1.0 (auditoria de gastos publicos)"


class FornecedorError(RuntimeError):
    """Falha apresentável na consulta de um CNPJ."""


@dataclass(frozen=True)
class FornecedorInfo:
    cnpj: str
    razao_social: str = ""
    nome_fantasia: str = ""
    uf: str = ""
    municipio: str = ""
    situacao: str = ""
    data_abertura: dt.date | None = None
    cnae: str = ""
    cnae_descricao: str = ""
    capital_social: float = 0.0
    natureza_juridica: str = ""
    porte: str = ""
    qsa: tuple[dict[str, str], ...] = ()
    endereco: str = ""
    telefone: str = ""
    email: str = ""
    fonte_dados: str = "brasilapi"
    erro: str | None = None

    def para_registro(self) -> dict[str, Any]:
        return {
            "cnpj": self.cnpj,
            "razao_social": self.razao_social,
            "nome_fantasia": self.nome_fantasia,
            "uf": self.uf,
            "municipio": self.municipio,
            "situacao": self.situacao,
            "data_abertura": self.data_abertura,
            "cnae": self.cnae,
            "cnae_descricao": self.cnae_descricao,
            "capital_social": self.capital_social,
            "natureza_juridica": self.natureza_juridica,
            "porte": self.porte,
            "endereco": self.endereco,
            "telefone": self.telefone,
            "email": self.email,
            "fonte_dados": self.fonte_dados,
            "erro": self.erro,
        }


def normalizar_cnpj(valor: Any) -> str:
    return only_digits(str(valor or ""))


def somente_cnpj(valor: Any) -> bool:
    return len(normalizar_cnpj(valor)) == 14


def cnpj_valido(valor: Any) -> bool:
    """Valida os 14 dígitos e os dois dígitos verificadores do CNPJ.

    Evita consultar (e gravar) números de preenchimento como
    ``00000000000000`` ou documentos truncados que aparecem nas bases
    públicas. Não valida se a empresa existe: isso é papel da fonte.
    """
    numero = normalizar_cnpj(valor)
    if len(numero) != 14 or len(set(numero)) == 1:
        return False
    pesos_1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    pesos_2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)

    def digito(base: str, pesos: tuple[int, ...]) -> int:
        soma = sum(int(d) * p for d, p in zip(base, pesos))
        resto = soma % 11
        return 0 if resto < 2 else 11 - resto

    primeiro = digito(numero[:12], pesos_1)
    segundo = digito(numero[:12] + str(primeiro), pesos_2)
    return numero[12] == str(primeiro) and numero[13] == str(segundo)


def _data_iso(valor: Any) -> dt.date | None:
    texto = str(valor or "").strip()
    if not texto:
        return None
    try:
        return dt.date.fromisoformat(texto[:10])
    except ValueError:
        return None


def _numero(valor: Any) -> float:
    """Converte capital social (a API pode devolver número ou texto)."""
    if valor in (None, ""):
        return 0.0
    try:
        return round(float(str(valor).replace(",", ".")), 2)
    except (TypeError, ValueError):
        return 0.0


def _qsa(valor: Any) -> tuple[dict[str, str], ...]:
    """Normaliza o quadro de sócios da BrasilAPI em texto simples."""
    if not isinstance(valor, list):
        return ()
    saida: list[dict[str, str]] = []
    for item in valor:
        if not isinstance(item, dict):
            continue
        saida.append(
            {
                "nome": str(item.get("nome_socio") or "").strip(),
                "qualificacao": str(item.get("qualificacao_socio") or "").strip(),
                "documento": str(item.get("cnpj_cpf_do_socio") or "").strip(),
                "desde": str(item.get("data_entrada_sociedade") or "").strip(),
            }
        )
    return tuple(item for item in saida if item["nome"])


def _endereco(dados: dict[str, Any]) -> str:
    partes = [
        dados.get("logradouro"),
        dados.get("numero"),
        dados.get("complemento"),
        dados.get("bairro"),
        dados.get("cep"),
    ]
    return ", ".join(str(parte).strip() for parte in partes if str(parte or "").strip())


class BrasilApiClient:
    """Cliente mínimo, com limite de ritmo e tratamento de 404/429/timeout."""

    def __init__(
        self,
        *,
        timeout: int = 30,
        min_interval: float = 0.25,
        max_tentativas: int = 3,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.timeout = max(5, int(timeout))
        self.min_interval = max(0.0, float(min_interval))
        self.max_tentativas = max(1, int(max_tentativas))
        self.session = session or requests.Session()
        self._sleep = sleep or time.sleep
        self._lock = threading.Lock()
        self._ultima = 0.0

    def _esperar(self) -> None:
        with self._lock:
            agora = time.monotonic()
            falta = self.min_interval - (agora - self._ultima)
            if falta > 0:
                self._sleep(falta)
            self._ultima = time.monotonic()

    def clone(self) -> "BrasilApiClient":
        """Cópia independente (sessão HTTP própria) para uso concorrente."""
        return BrasilApiClient(
            timeout=self.timeout,
            min_interval=self.min_interval,
            max_tentativas=self.max_tentativas,
        )

    def consultar(self, cnpj: str) -> FornecedorInfo | None:
        """Devolve o cadastro ou ``None`` quando o CNPJ não existe (HTTP 404)."""
        numero = normalizar_cnpj(cnpj)
        if len(numero) != 14:
            raise FornecedorError(
                "CNPJ inválido (a BrasilAPI consulta apenas 14 dígitos; "
                "CPF de pessoa física não é consultável)."
            )

        url = f"{BASE_URL}/{numero}"
        ultimo_erro = ""
        for tentativa in range(1, self.max_tentativas + 1):
            self._esperar()
            try:
                resposta = self.session.get(
                    url,
                    headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                    timeout=self.timeout,
                )
            except requests.Timeout as exc:
                ultimo_erro = "tempo esgotado"
                if tentativa < self.max_tentativas:
                    self._sleep(1.5 * tentativa)
                    continue
                raise FornecedorError(f"Tempo esgotado ao consultar o CNPJ: {exc}") from exc
            except requests.RequestException as exc:
                raise FornecedorError(f"Falha de rede ao consultar o CNPJ: {exc}") from exc

            if resposta.status_code == 404:
                return None
            if resposta.status_code == 429:
                # A BrasilAPI não envia Retry-After de forma consistente.
                # Espera crescente (5s, 10s, 20s…) para não insistir no limite.
                espera = 5.0 * (2 ** (tentativa - 1))
                try:
                    espera = max(espera, float(resposta.headers.get("Retry-After") or 0))
                except (TypeError, ValueError):
                    pass
                ultimo_erro = "limite de uso da BrasilAPI (HTTP 429)"
                if tentativa < self.max_tentativas:
                    self._sleep(min(60.0, espera))
                    continue
                raise FornecedorError(ultimo_erro)
            if resposta.status_code >= 400:
                detalhe = (resposta.text or "").strip()[:200]
                raise FornecedorError(
                    f"BrasilAPI retornou HTTP {resposta.status_code}: {detalhe}"
                )

            try:
                dados = resposta.json()
            except ValueError as exc:
                raise FornecedorError("Resposta da BrasilAPI em formato inesperado.") from exc
            if not isinstance(dados, dict):
                raise FornecedorError("Resposta da BrasilAPI em formato inesperado.")
            return FornecedorInfo(
                cnpj=numero,
                razao_social=str(dados.get("razao_social") or "").strip(),
                nome_fantasia=str(dados.get("nome_fantasia") or "").strip(),
                uf=str(dados.get("uf") or "").strip().upper()[:2],
                municipio=str(dados.get("municipio") or "").strip(),
                situacao=str(dados.get("descricao_situacao_cadastral") or "").strip(),
                data_abertura=_data_iso(dados.get("data_inicio_atividade")),
                cnae=str(dados.get("cnae_fiscal") or "").strip(),
                cnae_descricao=str(dados.get("cnae_fiscal_descricao") or "").strip(),
                capital_social=_numero(dados.get("capital_social")),
                natureza_juridica=str(dados.get("natureza_juridica") or "").strip(),
                porte=str(dados.get("porte") or "").strip(),
                qsa=_qsa(dados.get("qsa")),
                endereco=_endereco(dados),
                telefone=str(
                    dados.get("ddd_telefone_1") or dados.get("ddd_telefone_2") or ""
                ).strip(),
                email=str(dados.get("email") or "").strip(),
            )

        raise FornecedorError(ultimo_erro or "Falha desconhecida na consulta do CNPJ.")


def _classificar(cliente: Any, cnpj: str) -> tuple[str, Any]:
    """Consulta um CNPJ e devolve um resultado que a thread principal grava."""
    try:
        info = cliente.consultar(cnpj)
    except FornecedorError as exc:
        return ("erro", str(exc))
    except Exception as exc:  # noqa: BLE001 - falha de uma thread não derruba o lote
        return ("erro", f"falha inesperada: {exc}")
    return ("ok", info) if info is not None else ("nao_encontrado", None)


def enriquecer_fornecedores(
    repo: Any,
    *,
    cnpjs: Iterable[str] | None = None,
    ano: int | None = None,
    mes: int | None = None,
    valor_min: float | None = None,
    limite: int = 500,
    refazer: bool = False,
    client: BrasilApiClient | None = None,
    progresso: Callable[[int, int, str, str], None] | None = None,
    cancelar: Callable[[], bool] | None = None,
    lote: int = 25,
    workers: int = 1,
) -> dict[str, Any]:
    """Consulta CNPJs e grava o cadastro complementar.

    Quando ``cnpjs`` não é informado, a lista vem do repositório (maiores
    valores primeiro). O retorno resume o que foi consultado e gravado.
    ``cancelar`` é consultado a cada item e interrompe a execução guardando o
    que já foi gravado.
    """
    cliente = client or BrasilApiClient()
    if cnpjs is not None:
        alvos = [
            {"cnpj": normalizar_cnpj(item), "fornecedor": "", "notas": 0, "total": 0.0}
            for item in cnpjs
            if normalizar_cnpj(item)
        ]
    else:
        alvos = repo.fornecedores_para_enriquecer(
            ano,
            mes,
            valor_min=valor_min,
            limite=limite,
            refazer=refazer,
        )
        alvos = alvos[: max(0, int(limite))]

    # Remove duplicatas preservando a ordem: um CNPJ pode aparecer em mais de
    # um ano ou em uma lista passada manualmente.
    vistos: set[str] = set()
    unicos: list[dict[str, Any]] = []
    for alvo in alvos:
        cnpj = normalizar_cnpj(alvo.get("cnpj"))
        if not cnpj or cnpj in vistos:
            continue
        vistos.add(cnpj)
        unicos.append(alvo)
    alvos = unicos

    total = len(alvos)
    estatisticas = {
        "total": total,
        "consultados": 0,
        "encontrados": 0,
        "nao_encontrados": 0,
        "ignorados": 0,
        "erros": 0,
        "gravados": 0,
        "socios": 0,
        "cancelado": False,
        "inicio": dt.datetime.now(),
    }
    pendentes: list[dict[str, Any]] = []
    pendentes_socios: list[tuple[str, tuple[dict[str, str], ...]]] = []
    consecutivos_429 = 0

    def descarregar() -> None:
        nonlocal pendentes, pendentes_socios
        if pendentes:
            estatisticas["gravados"] += repo.upsert_fornecedores(pendentes)
            pendentes = []
        # O sócio referencia o CNPJ do fornecedor (chave estrangeira), então a
        # gravação acontece somente depois que o lote de fornecedores foi
        # efetivado. Antes disso o INSERT falharia com FK 1452.
        if pendentes_socios and hasattr(repo, "upsert_socios"):
            for cnpj_socio, qsa in pendentes_socios:
                estatisticas["socios"] += int(repo.upsert_socios(cnpj_socio, qsa) or 0)
            pendentes_socios = []

    def registrar(cnpj: str, resultado: tuple[str, Any]) -> str:
        """Atualiza estatísticas e a fila de gravação. Roda só na thread principal."""
        nonlocal consecutivos_429
        tipo, dado = resultado
        if tipo == "invalido":
            # CPF (11 dígitos), CNPJ com dígito verificador errado ou número de
            # preenchimento: não é consultável. CNPJ inválido de 14 dígitos
            # recebe um marcador para não consumir consultas em toda execução;
            # CPF não é gravado (não é fornecedor PJ nem dado a publicar).
            estatisticas["ignorados"] += 1
            if len(cnpj) == 14:
                pendentes.append(
                    {"cnpj": cnpj, "erro": "CNPJ inválido (dígito verificador)"}
                )
            return "ignorado (CNPJ inválido)"
        if tipo == "erro":
            estatisticas["erros"] += 1
            pendentes.append({"cnpj": cnpj, "erro": str(dado)[:255]})
            if "429" in str(dado):
                consecutivos_429 += 1
                if consecutivos_429 >= 8:
                    estatisticas["motivo"] = (
                        "limite de uso da BrasilAPI (HTTP 429); retome mais tarde"
                    )
            else:
                consecutivos_429 = 0
            return f"erro: {dado}"
        consecutivos_429 = 0
        estatisticas["consultados"] += 1
        if tipo == "nao_encontrado" or dado is None:
            estatisticas["nao_encontrados"] += 1
            pendentes.append({"cnpj": cnpj, "erro": "CNPJ não encontrado na BrasilAPI"})
            return "não encontrado"
        info = dado
        estatisticas["encontrados"] += 1
        pendentes.append(info.para_registro())
        if info.qsa:
            pendentes_socios.append((cnpj, info.qsa))
        return info.razao_social or "encontrado"

    if workers > 1 and hasattr(cliente, "clone"):
        # Cada thread usa a própria sessão HTTP. O intervalo de cada cliente é
        # multiplicado pelo número de threads para preservar a taxa global.
        clientes = [cliente]
        for _ in range(workers - 1):
            try:
                clientes.append(cliente.clone())
            except Exception:  # noqa: BLE001 - sem clone, segue sequencial
                break
        intervalo = max(0.05, float(getattr(cliente, "min_interval", 0.3)))
        for item in clientes:
            item.min_interval = max(0.05, intervalo * len(clientes))
        workers = len(clientes)
        if workers > 1:
            with ThreadPoolExecutor(max_workers=workers) as executor:
                tamanho_bloco = max(workers * 4, workers)
                for inicio in range(0, total, tamanho_bloco):
                    if cancelar is not None and cancelar():
                        estatisticas["cancelado"] = True
                        break
                    if estatisticas.get("motivo"):
                        estatisticas["cancelado"] = True
                        break
                    bloco = alvos[inicio : inicio + tamanho_bloco]
                    futuros: dict[Any, tuple[int, str]] = {}
                    for deslocamento, alvo in enumerate(bloco):
                        posicao = inicio + deslocamento + 1
                        cnpj = normalizar_cnpj(alvo.get("cnpj"))
                        if not cnpj_valido(cnpj):
                            status = registrar(cnpj, ("invalido", None))
                            if progresso is not None:
                                progresso(posicao, total, cnpj, status)
                            continue
                        futuro = executor.submit(
                            _classificar, clientes[(posicao - 1) % workers], cnpj
                        )
                        futuros[futuro] = (posicao, cnpj)
                    for futuro in as_completed(futuros):
                        posicao, cnpj = futuros[futuro]
                        status = registrar(cnpj, futuro.result())
                        if progresso is not None:
                            progresso(posicao, total, cnpj, status)
                    descarregar()
            descarregar()
            estatisticas["fim"] = dt.datetime.now()
            estatisticas["duracao_segundos"] = round(
                (estatisticas["fim"] - estatisticas["inicio"]).total_seconds(), 1
            )
            return estatisticas

    for posicao, alvo in enumerate(alvos, start=1):
        if estatisticas.get("motivo"):
            estatisticas["cancelado"] = True
            break
        if cancelar is not None and cancelar():
            estatisticas["cancelado"] = True
            break
        cnpj = normalizar_cnpj(alvo.get("cnpj"))
        resultado = (
            ("invalido", None) if not cnpj_valido(cnpj) else _classificar(cliente, cnpj)
        )
        status = registrar(cnpj, resultado)
        if progresso is not None:
            progresso(posicao, total, cnpj, status)
        if len(pendentes) >= max(1, int(lote)):
            descarregar()

    descarregar()
    estatisticas["fim"] = dt.datetime.now()
    estatisticas["duracao_segundos"] = round(
        (estatisticas["fim"] - estatisticas["inicio"]).total_seconds(), 1
    )
    return estatisticas
