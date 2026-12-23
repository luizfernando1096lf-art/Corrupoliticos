"""Download e cache local das fotos oficiais dos parlamentares."""
from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import Callable

import requests
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QPixmap

from src.config import user_data_dir
from src.utils.logging_setup import get_logger

logger = get_logger("corrupoliticos.photos")

CACHE_DIR = user_data_dir() / "photos"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

PhotoCallback = Callable[[QPixmap | None], None]


def cached_path(url: str) -> Path:
    digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
    return CACHE_DIR / f"{digest}.img"


class _DownloadTask(QRunnable):
    def __init__(self, service: "PhotoService", url: str) -> None:
        super().__init__()
        self.service = service
        self.url = url

    def run(self) -> None:  # pragma: no cover - executado em thread
        destino = cached_path(self.url)
        try:
            if destino.exists() and destino.stat().st_size > 256:
                data = destino.read_bytes()
            else:
                response = requests.get(
                    self.url,
                    timeout=(5, 20),
                    headers={"User-Agent": "Corrupoliticos/1.0"},
                )
                if response.status_code != 200 or not response.content:
                    self.service._failed.emit(self.url)
                    return
                data = response.content
                if len(data) > 256:
                    destino.write_bytes(data)
            self.service._ready.emit(self.url, data)
        except Exception as exc:  # pragma: no cover - rede
            logger.debug("Falha ao baixar foto %s: %s", self.url, exc)
            self.service._failed.emit(self.url)


class PhotoService(QObject):
    """Serviço singleton com cache em disco e em memória."""

    _ready = Signal(str, bytes)
    _failed = Signal(str)

    _instance: "PhotoService | None" = None

    def __init__(self) -> None:
        super().__init__()
        self._callbacks: dict[str, list[PhotoCallback]] = {}
        self._memory: dict[str, QPixmap] = {}
        self._lock = threading.Lock()
        self._pool = QThreadPool.globalInstance()
        self._pool.setMaxThreadCount(min(6, max(2, self._pool.maxThreadCount())))
        self._ready.connect(self._on_ready)
        self._failed.connect(self._on_failed)

    @classmethod
    def instance(cls) -> "PhotoService":
        if cls._instance is None:
            cls._instance = PhotoService()
        return cls._instance

    def request(self, url: str | None, callback: PhotoCallback) -> None:
        if not url:
            callback(None)
            return
        url = url.strip()
        if not url.startswith("http"):
            callback(None)
            return
        if url in self._memory:
            callback(self._memory[url])
            return

        destino = cached_path(url)
        if destino.exists() and destino.stat().st_size > 256:
            pixmap = QPixmap(str(destino))
            if not pixmap.isNull():
                self._memory[url] = pixmap
                callback(pixmap)
                return

        with self._lock:
            if url in self._callbacks:
                self._callbacks[url].append(callback)
                return
            self._callbacks[url] = [callback]
        self._pool.start(_DownloadTask(self, url))

    def _on_ready(self, url: str, data: bytes) -> None:
        pixmap = QPixmap()
        pixmap.loadFromData(data)
        if pixmap.isNull():
            self._on_failed(url)
            return
        self._memory[url] = pixmap
        with self._lock:
            callbacks = self._callbacks.pop(url, [])
        for callback in callbacks:
            try:
                callback(pixmap)
            except RuntimeError:
                continue

    def _on_failed(self, url: str) -> None:
        with self._lock:
            callbacks = self._callbacks.pop(url, [])
        for callback in callbacks:
            try:
                callback(None)
            except RuntimeError:
                continue
