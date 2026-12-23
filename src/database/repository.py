"""Repositório de dados: upserts idempotentes e consultas analíticas."""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any, Iterable, Sequence

from src.api.models import ParlamentarDTO
from src.database.connection import Database, DatabaseError
from src.utils.logging_setup import get_logger
from src.utils.text import normalize_documento, normalize_key, only_digits

logger = get_logger("corrupoliticos.repository")

_CHUNK = 500

_ORDENACOES = {
    "total_desc": "total DESC, p.nome ASC",
    "total_asc": "total ASC, p.nome ASC",
    "nome_asc": "p.nome ASC",
    "nome_desc": "p.nome DESC",
    "notas_desc": "notas DESC, total DESC",
}


def _chunks(items: Sequence[Any], size: int = _CHUNK) -> Iterable[Sequence[Any]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _to_float(value: Any) -> float:
    if isinstance(value, Decimal):
        return float(value)
    if value is None:
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _to_float_opt(value: Any) -> float | None:
    """Como :func:`_to_float`, mas preserva ``None`` (valor não informado)."""
    if value is None or value == "":
        return None
    return _to_float(value)


class Repository:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ================================================================ ESCRITA
    def upsert_parlamentares(
        self, parlamentares: Sequence[ParlamentarDTO], *, desativar_ausentes: bool = True
    ) -> int:
        """Insere/atualiza parlamentares e devolve o total gravado."""
        if not parlamentares:
            return 0
        fontes = sorted({p.fonte for p in parlamentares})
        rows = [
            (
                p.fonte,
                p.id_externo,
                p.nome,
                normalize_key(p.nome),
                getattr(p, "nome_civil", None),
                p.cargo,
                p.partido,
                (p.uf or "").upper()[:2] or None,
                p.url_foto,
                p.email,
                1 if getattr(p, "ativo", True) else 0,
            )
            for p in parlamentares
        ]
        sql = """
            INSERT INTO parlamentares
                (fonte, id_externo, nome, nome_normalizado, nome_civil, cargo,
                 partido, uf, url_foto, email, ativo, ultima_atualizacao)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
            ON DUPLICATE KEY UPDATE
                nome = VALUES(nome),
                nome_normalizado = VALUES(nome_normalizado),
                nome_civil = COALESCE(VALUES(nome_civil), nome_civil),
                cargo = VALUES(cargo),
                partido = VALUES(partido),
                uf = VALUES(uf),
                url_foto = COALESCE(VALUES(url_foto), url_foto),
                email = COALESCE(VALUES(email), email),
                ativo = VALUES(ativo),
                ultima_atualizacao = CURRENT_TIMESTAMP
        """
        with self.db.cursor(commit=True) as cur:
            if desativar_ausentes:
                for fonte in fontes:
                    oficial = [
                        p.id_externo
                        for p in parlamentares
                        if p.fonte == fonte and not p.id_externo.startswith("csv:")
                    ]
                    if not oficial:
                        continue
                    placeholders = ", ".join(["%s"] * len(oficial))
                    cur.execute(
                        f"UPDATE parlamentares SET ativo = 0 "
                        f"WHERE fonte = %s AND id_externo NOT IN ({placeholders})",
                        tuple([fonte, *oficial]),
                    )
            cur.executemany(sql, rows)
        return len(rows)

    def upsert_categorias(self, descricoes: Iterable[tuple[str, str]]) -> dict[str, int]:
        """Garante as categorias e devolve {descricao_original: id}."""
        unicos: dict[str, str] = {}
        for descricao, normalizada in descricoes:
            descricao = (descricao or "").strip()[:255]
            if descricao and descricao not in unicos:
                unicos[descricao] = normalizada
        if unicos:
            rows = [(descricao, normalizada) for descricao, normalizada in unicos.items()]
            with self.db.cursor(commit=True) as cur:
                cur.executemany(
                    """
                    INSERT INTO categorias_gasto (descricao_original, categoria_normalizada)
                    VALUES (%s, %s)
                    ON DUPLICATE KEY UPDATE categoria_normalizada = VALUES(categoria_normalizada)
                    """,
                    rows,
                )
        return self.carregar_categorias()

    def carregar_categorias(self) -> dict[str, int]:
        with self.db.cursor() as cur:
            cur.execute("SELECT id, descricao_original FROM categorias_gasto")
            return {row["descricao_original"]: int(row["id"]) for row in cur.fetchall()}

    def carregar_mapa_parlamentares(self) -> dict[tuple[str, str], int]:
        """Mapa (fonte, id_externo) e (fonte, 'nome:<normalizado>') -> id."""
        with self.db.cursor() as cur:
            cur.execute("SELECT id, fonte, id_externo, nome_normalizado FROM parlamentares")
            mapa: dict[tuple[str, str], int] = {}
            for row in cur.fetchall():
                pid = int(row["id"])
                mapa[(row["fonte"], row["id_externo"])] = pid
                mapa.setdefault((row["fonte"], "nome:" + row["nome_normalizado"]), pid)
            return mapa

    def parlamentares_sem_nome_civil(self, fonte: str) -> list[dict[str, Any]]:
        """Parlamentares da fonte cujo nome civil ainda não foi gravado."""
        with self.db.cursor() as cur:
            cur.execute(
                "SELECT id, id_externo, nome FROM parlamentares "
                "WHERE fonte = %s AND (nome_civil IS NULL OR TRIM(nome_civil) = '') "
                "ORDER BY nome",
                (fonte,),
            )
            return list(cur.fetchall())

    def atualizar_nome_civil(
        self, fonte: str, id_externo: str, nome_civil: str
    ) -> int:
        """Grava o nome civil de um parlamentar já cadastrado."""
        nome = (nome_civil or "").strip()
        if not nome:
            return 0
        with self.db.cursor(commit=True) as cur:
            cur.execute(
                "UPDATE parlamentares SET nome_civil = %s "
                "WHERE fonte = %s AND id_externo = %s",
                (nome[:180], fonte, id_externo),
            )
            return int(cur.rowcount or 0)

    def upsert_despesas(self, registros: Sequence[dict[str, Any]]) -> tuple[int, int]:
        """Grava despesas de forma idempotente. Devolve (novas, atualizadas)."""
        if not registros:
            return 0, 0

        deduplicados: dict[str, dict[str, Any]] = {}
        for registro in registros:
            deduplicados[registro["hash_unico"]] = registro
        registros = list(deduplicados.values())

        hashes = [r["hash_unico"] for r in registros]
        existentes: set[str] = set()
        with self.db.cursor() as cur:
            for bloco in _chunks(hashes):
                placeholders = ", ".join(["%s"] * len(bloco))
                cur.execute(
                    f"SELECT hash_unico FROM despesas WHERE hash_unico IN ({placeholders})",
                    tuple(bloco),
                )
                existentes.update(row["hash_unico"] for row in cur.fetchall())

        rows = [
            (
                r["parlamentar_id"],
                r["categoria_id"],
                r["fonte"],
                r["ano"],
                r["mes"],
                r.get("data_documento"),
                r.get("documento"),
                r.get("fornecedor"),
                r.get("cnpj_cpf_fornecedor"),
                r.get("valor_documento", 0),
                r.get("valor_glosa"),
                r.get("valor_liquido", 0),
                r.get("url_documento"),
                r.get("passageiro"),
                r.get("trecho"),
                r.get("localizador"),
                r.get("voo"),
                r.get("data_voo"),
                r.get("detalhe_voo"),
                r["hash_unico"],
            )
            for r in registros
        ]
        sql = """
            INSERT INTO despesas
                (parlamentar_id, categoria_id, fonte, ano, mes, data_documento,
                 documento, fornecedor, cnpj_cpf_fornecedor, valor_documento,
                 valor_glosa, valor_liquido, url_documento, passageiro, trecho,
                 localizador, voo, data_voo, detalhe_voo, hash_unico)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                categoria_id = VALUES(categoria_id),
                data_documento = VALUES(data_documento),
                fornecedor = VALUES(fornecedor),
                cnpj_cpf_fornecedor = VALUES(cnpj_cpf_fornecedor),
                valor_documento = VALUES(valor_documento),
                valor_glosa = COALESCE(VALUES(valor_glosa), valor_glosa),
                valor_liquido = VALUES(valor_liquido),
                url_documento = COALESCE(VALUES(url_documento), url_documento),
                passageiro = COALESCE(VALUES(passageiro), passageiro),
                trecho = COALESCE(VALUES(trecho), trecho),
                localizador = COALESCE(VALUES(localizador), localizador),
                voo = COALESCE(VALUES(voo), voo),
                data_voo = COALESCE(VALUES(data_voo), data_voo),
                detalhe_voo = COALESCE(VALUES(detalhe_voo), detalhe_voo),
                atualizado_em = CURRENT_TIMESTAMP
        """
        with self.db.cursor(commit=True) as cur:
            for bloco in _chunks(rows):
                cur.executemany(sql, bloco)

        atualizadas = sum(1 for h in hashes if h in existentes)
        return len(hashes) - atualizadas, atualizadas

    # ------------------------------------------------------- dados de voo
    def atualizar_voos_camara(
        self, ano: int, detalhes: dict[str, dict[str, Any]]
    ) -> int:
        """Completa passageiro, trecho e URL das passagens da Câmara.

        O CSV anual é casado pelo número do documento/bilhete normalizado. A
        atualização não cria notas e preserva qualquer valor que a fonte não
        tenha publicado (``COALESCE``). Quando o CSV informa o parlamentar, a
        nota só é atualizada se o nome casar — bilhetes genéricos podem se
        repetir entre gabinetes. A URL da API nunca é substituída: o CSV só
        preenche quando a nota ainda não tem link. Devolve quantas linhas
        foram tocadas.
        """
        if not detalhes:
            return 0
        with self.db.cursor() as cur:
            cur.execute(
                """
                SELECT d.id, d.parlamentar_id, d.documento, p.nome_normalizado
                FROM despesas d
                JOIN categorias_gasto c ON c.id = d.categoria_id
                JOIN parlamentares p ON p.id = d.parlamentar_id
                WHERE d.fonte = 'camara' AND d.ano = %s
                  AND c.categoria_normalizada = 'Passagens Aéreas'
                """,
                (int(ano),),
            )
            linhas = cur.fetchall()

        # Quantos parlamentares compartilham o mesmo documento no ano. Quando é
        # só um, o documento identifica a nota e o nome do CSV pode ser um
        # apelido parlamentar diferente do nome cadastrado. Quando há mais de
        # um, o nome precisa casar para não atribuir a viagem à pessoa errada.
        por_documento: dict[str, set[int]] = {}
        for linha in linhas:
            chave = normalize_documento(linha["documento"])
            por_documento.setdefault(chave, set()).add(int(linha["parlamentar_id"]))

        atualizacoes: list[tuple[Any, ...]] = []
        for linha in linhas:
            chave = normalize_documento(linha["documento"])
            detalhe = detalhes.get(chave)
            if not detalhe:
                continue
            if len(por_documento.get(chave, ())) > 1:
                nome = normalize_key(detalhe.get("nome_parlamentar"))
                if nome and nome != linha["nome_normalizado"]:
                    continue
            atualizacoes.append(
                (
                    detalhe.get("passageiro"),
                    detalhe.get("trecho"),
                    detalhe.get("url_documento"),
                    int(linha["id"]),
                )
            )
        if not atualizacoes:
            return 0
        with self.db.cursor(commit=True) as cur:
            for bloco in _chunks(atualizacoes):
                cur.executemany(
                    """
                    UPDATE despesas
                    SET passageiro = COALESCE(%s, passageiro),
                        trecho = COALESCE(%s, trecho),
                        url_documento = COALESCE(url_documento, %s)
                    WHERE id = %s
                    """,
                    bloco,
                )
        return len(atualizacoes)

    def atualizar_voos_senado(
        self, ano: int, despesas: Sequence[Any]
    ) -> int:
        """Completa os dados de voo das notas do Senado já gravadas.

        O casamento usa senador, documento, data e valor — a mesma identidade
        natural que o CSV da CEAPS publica. Notas que não casarem são deixadas
        intactas. Devolve quantas linhas foram tocadas.
        """
        alvos = [
            d
            for d in despesas
            if any(
                (
                    getattr(d, "passageiro", None),
                    getattr(d, "trecho", None),
                    getattr(d, "localizador", None),
                    getattr(d, "voo", None),
                    getattr(d, "data_voo", None),
                    getattr(d, "detalhe_voo", None),
                )
            )
        ]
        if not alvos:
            return 0
        with self.db.cursor() as cur:
            cur.execute(
                """
                SELECT d.id, d.documento, d.data_documento, d.valor_documento,
                       p.nome_normalizado
                FROM despesas d
                JOIN parlamentares p ON p.id = d.parlamentar_id
                WHERE d.fonte = 'senado' AND d.ano = %s
                """,
                (int(ano),),
            )
            existentes = cur.fetchall()

        por_chave: dict[tuple[Any, ...], list[int]] = {}
        for linha in existentes:
            chave = (
                linha["nome_normalizado"],
                normalize_documento(linha["documento"]),
                linha["data_documento"],
                linha["valor_documento"],
            )
            por_chave.setdefault(chave, []).append(int(linha["id"]))

        atualizacoes: list[tuple[Any, ...]] = []
        for d in alvos:
            chave = (
                normalize_key(getattr(d, "nome_parlamentar", None)),
                normalize_documento(getattr(d, "documento", None)),
                getattr(d, "data_documento", None),
                getattr(d, "valor_documento", None),
            )
            for identificador in por_chave.get(chave, []):
                atualizacoes.append(
                    (
                        getattr(d, "passageiro", None),
                        getattr(d, "trecho", None),
                        getattr(d, "localizador", None),
                        getattr(d, "voo", None),
                        getattr(d, "data_voo", None),
                        getattr(d, "detalhe_voo", None),
                        identificador,
                    )
                )
        if not atualizacoes:
            return 0
        with self.db.cursor(commit=True) as cur:
            for bloco in _chunks(atualizacoes):
                cur.executemany(
                    """
                    UPDATE despesas
                    SET passageiro = COALESCE(%s, passageiro),
                        trecho = COALESCE(%s, trecho),
                        localizador = COALESCE(%s, localizador),
                        voo = COALESCE(%s, voo),
                        data_voo = COALESCE(%s, data_voo),
                        detalhe_voo = COALESCE(%s, detalhe_voo)
                    WHERE id = %s
                    """,
                    bloco,
                )
        return len(atualizacoes)

    # ================================================================ LEITURA
    def contar_despesas(self) -> int:
        with self.db.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS total FROM despesas")
            return int(cur.fetchone()["total"])

    def contar_parlamentares(self) -> int:
        with self.db.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS total FROM parlamentares WHERE ativo = 1")
            return int(cur.fetchone()["total"])

    def anos_disponiveis(self) -> list[int]:
        with self.db.cursor() as cur:
            cur.execute("SELECT DISTINCT ano FROM despesas ORDER BY ano DESC")
            return [int(row["ano"]) for row in cur.fetchall()]

    def opcoes_filtros(self) -> dict[str, Any]:
        with self.db.cursor() as cur:
            cur.execute(
                "SELECT DISTINCT partido FROM parlamentares "
                "WHERE ativo = 1 AND partido IS NOT NULL AND partido <> '' ORDER BY partido"
            )
            partidos = [row["partido"] for row in cur.fetchall()]
            cur.execute(
                "SELECT DISTINCT uf FROM parlamentares "
                "WHERE ativo = 1 AND uf IS NOT NULL AND uf <> '' ORDER BY uf"
            )
            ufs = [row["uf"] for row in cur.fetchall()]
            cur.execute(
                "SELECT DISTINCT categoria_normalizada FROM categorias_gasto "
                "ORDER BY categoria_normalizada"
            )
            categorias = [row["categoria_normalizada"] for row in cur.fetchall()]
            cur.execute("SELECT MIN(ano) AS minimo, MAX(ano) AS maximo FROM despesas")
            linha = cur.fetchone() or {}
        return {
            "partidos": partidos,
            "ufs": ufs,
            "categorias": categorias,
            "ano_min": int(linha.get("minimo") or 0),
            "ano_max": int(linha.get("maximo") or 0),
        }

    @staticmethod
    def _filtro_periodo(ano: int | None, mes: int | None, alias: str = "d") -> tuple[list[str], list[Any]]:
        condicoes: list[str] = []
        params: list[Any] = []
        if ano:
            condicoes.append(f"{alias}.ano = %s")
            params.append(int(ano))
        if mes:
            condicoes.append(f"{alias}.mes = %s")
            params.append(int(mes))
        return condicoes, params

    def resumo(self, ano: int | None = None, mes: int | None = None) -> dict[str, Any]:
        condicoes, params = self._filtro_periodo(ano, mes)
        where = ("WHERE " + " AND ".join(condicoes)) if condicoes else ""
        with self.db.cursor() as cur:
            cur.execute(
                f"""
                SELECT COALESCE(SUM(d.valor_liquido), 0) AS total,
                       COUNT(*) AS notas,
                       COUNT(DISTINCT d.parlamentar_id) AS parlamentares
                FROM despesas d
                {where}
                """,
                tuple(params),
            )
            base = cur.fetchone() or {}
            total = _to_float(base.get("total"))
            n_parlamentares = int(base.get("parlamentares") or 0)

            cur.execute(
                f"""
                SELECT p.id, p.nome, p.partido, p.uf, p.cargo, p.url_foto,
                       SUM(d.valor_liquido) AS total
                FROM despesas d
                JOIN parlamentares p ON p.id = d.parlamentar_id
                {where}
                GROUP BY p.id, p.nome, p.partido, p.uf, p.cargo, p.url_foto
                ORDER BY total DESC
                LIMIT 1
                """,
                tuple(params),
            )
            maior = cur.fetchone()

        return {
            "total": total,
            "notas": int(base.get("notas") or 0),
            "parlamentares": n_parlamentares,
            "media_por_parlamentar": (total / n_parlamentares) if n_parlamentares else 0.0,
            "maior": (
                {
                    "id": int(maior["id"]),
                    "nome": maior["nome"],
                    "partido": maior["partido"],
                    "uf": maior["uf"],
                    "cargo": maior["cargo"],
                    "url_foto": maior["url_foto"],
                    "total": _to_float(maior["total"]),
                }
                if maior
                else None
            ),
        }

    def ranking(
        self,
        ano: int | None = None,
        mes: int | None = None,
        *,
        limite: int = 10,
        categoria_nome: str | None = None,
        cargo: str | None = None,
    ) -> list[dict[str, Any]]:
        condicoes, params = self._filtro_periodo(ano, mes)
        if categoria_nome:
            condicoes.append(
                "d.categoria_id IN (SELECT id FROM categorias_gasto "
                "WHERE categoria_normalizada = %s)"
            )
            params.append(categoria_nome)
        if cargo:
            condicoes.append("p.cargo = %s")
            params.append(cargo)
        where = ("WHERE " + " AND ".join(condicoes)) if condicoes else ""
        with self.db.cursor() as cur:
            cur.execute(
                f"""
                SELECT p.id, p.nome, p.partido, p.uf, p.cargo, p.url_foto,
                       SUM(d.valor_liquido) AS total, COUNT(*) AS notas
                FROM despesas d
                JOIN parlamentares p ON p.id = d.parlamentar_id
                {where}
                GROUP BY p.id, p.nome, p.partido, p.uf, p.cargo, p.url_foto
                ORDER BY total DESC
                LIMIT %s
                """,
                tuple([*params, int(limite)]),
            )
            rows = cur.fetchall()
        for row in rows:
            row["total"] = _to_float(row["total"])
        return rows

    def distribuicao_categorias(
        self, ano: int | None = None, mes: int | None = None
    ) -> list[dict[str, Any]]:
        condicoes, params = self._filtro_periodo(ano, mes)
        where = ("WHERE " + " AND ".join(condicoes)) if condicoes else ""
        with self.db.cursor() as cur:
            cur.execute(
                f"""
                SELECT c.categoria_normalizada AS categoria,
                       SUM(d.valor_liquido) AS total,
                       COUNT(*) AS notas
                FROM despesas d
                JOIN categorias_gasto c ON c.id = d.categoria_id
                {where}
                GROUP BY c.categoria_normalizada
                ORDER BY total DESC
                """,
                tuple(params),
            )
            rows = cur.fetchall()
        for row in rows:
            row["total"] = _to_float(row["total"])
            row["notas"] = int(row["notas"])
        return rows

    def explorar(
        self,
        *,
        nome: str | None = None,
        cargo: str | None = None,
        partido: str | None = None,
        uf: str | None = None,
        ano: int | None = None,
        mes: int | None = None,
        categoria_nome: str | None = None,
        ordenacao: str = "total_desc",
        limite: int | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        condicoes_join: list[str] = []
        params: list[Any] = []
        if ano:
            condicoes_join.append("d.ano = %s")
            params.append(int(ano))
        if mes:
            condicoes_join.append("d.mes = %s")
            params.append(int(mes))
        if categoria_nome:
            condicoes_join.append(
                "d.categoria_id IN (SELECT id FROM categorias_gasto "
                "WHERE categoria_normalizada = %s)"
            )
            params.append(categoria_nome)

        condicoes_p: list[str] = ["p.ativo = 1"]
        if nome and nome.strip():
            condicoes_p.append("p.nome_normalizado LIKE %s")
            params.append(f"%{normalize_key(nome)}%")
        if cargo:
            condicoes_p.append("p.cargo = %s")
            params.append(cargo)
        if partido:
            condicoes_p.append("p.partido = %s")
            params.append(partido)
        if uf:
            condicoes_p.append("p.uf = %s")
            params.append(uf.upper())

        join_extra = (" AND " + " AND ".join(condicoes_join)) if condicoes_join else ""
        where = "WHERE " + " AND ".join(condicoes_p)
        order = _ORDENACOES.get(ordenacao, _ORDENACOES["total_desc"])
        offset = max(0, int(offset or 0))
        if limite:
            limite_sql = f"LIMIT {int(limite)} OFFSET {offset}"
        elif offset:
            limite_sql = f"LIMIT 18446744073709551615 OFFSET {offset}"
        else:
            limite_sql = ""

        sql = f"""
            SELECT p.id, p.nome, p.cargo, p.partido, p.uf, p.url_foto, p.email,
                   COALESCE(SUM(d.valor_liquido), 0) AS total,
                   COUNT(d.id) AS notas,
                   MAX(d.data_documento) AS ultima_despesa
            FROM parlamentares p
            LEFT JOIN despesas d ON d.parlamentar_id = p.id{join_extra}
            {where}
            GROUP BY p.id, p.nome, p.cargo, p.partido, p.uf, p.url_foto, p.email
            ORDER BY {order}
            {limite_sql}
        """
        with self.db.cursor() as cur:
            cur.execute(sql, tuple(params))
            rows = cur.fetchall()
        for row in rows:
            row["total"] = _to_float(row["total"])
            row["notas"] = int(row["notas"] or 0)
            row["id"] = int(row["id"])
        return rows

    def parlamentar(self, parlamentar_id: int) -> dict[str, Any] | None:
        with self.db.cursor() as cur:
            cur.execute(
                """
                SELECT id, fonte, id_externo, nome, nome_civil, cargo, partido, uf,
                       url_foto, email, ativo, ultima_atualizacao
                FROM parlamentares WHERE id = %s
                """,
                (int(parlamentar_id),),
            )
            return cur.fetchone()

    def upsert_socios(self, cnpj: str, socios: Sequence[dict[str, Any]] | None) -> int:
        """Substitui o quadro de sócios de um CNPJ."""
        digits = only_digits(str(cnpj or ""))
        if len(digits) != 14:
            return 0
        with self.db.cursor(commit=True) as cur:
            cur.execute("DELETE FROM fornecedores_socios WHERE cnpj = %s", (digits,))
            if not socios:
                return 0
            rows = []
            for socio in socios:
                nome = str((socio or {}).get("nome") or "").strip()
                if not nome:
                    continue
                rows.append(
                    (
                        digits,
                        nome[:255],
                        str((socio or {}).get("documento") or "").strip()[:20] or None,
                        str((socio or {}).get("qualificacao") or "").strip()[:120] or None,
                        str((socio or {}).get("desde") or "").strip()[:20] or None,
                    )
                )
            if rows:
                cur.executemany(
                    "INSERT INTO fornecedores_socios "
                    "(cnpj, nome, documento, qualificacao, desde) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    rows,
                )
        return len(rows)

    def socios_por_cnpjs(self, cnpjs: Sequence[str]) -> dict[str, list[dict[str, Any]]]:
        limpos = [only_digits(str(c)) for c in cnpjs if only_digits(str(c))]
        if not limpos:
            return {}
        resultado: dict[str, list[dict[str, Any]]] = {c: [] for c in limpos}
        with self.db.cursor() as cur:
            for bloco in _chunks(list(dict.fromkeys(limpos))):
                placeholders = ", ".join(["%s"] * len(bloco))
                cur.execute(
                    f"SELECT cnpj, nome, documento, qualificacao, desde "
                    f"FROM fornecedores_socios WHERE cnpj IN ({placeholders})",
                    tuple(bloco),
                )
                for row in cur.fetchall():
                    resultado.setdefault(str(row["cnpj"]), []).append(dict(row))
        return resultado

    def upsert_sancoes(self, cnpj: str, sancoes: Sequence[dict[str, Any]] | None) -> int:
        digits = only_digits(str(cnpj or ""))
        if len(digits) != 14:
            return 0
        with self.db.cursor(commit=True) as cur:
            cur.execute("DELETE FROM fornecedores_sancoes WHERE cnpj = %s", (digits,))
            if not sancoes:
                return 0
            rows = []
            for sancao in sancoes:
                sancao = sancao or {}
                rows.append(
                    (
                        digits,
                        str(sancao.get("tipo") or "").strip()[:80] or None,
                        str(sancao.get("orgao") or "").strip()[:255] or None,
                        sancao.get("inicio"),
                        sancao.get("fim"),
                        str(sancao.get("motivo") or "").strip()[:500] or None,
                        str(sancao.get("fonte") or "portal_transparencia")[:40],
                    )
                )
            cur.executemany(
                "INSERT INTO fornecedores_sancoes "
                "(cnpj, tipo, orgao, inicio, fim, motivo, fonte) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                rows,
            )
        return len(rows)

    def sancoes_do_cnpj(self, cnpj: str) -> list[dict[str, Any]]:
        digits = only_digits(str(cnpj or ""))
        if len(digits) != 14:
            return []
        with self.db.cursor() as cur:
            cur.execute(
                "SELECT tipo, orgao, inicio, fim, motivo, fonte, consultado_em "
                "FROM fornecedores_sancoes WHERE cnpj = %s "
                "ORDER BY inicio DESC, id DESC",
                (digits,),
            )
            return [dict(row) for row in cur.fetchall()]

    def substituir_sancoes(
        self, fonte: str, registros: Sequence[dict[str, Any]]
    ) -> dict[str, int]:
        """Substitui as sanções de uma fonte (CEIS/CNEP) em lote.

        As pessoas vão para ``sancoes_pessoas``. Pessoas jurídicas com CNPJ
        válido também vão para ``fornecedores_sancoes``, que é a tabela usada
        pela regra de fornecedor sancionado. O CPF de pessoa física não é
        gravado.
        """
        fonte = (str(fonte or "").strip().upper()[:40]) or "DESCONHECIDA"
        pessoas: list[tuple[Any, ...]] = []
        fornecedores: list[tuple[Any, ...]] = []
        for bruto in registros or []:
            if not isinstance(bruto, dict):
                continue
            nome = str(bruto.get("nome") or "").strip()[:255]
            if not nome:
                continue
            tipo = str(bruto.get("tipo_pessoa") or "J").strip().upper()[:1] or "J"
            documento = only_digits(str(bruto.get("documento") or ""))
            documento = documento[:20] if tipo == "J" and documento else None
            categoria = str(bruto.get("categoria") or "").strip()[:255] or None
            orgao = str(bruto.get("orgao") or "").strip()[:255] or None
            processo = str(bruto.get("processo") or "").strip()[:120]
            fundamentacao = str(bruto.get("fundamentacao") or "").strip()[:500]
            nome_chave = (
                str(bruto.get("nome_chave") or "").strip()[:255]
                or normalize_key(nome)[:255]
            )
            pessoas.append(
                (
                    fonte,
                    tipo,
                    documento,
                    nome,
                    nome_chave,
                    categoria,
                    orgao,
                    bruto.get("inicio"),
                    bruto.get("fim"),
                    processo or None,
                    fundamentacao or None,
                    str(bruto.get("uf_orgao") or "").strip()[:2].upper() or None,
                )
            )
            if tipo != "J" or len(documento or "") != 14:
                continue
            motivo = " — ".join(
                parte
                for parte in (
                    categoria or "",
                    fundamentacao,
                    f"Processo {processo}" if processo else "",
                )
                if parte
            )[:500]
            fornecedores.append(
                (
                    documento,
                    categoria[:80] if categoria else None,
                    orgao,
                    bruto.get("inicio"),
                    bruto.get("fim"),
                    motivo or None,
                    fonte,
                )
            )
        with self.db.cursor(commit=True) as cur:
            cur.execute("DELETE FROM sancoes_pessoas WHERE fonte = %s", (fonte,))
            cur.execute("DELETE FROM fornecedores_sancoes WHERE fonte = %s", (fonte,))
            for bloco in _chunks(pessoas):
                cur.executemany(
                    "INSERT INTO sancoes_pessoas "
                    "(fonte, tipo_pessoa, documento, nome, nome_chave, categoria, "
                    "orgao, inicio, fim, processo, fundamentacao, uf_orgao) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    bloco,
                )
            for bloco in _chunks(fornecedores):
                cur.executemany(
                    "INSERT INTO fornecedores_sancoes "
                    "(cnpj, tipo, orgao, inicio, fim, motivo, fonte) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    bloco,
                )
        return {"pessoas": len(pessoas), "fornecedores": len(fornecedores)}

    def sancoes_pessoas_publicas(
        self, tipo_pessoa: str | None = None
    ) -> list[dict[str, Any]]:
        """Lista as pessoas sancionadas importadas (nomes públicos)."""
        condicao = ""
        params: tuple[Any, ...] = ()
        if tipo_pessoa:
            condicao = "WHERE tipo_pessoa = %s"
            params = (str(tipo_pessoa).strip().upper()[:1],)
        with self.db.cursor() as cur:
            cur.execute(
                "SELECT fonte, tipo_pessoa, documento, nome, nome_chave, categoria, "
                "orgao, inicio, fim, processo, fundamentacao, uf_orgao, importado_em "
                f"FROM sancoes_pessoas {condicao} ORDER BY nome",
                params,
            )
            return [dict(row) for row in cur.fetchall()]

    def cobertura_sancoes(self) -> dict[str, Any]:
        """Resumo do que já foi importado de CEIS/CNEP."""
        with self.db.cursor() as cur:
            cur.execute(
                "SELECT fonte, COUNT(*) AS total, "
                "SUM(tipo_pessoa = 'F') AS fisicas, "
                "SUM(tipo_pessoa = 'J') AS juridicas, "
                "MAX(importado_em) AS atualizado_em "
                "FROM sancoes_pessoas GROUP BY fonte ORDER BY fonte"
            )
            fontes = [dict(row) for row in cur.fetchall()]
            cur.execute("SELECT COUNT(DISTINCT cnpj) AS total FROM fornecedores_sancoes")
            fornecedores = int((cur.fetchone() or {}).get("total") or 0)
        total = sum(int(item.get("total") or 0) for item in fontes)
        fisicas = sum(int(item.get("fisicas") or 0) for item in fontes)
        juridicas = sum(int(item.get("juridicas") or 0) for item in fontes)
        datas = [
            item.get("atualizado_em")
            for item in fontes
            if item.get("atualizado_em") is not None
        ]
        return {
            "total": total,
            "pessoas_fisicas": fisicas,
            "pessoas_juridicas": juridicas,
            "fornecedores_marcados": fornecedores,
            "fontes": {str(item.get("fonte")): int(item.get("total") or 0) for item in fontes},
            "ultima_importacao": max(datas) if datas else None,
        }


    def upsert_conferencia(
        self,
        *,
        parlamentar_id: int | None,
        regra: str,
        despesas_ids: str | None,
        status: str,
        justificativa: str | None = None,
        responsavel: str | None = None,
    ) -> int:
        regra = (regra or "").strip()
        if not regra:
            return 0
        status = (status or "em_analise").strip()
        if status not in {"em_analise", "confirmado", "descartado"}:
            status = "em_analise"
        ids = (despesas_ids or "").strip() or None
        with self.db.cursor() as cur:
            cur.execute(
                "SELECT id FROM conferencias WHERE parlamentar_id <=> %s "
                "AND regra = %s AND COALESCE(despesas_ids,'') = COALESCE(%s,'')",
                (parlamentar_id, regra, ids),
            )
            row = cur.fetchone()
            if row:
                cur2 = self.db.cursor(commit=True)
                cur2.execute(
                    "UPDATE conferencias SET status=%s, justificativa=%s, "
                    "responsavel=%s, atualizado_em=CURRENT_TIMESTAMP WHERE id=%s",
                    (status, justificativa, responsavel, int(row["id"])),
                )
                cur2.close()
                return int(row["id"])
        with self.db.cursor(commit=True) as cur:
            cur.execute(
                "INSERT INTO conferencias "
                "(parlamentar_id, regra, despesas_ids, status, justificativa, responsavel) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (parlamentar_id, regra, ids, status, justificativa, responsavel),
            )
            return int(cur.lastrowid or 0)

    def conferencias_por_despesa(self, despesa_id: int) -> list[dict[str, Any]]:
        with self.db.cursor() as cur:
            cur.execute(
                "SELECT id, parlamentar_id, regra, despesas_ids, status, "
                "justificativa, responsavel, criado_em, atualizado_em "
                "FROM conferencias WHERE FIND_IN_SET(%s, REPLACE(despesas_ids, ' ', '')) > 0 "
                "OR despesas_ids IS NULL",
                (int(despesa_id),),
            )
            rows = cur.fetchall()
        # filtra os que realmente contêm o id
        saida = []
        for row in rows:
            ids = [x for x in str(row.get("despesas_ids") or "").replace(" ", "").split(",") if x]
            if ids and str(despesa_id) not in ids:
                continue
            saida.append(dict(row))
        return saida

    def listar_conferencias(
        self, *, status: str | None = None, limite: int = 500
    ) -> list[dict[str, Any]]:
        condicoes: list[str] = []
        params: list[Any] = []
        if status:
            condicoes.append("status = %s")
            params.append(status)
        where = ("WHERE " + " AND ".join(condicoes)) if condicoes else ""
        with self.db.cursor() as cur:
            cur.execute(
                f"SELECT id, parlamentar_id, regra, despesas_ids, status, "
                f"justificativa, responsavel, criado_em, atualizado_em "
                f"FROM conferencias {where} ORDER BY atualizado_em DESC LIMIT %s",
                tuple([*params, int(limite)]),
            )
            return [dict(row) for row in cur.fetchall()]

    def criar_alerta(
        self,
        *,
        tipo: str,
        titulo: str,
        descricao: str | None = None,
        chave: str | None = None,
        parlamentar_id: int | None = None,
        fornecedor: str | None = None,
        cnpj: str | None = None,
        despesa_id: int | None = None,
        regra: str | None = None,
    ) -> int:
        if chave:
            with self.db.cursor() as cur:
                cur.execute("SELECT id FROM alertas WHERE chave = %s LIMIT 1", (chave,))
                if cur.fetchone():
                    return 0
        with self.db.cursor(commit=True) as cur:
            cur.execute(
                "INSERT INTO alertas (tipo, chave, titulo, descricao, parlamentar_id, "
                "fornecedor, cnpj, despesa_id, regra) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (tipo, chave, titulo, descricao, parlamentar_id, fornecedor, cnpj, despesa_id, regra),
            )
            return int(cur.lastrowid or 0)

    def listar_alertas(self, *, apenas_nao_lidos: bool = False, limite: int = 200) -> list[dict[str, Any]]:
        condicoes: list[str] = []
        params: list[Any] = []
        if apenas_nao_lidos:
            condicoes.append("lido = 0")
        where = ("WHERE " + " AND ".join(condicoes)) if condicoes else ""
        with self.db.cursor() as cur:
            cur.execute(
                f"SELECT id, tipo, chave, titulo, descricao, parlamentar_id, fornecedor, "
                f"cnpj, despesa_id, regra, lido, criado_em FROM alertas {where} "
                f"ORDER BY criado_em DESC LIMIT %s",
                tuple([*params, int(limite)]),
            )
            return [dict(row) for row in cur.fetchall()]

    def contar_alertas_nao_lidos(self) -> int:
        with self.db.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM alertas WHERE lido = 0")
            row = cur.fetchone() or {}
            return int(row.get("n") or 0)

    def marcar_alerta_lido(self, alerta_id: int, lido: bool = True) -> None:
        with self.db.cursor(commit=True) as cur:
            cur.execute("UPDATE alertas SET lido = %s WHERE id = %s", (1 if lido else 0, int(alerta_id)))

    def marcar_todos_alertas_lidos(self) -> None:
        with self.db.cursor(commit=True) as cur:
            cur.execute("UPDATE alertas SET lido = 1 WHERE lido = 0")

    def fornecedor_resumo(self, cnpj: str) -> dict[str, Any]:
        """Exposição do fornecedor no recorte sincronizado (todas as notas)."""
        digits = only_digits(str(cnpj or ""))
        if len(digits) != 14:
            return {}
        with self.db.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS notas,
                       COALESCE(SUM(valor_liquido), 0) AS total,
                       COUNT(DISTINCT parlamentar_id) AS parlamentares,
                       MIN(data_documento) AS primeira,
                       MAX(data_documento) AS ultima
                FROM despesas
                WHERE cnpj_cpf_fornecedor = %s
                """,
                (digits,),
            )
            base = cur.fetchone() or {}
            cur.execute(
                """
                SELECT c.categoria_normalizada AS categoria,
                       COUNT(*) AS notas,
                       COALESCE(SUM(d.valor_liquido), 0) AS total
                FROM despesas d
                JOIN categorias_gasto c ON c.id = d.categoria_id
                WHERE d.cnpj_cpf_fornecedor = %s
                GROUP BY c.categoria_normalizada
                ORDER BY total DESC
                LIMIT 5
                """,
                (digits,),
            )
            categorias = cur.fetchall()
        return {
            "cnpj": digits,
            "notas": int(base.get("notas") or 0),
            "total": _to_float(base.get("total")),
            "parlamentares": int(base.get("parlamentares") or 0),
            "primeira": base.get("primeira"),
            "ultima": base.get("ultima"),
            "categorias": [
                {
                    "categoria": row.get("categoria"),
                    "notas": int(row.get("notas") or 0),
                    "total": _to_float(row.get("total")),
                }
                for row in categorias
            ],
        }

    def resumo_parlamentar(
        self, parlamentar_id: int, ano: int | None = None, mes: int | None = None
    ) -> dict[str, Any]:
        condicoes, params = self._filtro_periodo(ano, mes)
        condicoes.insert(0, "d.parlamentar_id = %s")
        params.insert(0, int(parlamentar_id))
        where = "WHERE " + " AND ".join(condicoes)
        with self.db.cursor() as cur:
            cur.execute(
                f"""
                SELECT COALESCE(SUM(d.valor_liquido), 0) AS total,
                       COALESCE(SUM(d.valor_documento), 0) AS valor_documento,
                       COALESCE(SUM(COALESCE(d.valor_glosa, 0)), 0) AS glosado,
                       COALESCE(SUM(CASE WHEN COALESCE(d.valor_glosa, 0) > 0
                                         THEN 1 ELSE 0 END), 0) AS notas_com_glosa,
                       COALESCE(SUM(CASE WHEN d.valor_glosa IS NOT NULL
                                         THEN 1 ELSE 0 END), 0) AS notas_glosa_informada,
                       COUNT(*) AS notas,
                       MIN(d.data_documento) AS primeira,
                       MAX(d.data_documento) AS ultima
                FROM despesas d
                {where}
                """,
                tuple(params),
            )
            base = cur.fetchone() or {}
            cur.execute(
                f"""
                SELECT c.categoria_normalizada AS categoria,
                       SUM(d.valor_liquido) AS total
                FROM despesas d
                JOIN categorias_gasto c ON c.id = d.categoria_id
                {where}
                GROUP BY c.categoria_normalizada
                ORDER BY total DESC
                """,
                tuple(params),
            )
            categorias = cur.fetchall()
        return {
            "total": _to_float(base.get("total")),
            "valor_documento": _to_float(base.get("valor_documento")),
            "glosado": _to_float(base.get("glosado")),
            "notas_com_glosa": int(base.get("notas_com_glosa") or 0),
            "notas_glosa_informada": int(base.get("notas_glosa_informada") or 0),
            "notas": int(base.get("notas") or 0),
            "primeira": base.get("primeira"),
            "ultima": base.get("ultima"),
            "categorias": [
                {"categoria": row["categoria"], "total": _to_float(row["total"])}
                for row in categorias
            ],
        }

    def despesas_parlamentar(
        self,
        parlamentar_id: int,
        ano: int | None = None,
        mes: int | None = None,
        categoria_nome: str | None = None,
        *,
        limite: int = 20000,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        condicoes, params = self._filtro_periodo(ano, mes)
        condicoes.insert(0, "d.parlamentar_id = %s")
        params.insert(0, int(parlamentar_id))
        if categoria_nome:
            condicoes.append(
                "d.categoria_id IN (SELECT id FROM categorias_gasto "
                "WHERE categoria_normalizada = %s)"
            )
            params.append(categoria_nome)
        where = "WHERE " + " AND ".join(condicoes)
        with self.db.cursor() as cur:
            cur.execute(
                f"""
                SELECT d.id, d.ano, d.mes, d.data_documento,
                       c.categoria_normalizada AS categoria,
                       d.fornecedor, d.cnpj_cpf_fornecedor, d.documento,
                       d.valor_documento, d.valor_glosa, d.valor_liquido,
                       d.url_documento, d.passageiro, d.trecho, d.localizador,
                       d.voo, d.data_voo, d.detalhe_voo,
                       f.situacao AS fornecedor_situacao,
                       f.data_abertura AS fornecedor_abertura,
                       f.capital_social AS fornecedor_capital_social,
                       f.cnae AS fornecedor_cnae,
                       f.cnae_descricao AS fornecedor_cnae_descricao
                FROM despesas d
                JOIN categorias_gasto c ON c.id = d.categoria_id
                LEFT JOIN fornecedores f ON f.cnpj = d.cnpj_cpf_fornecedor
                {where}
                ORDER BY d.data_documento DESC, d.valor_liquido DESC
                LIMIT %s OFFSET %s
                """,
                tuple([*params, int(limite), max(0, int(offset or 0))]),
            )
            rows = cur.fetchall()
        for row in rows:
            row["valor_documento"] = _to_float(row["valor_documento"])
            row["valor_glosa"] = _to_float_opt(row.get("valor_glosa"))
            row["valor_liquido"] = _to_float(row["valor_liquido"])
        return rows

    def contar_despesas_parlamentar(
        self,
        parlamentar_id: int,
        ano: int | None = None,
        mes: int | None = None,
        categoria_nome: str | None = None,
    ) -> int:
        """Total de notas de um parlamentar (para paginação da API)."""
        condicoes, params = self._filtro_periodo(ano, mes)
        condicoes.insert(0, "d.parlamentar_id = %s")
        params.insert(0, int(parlamentar_id))
        if categoria_nome:
            condicoes.append(
                "d.categoria_id IN (SELECT id FROM categorias_gasto "
                "WHERE categoria_normalizada = %s)"
            )
            params.append(categoria_nome)
        where = "WHERE " + " AND ".join(condicoes)
        with self.db.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS total FROM despesas d {where}", tuple(params))
            return int((cur.fetchone() or {}).get("total") or 0)

    def despesas_por_ids(
        self, ids: Sequence[int], *, limite: int = 500
    ) -> list[dict[str, Any]]:
        """Notas individuais a partir de IDs (painel de evidências)."""
        limpos: list[int] = []
        for bruto in ids:
            try:
                identificador = int(bruto)
            except (TypeError, ValueError):
                continue
            if identificador and identificador not in limpos:
                limpos.append(identificador)
        limpos = limpos[: int(limite)]
        if not limpos:
            return []
        linhas: list[dict[str, Any]] = []
        with self.db.cursor() as cur:
            for bloco in _chunks(limpos):
                placeholders = ", ".join(["%s"] * len(bloco))
                cur.execute(
                    f"""
                    SELECT d.id, d.ano, d.mes, d.data_documento, d.documento,
                           d.parlamentar_id, d.fornecedor, d.cnpj_cpf_fornecedor, d.valor_documento,
                           d.valor_glosa, d.valor_liquido, d.url_documento,
                           d.passageiro, d.trecho, d.localizador, d.voo,
                           d.data_voo, d.detalhe_voo,
                           d.fonte, p.nome AS parlamentar, p.partido, p.uf, p.cargo,
                           c.categoria_normalizada AS categoria,
                           f.uf AS fornecedor_uf,
                           f.municipio AS fornecedor_municipio,
                           f.data_abertura AS fornecedor_abertura
                    FROM despesas d
                    JOIN parlamentares p ON p.id = d.parlamentar_id
                    JOIN categorias_gasto c ON c.id = d.categoria_id
                    LEFT JOIN fornecedores f ON f.cnpj = d.cnpj_cpf_fornecedor
                    WHERE d.id IN ({placeholders})
                    ORDER BY d.data_documento DESC, d.valor_liquido DESC
                    """,
                    tuple(bloco),
                )
                linhas.extend(cur.fetchall())
        for linha in linhas:
            linha["id"] = int(linha["id"])
            linha["valor_documento"] = _to_float(linha.get("valor_documento"))
            linha["valor_glosa"] = _to_float_opt(linha.get("valor_glosa"))
            linha["valor_liquido"] = _to_float(linha.get("valor_liquido"))
        return linhas

    # --------------------------------------------------------- fornecedores
    def fornecedores_unicos(
        self,
        ano: int | None = None,
        mes: int | None = None,
        *,
        valor_min: float | None = None,
        limite: int | None = None,
    ) -> list[dict[str, Any]]:
        """CNPJs das despesas com totais, do maior para o menor."""
        condicoes, params = self._filtro_periodo(ano, mes)
        condicoes.append(
            "d.cnpj_cpf_fornecedor IS NOT NULL AND d.cnpj_cpf_fornecedor <> ''"
        )
        where = "WHERE " + " AND ".join(condicoes)
        having = ""
        if valor_min is not None:
            having = "HAVING SUM(d.valor_liquido) >= %s"
            params.append(float(valor_min))
        limite_sql = f"LIMIT {int(limite)}" if limite else ""
        with self.db.cursor() as cur:
            cur.execute(
                f"""
                SELECT d.cnpj_cpf_fornecedor AS cnpj,
                       MIN(d.fornecedor) AS fornecedor,
                       COUNT(*) AS notas,
                       COUNT(DISTINCT d.parlamentar_id) AS parlamentares,
                       SUM(d.valor_liquido) AS total
                FROM despesas d
                {where}
                GROUP BY d.cnpj_cpf_fornecedor
                {having}
                ORDER BY total DESC
                {limite_sql}
                """,
                tuple(params),
            )
            rows = cur.fetchall()
        for row in rows:
            row["notas"] = int(row["notas"] or 0)
            row["parlamentares"] = int(row["parlamentares"] or 0)
            row["total"] = _to_float(row["total"])
        return rows

    def fornecedores_para_enriquecer(
        self,
        ano: int | None = None,
        mes: int | None = None,
        *,
        valor_min: float | None = None,
        limite: int = 500,
        refazer: bool = False,
    ) -> list[dict[str, Any]]:
        """CNPJs ainda sem cadastro (ou com erro) que devem ser consultados.

        Somente pessoas jurídicas (14 dígitos) entram na consulta: CPF de
        pessoa física não é consultável na BrasilAPI e não deve alimentar a
        tabela de fornecedores. Um CNPJ não encontrado (HTTP 404) não é
        reconsultado por 90 dias; erros temporários voltam na próxima execução.
        """
        condicoes, params = self._filtro_periodo(ano, mes)
        condicoes.append(
            "d.cnpj_cpf_fornecedor IS NOT NULL "
            "AND CHAR_LENGTH(d.cnpj_cpf_fornecedor) = 14"
        )
        if valor_min:
            condicoes.append("d.valor_liquido >= %s")
            params.append(float(valor_min))
        if not refazer:
            condicoes.append(
                "(f.cnpj IS NULL OR ("
                "f.erro IS NOT NULL AND ("
                "(f.erro NOT LIKE 'CNPJ não encontrado%' "
                "AND f.erro NOT LIKE 'CNPJ inválido%') "
                "OR f.consultado_em < (NOW() - INTERVAL 90 DAY)"
                ")))"
            )
        where = "WHERE " + " AND ".join(condicoes)
        with self.db.cursor() as cur:
            cur.execute(
                f"""
                SELECT d.cnpj_cpf_fornecedor AS cnpj,
                       MIN(d.fornecedor) AS fornecedor,
                       COUNT(*) AS notas,
                       SUM(d.valor_liquido) AS total
                FROM despesas d
                LEFT JOIN fornecedores f ON f.cnpj = d.cnpj_cpf_fornecedor
                {where}
                GROUP BY d.cnpj_cpf_fornecedor
                ORDER BY total DESC
                LIMIT %s
                """,
                tuple([*params, int(limite)]),
            )
            rows = cur.fetchall()
        for row in rows:
            row["cnpj"] = only_digits(str(row.get("cnpj") or ""))
            row["notas"] = int(row["notas"] or 0)
            row["total"] = _to_float(row["total"])
        return rows

    def upsert_fornecedores(self, registros: Sequence[dict[str, Any]]) -> int:
        """Grava o cadastro complementar dos fornecedores."""
        if not registros:
            return 0
        rows = []
        for registro in registros:
            cnpj = only_digits(str(registro.get("cnpj") or ""))
            if not cnpj:
                continue
            rows.append(
                (
                    cnpj[:20],
                    (registro.get("razao_social") or "")[:255] or None,
                    (registro.get("nome_fantasia") or "")[:255] or None,
                    (registro.get("uf") or "")[:2].upper() or None,
                    (registro.get("municipio") or "")[:120] or None,
                    (registro.get("situacao") or "")[:60] or None,
                    registro.get("data_abertura") or None,
                    (registro.get("cnae") or "")[:15] or None,
                    (registro.get("cnae_descricao") or "")[:255] or None,
                    registro.get("capital_social"),
                    (registro.get("natureza_juridica") or "")[:120] or None,
                    (registro.get("porte") or "")[:60] or None,
                    (registro.get("endereco") or "")[:500] or None,
                    (registro.get("telefone") or "")[:80] or None,
                    (registro.get("email") or "")[:160] or None,
                    (registro.get("fonte_dados") or "brasilapi")[:40],
                    (registro.get("erro") or "")[:255] or None,
                )
            )
        if not rows:
            return 0
        sql = """
            INSERT INTO fornecedores
                (cnpj, razao_social, nome_fantasia, uf, municipio, situacao,
                 data_abertura, cnae, cnae_descricao, capital_social,
                 natureza_juridica, porte, endereco, telefone, email,
                 fonte_dados, erro, consultado_em)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, CURRENT_TIMESTAMP)
            ON DUPLICATE KEY UPDATE
                razao_social = VALUES(razao_social),
                nome_fantasia = VALUES(nome_fantasia),
                uf = VALUES(uf),
                municipio = VALUES(municipio),
                situacao = VALUES(situacao),
                data_abertura = VALUES(data_abertura),
                cnae = VALUES(cnae),
                cnae_descricao = VALUES(cnae_descricao),
                capital_social = VALUES(capital_social),
                natureza_juridica = VALUES(natureza_juridica),
                porte = VALUES(porte),
                endereco = VALUES(endereco),
                telefone = VALUES(telefone),
                email = VALUES(email),
                fonte_dados = VALUES(fonte_dados),
                erro = VALUES(erro),
                consultado_em = CURRENT_TIMESTAMP
        """
        with self.db.cursor(commit=True) as cur:
            for bloco in _chunks(rows):
                cur.executemany(sql, bloco)
        return len(rows)

    def cobertura_fornecedores(
        self, ano: int | None = None, mes: int | None = None
    ) -> dict[str, Any]:
        condicoes, params = self._filtro_periodo(ano, mes)
        condicoes.append(
            "d.cnpj_cpf_fornecedor IS NOT NULL "
            "AND CHAR_LENGTH(d.cnpj_cpf_fornecedor) = 14"
        )
        where = "WHERE " + " AND ".join(condicoes)
        with self.db.cursor() as cur:
            cur.execute(
                f"""
                SELECT COUNT(DISTINCT d.cnpj_cpf_fornecedor) AS total,
                       COUNT(DISTINCT CASE WHEN f.cnpj IS NOT NULL
                                           THEN d.cnpj_cpf_fornecedor END) AS conhecidos,
                       COUNT(DISTINCT CASE WHEN f.uf IS NOT NULL
                                           THEN d.cnpj_cpf_fornecedor END) AS com_uf,
                       COUNT(DISTINCT CASE WHEN f.data_abertura IS NOT NULL
                                           THEN d.cnpj_cpf_fornecedor END) AS com_abertura,
                       COUNT(DISTINCT CASE WHEN f.erro IS NOT NULL
                                           THEN d.cnpj_cpf_fornecedor END) AS com_erro
                FROM despesas d
                LEFT JOIN fornecedores f ON f.cnpj = d.cnpj_cpf_fornecedor
                {where}
                """,
                tuple(params),
            )
            row = cur.fetchone() or {}
        return {
            "total": int(row.get("total") or 0),
            "conhecidos": int(row.get("conhecidos") or 0),
            "com_uf": int(row.get("com_uf") or 0),
            "com_abertura": int(row.get("com_abertura") or 0),
            "com_erro": int(row.get("com_erro") or 0),
        }

    def fornecedores_mapa(self, cnpjs: Sequence[str]) -> dict[str, dict[str, Any]]:
        limpos = [only_digits(str(c)) for c in cnpjs if only_digits(str(c))]
        if not limpos:
            return {}
        mapa: dict[str, dict[str, Any]] = {}
        with self.db.cursor() as cur:
            for bloco in _chunks(list(dict.fromkeys(limpos))):
                placeholders = ", ".join(["%s"] * len(bloco))
                cur.execute(
                    f"""
                    SELECT cnpj, razao_social, nome_fantasia, uf, municipio,
                           situacao, data_abertura, cnae, cnae_descricao,
                           capital_social, natureza_juridica, porte, endereco,
                           telefone, email, erro
                    FROM fornecedores WHERE cnpj IN ({placeholders})
                    """,
                    tuple(bloco),
                )
                for row in cur.fetchall():
                    mapa[str(row["cnpj"])] = row
        # O quadro societário fica em outra tabela; anexá-lo ao cadastro evita
        # uma consulta por fornecedor ao montar o grafo de vínculos.
        if mapa:
            socios = self.socios_por_cnpjs(list(mapa))
            for cnpj, lista in socios.items():
                if cnpj in mapa:
                    mapa[cnpj]["socios"] = lista
        return mapa

    def categoria_por_nome(self, nome: str) -> int | None:
        with self.db.cursor() as cur:
            cur.execute(
                "SELECT id FROM categorias_gasto WHERE categoria_normalizada = %s LIMIT 1",
                (nome,),
            )
            row = cur.fetchone()
            return int(row["id"]) if row else None

    def ranking_por_categoria(
        self,
        categoria_nome: str,
        ano: int | None = None,
        mes: int | None = None,
        *,
        limite: int = 15,
    ) -> list[dict[str, Any]]:
        return self.ranking(ano, mes, limite=limite, categoria_nome=categoria_nome)

    def fornecedores_por_categoria(
        self,
        categoria_nome: str,
        ano: int | None = None,
        mes: int | None = None,
        *,
        limite: int = 15,
    ) -> list[dict[str, Any]]:
        condicoes, params = self._filtro_periodo(ano, mes)
        condicoes.append(
            "d.categoria_id IN (SELECT id FROM categorias_gasto "
            "WHERE categoria_normalizada = %s)"
        )
        params.append(categoria_nome)
        where = "WHERE " + " AND ".join(condicoes)
        with self.db.cursor() as cur:
            cur.execute(
                f"""
                SELECT d.fornecedor,
                       MAX(d.cnpj_cpf_fornecedor) AS cnpj_cpf_fornecedor,
                       SUM(d.valor_liquido) AS total,
                       COUNT(*) AS notas,
                       COUNT(DISTINCT d.parlamentar_id) AS parlamentares
                FROM despesas d
                {where}
                GROUP BY d.fornecedor
                ORDER BY total DESC
                LIMIT %s
                """,
                tuple([*params, int(limite)]),
            )
            rows = cur.fetchall()
        for row in rows:
            row["total"] = _to_float(row["total"])
            row["notas"] = int(row["notas"])
            row["parlamentares"] = int(row["parlamentares"])
        return rows

    def resumo_categoria(
        self, categoria_nome: str, ano: int | None = None, mes: int | None = None
    ) -> dict[str, Any]:
        condicoes, params = self._filtro_periodo(ano, mes)
        condicoes.append(
            "d.categoria_id IN (SELECT id FROM categorias_gasto "
            "WHERE categoria_normalizada = %s)"
        )
        params.append(categoria_nome)
        where = "WHERE " + " AND ".join(condicoes)
        with self.db.cursor() as cur:
            cur.execute(
                f"""
                SELECT COALESCE(SUM(d.valor_liquido), 0) AS total,
                       COUNT(*) AS notas,
                       COUNT(DISTINCT d.parlamentar_id) AS parlamentares,
                       COUNT(DISTINCT d.cnpj_cpf_fornecedor) AS fornecedores
                FROM despesas d
                {where}
                """,
                tuple(params),
            )
            row = cur.fetchone() or {}
        return {
            "total": _to_float(row.get("total")),
            "notas": int(row.get("notas") or 0),
            "parlamentares": int(row.get("parlamentares") or 0),
            "fornecedores": int(row.get("fornecedores") or 0),
        }

    # ------------------------------------------------------ sincronizações
    def iniciar_sincronizacao(self, fonte: str, ano: int | None) -> int:
        with self.db.cursor(commit=True) as cur:
            cur.execute(
                "INSERT INTO sincronizacoes (fonte, ano, status) VALUES (%s, %s, 'em_andamento')",
                (fonte, ano),
            )
            return int(cur.lastrowid)

    def finalizar_sincronizacao(
        self, sync_id: int, status: str, registros: int, mensagem: str | None = None
    ) -> None:
        try:
            with self.db.cursor(commit=True) as cur:
                cur.execute(
                    """
                    UPDATE sincronizacoes
                    SET status = %s, registros = %s, mensagem = %s, finalizado_em = CURRENT_TIMESTAMP
                    WHERE id = %s
                    """,
                    (status, int(registros), (mensagem or "")[:60000], int(sync_id)),
                )
        except DatabaseError:
            logger.warning("Não foi possível registrar o fim da sincronização", exc_info=True)

    def ultima_sincronizacao(self) -> dict[str, Any] | None:
        with self.db.cursor() as cur:
            cur.execute(
                "SELECT fonte, ano, iniciado_em, finalizado_em, status, registros, mensagem "
                "FROM sincronizacoes ORDER BY id DESC LIMIT 1"
            )
            row = cur.fetchone()
        return row or None

    def estatisticas_periodo(self, ano: int | None = None, mes: int | None = None) -> dict[str, Any]:
        """Totais rápidos usados no rodapé da Central de Sincronização."""
        condicoes, params = self._filtro_periodo(ano, mes)
        where = ("WHERE " + " AND ".join(condicoes)) if condicoes else ""
        with self.db.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS total FROM despesas d {where}", tuple(params))
            total = int((cur.fetchone() or {}).get("total") or 0)
        return {"despesas": total, "gerado_em": dt.datetime.now()}

    # ---------------------------------------------------- preços de referência
    def upsert_precos_referencia(self, registros: Sequence[dict[str, Any]]) -> int:
        """Grava o cache de preços públicos usado pela regra de sobrepreço."""
        if not registros:
            return 0
        rows = []
        for registro in registros:
            categoria = str(registro.get("categoria") or "").strip()[:120]
            if not categoria:
                continue
            rows.append(
                (
                    categoria,
                    (str(registro.get("tipo") or "servico").strip() or "servico")[:20],
                    str(registro.get("codigo") or "")[:20],
                    (str(registro.get("nome") or categoria).strip() or categoria)[:255],
                    str(registro.get("unidade") or "").strip()[:40] or None,
                    _to_float_opt(registro.get("mediana")),
                    _to_float_opt(registro.get("p25")),
                    _to_float_opt(registro.get("p75")),
                    _to_float_opt(registro.get("minimo")),
                    _to_float_opt(registro.get("maximo")),
                    max(0, int(_to_float(registro.get("amostra")))),
                    registro.get("periodo_inicio") or None,
                    registro.get("periodo_fim") or None,
                    str(registro.get("fonte") or "").strip()[:255] or None,
                    str(registro.get("url") or "").strip()[:500] or None,
                    str(registro.get("erro") or "").strip()[:255] or None,
                )
            )
        if not rows:
            return 0
        sql = """
            INSERT INTO precos_referencia
                (categoria, tipo, codigo, nome, unidade, mediana, p25, p75,
                 minimo, maximo, amostra, periodo_inicio, periodo_fim, fonte,
                 url, erro, consultado_em)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, CURRENT_TIMESTAMP)
            ON DUPLICATE KEY UPDATE
                tipo = VALUES(tipo),
                codigo = VALUES(codigo),
                nome = VALUES(nome),
                unidade = VALUES(unidade),
                mediana = VALUES(mediana),
                p25 = VALUES(p25),
                p75 = VALUES(p75),
                minimo = VALUES(minimo),
                maximo = VALUES(maximo),
                amostra = VALUES(amostra),
                periodo_inicio = VALUES(periodo_inicio),
                periodo_fim = VALUES(periodo_fim),
                fonte = VALUES(fonte),
                url = VALUES(url),
                erro = VALUES(erro),
                consultado_em = CURRENT_TIMESTAMP
        """
        with self.db.cursor(commit=True) as cur:
            for bloco in _chunks(rows):
                cur.executemany(sql, bloco)
        return len(rows)

    def precos_referencia(
        self,
        categoria: str | None = None,
        *,
        categorias: Sequence[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Cache de preços públicos, opcionalmente filtrado por categoria."""
        condicoes: list[str] = []
        params: list[Any] = []
        if categoria:
            condicoes.append("categoria = %s")
            params.append(categoria)
        if categorias:
            lista = [str(c) for c in categorias if str(c or "").strip()]
            if lista:
                marcadores = ", ".join(["%s"] * len(lista))
                condicoes.append(f"categoria IN ({marcadores})")
                params.extend(lista)
        where = ("WHERE " + " AND ".join(condicoes)) if condicoes else ""
        with self.db.cursor() as cur:
            cur.execute(
                f"SELECT categoria, tipo, codigo, nome, unidade, mediana, p25, "
                f"p75, minimo, maximo, amostra, periodo_inicio, periodo_fim, "
                f"fonte, url, erro, consultado_em "
                f"FROM precos_referencia {where} ORDER BY categoria",
                tuple(params),
            )
            rows = cur.fetchall()
        saida = []
        for row in rows:
            item = dict(row)
            for campo in ("mediana", "p25", "p75", "minimo", "maximo"):
                item[campo] = _to_float_opt(item.get(campo))
            item["amostra"] = int(_to_float(item.get("amostra")))
            saida.append(item)
        return saida

    def preco_referencia(self, categoria: str) -> dict[str, Any] | None:
        itens = self.precos_referencia(categoria)
        return itens[0] if itens else None

    # =============================================================== AUDITORIA
    def auditar(self, **filtros: Any) -> dict[str, Any]:
        """Executa a auditoria automática no recorte informado.

        Aceita os mesmos filtros da tela: ``ano``, ``mes``, ``fonte``,
        ``categoria``, ``partido``, ``uf``, ``parlamentar_id``, ``fornecedor``,
        ``valor_min``, ``severidade``, ``regra`` e ``limite``.
        """
        from src.audit.engine import AuditEngine

        return AuditEngine(self.db).analisar(**filtros)
