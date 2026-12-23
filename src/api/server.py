"""API HTTP read-only do Corrupoliticos (stdlib, sem dependencias externas).

Expoe os dados sincronizados e a auditoria automatica em JSON, mais uma
interface web minima em ``/``. Uso::

    python -m src.api.server --host 127.0.0.1 --port 8000
    python -m src.api.server --port 8000 --api-key MINHA_CHAVE
    python -m src.api.server --demo --port 8000

A chave (opcional) pode ser passada por ``API_KEY`` no ambiente ou por
``--api-key``; quando definida, todas as rotas (exceto ``/``, ``/health``,
``/api/docs`` e ``/api/regras``) exigem ``?key=...`` ou o header
``X-API-Key``.

A API e somente leitura: nao existe rota de escrita. Os dados sao os mesmos
do aplicativo desktop. Indicios sao sinais para conferencia, nunca prova de
crime ou de ma-fe.
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import sys
import threading
import time
from datetime import date, datetime, timezone
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE = Path(__file__).resolve().parent.parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from src.audit import regras as AUDIT_REGRAS
from src.config import APP_VERSION, Settings, resource_path
from src.database.connection import Database
from src.database.repository import Repository

WEB_DIR = resource_path("web")

AVISO_LEGAL = (
    "Os indicios apontam padroes que merecem conferencia documental. "
    "Nao constituem prova de crime, ilegalidade ou ma-fe."
)

ROTAS = [
    {
        "metodo": "GET",
        "rota": "/health",
        "descricao": "Estado do servico (sem autenticacao).",
    },
    {
        "metodo": "GET",
        "rota": "/api/docs",
        "descricao": "Esta documentacao (sem autenticacao).",
    },
    {
        "metodo": "GET",
        "rota": "/api/regras",
        "descricao": (
            f"Catalogo das {len(AUDIT_REGRAS.REGRAS)} regras de auditoria e "
            "dos cruzamentos."
        ),
    },
    {
        "metodo": "GET",
        "rota": "/api/estatisticas",
        "descricao": "Resumo do periodo, anos disponiveis, filtros e alertas.",
    },
    {
        "metodo": "GET",
        "rota": "/api/parlamentares",
        "descricao": (
            "Lista parlamentares. Parametros: q, cargo, partido, uf, ano, mes, "
            "categoria, ordenacao, limite, offset."
        ),
    },
    {
        "metodo": "GET",
        "rota": "/api/parlamentares/{id}",
        "descricao": "Ficha cadastral do parlamentar.",
    },
    {
        "metodo": "GET",
        "rota": "/api/parlamentares/{id}/despesas",
        "descricao": "Notas do parlamentar. Parametros: ano, mes, categoria, limite, offset.",
    },
    {
        "metodo": "GET",
        "rota": "/api/parlamentares/{id}/indicios",
        "descricao": "Auditoria restrita ao parlamentar. Parametros: ano, mes.",
    },
    {
        "metodo": "GET",
        "rota": "/api/fornecedores",
        "descricao": (
            "Fornecedores agregados. Parametros: cnpj, ano, mes, valor_min, limite. "
            "Com cnpj, devolve o cadastro e o resumo."
        ),
    },
    {
        "metodo": "GET",
        "rota": "/api/fornecedores/{cnpj}",
        "descricao": "Cadastro do fornecedor (BrasilAPI) e resumo de notas.",
    },
    {
        "metodo": "GET",
        "rota": "/api/auditoria",
        "descricao": (
            "Relatorio completo de indicios e cruzamentos. Parametros: ano, mes, "
            "fonte, categoria, partido, uf, parlamentar_id, fornecedor, valor_min, "
            "severidade, regra, limite."
        ),
    },
    {
        "metodo": "GET",
        "rota": "/api/alertas",
        "descricao": "Alertas proativos. Parametros: nao_lidos=1, limite.",
    },
    {
        "metodo": "GET",
        "rota": "/api/conferencias",
        "descricao": "Conferencias registradas. Parametros: status, limite.",
    },
    {
        "metodo": "GET",
        "rota": "/api/precos",
        "descricao": (
            "Precos de referencia de compras publicas (Compras.gov.br). "
            "Parametros: categoria. Inclui catalogo e cache local."
        ),
    },
]


def _json_default(obj):
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, bytes):
        return obj.decode("utf-8", "replace")
    raise TypeError(f"Nao serializavel: {type(obj)}")


def _jsonify(data) -> bytes:
    return json.dumps(data, default=_json_default, ensure_ascii=False).encode("utf-8")


# Cache curto de auditorias: a mesma consulta (ano, filtros) e cara e tende a
# ser repetida pela interface web. O relatorio nao muda entre sincronizacoes.
_AUDIT_CACHE: dict[tuple, tuple[float, dict]] = {}
_AUDIT_LOCK = threading.Lock()
_AUDIT_TTL = 300.0
_AUDIT_CACHE_MAX = 32


def auditar_com_cache(repo, filtros: dict) -> dict:
    chave = (id(repo), tuple(sorted(filtros.items())))
    agora = time.monotonic()
    with _AUDIT_LOCK:
        item = _AUDIT_CACHE.get(chave)
        if item and agora - item[0] < _AUDIT_TTL:
            return item[1]
    resultado = repo.auditar(**filtros)
    with _AUDIT_LOCK:
        if len(_AUDIT_CACHE) >= _AUDIT_CACHE_MAX:
            mais_antigo = min(_AUDIT_CACHE, key=lambda k: _AUDIT_CACHE[k][0])
            _AUDIT_CACHE.pop(mais_antigo, None)
        _AUDIT_CACHE[chave] = (agora, resultado)
    return resultado


def limpar_cache_auditorias() -> None:
    with _AUDIT_LOCK:
        _AUDIT_CACHE.clear()


def _somente_digitos(valor: str) -> str:
    return "".join(ch for ch in str(valor or "") if ch.isdigit())


class ApiState:
    """Conexao unica com o banco, compartilhada pelo pool do ``Database``."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.db = Database(settings.db)
        self.db.connect()
        self.repo = Repository(self.db)

    def close(self) -> None:
        try:
            self.db.close()
        except Exception:  # noqa: BLE001
            pass


class Handler(BaseHTTPRequestHandler):
    state: object
    api_key: str = ""
    demo: bool = False

    # --------------------------------------------------------------- resposta
    def _send(
        self,
        status: int,
        body: bytes,
        content_type: str = "application/json",
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "X-API-Key, Content-Type")
        self.send_header("Access-Control-Expose-Headers", "X-Total-Count")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for chave, valor in (extra_headers or {}).items():
            self.send_header(chave, valor)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, data, extra_headers: dict[str, str] | None = None) -> None:
        self._send(status, _jsonify(data), extra_headers=extra_headers)

    def _erro(self, status: int, mensagem: str) -> None:
        self._json(status, {"erro": mensagem})

    # ------------------------------------------------------------ autenticacao
    def _auth_ok(self) -> bool:
        if not self.api_key:
            return True
        params = self._params()
        enviada = params.get("key", "") or self.headers.get("X-API-Key", "")
        return hmac.compare_digest(enviada, self.api_key)

    # --------------------------------------------------------------- utilitarios
    def _params(self) -> dict[str, str]:
        return {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}

    @staticmethod
    def _int(valor, padrao=None):
        try:
            return int(valor) if valor is not None and str(valor) != "" else padrao
        except (TypeError, ValueError):
            return padrao

    @staticmethod
    def _float(valor, padrao=None):
        try:
            return float(valor) if valor is not None and str(valor) != "" else padrao
        except (TypeError, ValueError):
            return padrao

    @staticmethod
    def _periodo(params: dict[str, str]) -> dict[str, object]:
        filtros: dict[str, object] = {
            "ano": Handler._int(params.get("ano")),
            "mes": Handler._int(params.get("mes")),
            "fonte": params.get("fonte") or None,
            "categoria": params.get("categoria") or None,
            "partido": params.get("partido") or None,
            "uf": params.get("uf") or None,
            "parlamentar_id": Handler._int(params.get("parlamentar_id")),
            "fornecedor": params.get("fornecedor") or None,
            "valor_min": Handler._float(params.get("valor_min")),
            "severidade": params.get("severidade") or None,
            "regra": params.get("regra") or None,
        }
        return {k: v for k, v in filtros.items() if v is not None}

    def _paginacao(self, params: dict[str, str]) -> tuple[int, int]:
        limite = self._int(params.get("limite"), 50) or 50
        offset = self._int(params.get("offset"), 0) or 0
        limite = max(1, min(int(limite), 1000))
        offset = max(0, int(offset))
        return limite, offset

    # ------------------------------------------------------------------- rotas
    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "X-API-Key, Content-Type")
        self.send_header("Access-Control-Max-Age", "86400")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self) -> None:  # noqa: N802
        self.do_GET()

    def do_POST(self) -> None:  # noqa: N802
        self._erro(405, "A API e somente leitura.")

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        params = self._params()

        # Rotas publicas
        if path == "/health":
            self._json(
                200,
                {
                    "status": "ok",
                    "versao": APP_VERSION,
                    "modo_demo": bool(self.demo),
                    "hora": datetime.now(timezone.utc).isoformat(),
                },
            )
            return
        if path in ("/", "/index.html"):
            arquivo = WEB_DIR / "index.html"
            if arquivo.exists():
                self._send(200, arquivo.read_bytes(), "text/html")
            else:
                self._send(
                    200,
                    b"<h1>Corrupoliticos API</h1><p>Interface web nao encontrada.</p>",
                    "text/html",
                )
            return
        if path in ("/api", "/api/docs"):
            self._json(
                200,
                {
                    "nome": "Corrupoliticos API",
                    "versao": APP_VERSION,
                    "somente_leitura": True,
                    "autenticacao": (
                        "Envie a chave em ?key=... ou no header X-API-Key. "
                        "Sem chave configurada no servidor, o acesso e livre."
                    ),
                    "rotas": ROTAS,
                    "aviso": AVISO_LEGAL,
                },
            )
            return
        if path == "/api/regras":
            self._json(200, self._regras())
            return

        if not self._auth_ok():
            self._erro(401, "Chave de API invalida ou ausente.")
            return

        repo = getattr(self.state, "repo", self.state)
        try:
            if path == "/api/estatisticas":
                self._estatisticas(repo, params)
                return
            if path == "/api/parlamentares":
                self._parlamentares(repo, params)
                return
            if path.startswith("/api/parlamentares/"):
                self._parlamentar_rotas(repo, path, params)
                return
            if path == "/api/fornecedores":
                self._fornecedores(repo, params)
                return
            if path.startswith("/api/fornecedores/"):
                self._fornecedor_detalhe(repo, path)
                return
            if path == "/api/auditoria":
                filtros = self._periodo(params)
                filtros["limite"] = min(self._int(params.get("limite"), 800) or 800, 5000)
                self._json(200, auditar_com_cache(repo, filtros))
                return
            if path == "/api/alertas":
                alertas = repo.listar_alertas(
                    apenas_nao_lidos=params.get("nao_lidos") == "1",
                    limite=min(self._int(params.get("limite"), 200) or 200, 1000),
                )
                self._json(200, {"total": len(alertas), "itens": alertas})
                return
            if path == "/api/conferencias":
                confs = repo.listar_conferencias(
                    status=params.get("status") or None,
                    limite=min(self._int(params.get("limite"), 500) or 500, 2000),
                )
                self._json(200, {"total": len(confs), "itens": confs})
                return
            if path == "/api/precos":
                from src.services import precos as P

                categoria = (params.get("categoria") or "").strip() or None
                if categoria:
                    linhas = repo.precos_referencia(categoria=categoria)
                else:
                    linhas = repo.precos_referencia()
                self._json(
                    200,
                    {
                        "fonte": P.FONTE_NOME,
                        "fonte_url": P.FONTE_URL,
                        "aviso": (
                            "Precos de referencia sao ordens de grandeza para "
                            "conferencia. Nao provam sobrepreco, erro ou "
                            "irregularidade."
                        ),
                        "amostra_minima": P.AMOSTRA_MINIMA,
                        "catalogo": P.catalogo_referencias(),
                        "sem_referencia": P.categorias_sem_referencia(),
                        "resumo": P.resumo_cache(linhas),
                        "total": len(linhas),
                        "itens": linhas,
                    },
                )
                return
            self._erro(404, "Rota nao encontrada.")
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            # O cliente fechou a aba ou cancelou a requisicao durante a resposta.
            return
        except ValueError as exc:
            self._erro(400, str(exc))
        except Exception as exc:  # noqa: BLE001
            self._erro(500, f"Falha ao processar a consulta: {exc}")

    # ---------------------------------------------------------- implementacoes
    def _regras(self) -> dict:
        from src.audit import regras as R

        itens = []
        for info in R.REGRAS.values():
            itens.append(
                {
                    "id": info.id,
                    "titulo": info.titulo,
                    "descricao": info.descricao,
                    "severidade": info.severidade,
                    "como_calcula": info.como_calcula,
                    "base_legal": info.base_legal,
                    "cruzamento": info.id in R.CROSSAMENTOS,
                    "sessao": info.id
                    in (
                        "documento_reapresentado",
                        "deslocamento_voo",
                        "glosa_recorrente",
                        "salto_de_gasto",
                    ),
                }
            )
        return {
            "total": len(itens),
            "cruzamentos": len(R.CROSSAMENTOS),
            "itens": itens,
            "aviso": AVISO_LEGAL,
        }

    def _estatisticas(self, repo, params: dict[str, str]) -> None:
        ano = self._int(params.get("ano"))
        mes = self._int(params.get("mes"))
        resumo = repo.resumo(ano=ano, mes=mes)
        alertas = repo.contar_alertas_nao_lidos()
        opcoes = repo.opcoes_filtros()
        self._json(
            200,
            {
                "periodo": {"ano": ano, "mes": mes},
                "resumo": resumo,
                "anos_disponiveis": repo.anos_disponiveis(),
                "opcoes": opcoes,
                "alertas_nao_lidos": alertas,
                "gerado_em": datetime.now(timezone.utc).isoformat(),
                "aviso": AVISO_LEGAL,
            },
        )

    def _parlamentares(self, repo, params: dict[str, str]) -> None:
        limite, offset = self._paginacao(params)
        # Carrega o conjunto filtrado (aprox. 600 parlamentares) para informar
        # o total real e paginar sem uma segunda consulta de contagem.
        todas = repo.explorar(
            nome=params.get("q") or None,
            cargo=params.get("cargo") or None,
            partido=params.get("partido") or None,
            uf=params.get("uf") or None,
            ano=self._int(params.get("ano")),
            mes=self._int(params.get("mes")),
            categoria_nome=params.get("categoria") or None,
            ordenacao=params.get("ordenacao") or "total_desc",
            limite=None,
        )
        total = len(todas)
        pagina = todas[offset: offset + limite]
        self._json(
            200,
            {
                "total": total,
                "limite": limite,
                "offset": offset,
                "itens": pagina,
            },
        )

    def _parlamentar_rotas(self, repo, path: str, params: dict[str, str]) -> None:
        partes = [p for p in path.split("/") if p]
        if len(partes) < 3:
            self._erro(404, "Rota nao encontrada.")
            return
        try:
            pid = int(partes[2])
        except ValueError:
            self._erro(400, "Identificador de parlamentar invalido.")
            return
        if len(partes) == 3:
            dados = repo.parlamentar(pid)
            if not dados:
                self._erro(404, "Parlamentar nao encontrado.")
                return
            dados = dict(dados)
            resumo = repo.resumo_parlamentar(
                pid,
                ano=self._int(params.get("ano")),
                mes=self._int(params.get("mes")),
            )
            dados["resumo"] = resumo
            dados["total"] = resumo.get("total", 0)
            dados["notas"] = resumo.get("notas", 0)
            self._json(200, dados)
            return
        if len(partes) == 4 and partes[3] == "despesas":
            limite, offset = self._paginacao(params)
            total = repo.contar_despesas_parlamentar(
                pid,
                ano=self._int(params.get("ano")),
                mes=self._int(params.get("mes")),
                categoria_nome=params.get("categoria") or None,
            )
            itens = repo.despesas_parlamentar(
                pid,
                ano=self._int(params.get("ano")),
                mes=self._int(params.get("mes")),
                categoria_nome=params.get("categoria") or None,
                limite=limite,
                offset=offset,
            )
            self._json(
                200,
                {"total": total, "limite": limite, "offset": offset, "itens": itens},
            )
            return
        if len(partes) == 4 and partes[3] == "indicios":
            filtros = {
                "ano": self._int(params.get("ano")),
                "mes": self._int(params.get("mes")),
                "parlamentar_id": pid,
                "limite": 800,
            }
            filtros = {k: v for k, v in filtros.items() if v is not None}
            self._json(200, auditar_com_cache(repo, filtros))
            return
        self._erro(404, "Rota nao encontrada.")

    def _fornecedores(self, repo, params: dict[str, str]) -> None:
        cnpj = _somente_digitos(params.get("cnpj") or "")
        if cnpj:
            self._json(200, self._fornecedor_item(repo, cnpj))
            return
        limite, offset = self._paginacao(params)
        rows = repo.fornecedores_unicos(
            ano=self._int(params.get("ano")),
            mes=self._int(params.get("mes")),
            valor_min=self._float(params.get("valor_min")),
            limite=None,
        )
        total = len(rows)
        self._json(
            200,
            {
                "total": total,
                "limite": limite,
                "offset": offset,
                "itens": rows[offset: offset + limite],
            },
        )

    @staticmethod
    def _fornecedor_item(repo, cnpj: str) -> dict:
        if len(cnpj) != 14:
            raise ValueError("CNPJ invalido: informe os 14 digitos.")
        mapa = repo.fornecedores_mapa([cnpj])
        if mapa:
            item = dict(mapa.get(cnpj) or list(mapa.values())[0])
        else:
            item = {
                "cnpj": cnpj,
                "razao_social": None,
                "cadastro": False,
                "aviso": (
                    "Cadastro ainda nao enriquecido. O resumo abaixo vem das "
                    "notas sincronizadas."
                ),
            }
        item["resumo"] = repo.fornecedor_resumo(cnpj)
        return item

    def _fornecedor_detalhe(self, repo, path: str) -> None:
        partes = [p for p in path.split("/") if p]
        if len(partes) != 3:
            self._erro(404, "Rota nao encontrada.")
            return
        cnpj = _somente_digitos(partes[2])
        self._json(200, self._fornecedor_item(repo, cnpj))

    def log_message(self, format, *args) -> None:  # noqa: A003
        return


def criar_servidor(
    estado,
    host: str = "127.0.0.1",
    port: int = 8000,
    api_key: str = "",
    *,
    demo: bool = False,
) -> ThreadingHTTPServer:
    """Cria o servidor HTTP (porta 0 escolhe uma livre, util em testes)."""
    configurado = type(
        "HandlerConfigurado",
        (Handler,),
        {
            "state": estado,
            "api_key": (api_key or "").strip(),
            "demo": bool(demo),
        },
    )
    return ThreadingHTTPServer((host, int(port)), configurado)


def main() -> None:
    # Carrega .env/config antes de ler API_KEY do ambiente.
    settings = Settings.load()
    parser = argparse.ArgumentParser(description="API HTTP do Corrupoliticos")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--api-key", default=os.environ.get("API_KEY", ""))
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Usa dados ficticios em memoria (nao acessa o MySQL).",
    )
    args = parser.parse_args()

    if args.demo:
        from src.demo import DemoRepository

        estado = DemoRepository()
        print("Modo demo: dados ficticios, nenhum banco acessado.")
    else:
        settings.db.port = settings.db.port or 3306
        try:
            estado = ApiState(settings)
        except Exception as exc:  # noqa: BLE001
            print("Nao foi possivel conectar ao banco:")
            print(f"  {exc}")
            print("Verifique se o MySQL/MariaDB esta ligado (INICIAR.bat) ou use --demo.")
            return

    if args.host not in ("127.0.0.1", "localhost", "::1") and not (args.api_key or "").strip():
        print("ATENCAO: a API esta exposta na rede sem chave. Use --api-key.")

    httpd = criar_servidor(estado, args.host, args.port, args.api_key, demo=args.demo)
    host, porta = httpd.server_address[:2]
    print(f"API Corrupoliticos em http://{host}:{porta}/")
    print(f"Documentacao: http://{host}:{porta}/api/docs")
    print("Ctrl+C para encerrar.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if hasattr(estado, "close"):
            estado.close()
        httpd.server_close()


if __name__ == "__main__":
    main()
