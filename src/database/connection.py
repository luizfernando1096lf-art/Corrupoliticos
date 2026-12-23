"""Conexão com MySQL: criação do banco, pool e execução do schema."""
from __future__ import annotations

import re
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

import mysql.connector
from mysql.connector import Error as MySQLError
from mysql.connector import pooling

from src.config import DatabaseConfig, resource_path
from src.utils.logging_setup import get_logger

logger = get_logger("corrupoliticos.database")

_POOL_NAME = "corrupoliticos_pool"
_DB_NAME_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")

# Índices adicionados depois da versão inicial do esquema. São criados de
# forma tolerante para não impedir a abertura em bancos já existentes.
_INDICES_AUDITORIA = {
    "ix_despesa_documento": "ALTER TABLE despesas ADD INDEX ix_despesa_documento (documento)",
    "ix_despesa_fornecedor_nome": (
        "ALTER TABLE despesas ADD INDEX ix_despesa_fornecedor_nome (fornecedor(80))"
    ),
    "ix_despesa_categoria_ano": (
        "ALTER TABLE despesas ADD INDEX ix_despesa_categoria_ano (categoria_id, ano)"
    ),
    "ix_despesa_parlamentar_fornecedor": (
        "ALTER TABLE despesas ADD INDEX ix_despesa_parlamentar_fornecedor "
        "(parlamentar_id, cnpj_cpf_fornecedor)"
    ),
    "ix_despesa_fonte_ano": (
        "ALTER TABLE despesas ADD INDEX ix_despesa_fonte_ano (fonte, ano)"
    ),
}

# Colunas adicionadas depois da versão inicial do esquema. Aplicadas de forma
# tolerante para que bancos já sincronizados ganhem o campo sem reinstalação.
_COLUNAS_FORNECEDORES = {
    "capital_social": "ALTER TABLE fornecedores ADD COLUMN capital_social DECIMAL(15,2) NULL AFTER cnae_descricao",
    "natureza_juridica": "ALTER TABLE fornecedores ADD COLUMN natureza_juridica VARCHAR(120) NULL AFTER capital_social",
    "porte": "ALTER TABLE fornecedores ADD COLUMN porte VARCHAR(60) NULL AFTER natureza_juridica",
    "endereco": "ALTER TABLE fornecedores ADD COLUMN endereco VARCHAR(500) NULL AFTER porte",
    "telefone": "ALTER TABLE fornecedores ADD COLUMN telefone VARCHAR(80) NULL AFTER endereco",
    "email": "ALTER TABLE fornecedores ADD COLUMN email VARCHAR(160) NULL AFTER telefone",
}

# A lista de deputados publica só o nome de urna; o nome civil completo vem do
# detalhe de cada parlamentar e é usado para conferir bilhetes abreviados.
_COLUNAS_PARLAMENTARES = {
    "nome_civil": (
        "ALTER TABLE parlamentares ADD COLUMN nome_civil VARCHAR(180) NULL "
        "COMMENT 'Nome civil completo publicado pela casa' "
        "AFTER nome_normalizado"
    ),
}

_TABELAS_NOVAS = {
    "fornecedores_socios": (
        "CREATE TABLE IF NOT EXISTS fornecedores_socios ("
        "cnpj VARCHAR(20) NOT NULL, nome VARCHAR(255) NOT NULL, "
        "documento VARCHAR(20) NULL, qualificacao VARCHAR(120) NULL, "
        "desde VARCHAR(20) NULL, "
        "atualizado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP "
        "ON UPDATE CURRENT_TIMESTAMP, "
        "PRIMARY KEY (cnpj, nome), KEY ix_socio_nome (nome))"
        " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
    ),
    "fornecedores_sancoes": (
        "CREATE TABLE IF NOT EXISTS fornecedores_sancoes ("
        "id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, cnpj VARCHAR(20) NOT NULL, "
        "tipo VARCHAR(80) NULL, orgao VARCHAR(255) NULL, inicio DATE NULL, "
        "fim DATE NULL, motivo VARCHAR(500) NULL, "
        "fonte VARCHAR(40) NOT NULL DEFAULT 'portal_transparencia', "
        "consultado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "PRIMARY KEY (id), KEY ix_sancao_cnpj (cnpj), KEY ix_sancao_periodo (inicio, fim))"
        " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
    ),
    "sancoes_pessoas": (
        "CREATE TABLE IF NOT EXISTS sancoes_pessoas ("
        "id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, "
        "fonte VARCHAR(20) NOT NULL, tipo_pessoa CHAR(1) NOT NULL, "
        "documento VARCHAR(20) NULL, nome VARCHAR(255) NOT NULL, "
        "nome_chave VARCHAR(255) NOT NULL, categoria VARCHAR(255) NULL, "
        "orgao VARCHAR(255) NULL, inicio DATE NULL, fim DATE NULL, "
        "processo VARCHAR(120) NULL, fundamentacao VARCHAR(500) NULL, "
        "uf_orgao VARCHAR(2) NULL, "
        "importado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "PRIMARY KEY (id), KEY ix_sancao_pessoa_chave (nome_chave), "
        "KEY ix_sancao_pessoa_doc (documento), KEY ix_sancao_pessoa_fonte (fonte))"
        " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
    ),
    "conferencias": (
        "CREATE TABLE IF NOT EXISTS conferencias ("
        "id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, parlamentar_id BIGINT UNSIGNED NULL, "
        "regra VARCHAR(80) NOT NULL, despesas_ids VARCHAR(500) NULL, "
        "status VARCHAR(20) NOT NULL DEFAULT 'em_analise', "
        "justificativa TEXT NULL, responsavel VARCHAR(120) NULL, "
        "criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "atualizado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP, "
        "PRIMARY KEY (id), KEY ix_conf_parlamentar (parlamentar_id), "
        "KEY ix_conf_regra (regra), KEY ix_conf_status (status))"
        " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
    ),
    "alertas": (
        "CREATE TABLE IF NOT EXISTS alertas ("
        "id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, tipo VARCHAR(40) NOT NULL, "
        "chave VARCHAR(255) NULL, titulo VARCHAR(255) NOT NULL, descricao TEXT NULL, "
        "parlamentar_id BIGINT UNSIGNED NULL, fornecedor VARCHAR(255) NULL, "
        "cnpj VARCHAR(20) NULL, despesa_id BIGINT UNSIGNED NULL, regra VARCHAR(80) NULL, "
        "lido TINYINT(1) NOT NULL DEFAULT 0, criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "PRIMARY KEY (id), KEY ix_alerta_lido (lido), KEY ix_alerta_criado (criado_em), "
        "KEY ix_alerta_chave (chave), KEY ix_alerta_parlamentar (parlamentar_id))"
        " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
    ),
    "precos_referencia": (
        "CREATE TABLE IF NOT EXISTS precos_referencia ("
        "id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT, "
        "categoria VARCHAR(120) NOT NULL, tipo VARCHAR(20) NOT NULL, "
        "codigo VARCHAR(20) NOT NULL, nome VARCHAR(255) NOT NULL, "
        "unidade VARCHAR(40) NULL, mediana DECIMAL(15,4) NULL, "
        "p25 DECIMAL(15,4) NULL, p75 DECIMAL(15,4) NULL, "
        "minimo DECIMAL(15,4) NULL, maximo DECIMAL(15,4) NULL, "
        "amostra INT NOT NULL DEFAULT 0, periodo_inicio DATE NULL, "
        "periodo_fim DATE NULL, fonte VARCHAR(255) NULL, url VARCHAR(500) NULL, "
        "erro VARCHAR(255) NULL, "
        "consultado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, "
        "PRIMARY KEY (id), UNIQUE KEY uq_preco_categoria (categoria), "
        "KEY ix_preco_codigo (tipo, codigo))"
        " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci"
    ),
}

_COLUNAS_NOVAS = {
    "valor_glosa": (
        "ALTER TABLE despesas ADD COLUMN valor_glosa DECIMAL(15,2) NULL "
        "COMMENT 'Valor glosado (nao restituido). NULL = nao informado pela fonte' "
        "AFTER valor_documento"
    ),
    "passageiro": (
        "ALTER TABLE despesas ADD COLUMN passageiro VARCHAR(255) NULL "
        "COMMENT 'Passageiro(s) do bilhete aereo' AFTER url_documento"
    ),
    "trecho": (
        "ALTER TABLE despesas ADD COLUMN trecho VARCHAR(255) NULL "
        "COMMENT 'Trecho(s) do voo' AFTER passageiro"
    ),
    "localizador": (
        "ALTER TABLE despesas ADD COLUMN localizador VARCHAR(80) NULL "
        "COMMENT 'Localizador do bilhete' AFTER trecho"
    ),
    "voo": (
        "ALTER TABLE despesas ADD COLUMN voo VARCHAR(160) NULL "
        "COMMENT 'Numero(s) do voo' AFTER localizador"
    ),
    "data_voo": (
        "ALTER TABLE despesas ADD COLUMN data_voo DATE NULL "
        "COMMENT 'Data de embarque' AFTER voo"
    ),
    "detalhe_voo": (
        "ALTER TABLE despesas ADD COLUMN detalhe_voo TEXT NULL "
        "COMMENT 'Detalhamento original do voo' AFTER data_voo"
    ),
}


class DatabaseError(RuntimeError):
    """Erro de banco de dados apresentável ao usuário."""


def _connection_kwargs(cfg: DatabaseConfig, *, with_database: bool = True) -> dict[str, Any]:
    if not _DB_NAME_RE.match(cfg.database):
        raise DatabaseError(
            "Nome do banco inválido. Use apenas letras, números e sublinhado."
        )
    kwargs: dict[str, Any] = {
        "host": cfg.host,
        "port": int(cfg.port),
        "user": cfg.user,
        "password": cfg.password,
        "charset": "utf8mb4",
        "use_pure": True,
        "connection_timeout": 12,
        "autocommit": False,
    }
    if with_database:
        kwargs["database"] = cfg.database
    return kwargs


def test_connection(cfg: DatabaseConfig) -> tuple[bool, str]:
    """Testa a conexão e devolve (ok, mensagem)."""
    try:
        conn = mysql.connector.connect(**_connection_kwargs(cfg, with_database=False))
    except MySQLError as exc:
        return False, _humanize_error(exc, cfg)
    except DatabaseError as exc:
        return False, str(exc)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT VERSION()")
            version = cur.fetchone()[0]
        return True, f"Conectado ao MySQL {version}"
    finally:
        conn.close()


def _tem_sql(statement: str) -> bool:
    """Ignora blocos que só têm comentários (o ``;`` no comentário quebra o split)."""
    return any(
        linha.strip() and not linha.strip().startswith("--")
        for linha in statement.splitlines()
    )


def _humanize_error(exc: Exception, cfg: DatabaseConfig) -> str:
    text = str(exc)
    code = getattr(exc, "errno", None)
    if code == 2003:
        return (
            f"Não foi possível conectar em {cfg.host}:{cfg.port}. "
            "Verifique se o serviço do MySQL está em execução."
        )
    if code == 1045:
        return "Usuário ou senha inválidos para o MySQL."
    if code == 1049:
        return f"O banco '{cfg.database}' não existe."
    if code == 1251:
        return "Falha de autenticação (plugin antigo). Atualize o MySQL ou use mysql_native_password."
    return f"Erro do MySQL: {text}"


class Database:
    """Gerencia o pool de conexões e a criação automática do esquema."""

    def __init__(self, cfg: DatabaseConfig, *, pool_size: int = 6) -> None:
        self.cfg = cfg
        self.pool_size = pool_size
        self._pool: pooling.MySQLConnectionPool | None = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------- conexão
    def connect(self) -> None:
        with self._lock:
            if self._pool is not None:
                return
            self._create_database_if_missing()
            try:
                self._pool = pooling.MySQLConnectionPool(
                    pool_name=_POOL_NAME,
                    pool_size=self.pool_size,
                    pool_reset_session=True,
                    **_connection_kwargs(self.cfg, with_database=True),
                )
            except MySQLError as exc:
                raise DatabaseError(_humanize_error(exc, self.cfg)) from exc
        self._apply_schema()
        logger.info(
            "Conectado ao MySQL %s:%s/%s", self.cfg.host, self.cfg.port, self.cfg.database
        )

    def _create_database_if_missing(self) -> None:
        try:
            conn = mysql.connector.connect(**_connection_kwargs(self.cfg, with_database=False))
        except MySQLError as exc:
            raise DatabaseError(_humanize_error(exc, self.cfg)) from exc
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"CREATE DATABASE IF NOT EXISTS `{self.cfg.database}` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
            conn.commit()
        finally:
            conn.close()

    def _apply_schema(self) -> None:
        schema_path = self._find_schema()
        sql = schema_path.read_text(encoding="utf-8")
        statements = [
            s.strip() for s in sql.split(";") if _tem_sql(s)
        ]
        with self.cursor(commit=True) as cur:
            for statement in statements:
                if statement.upper().startswith("SET NAMES"):
                    continue
                cur.execute(statement)
        logger.debug("Esquema aplicado a partir de %s", schema_path)
        self._apply_colunas_novas()
        self._apply_colunas_fornecedores()
        self._apply_colunas_parlamentares()
        self._apply_tabelas_novas()
        self._remover_fk_sancoes()
        self._apply_indices_auditoria()

    def _remover_fk_sancoes(self) -> None:
        """Remove a FK antiga de ``fornecedores_sancoes`` -> ``fornecedores``.

        A importação CEIS/CNEP grava sanções de CNPJs ainda não enriquecidos;
        a FK impedia a gravação e não é necessária porque o CNPJ é a chave de
        consulta da regra. Bancos novos já são criados sem a restrição.
        """
        try:
            with self.cursor() as cur:
                cur.execute(
                    "SELECT CONSTRAINT_NAME AS nome "
                    "FROM information_schema.TABLE_CONSTRAINTS "
                    "WHERE TABLE_SCHEMA = DATABASE() "
                    "AND TABLE_NAME = 'fornecedores_sancoes' "
                    "AND CONSTRAINT_TYPE = 'FOREIGN KEY'"
                )
                nomes = [row["nome"] for row in cur.fetchall()]
            for nome in nomes:
                with self.cursor(commit=True) as cur:
                    cur.execute(
                        f"ALTER TABLE fornecedores_sancoes DROP FOREIGN KEY `{nome}`"
                    )
                logger.info("Restrição removida de fornecedores_sancoes: %s", nome)
        except Exception:  # noqa: BLE001
            logger.warning(
                "Não foi possível remover a FK de fornecedores_sancoes",
                exc_info=True,
            )

    def _apply_colunas_novas(self) -> None:
        """Adiciona colunas novas em bancos criados por versões anteriores."""
        try:
            with self.cursor() as cur:
                cur.execute(
                    "SELECT COLUMN_NAME AS nome FROM information_schema.columns "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'despesas'"
                )
                existentes = {row["nome"] for row in cur.fetchall()}
        except Exception:  # noqa: BLE001
            logger.warning(
                "Não foi possível verificar as colunas de despesas", exc_info=True
            )
            return

        for nome, ddl in _COLUNAS_NOVAS.items():
            if nome in existentes:
                continue
            try:
                with self.cursor(commit=True) as cur:
                    cur.execute(ddl)
                logger.info("Coluna criada em despesas: %s", nome)
            except Exception:  # noqa: BLE001
                logger.warning("Não foi possível criar a coluna %s", nome, exc_info=True)

    def _apply_colunas_fornecedores(self) -> None:
        try:
            with self.cursor() as cur:
                cur.execute(
                    "SELECT COLUMN_NAME AS nome FROM information_schema.columns "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'fornecedores'"
                )
                existentes = {row["nome"] for row in cur.fetchall()}
        except Exception:  # noqa: BLE001
            logger.warning("Não foi possível verificar as colunas de fornecedores", exc_info=True)
            return
        for nome, ddl in _COLUNAS_FORNECEDORES.items():
            if nome in existentes:
                continue
            try:
                with self.cursor(commit=True) as cur:
                    cur.execute(ddl)
                logger.info("Coluna criada em fornecedores: %s", nome)
            except Exception:  # noqa: BLE001
                logger.warning("Não foi possível criar a coluna %s", nome, exc_info=True)

    def _apply_colunas_parlamentares(self) -> None:
        """Adiciona o nome civil aos bancos criados por versões anteriores."""
        try:
            with self.cursor() as cur:
                cur.execute(
                    "SELECT COLUMN_NAME AS nome FROM information_schema.columns "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'parlamentares'"
                )
                existentes = {row["nome"] for row in cur.fetchall()}
        except Exception:  # noqa: BLE001
            logger.warning("Não foi possível verificar as colunas de parlamentares", exc_info=True)
            return
        for nome, ddl in _COLUNAS_PARLAMENTARES.items():
            if nome in existentes:
                continue
            try:
                with self.cursor(commit=True) as cur:
                    cur.execute(ddl)
                logger.info("Coluna criada em parlamentares: %s", nome)
            except Exception:  # noqa: BLE001
                logger.warning("Não foi possível criar a coluna %s", nome, exc_info=True)

    def _apply_tabelas_novas(self) -> None:
        for nome, ddl in _TABELAS_NOVAS.items():
            try:
                with self.cursor(commit=True) as cur:
                    cur.execute(ddl)
                logger.debug("Tabela garantida: %s", nome)
            except Exception:  # noqa: BLE001
                logger.warning("Não foi possível criar a tabela %s", nome, exc_info=True)

    def _apply_indices_auditoria(self) -> None:
        """Cria índices de auditoria em bancos que já existiam."""
        try:
            with self.cursor() as cur:
                cur.execute(
                    "SELECT DISTINCT INDEX_NAME AS nome FROM information_schema.statistics "
                    "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'despesas'"
                )
                existentes = {row["nome"] for row in cur.fetchall()}
        except Exception:  # noqa: BLE001
            logger.warning("Não foi possível verificar os índices de auditoria", exc_info=True)
            return

        for nome, ddl in _INDICES_AUDITORIA.items():
            if nome in existentes:
                continue
            try:
                with self.cursor(commit=True) as cur:
                    cur.execute(ddl)
                logger.info("Índice de auditoria criado: %s", nome)
            except Exception as exc:  # noqa: BLE001
                # Índice é otimização; a aplicação continua funcional sem ele.
                logger.warning("Não foi possível criar o índice %s: %s", nome, exc)

    @staticmethod
    def _find_schema() -> Path:
        candidates = [
            resource_path("schema.sql"),
            Path(__file__).resolve().parent / "schema.sql",
            Path(__file__).resolve().parent.parent.parent / "schema.sql",
        ]
        for candidate in candidates:
            if candidate.exists():
                return candidate
        raise DatabaseError("Arquivo schema.sql não encontrado na instalação.")

    # ------------------------------------------------------------ contexto
    def _get_connection(self) -> mysql.connector.MySQLConnection:
        if self._pool is None:
            self.connect()
        assert self._pool is not None
        try:
            return self._pool.get_connection()
        except MySQLError as exc:
            # Pool pode conter conexões mortas após suspensão/queda do servidor.
            logger.warning("Conexão inválida no pool, reconectando: %s", exc)
            self._pool = None
            self.connect()
            assert self._pool is not None
            return self._pool.get_connection()

    @contextmanager
    def cursor(
        self, *, commit: bool = False, dictionary: bool = True
    ) -> Iterator[mysql.connector.cursor.MySQLCursor]:
        conn = self._get_connection()
        cur = None
        try:
            cur = conn.cursor(dictionary=dictionary)
            yield cur
            if commit:
                conn.commit()
        except MySQLError as exc:
            try:
                conn.rollback()
            except MySQLError:
                pass
            raise DatabaseError(_humanize_error(exc, self.cfg)) from exc
        except Exception:
            try:
                conn.rollback()
            except MySQLError:
                pass
            raise
        finally:
            if cur is not None:
                try:
                    cur.close()
                except MySQLError:
                    pass
            try:
                conn.close()
            except MySQLError:
                pass

    def close(self) -> None:
        self._pool = None

    @property
    def is_connected(self) -> bool:
        return self._pool is not None
