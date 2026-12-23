"""Configuração da aplicação (banco, diretórios, parâmetros de rede)."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

APP_NAME = "Corrupoliticos"
APP_TITLE = "Corrupoliticos — Transparência Parlamentar"
APP_VERSION = "1.0.0"

# Anos usados como sugestão na Central de Sincronização.
DEFAULT_SYNC_YEARS = (2023, 2024, 2025, 2026)


def project_dir() -> Path:
    """Diretório base do código (ou do executável empacotado)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_path(relative: str) -> Path:
    """Resolve um recurso embarcado pelo PyInstaller (--add-data)."""
    bundle_dir = getattr(sys, "_MEIPASS", None)
    if bundle_dir:
        candidate = Path(bundle_dir) / relative
        if candidate.exists():
            return candidate
    return project_dir() / relative


def user_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    root = Path(base) if base else Path.home() / ".local" / "share"
    path = root / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_file() -> Path:
    override = os.environ.get("CORRUPOLITICOS_CONFIG")
    if override:
        return Path(override).expanduser()
    return user_data_dir() / "config.env"


@dataclass
class DatabaseConfig:
    host: str = "127.0.0.1"
    port: int = 3306
    user: str = "root"
    password: str = ""
    database: str = "corrupoliticos"

    def is_complete(self) -> bool:
        return bool(self.host and self.port and self.user and self.database)


@dataclass
class Settings:
    db: DatabaseConfig = field(default_factory=DatabaseConfig)
    http_timeout: int = 45
    rate_limit_interval: float = 0.22
    photo_cache_dir: Path = field(default_factory=lambda: user_data_dir() / "photos")
    log_dir: Path = field(default_factory=lambda: user_data_dir() / "logs")
    config_path: Path = field(default_factory=config_file)
    ai_api_key: str = ""
    ai_base_url: str = "https://api.openai.com/v1"
    ai_model: str = "gpt-4o-mini"
    ai_timeout: int = 60
    portal_transparencia_api_key: str = ""

    @property
    def ai_disponivel(self) -> bool:
        return bool(self.ai_api_key.strip())

    @property
    def portal_disponivel(self) -> bool:
        return bool(self.portal_transparencia_api_key.strip())

    # ------------------------------------------------------------------ load
    @classmethod
    def load(cls) -> "Settings":
        env_local = project_dir() / ".env"
        if env_local.exists():
            load_dotenv(env_local, override=False, encoding="utf-8")
        cfg = config_file()
        if cfg.exists():
            load_dotenv(cfg, override=True, encoding="utf-8")

        def _int(name: str, default: int) -> int:
            raw = os.environ.get(name, "").strip()
            try:
                return int(raw) if raw else default
            except ValueError:
                return default

        def _float(name: str, default: float) -> float:
            raw = os.environ.get(name, "").strip()
            try:
                return float(raw) if raw else default
            except ValueError:
                return default

        port = _int("DB_PORT", 3306)
        settings = cls(
            db=DatabaseConfig(
                host=os.environ.get("DB_HOST", "127.0.0.1").strip() or "127.0.0.1",
                port=port if 0 < port < 65536 else 3306,
                user=os.environ.get("DB_USER", "root").strip() or "root",
                password=os.environ.get("DB_PASSWORD", ""),
                database=os.environ.get("DB_NAME", "corrupoliticos").strip() or "corrupoliticos",
            ),
            http_timeout=max(5, _int("HTTP_TIMEOUT", 45)),
            rate_limit_interval=max(0.0, _float("RATE_LIMIT_INTERVAL", 0.22)),
            photo_cache_dir=Path(os.environ.get("PHOTO_CACHE_DIR") or (user_data_dir() / "photos")),
            log_dir=Path(os.environ.get("LOG_DIR") or (user_data_dir() / "logs")),
            config_path=config_file(),
            ai_api_key=(
                os.environ.get("AI_API_KEY") or os.environ.get("OPENAI_API_KEY") or ""
            ).strip(),
            ai_base_url=(os.environ.get("AI_BASE_URL") or "https://api.openai.com/v1").strip(),
            ai_model=(os.environ.get("AI_MODEL") or "gpt-4o-mini").strip(),
            ai_timeout=max(10, _int("AI_TIMEOUT", 60)),
            portal_transparencia_api_key=(
                os.environ.get("PORTAL_TRANSPARENCIA_API_KEY")
                or os.environ.get("TRANSPARENCY_API_KEY")
                or ""
            ).strip(),
        )
        settings.photo_cache_dir.mkdir(parents=True, exist_ok=True)
        settings.log_dir.mkdir(parents=True, exist_ok=True)
        return settings

    # ------------------------------------------------------------------ save
    def save_database(self, db: DatabaseConfig | None = None) -> Path:
        """Persiste a configuração do banco no arquivo de usuário."""
        if db is not None:
            self.db = db
        path = self.config_path
        path.parent.mkdir(parents=True, exist_ok=True)
        content = (
            "# Configuração local do Corrupoliticos (gerada pela Central de Sincronização)\n"
            f"DB_HOST={self.db.host}\n"
            f"DB_PORT={self.db.port}\n"
            f"DB_USER={self.db.user}\n"
            f"DB_PASSWORD={self.db.password}\n"
            f"DB_NAME={self.db.database}\n"
            f"HTTP_TIMEOUT={self.http_timeout}\n"
            f"RATE_LIMIT_INTERVAL={self.rate_limit_interval}\n"
        )
        path.write_text(content, encoding="utf-8")
        return path
