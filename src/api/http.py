"""Cliente HTTP resiliente: rate limiting, retries com backoff e paginação."""
from __future__ import annotations

import http.client
import random
import threading
import time
from typing import Any, Callable
from urllib.parse import urljoin

import requests
from requests.adapters import HTTPAdapter
from requests.exceptions import ChunkedEncodingError

from src.utils.logging_setup import get_logger

logger = get_logger("corrupoliticos.http")

USER_AGENT = (
    "Corrupoliticos/1.0 (aplicativo de transparencia publica; "
    "https://dadosabertos.camara.leg.br; https://legis.senado.leg.br)"
)

RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504, 522, 524}


class ApiError(RuntimeError):
    """Falha definitiva de comunicação com uma API pública."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class CancelledError(RuntimeError):
    """Sincronização cancelada pelo usuário."""


class HttpClient:
    def __init__(
        self,
        base_url: str = "",
        *,
        timeout: int = 45,
        min_interval: float = 0.22,
        max_retries: int = 4,
        cancel_event: threading.Event | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/") + "/" if base_url else ""
        self.timeout = (min(timeout, 15), timeout)
        self.min_interval = max(0.0, min_interval)
        self.max_retries = max(1, max_retries)
        self.cancel_event = cancel_event
        self._lock = threading.Lock()
        self._last_request = 0.0
        self._session = requests.Session()
        self._session.headers.update(
            {"User-Agent": USER_AGENT, "Accept": "application/json, text/csv, */*;q=0.8"}
        )
        adapter = HTTPAdapter(pool_connections=4, pool_maxsize=8, max_retries=0)
        self._session.mount("https://", adapter)
        self._session.mount("http://", adapter)

    # -------------------------------------------------------------- helpers
    def _check_cancel(self) -> None:
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise CancelledError("Operação cancelada pelo usuário.")

    def _throttle(self) -> None:
        if self.min_interval <= 0:
            return
        with self._lock:
            elapsed = time.monotonic() - self._last_request
            remaining = self.min_interval - elapsed
            if remaining > 0:
                time.sleep(remaining + random.uniform(0, 0.05))
            self._last_request = time.monotonic()

    def _sleep_backoff(self, attempt: int) -> None:
        delay = min(30.0, (2 ** attempt) + random.uniform(0, 0.6))
        logger.debug("Aguardando %.1fs antes de tentar novamente", delay)
        if self.cancel_event is not None:
            if self.cancel_event.wait(delay):
                raise CancelledError("Operação cancelada pelo usuário.")
        else:
            time.sleep(delay)

    def _url(self, path: str) -> str:
        if path.startswith("http://") or path.startswith("https://"):
            return path
        return urljoin(self.base_url, path.lstrip("/"))

    # ------------------------------------------------------------------ GET
    def get(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        timeout: int | None = None,
    ) -> requests.Response:
        url = self._url(path)
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            self._check_cancel()
            self._throttle()
            try:
                response = self._session.get(
                    url, params=params, timeout=timeout or self.timeout, stream=True
                )
            except requests.RequestException as exc:
                last_error = exc
                logger.warning("Falha de rede (%s/%s) em %s: %s", attempt + 1, self.max_retries, url, exc)
                if attempt + 1 < self.max_retries:
                    self._sleep_backoff(attempt)
                continue

            if response.status_code in RETRY_STATUS:
                last_error = ApiError(f"HTTP {response.status_code} em {url}", status_code=response.status_code)
                retry_after = response.headers.get("Retry-After")
                response.close()
                logger.warning(
                    "HTTP %s (%s/%s) em %s", last_error, attempt + 1, self.max_retries, url
                )
                if retry_after:
                    try:
                        wait = min(60.0, float(retry_after))
                        if self.cancel_event is not None:
                            if self.cancel_event.wait(wait):
                                raise CancelledError
                        else:
                            time.sleep(wait)
                    except (TypeError, ValueError):
                        self._sleep_backoff(attempt)
                elif attempt + 1 < self.max_retries:
                    self._sleep_backoff(attempt)
                continue

            if response.status_code >= 400:
                body = ""
                try:
                    body = response.text[:300]
                except Exception:  # pragma: no cover - resposta sem corpo
                    pass
                response.close()
                raise ApiError(
                    f"HTTP {response.status_code} em {url}. {body}".strip(),
                    status_code=response.status_code,
                )

            return response

        raise ApiError(f"Não foi possível acessar {url}: {last_error}")

    def get_json(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        response = self.get(path, params=params)
        try:
            return response.json()
        except ValueError as exc:
            raise ApiError(f"Resposta JSON inválida de {response.url}") from exc
        finally:
            response.close()

    def get_bytes(
        self,
        path: str,
        *,
        progress: Callable[[int, int], None] | None = None,
        chunk_size: int = 64 * 1024,
    ) -> bytes:
        """Baixa conteúdo binário tolerando conexões interrompidas."""
        url = self._url(path)
        last_error: Exception | None = None
        for attempt in range(self.max_retries):
            self._check_cancel()
            self._throttle()
            buffer = bytearray()
            total = 0
            try:
                with self._session.get(url, timeout=self.timeout, stream=True) as response:
                    if response.status_code >= 400:
                        raise ApiError(f"HTTP {response.status_code} ao baixar {url}")
                    total = int(response.headers.get("Content-Length") or 0)
                    for chunk in response.iter_content(chunk_size=chunk_size):
                        self._check_cancel()
                        if not chunk:
                            continue
                        buffer.extend(chunk)
                        if progress:
                            progress(len(buffer), total)
            except (requests.RequestException, http.client.IncompleteRead, ChunkedEncodingError) as exc:
                last_error = exc
                partial = bytes(buffer)
                expected = total or len(partial)
                logger.warning(
                    "Download interrompido (%s/%s) em %s: %s (%d/%d bytes)",
                    attempt + 1,
                    self.max_retries,
                    url,
                    exc,
                    len(partial),
                    expected,
                )
                # Arquivos grandes do Senado às vezes perdem apenas o último chunk.
                if partial and expected and len(partial) >= expected * 0.995:
                    return partial
                if attempt + 1 < self.max_retries:
                    self._sleep_backoff(attempt)
                continue
            return bytes(buffer)
        raise ApiError(f"Falha ao baixar {url}: {last_error}")

    # ------------------------------------------------------------ paginação
    def paginate(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        items_key: str = "dados",
        page_size: int = 100,
        max_pages: int = 500,
        on_page: Callable[[int, int], None] | None = None,
    ) -> list[dict[str, Any]]:
        """Percorre todas as páginas seguindo ``links[rel=next]``."""
        results: list[dict[str, Any]] = []
        next_url: str | None = self._url(path)
        query: dict[str, Any] | None = dict(params or {})
        page = 1
        while next_url and page <= max_pages:
            payload = self.get_json(next_url, params=query)
            query = None
            if isinstance(payload, list):
                rows = payload
            elif isinstance(payload, dict):
                rows = payload.get(items_key) or []
            else:
                rows = []
            if not isinstance(rows, list):
                rows = [rows]
            results.extend(row for row in rows if isinstance(row, dict))
            if on_page:
                on_page(page, len(results))

            next_url = None
            if isinstance(payload, dict):
                for link in payload.get("links") or []:
                    if isinstance(link, dict) and link.get("rel") == "next":
                        next_url = link.get("href")
                        break
            if not next_url and len(rows) >= page_size:
                # Algumas APIs não devolvem 'next'; segue por página.
                page += 1
                next_url = self._url(path)
                query = dict(params or {})
                query["pagina"] = page
            else:
                page += 1
            if not rows:
                break
        return results
