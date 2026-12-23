"""Motor de auditoria em SQL para MySQL 8+/MariaDB 10.5+.

Cada regra é uma consulta agregada sobre o mesmo recorte (período, casa,
categoria, parlamentar, fornecedor e valor mínimo). O resultado é normalizado
por :mod:`src.audit.regras`, que também calcula pontuação e narrativa.
"""
from __future__ import annotations

import datetime as dt
import statistics
from typing import Any

from src.audit import cnae as CNAE
from src.audit import regras as R
from src.database.connection import Database
from src.utils.formatting import brl, cnpj_cpf, format_int
from src.utils.logging_setup import get_logger

logger = get_logger("corrupoliticos.audit")

_LIMITE_POR_REGRA = 200
_LIMITE_OUTLIERS = 150
_LIMITE_FORNECEDORES = 150
_LIMITE_CRUZAMENTOS = 150
_LIMITE_CNAE = 600
# Passageiro recorrente e situação cadastral geram muitos grupos legítimos
# (nomes comuns, fornecedores inaptos). Um corte baixo escondia a contagem
# real no resumo; estes limites cobrem o volume observado na base atual.
_LIMITE_PASSAGEIRO = 600
_LIMITE_SITUACAO = 400

_COLUNAS_BASE = """
    d.id AS despesa_id,
    d.parlamentar_id,
    p.nome AS parlamentar,
    p.nome_civil,
    p.partido,
    p.uf,
    p.cargo,
    c.categoria_normalizada AS categoria,
    d.fonte,
    d.ano,
    d.mes,
    d.data_documento,
    d.documento,
    d.fornecedor,
    d.cnpj_cpf_fornecedor,
    CASE WHEN CHAR_LENGTH(d.cnpj_cpf_fornecedor) = 14
         THEN LEFT(d.cnpj_cpf_fornecedor, 8) END AS cnpj_raiz,
    f.uf AS fornecedor_uf,
    f.municipio AS fornecedor_municipio,
    f.data_abertura AS fornecedor_abertura,
    f.cnae AS fornecedor_cnae,
    f.cnae_descricao AS fornecedor_cnae_descricao,
    f.endereco AS fornecedor_endereco,
    f.telefone AS fornecedor_telefone,
    f.email AS fornecedor_email,
    f.capital_social AS fornecedor_capital_social,
    f.situacao AS fornecedor_situacao,
    d.valor_liquido AS valor,
    d.valor_documento,
    d.valor_glosa,
    d.url_documento,
    d.passageiro,
    d.data_voo,
    d.trecho
""".strip()


def _num(valor: Any) -> float:
    try:
        return float(valor or 0)
    except (TypeError, ValueError):
        return 0.0


def _inteiro(valor: Any) -> int:
    try:
        return int(valor or 0)
    except (TypeError, ValueError):
        return 0


def _ids(valor: Any) -> list[int]:
    """Converte um ``GROUP_CONCAT`` de IDs em lista de inteiros únicos."""
    if valor is None:
        return []
    ids: list[int] = []
    for parte in str(valor).split(","):
        try:
            identificador = int(parte.strip())
        except (TypeError, ValueError):
            continue
        if identificador and identificador not in ids:
            ids.append(identificador)
    return ids


class AuditEngine:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------ consulta
    def analisar(
        self,
        *,
        ano: int | None = None,
        mes: int | None = None,
        fonte: str | None = None,
        categoria: str | None = None,
        partido: str | None = None,
        uf: str | None = None,
        parlamentar_id: int | None = None,
        fornecedor: str | None = None,
        valor_min: float | None = None,
        severidade: str | None = None,
        regra: str | None = None,
        limite: int = R.LIMITE_INDICIOS,
    ) -> dict[str, Any]:
        filtros_brutos = {
            "ano": int(ano) if ano else None,
            "mes": int(mes) if mes else None,
            "fonte": (fonte or "").strip() or None,
            "categoria": (categoria or "").strip() or None,
            "partido": (partido or "").strip() or None,
            "uf": (uf or "").strip().upper() or None,
            "parlamentar_id": int(parlamentar_id) if parlamentar_id else None,
            "fornecedor": (fornecedor or "").strip() or None,
            "valor_min": float(valor_min) if valor_min else None,
            "severidade": (severidade or "").strip().lower() or None,
            "regra": (regra or "").strip() or None,
        }

        cte, params = self._base(filtros_brutos)
        # Dois cruzamentos só existem olhando outros parlamentares. Quando o
        # recorte é de um perfil, monta-se uma segunda base sem o filtro de
        # parlamentar e o recorte é aplicado dentro do detector.
        pid_filtro = filtros_brutos["parlamentar_id"]
        cte_cruzado, params_cruzado = cte, params
        if pid_filtro:
            filtros_cruzados = dict(filtros_brutos)
            filtros_cruzados["parlamentar_id"] = None
            cte_cruzado, params_cruzado = self._base(filtros_cruzados)
        notas, valor_total, glosado, notas_com_glosa, notas_glosa_informada, valor_face = self._totais(cte, params)

        indicios: list[dict[str, Any]] = []
        for consulta in (
            self._documentos_duplicados,
            self._documento_entre_parlamentares,
            self._duplicidade_mesmo_dia,
            self._documento_valor_divergente,
            self._duplicidade_semelhante,
            self._fracionamento,
            self._deslocamento_incompativel,
            self._fornecedor_recem_aberto,
            self._fornecedor_situacao_irregular,
            self._valores_atipicos,
            self._concentracao,
            self._recorrencia,
            self._documentacao_ausente,
            self._fornecedor_sem_cnpj,
            self._glosa_elevada,
            self._concentracao_grupo_economico,
            self._documento_reapresentado,
            self._cnae_incompativel,
            self._deslocamento_voo,
            self._passageiro_recorrente,
            self._glosa_recorrente,
            self._salto_de_gasto,
            self._socio_parlamentar,
            self._socio_sancionado,
            self._fornecedor_sancionado,
            self._socio_compartilhado,
            self._endereco_compartilhado,
            self._telefone_compartilhado,
            self._email_compartilhado,
            self._capital_baixo_volume_alto,
            self._sobrepreco,
        ):
            if pid_filtro and consulta in (
                self._documento_entre_parlamentares,
                self._passageiro_recorrente,
            ):
                continue
            try:
                indicios.extend(consulta(cte, params))
            except Exception:  # noqa: BLE001
                logger.exception("Falha ao executar a regra %s", consulta.__name__)

        if pid_filtro:
            for consulta in (
                self._documento_entre_parlamentares,
                self._passageiro_recorrente,
            ):
                try:
                    indicios.extend(
                        consulta(
                            cte_cruzado,
                            params_cruzado,
                            parlamentar_id=int(pid_filtro),
                        )
                    )
                except Exception:  # noqa: BLE001
                    logger.exception(
                        "Falha ao executar a regra %s no recorte ampliado",
                        consulta.__name__,
                    )

        fornecedores = self._fornecedores_compartilhados(cte, params)
        cobertura = self._cobertura_fornecedores(cte, params)
        indicios = R.filtrar_indicios(
            indicios, severidade=filtros_brutos["severidade"], regra=filtros_brutos["regra"]
        )
        relatorio = R.consolidar(
            indicios,
            fornecedores,
            despesas_analisadas=notas,
            valor_analisado=valor_total,
            valor_glosado=glosado,
            notas_com_glosa=notas_com_glosa,
            notas_glosa_informada=notas_glosa_informada,
            valor_documento=valor_face,
            filtros=R.descrever_filtros(filtros_brutos),
            limite=limite,
            cobertura=cobertura,
        )
        # Scoring ML (priorização) — não altera indícios, apenas enriquece o relatório.
        try:
            from src.audit import scoring as SC

            agregados = self._agregados_parlamentar(cte, params)
            relatorio["scores_parlamentares"] = SC.calcular_scores_parlamentares(
                relatorio, agregados_por_parlamentar=agregados
            )
            base_rows = self._executar(
                cte
                + """
                SELECT despesa_id AS id, parlamentar_id, categoria, valor, valor AS valor_liquido, valor_glosa,
                       valor_documento, mes, data_documento, cnpj_cpf_fornecedor
                FROM base
                ORDER BY valor DESC
                LIMIT 5000
                """,
                params,
            )
            relatorio["anomalias_notas"] = SC.anomalia_notas(
                base_rows, relatorio.get("indicios") or []
            )
        except Exception:  # noqa: BLE001
            logger.exception("Falha no scoring ML")
            relatorio["scores_parlamentares"] = []
            relatorio["anomalias_notas"] = {}
        return relatorio

    # --------------------------------------------------------------- base
    @staticmethod
    def _base(filtros: dict[str, Any]) -> tuple[str, list[Any]]:
        condicoes = ["(d.valor_liquido > 0 OR COALESCE(d.valor_glosa, 0) > 0)"]
        params: list[Any] = []
        if filtros.get("ano"):
            condicoes.append("d.ano = %s")
            params.append(filtros["ano"])
        if filtros.get("mes"):
            condicoes.append("d.mes = %s")
            params.append(filtros["mes"])
        if filtros.get("fonte"):
            condicoes.append("d.fonte = %s")
            params.append(filtros["fonte"])
        if filtros.get("categoria"):
            condicoes.append("c.categoria_normalizada = %s")
            params.append(filtros["categoria"])
        if filtros.get("partido"):
            condicoes.append("p.partido = %s")
            params.append(filtros["partido"])
        if filtros.get("uf"):
            condicoes.append("p.uf = %s")
            params.append(filtros["uf"])
        if filtros.get("parlamentar_id"):
            condicoes.append("d.parlamentar_id = %s")
            params.append(filtros["parlamentar_id"])
        if filtros.get("fornecedor"):
            condicoes.append("d.fornecedor LIKE %s")
            params.append(f"%{filtros['fornecedor']}%")
        if filtros.get("valor_min"):
            condicoes.append("d.valor_liquido >= %s")
            params.append(float(filtros["valor_min"]))

        where = " AND ".join(condicoes)
        cte = f"""
            WITH base AS (
                SELECT {_COLUNAS_BASE}
                FROM despesas d
                JOIN parlamentares p ON p.id = d.parlamentar_id
                JOIN categorias_gasto c ON c.id = d.categoria_id
                LEFT JOIN fornecedores f ON f.cnpj = d.cnpj_cpf_fornecedor
                WHERE {where}
            )
        """
        return cte, params

    def _executar(
        self, sql: str, params: list[Any], *, sessao: bool = False
    ) -> list[dict[str, Any]]:
        with self.db.cursor() as cur:
            if sessao:
                # GROUP_CONCAT de IDs pode passar do limite padrão de 1 KB.
                cur.execute("SET SESSION group_concat_max_len = 4194304")
            cur.execute(sql, tuple(params))
            return list(cur.fetchall())

    def _totais(
        self, cte: str, params: list[Any]
    ) -> tuple[int, float, float, int, int, float]:
        rows = self._executar(
            cte
            + """
            SELECT COUNT(*) AS notas,
                   COALESCE(SUM(valor), 0) AS total,
                   COALESCE(SUM(COALESCE(valor_glosa, 0)), 0) AS glosado,
                   COALESCE(SUM(CASE WHEN COALESCE(valor_glosa, 0) > 0
                                     THEN 1 ELSE 0 END), 0) AS notas_com_glosa,
                   COALESCE(SUM(CASE WHEN valor_glosa IS NOT NULL
                                     THEN 1 ELSE 0 END), 0) AS notas_glosa_informada,
                   COALESCE(SUM(valor_documento), 0) AS valor_documento
            FROM base
            """,
            params,
        )
        if not rows:
            return 0, 0.0, 0.0, 0, 0, 0.0
        row = rows[0]
        return (
            _inteiro(row.get("notas")),
            _num(row.get("total")),
            _num(row.get("glosado")),
            _inteiro(row.get("notas_com_glosa")),
            _inteiro(row.get("notas_glosa_informada")),
            _num(row.get("valor_documento")),
        )

    # -------------------------------------------------------------- regras
    def _documentos_duplicados(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            SELECT documento, cnpj_cpf_fornecedor, data_documento, valor,
                   COUNT(*) AS notas,
                   COUNT(DISTINCT parlamentar_id) AS parlamentares,
                   MIN(despesa_id) AS despesa_id,
                   MIN(parlamentar_id) AS parlamentar_id,
                   MIN(parlamentar) AS parlamentar,
                   MIN(partido) AS partido,
                   MIN(uf) AS uf,
                   MIN(cargo) AS cargo,
                   MIN(categoria) AS categoria,
                   MIN(fornecedor) AS fornecedor,
                   MIN(fonte) AS fonte,
                   MIN(ano) AS ano,
                   MIN(mes) AS mes,
                   GROUP_CONCAT(DISTINCT despesa_id ORDER BY despesa_id SEPARATOR ',') AS despesas_ids,
                   GROUP_CONCAT(DISTINCT parlamentar ORDER BY parlamentar SEPARATOR ' | ') AS nomes
            FROM base
            WHERE documento IS NOT NULL AND CHAR_LENGTH(TRIM(documento)) >= 3
                  AND UPPER(TRIM(documento)) NOT IN
                      ('0', '-', '—', 'S/N', 'SN', 'S/N.', 'SEM NUMERO',
                       'SEM NÚMERO', 'ND', 'N/D', 'NAO INFORMADO')
              AND cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
              AND data_documento IS NOT NULL
            GROUP BY documento, cnpj_cpf_fornecedor, data_documento, valor
            HAVING COUNT(*) > 1
            ORDER BY valor DESC, notas DESC
            LIMIT %s
            """,
            [*params, _LIMITE_POR_REGRA],
            sessao=True,
        )
        saida = []
        for row in rows:
            parlamentares = _inteiro(row.get("parlamentares"))
            notas = _inteiro(row.get("notas"))
            nomes = str(row.get("nomes") or "").strip()
            saida.append(
                R.criar_indicio(
                    regra="documento_duplicado",
                    severidade="alta" if parlamentares > 1 else "media",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    documento=row.get("documento"),
                    data_documento=row.get("data_documento"),
                    valor=_num(row.get("valor")) * notas,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    despesas_ids=_ids(row.get("despesas_ids")),
                    descricao=(
                        f"O documento {row.get('documento')} do fornecedor "
                        f"{row.get('fornecedor') or '—'} aparece {notas} vezes com "
                        "a mesma data e o mesmo valor."
                    ),
                    evidencia=(
                        f"{notas} notas iguais · {parlamentares} parlamentar(es)"
                        + (f": {nomes}" if nomes else "")
                    ),
                )
            )
        return saida

    def _documento_entre_parlamentares(
        self,
        cte: str,
        params: list[Any],
        *,
        parlamentar_id: int | None = None,
    ) -> list[dict[str, Any]]:
        """Mesmo documento (CNPJ, data e valor) em mais de um parlamentar.

        Diferente de ``documento_duplicado``, gera um indício para **cada**
        parlamentar envolvido, para que o cruzamento apareça no perfil de todos.

        Quando ``parlamentar_id`` é informado, ``cte`` deve ter sido montada sem
        o filtro de parlamentar: o cruzamento só existe olhando os outros
        perfis, e o recorte é aplicado na seleção final.
        """
        filtro_parlamentar = (
            "WHERE b.parlamentar_id = %s" if parlamentar_id else ""
        )
        parametros = (
            [*params, int(parlamentar_id), _LIMITE_POR_REGRA]
            if parlamentar_id
            else [*params, _LIMITE_POR_REGRA]
        )
        rows = self._executar(
            cte
            + f"""
            , compartilhados AS (
                SELECT documento, cnpj_cpf_fornecedor, data_documento, valor,
                       COUNT(DISTINCT parlamentar_id) AS parlamentares,
                       GROUP_CONCAT(DISTINCT parlamentar ORDER BY parlamentar
                                    SEPARATOR ' | ') AS nomes
                FROM base
                WHERE documento IS NOT NULL AND CHAR_LENGTH(TRIM(documento)) >= 3
                  AND UPPER(TRIM(documento)) NOT IN
                      ('0', '-', '—', 'S/N', 'SN', 'S/N.', 'SEM NUMERO',
                       'SEM NÚMERO', 'ND', 'N/D', 'NAO INFORMADO')
                  AND cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
                  AND data_documento IS NOT NULL
                GROUP BY documento, cnpj_cpf_fornecedor, data_documento, valor
                HAVING COUNT(DISTINCT parlamentar_id) > 1
            )
            SELECT b.parlamentar_id,
                   MIN(b.parlamentar) AS parlamentar,
                   MIN(b.partido) AS partido,
                   MIN(b.uf) AS uf,
                   MIN(b.cargo) AS cargo,
                   MIN(b.categoria) AS categoria,
                   MIN(b.fornecedor) AS fornecedor,
                   b.cnpj_cpf_fornecedor,
                   b.documento,
                   b.data_documento,
                   b.valor,
                   MIN(b.ano) AS ano,
                   MIN(b.mes) AS mes,
                   MIN(b.fonte) AS fonte,
                   MIN(b.despesa_id) AS despesa_id,
                   COUNT(*) AS notas,
                   MAX(c.parlamentares) AS parlamentares,
                   GROUP_CONCAT(DISTINCT b.despesa_id ORDER BY b.despesa_id
                                SEPARATOR ',') AS despesas_ids,
                   MAX(c.nomes) AS nomes
            FROM base b
            JOIN compartilhados c
              ON c.documento = b.documento
             AND c.cnpj_cpf_fornecedor = b.cnpj_cpf_fornecedor
             AND c.data_documento = b.data_documento
             AND c.valor = b.valor
            {filtro_parlamentar}
            GROUP BY b.parlamentar_id, b.cnpj_cpf_fornecedor, b.documento,
                     b.data_documento, b.valor
            ORDER BY b.valor DESC, notas DESC
            LIMIT %s
            """,
            parametros,
            sessao=True,
        )
        saida = []
        for row in rows:
            notas = _inteiro(row.get("notas"))
            parlamentares = _inteiro(row.get("parlamentares"))
            nomes = str(row.get("nomes") or "").strip()
            valor_nota = _num(row.get("valor"))
            saida.append(
                R.criar_indicio(
                    regra="documento_entre_parlamentares",
                    severidade="alta",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    documento=row.get("documento"),
                    data_documento=row.get("data_documento"),
                    valor=valor_nota * notas,
                    valor_documento=valor_nota,
                    valor_restituido=valor_nota,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    despesas_ids=_ids(row.get("despesas_ids")),
                    descricao=(
                        "O mesmo documento do mesmo fornecedor, na mesma data e "
                        "com o mesmo valor, foi reembolsado a mais de um "
                        "parlamentar."
                    ),
                    evidencia=(
                        f"Documento {row.get('documento')} de "
                        f"{row.get('fornecedor') or '—'} em "
                        f"{R.data_br(row.get('data_documento'))}: "
                        f"{brl(valor_nota)} por nota, {parlamentares} "
                        f"parlamentar(es){f': {nomes}' if nomes else ''}. "
                        f"Neste perfil, {notas} nota(s)."
                    ),
                )
            )
        return saida

    def _duplicidade_mesmo_dia(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            SELECT parlamentar_id, cnpj_cpf_fornecedor, data_documento, valor,
                   MIN(despesa_id) AS despesa_id,
                   MIN(parlamentar) AS parlamentar,
                   MIN(partido) AS partido,
                   MIN(uf) AS uf,
                   MIN(cargo) AS cargo,
                   MIN(categoria) AS categoria,
                   MIN(fornecedor) AS fornecedor,
                   MIN(fonte) AS fonte,
                   MIN(ano) AS ano,
                   MIN(mes) AS mes,
                   COUNT(*) AS notas,
                   COUNT(DISTINCT NULLIF(TRIM(documento), '')) AS documentos,
                   GROUP_CONCAT(DISTINCT despesa_id ORDER BY despesa_id SEPARATOR ',') AS despesas_ids,
                   GROUP_CONCAT(DISTINCT documento ORDER BY documento SEPARATOR ', ') AS docs
            FROM base
            WHERE data_documento IS NOT NULL AND valor > 0
              AND cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
            GROUP BY parlamentar_id, cnpj_cpf_fornecedor, data_documento, valor
            HAVING COUNT(*) > 1
               AND COUNT(DISTINCT NULLIF(TRIM(documento), '')) > 1
            ORDER BY valor DESC, notas DESC
            LIMIT %s
            """,
            [*params, _LIMITE_POR_REGRA],
            sessao=True,
        )
        saida = []
        for row in rows:
            notas = _inteiro(row.get("notas"))
            docs = str(row.get("docs") or "").strip()
            saida.append(
                R.criar_indicio(
                    regra="duplicidade_mesmo_dia",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    documento=docs or "—",
                    data_documento=row.get("data_documento"),
                    valor=_num(row.get("valor")) * notas,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    despesas_ids=_ids(row.get("despesas_ids")),
                    descricao=(
                        "Mesmo fornecedor, mesma data e mesmo valor em notas com "
                        "documentos diferentes."
                    ),
                    evidencia=(
                        f"{notas} notas no mesmo dia, com {_inteiro(row.get('documentos'))} "
                        f"documento(s) distinto(s)" + (f": {docs}" if docs else "")
                    ),
                )
            )
        return saida

    def _documento_valor_divergente(
        self, cte: str, params: list[Any]
    ) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            SELECT documento, cnpj_cpf_fornecedor, data_documento,
                   COUNT(*) AS notas,
                   COUNT(DISTINCT valor) AS valores,
                   COUNT(DISTINCT parlamentar_id) AS parlamentares,
                   MIN(valor) AS menor,
                   MAX(valor) AS maior,
                   SUM(valor) AS total,
                   MIN(despesa_id) AS despesa_id,
                   MIN(parlamentar_id) AS parlamentar_id,
                   MIN(parlamentar) AS parlamentar,
                   MIN(partido) AS partido,
                   MIN(uf) AS uf,
                   MIN(cargo) AS cargo,
                   MIN(categoria) AS categoria,
                   MIN(fornecedor) AS fornecedor,
                   MIN(fornecedor_uf) AS fornecedor_uf,
                   MIN(fornecedor_municipio) AS fornecedor_municipio,
                   MIN(fornecedor_abertura) AS fornecedor_abertura,
                   MIN(fonte) AS fonte,
                   MIN(ano) AS ano,
                   MIN(mes) AS mes,
                   GROUP_CONCAT(DISTINCT despesa_id ORDER BY despesa_id SEPARATOR ',') AS despesas_ids,
                   GROUP_CONCAT(DISTINCT valor ORDER BY valor SEPARATOR ' | ') AS valores_lista,
                   GROUP_CONCAT(DISTINCT parlamentar ORDER BY parlamentar SEPARATOR ' | ') AS nomes
            FROM base
            WHERE documento IS NOT NULL AND CHAR_LENGTH(TRIM(documento)) >= 3
                  AND UPPER(TRIM(documento)) NOT IN
                      ('0', '-', '—', 'S/N', 'SN', 'S/N.', 'SEM NUMERO',
                       'SEM NÚMERO', 'ND', 'N/D', 'NAO INFORMADO')
              AND cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
              AND data_documento IS NOT NULL
            GROUP BY documento, cnpj_cpf_fornecedor, data_documento
            HAVING COUNT(DISTINCT valor) > 1
            ORDER BY (MAX(valor) - MIN(valor)) DESC, notas DESC
            LIMIT %s
            """,
            [*params, _LIMITE_CRUZAMENTOS],
            sessao=True,
        )
        saida = []
        for row in rows:
            notas = _inteiro(row.get("notas"))
            valores = _inteiro(row.get("valores"))
            parlamentares = _inteiro(row.get("parlamentares"))
            lista = str(row.get("valores_lista") or "").strip()
            nomes = str(row.get("nomes") or "").strip()
            saida.append(
                R.criar_indicio(
                    regra="documento_valor_divergente",
                    severidade="alta" if parlamentares > 1 else "media",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    fornecedor_uf=row.get("fornecedor_uf"),
                    fornecedor_municipio=row.get("fornecedor_municipio"),
                    fornecedor_abertura=row.get("fornecedor_abertura"),
                    documento=row.get("documento"),
                    data_documento=row.get("data_documento"),
                    valor=_num(row.get("total")),
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    despesas_ids=_ids(row.get("despesas_ids")),
                    descricao=(
                        f"O documento {row.get('documento')} do fornecedor "
                        f"{row.get('fornecedor') or '—'} aparece {notas} vezes na "
                        f"mesma data com {valores} valores diferentes."
                    ),
                    evidencia=(
                        f"Valores: R$ {lista}; {notas} nota(s) e "
                        f"{parlamentares} parlamentar(es)"
                        + (f": {nomes}" if nomes else "")
                    ),
                )
            )
        return saida

    def _duplicidade_semelhante(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            SELECT parlamentar_id, cnpj_cpf_fornecedor, data_documento,
                   COUNT(*) AS notas,
                   COUNT(DISTINCT valor) AS valores,
                   MIN(valor) AS menor,
                   MAX(valor) AS maior,
                   SUM(valor) AS total,
                   MIN(despesa_id) AS despesa_id,
                   MIN(parlamentar) AS parlamentar,
                   MIN(partido) AS partido,
                   MIN(uf) AS uf,
                   MIN(cargo) AS cargo,
                   MIN(categoria) AS categoria,
                   MIN(fornecedor) AS fornecedor,
                   MIN(fornecedor_uf) AS fornecedor_uf,
                   MIN(fornecedor_municipio) AS fornecedor_municipio,
                   MIN(fornecedor_abertura) AS fornecedor_abertura,
                   MIN(fonte) AS fonte,
                   MIN(ano) AS ano,
                   MIN(mes) AS mes,
                   GROUP_CONCAT(DISTINCT despesa_id ORDER BY despesa_id SEPARATOR ',') AS despesas_ids,
                   GROUP_CONCAT(DISTINCT valor ORDER BY valor SEPARATOR ' | ') AS valores_lista
            FROM base
            WHERE data_documento IS NOT NULL
              AND cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
              AND valor >= %s
            GROUP BY parlamentar_id, cnpj_cpf_fornecedor, data_documento
            HAVING COUNT(*) >= 2
               AND COUNT(DISTINCT valor) > 1
               AND (MAX(valor) - MIN(valor)) <= %s * MAX(valor)
            ORDER BY total DESC
            LIMIT %s
            """,
            [
                *params,
                R.DUPLICIDADE_SEMELHANTE_VALOR_MINIMO,
                R.DUPLICIDADE_SEMELHANTE_TOLERANCIA,
                _LIMITE_CRUZAMENTOS,
            ],
            sessao=True,
        )
        saida = []
        for row in rows:
            notas = _inteiro(row.get("notas"))
            menor = _num(row.get("menor"))
            maior = _num(row.get("maior"))
            variacao = ((maior - menor) / maior) if maior else 0.0
            lista = str(row.get("valores_lista") or "").strip()
            saida.append(
                R.criar_indicio(
                    regra="duplicidade_semelhante",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    fornecedor_uf=row.get("fornecedor_uf"),
                    fornecedor_municipio=row.get("fornecedor_municipio"),
                    fornecedor_abertura=row.get("fornecedor_abertura"),
                    data_documento=row.get("data_documento"),
                    valor=_num(row.get("total")),
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    despesas_ids=_ids(row.get("despesas_ids")),
                    descricao=(
                        "Duas ou mais notas do mesmo fornecedor no mesmo dia com "
                        "valores quase idênticos, mas não iguais."
                    ),
                    evidencia=(
                        f"{notas} notas no mesmo dia; valores R$ {lista} "
                        f"(variação de {variacao:.1%})."
                    ),
                )
            )
        return saida

    def _fracionamento(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            SELECT parlamentar_id, cnpj_cpf_fornecedor, data_documento,
                   COUNT(*) AS notas,
                   COUNT(DISTINCT NULLIF(TRIM(documento), '')) AS documentos,
                   SUM(valor) AS total,
                   MIN(valor) AS menor,
                   MAX(valor) AS maior,
                   MIN(despesa_id) AS despesa_id,
                   MIN(parlamentar) AS parlamentar,
                   MIN(partido) AS partido,
                   MIN(uf) AS uf,
                   MIN(cargo) AS cargo,
                   MIN(categoria) AS categoria,
                   MIN(fornecedor) AS fornecedor,
                   MIN(fornecedor_uf) AS fornecedor_uf,
                   MIN(fornecedor_municipio) AS fornecedor_municipio,
                   MIN(fornecedor_abertura) AS fornecedor_abertura,
                   MIN(fonte) AS fonte,
                   MIN(ano) AS ano,
                   MIN(mes) AS mes,
                   GROUP_CONCAT(DISTINCT despesa_id ORDER BY despesa_id SEPARATOR ',') AS despesas_ids,
                   GROUP_CONCAT(DISTINCT documento ORDER BY documento SEPARATOR ', ') AS docs
            FROM base
            WHERE data_documento IS NOT NULL
              AND cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
            GROUP BY parlamentar_id, cnpj_cpf_fornecedor, data_documento
            HAVING COUNT(*) >= %s
               AND SUM(valor) >= %s
               AND COUNT(DISTINCT NULLIF(TRIM(documento), '')) >= %s
            ORDER BY total DESC
            LIMIT %s
            """,
            [
                *params,
                R.FRACIONAMENTO_MIN_NOTAS,
                R.FRACIONAMENTO_VALOR_MINIMO,
                R.FRACIONAMENTO_MIN_NOTAS,
                _LIMITE_CRUZAMENTOS,
            ],
            sessao=True,
        )
        saida = []
        for row in rows:
            notas = _inteiro(row.get("notas"))
            total = _num(row.get("total"))
            docs = str(row.get("docs") or "").strip()
            saida.append(
                R.criar_indicio(
                    regra="fracionamento_suspeito",
                    severidade=(
                        "alta"
                        if total >= R.FRACIONAMENTO_SEVERIDADE_ALTA_VALOR
                        else "media"
                    ),
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    fornecedor_uf=row.get("fornecedor_uf"),
                    fornecedor_municipio=row.get("fornecedor_municipio"),
                    fornecedor_abertura=row.get("fornecedor_abertura"),
                    documento=docs or "—",
                    data_documento=row.get("data_documento"),
                    valor=total,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    despesas_ids=_ids(row.get("despesas_ids")),
                    descricao=(
                        f"{notas} notas para o mesmo fornecedor no mesmo dia, com "
                        "documentos distintos e soma relevante."
                    ),
                    evidencia=(
                        f"{notas} notas em {row.get('data_documento')} somando "
                        f"{brl(total)} (documentos: {docs or '—'})."
                    ),
                )
            )
        return saida

    def _deslocamento_incompativel(
        self, cte: str, params: list[Any]
    ) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            , dias AS (
                SELECT parlamentar_id, data_documento,
                       COUNT(*) AS notas,
                       COUNT(DISTINCT fornecedor_uf) AS ufs,
                       SUM(valor) AS total,
                       GROUP_CONCAT(DISTINCT fornecedor_uf ORDER BY fornecedor_uf
                                    SEPARATOR ' | ') AS ufs_lista
                FROM base
                WHERE data_documento IS NOT NULL
                  AND fornecedor_uf IS NOT NULL AND fornecedor_uf <> ''
                GROUP BY parlamentar_id, data_documento
                HAVING COUNT(DISTINCT fornecedor_uf) >= %s
                   AND COUNT(*) >= %s
                   AND SUM(valor) >= %s
            )
            SELECT b.parlamentar_id, b.data_documento,
                   MIN(b.despesa_id) AS despesa_id,
                   MIN(b.parlamentar) AS parlamentar,
                   MIN(b.partido) AS partido,
                   MIN(b.uf) AS uf,
                   MIN(b.cargo) AS cargo,
                   MIN(b.categoria) AS categoria,
                   MIN(b.fornecedor) AS fornecedor,
                   MIN(b.cnpj_cpf_fornecedor) AS cnpj_cpf_fornecedor,
                   MIN(b.fornecedor_uf) AS fornecedor_uf,
                   MIN(b.fornecedor_municipio) AS fornecedor_municipio,
                   MIN(b.fornecedor_abertura) AS fornecedor_abertura,
                   MIN(b.fonte) AS fonte,
                   MIN(b.ano) AS ano,
                   MIN(b.mes) AS mes,
                   d.notas, d.ufs, d.total, d.ufs_lista,
                   GROUP_CONCAT(DISTINCT b.despesa_id ORDER BY b.despesa_id SEPARATOR ',') AS despesas_ids,
                   GROUP_CONCAT(DISTINCT CONCAT(b.fornecedor_uf, ': ', b.fornecedor)
                                ORDER BY b.fornecedor_uf SEPARATOR ' | ') AS locais
            FROM base b
            JOIN dias d ON d.parlamentar_id = b.parlamentar_id
                       AND d.data_documento = b.data_documento
            GROUP BY b.parlamentar_id, b.data_documento,
                     d.notas, d.ufs, d.total, d.ufs_lista
            ORDER BY d.ufs DESC, d.total DESC
            LIMIT %s
            """,
            [
                *params,
                R.DESLOCAMENTO_MIN_UFS,
                R.DESLOCAMENTO_MIN_NOTAS,
                R.DESLOCAMENTO_VALOR_MINIMO,
                _LIMITE_CRUZAMENTOS,
            ],
            sessao=True,
        )
        saida = []
        for row in rows:
            ufs = _inteiro(row.get("ufs"))
            notas = _inteiro(row.get("notas"))
            locais = str(row.get("locais") or "").strip()
            lista_ufs = str(row.get("ufs_lista") or "").strip()
            saida.append(
                R.criar_indicio(
                    regra="deslocamento_incompativel",
                    severidade="alta" if ufs >= 3 else "media",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    fornecedor_uf=row.get("fornecedor_uf"),
                    fornecedor_municipio=row.get("fornecedor_municipio"),
                    fornecedor_abertura=row.get("fornecedor_abertura"),
                    data_documento=row.get("data_documento"),
                    valor=_num(row.get("total")),
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    despesas_ids=_ids(row.get("despesas_ids")),
                    descricao=(
                        "Notas no mesmo dia para fornecedores com sedes em UFs "
                        "diferentes. A UF é a do cadastro do fornecedor, não o "
                        "local da prestação do serviço."
                    ),
                    evidencia=(
                        f"{notas} notas no mesmo dia em {ufs} UFs ({lista_ufs}): "
                        f"{locais}. Total {brl(row.get('total'))}."
                    ),
                )
            )
        return saida

    def _fornecedor_recem_aberto(
        self, cte: str, params: list[Any]
    ) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            SELECT *, DATEDIFF(data_documento, fornecedor_abertura) AS dias_abertura
            FROM base
            WHERE data_documento IS NOT NULL
              AND fornecedor_abertura IS NOT NULL
              AND DATEDIFF(data_documento, fornecedor_abertura) BETWEEN 0 AND %s
              AND valor >= %s
            ORDER BY dias_abertura ASC, valor DESC
            LIMIT %s
            """,
            [*params, R.RECEM_ABERTO_DIAS, R.RECEM_ABERTO_VALOR_MINIMO, _LIMITE_CRUZAMENTOS],
        )
        saida = []
        for row in rows:
            dias = _inteiro(row.get("dias_abertura"))
            valor = _num(row.get("valor"))
            severidade = (
                "alta"
                if dias <= R.RECEM_ABERTO_DIAS_CRITICO
                and valor >= R.RECEM_ABERTO_VALOR_CRITICO
                else "media"
            )
            saida.append(
                R.criar_indicio(
                    regra="fornecedor_recem_aberto",
                    severidade=severidade,
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    fornecedor_uf=row.get("fornecedor_uf"),
                    fornecedor_municipio=row.get("fornecedor_municipio"),
                    fornecedor_abertura=row.get("fornecedor_abertura"),
                    documento=row.get("documento"),
                    data_documento=row.get("data_documento"),
                    valor=valor,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    descricao=(
                        "Nota relevante para fornecedor com atividade iniciada há "
                        "menos de seis meses. Empresa nova é legal; o alerta pede "
                        "conferência de idoneidade e capacidade."
                    ),
                    evidencia=(
                        f"Fornecedor aberto em "
                        f"{R.data_br(row.get('fornecedor_abertura'))}, "
                        f"{dias} dia(s) antes da nota; valor {brl(valor)}."
                    ),
                )
            )
        return saida

    def _fornecedor_situacao_irregular(
        self, cte: str, params: list[Any]
    ) -> list[dict[str, Any]]:
        """Fornecedor com situação cadastral BAIXADA/INAPTA/SUSPENSA/NULA."""
        rows = self._executar(
            cte
            + """
            SELECT parlamentar_id,
                   cnpj_cpf_fornecedor,
                   MIN(fornecedor) AS fornecedor,
                   MIN(parlamentar) AS parlamentar,
                   MIN(partido) AS partido,
                   MIN(uf) AS uf,
                   MIN(cargo) AS cargo,
                   MIN(categoria) AS categoria,
                   MIN(fonte) AS fonte,
                   MIN(fornecedor_situacao) AS situacao,
                   MIN(data_documento) AS primeira,
                   MAX(data_documento) AS ultima,
                   MIN(ano) AS ano,
                   MIN(mes) AS mes,
                   MIN(despesa_id) AS despesa_id,
                   COUNT(*) AS notas,
                   COALESCE(SUM(valor), 0) AS total,
                   GROUP_CONCAT(DISTINCT despesa_id ORDER BY despesa_id
                                SEPARATOR ',') AS despesas_ids
            FROM base
            WHERE cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
              AND fornecedor_situacao IN ('BAIXADA', 'INAPTA', 'SUSPENSA', 'NULA')
            GROUP BY parlamentar_id, cnpj_cpf_fornecedor
            HAVING COALESCE(SUM(valor), 0) >= %s
            ORDER BY total DESC
            LIMIT %s
            """,
            [*params, R.SITUACAO_VALOR_MINIMO, _LIMITE_SITUACAO],
            sessao=True,
        )
        saida = []
        for row in rows:
            situacao = str(row.get("situacao") or "").strip().upper()
            total = _num(row.get("total"))
            notas = _inteiro(row.get("notas"))
            saida.append(
                R.criar_indicio(
                    regra="fornecedor_situacao_irregular",
                    severidade="media",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    valor=total,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    despesas_ids=_ids(row.get("despesas_ids")),
                    descricao=(
                        f"O CNPJ do fornecedor está com situação cadastral "
                        f"{situacao or 'irregular'} no cadastro público. A "
                        "situação é a do momento da consulta: conferir a data e "
                        "o motivo em relação às notas."
                    ),
                    evidencia=(
                        f"Situação cadastral {situacao or '—'}; {notas} nota(s) "
                        f"de {brl(total)} entre "
                        f"{R.data_br(row.get('primeira'))} e "
                        f"{R.data_br(row.get('ultima'))}."
                    ),
                )
            )
        return saida

    def _cobertura_fornecedores(
        self, cte: str, params: list[Any]
    ) -> dict[str, Any]:
        try:
            rows = self._executar(
                cte
                + """
                SELECT COUNT(DISTINCT cnpj_cpf_fornecedor) AS total,
                       COUNT(DISTINCT CASE WHEN fornecedor_uf IS NOT NULL
                                           THEN cnpj_cpf_fornecedor END) AS com_uf,
                       COUNT(DISTINCT CASE WHEN fornecedor_abertura IS NOT NULL
                                           THEN cnpj_cpf_fornecedor END) AS com_abertura,
                       COUNT(DISTINCT CASE WHEN fornecedor_uf IS NOT NULL
                                             OR fornecedor_abertura IS NOT NULL
                                           THEN cnpj_cpf_fornecedor END) AS conhecidos
                FROM base
                WHERE cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
                """,
                params,
            )
        except Exception:  # noqa: BLE001
            logger.warning("Falha ao calcular a cobertura de fornecedores", exc_info=True)
            return {}
        row = rows[0] if rows else {}
        return {
            "total": _inteiro(row.get("total")),
            "com_uf": _inteiro(row.get("com_uf")),
            "com_abertura": _inteiro(row.get("com_abertura")),
            "conhecidos": _inteiro(row.get("conhecidos")),
        }

    def _valores_atipicos(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            , stats AS (
                SELECT categoria, COUNT(*) AS amostra,
                       AVG(valor) AS media,
                       STDDEV_SAMP(valor) AS desvio
                FROM base
                WHERE valor > 0
                GROUP BY categoria
                HAVING COUNT(*) >= %s
            )
            SELECT b.*, s.amostra, s.media, s.desvio,
                   (b.valor - s.media) / NULLIF(s.desvio, 0) AS z
            FROM base b
            JOIN stats s ON s.categoria = b.categoria
            WHERE b.valor > s.media + %s * s.desvio
              AND b.valor >= %s
            ORDER BY z DESC, b.valor DESC
            LIMIT %s
            """,
            [
                *params,
                R.MIN_AMOSTRA_OUTLIER,
                R.DESVIOS_OUTLIER,
                R.VALOR_MINIMO_OUTLIER,
                _LIMITE_OUTLIERS,
            ],
        )
        saida = []
        for row in rows:
            z = _num(row.get("z"))
            media = _num(row.get("media"))
            desvio = _num(row.get("desvio"))
            amostra = _inteiro(row.get("amostra"))
            severidade = "alta" if z >= 8 else "media"
            saida.append(
                R.criar_indicio(
                    regra="valor_atipico",
                    severidade=severidade,
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    documento=row.get("documento"),
                    data_documento=row.get("data_documento"),
                    valor=_num(row.get("valor")),
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    descricao=(
                        "Nota muito acima do padrão histórico da categoria no "
                        "recorte analisado."
                    ),
                    evidencia=(
                        f"{brl(row.get('valor'))} contra média de {brl(media)} "
                        f"(desvio {brl(desvio)}, amostra {format_int(amostra)} notas, "
                        f"z = {z:.1f})"
                    ),
                )
            )
        return saida

    def _concentracao(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            , totais AS (
                SELECT parlamentar_id, SUM(valor) AS total
                FROM base
                GROUP BY parlamentar_id
            )
            SELECT b.parlamentar_id,
                   MIN(b.despesa_id) AS despesa_id,
                   MIN(b.parlamentar) AS parlamentar,
                   MIN(b.partido) AS partido,
                   MIN(b.uf) AS uf,
                   MIN(b.cargo) AS cargo,
                   MIN(b.categoria) AS categoria,
                   MIN(b.fornecedor) AS fornecedor,
                   b.cnpj_cpf_fornecedor,
                   MIN(b.fonte) AS fonte,
                   MIN(b.ano) AS ano,
                   MIN(b.mes) AS mes,
                   SUM(b.valor) AS total_fornecedor,
                   COUNT(*) AS notas,
                   GROUP_CONCAT(DISTINCT b.despesa_id ORDER BY b.despesa_id SEPARATOR ',') AS despesas_ids,
                   t.total AS total_parlamentar,
                   SUM(b.valor) / NULLIF(t.total, 0) AS participacao
            FROM base b
            JOIN totais t ON t.parlamentar_id = b.parlamentar_id
            WHERE b.cnpj_cpf_fornecedor IS NOT NULL AND b.cnpj_cpf_fornecedor <> ''
            GROUP BY b.parlamentar_id, b.cnpj_cpf_fornecedor, t.total
            HAVING COUNT(*) >= %s
               AND SUM(b.valor) >= %s
               AND SUM(b.valor) / NULLIF(t.total, 0) >= %s
            ORDER BY participacao DESC, total_fornecedor DESC
            LIMIT %s
            """,
            [
                *params,
                R.CONCENTRACAO_MIN_NOTAS,
                R.CONCENTRACAO_MIN_VALOR,
                R.CONCENTRACAO_MIN_PARTICIPACAO,
                _LIMITE_POR_REGRA,
            ],
            sessao=True,
        )
        saida = []
        for row in rows:
            participacao = _num(row.get("participacao"))
            notas = _inteiro(row.get("notas"))
            total_fornecedor = _num(row.get("total_fornecedor"))
            total_parlamentar = _num(row.get("total_parlamentar"))
            saida.append(
                R.criar_indicio(
                    regra="concentracao_fornecedor",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    valor=total_fornecedor,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    despesas_ids=_ids(row.get("despesas_ids")),
                    descricao=(
                        "Um único fornecedor concentra parcela relevante dos "
                        "gastos do parlamentar no recorte."
                    ),
                    evidencia=(
                        f"{participacao:.0%} dos gastos ({brl(total_fornecedor)} de "
                        f"{brl(total_parlamentar)}) em {notas} notas."
                    ),
                )
            )
        return saida

    def _recorrencia(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            SELECT parlamentar_id, cnpj_cpf_fornecedor, valor,
                   MIN(despesa_id) AS despesa_id,
                   MIN(parlamentar) AS parlamentar,
                   MIN(partido) AS partido,
                   MIN(uf) AS uf,
                   MIN(cargo) AS cargo,
                   MIN(categoria) AS categoria,
                   MIN(fornecedor) AS fornecedor,
                   MIN(fonte) AS fonte,
                   MIN(ano) AS ano,
                   MIN(mes) AS mes,
                   MIN(data_documento) AS primeira,
                   MAX(data_documento) AS ultima,
                   COUNT(DISTINCT ano * 100 + mes) AS meses,
                   COUNT(*) AS notas,
                   GROUP_CONCAT(DISTINCT despesa_id ORDER BY despesa_id SEPARATOR ',') AS despesas_ids,
                   SUM(valor) AS total,
                   GROUP_CONCAT(DISTINCT CONCAT(ano, '-', LPAD(mes, 2, '0'))
                                ORDER BY CONCAT(ano, '-', LPAD(mes, 2, '0'))
                                SEPARATOR ', ') AS meses_lista
            FROM base
            WHERE valor > 0
              AND cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
            GROUP BY parlamentar_id, cnpj_cpf_fornecedor, valor
            HAVING COUNT(DISTINCT ano * 100 + mes) >= %s
            ORDER BY meses DESC, total DESC
            LIMIT %s
            """,
            [*params, R.RECORRENCIA_MIN_MESES, _LIMITE_POR_REGRA],
            sessao=True,
        )
        saida = []
        for row in rows:
            meses = _inteiro(row.get("meses"))
            total = _num(row.get("total"))
            lista = str(row.get("meses_lista") or "").strip()
            saida.append(
                R.criar_indicio(
                    regra="recorrencia_mensal",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    valor=total,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    despesas_ids=_ids(row.get("despesas_ids")),
                    descricao=(
                        "O mesmo valor exato se repete para o mesmo fornecedor "
                        "em vários meses distintos."
                    ),
                    evidencia=(
                        f"{brl(row.get('valor'))} em {meses} meses distintos "
                        f"({lista}); total {brl(total)} em "
                        f"{_inteiro(row.get('notas'))} notas."
                    ),
                )
            )
        return saida

    def _documentacao_ausente(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            SELECT * FROM base
            WHERE valor >= %s
              AND (documento IS NULL OR TRIM(documento) = '')
            ORDER BY valor DESC
            LIMIT %s
            """,
            [*params, R.DOCUMENTACAO_VALOR_MINIMO, _LIMITE_POR_REGRA],
        )
        saida = []
        for row in rows:
            link = "sim" if row.get("url_documento") else "não"
            saida.append(
                R.criar_indicio(
                    regra="documentacao_ausente",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    documento="—",
                    data_documento=row.get("data_documento"),
                    valor=_num(row.get("valor")),
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    descricao=(
                        "Nota de valor elevado sem o número do documento fiscal, "
                        "dificultando a conferência na fonte oficial."
                    ),
                    evidencia=(
                        f"{brl(row.get('valor'))} sem número de documento; "
                        f"link oficial cadastrado: {link}."
                    ),
                )
            )
        return saida

    def _fornecedor_sem_cnpj(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            SELECT * FROM base
            WHERE valor >= %s
              AND (cnpj_cpf_fornecedor IS NULL OR TRIM(cnpj_cpf_fornecedor) = '')
            ORDER BY valor DESC
            LIMIT %s
            """,
            [*params, R.SEM_CNPJ_VALOR_MINIMO, _LIMITE_POR_REGRA],
        )
        saida = []
        for row in rows:
            saida.append(
                R.criar_indicio(
                    regra="fornecedor_nao_identificado",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=None,
                    documento=row.get("documento"),
                    data_documento=row.get("data_documento"),
                    valor=_num(row.get("valor")),
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    descricao=(
                        "Nota relevante sem CNPJ/CPF do fornecedor, impedindo o "
                        "cruzamento com outras bases."
                    ),
                    evidencia=(
                        f"{brl(row.get('valor'))} para "
                        f"{row.get('fornecedor') or 'fornecedor não informado'} "
                        "sem CNPJ/CPF."
                    ),
                )
            )
        return saida

    def _glosa_elevada(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            SELECT *
            FROM base
            WHERE valor_glosa IS NOT NULL
              AND valor_documento > 0
              AND (
                    (valor_glosa >= %s AND valor_glosa >= valor_documento * %s)
                    OR (valor <= 0 AND valor_glosa >= %s)
                  )
            ORDER BY valor_glosa DESC
            LIMIT %s
            """,
            [
                *params,
                R.GLOSA_VALOR_MINIMO,
                R.GLOSA_PERCENTUAL_MINIMO,
                R.GLOSA_TOTAL_VALOR_MINIMO,
                _LIMITE_POR_REGRA,
            ],
        )
        saida = []
        for row in rows:
            face = _num(row.get("valor_documento"))
            glosa = _num(row.get("valor_glosa"))
            restituido = _num(row.get("valor"))
            percentual = glosa / face if face else 0.0
            severidade = (
                "alta"
                if glosa >= R.GLOSA_SEVERIDADE_ALTA_VALOR
                and percentual >= R.GLOSA_SEVERIDADE_ALTA_PERCENTUAL
                else "media"
            )
            situacao = (
                "nota integralmente glosada (nada restituído)"
                if restituido <= 0
                else f"{brl(restituido)} restituídos"
            )
            saida.append(
                R.criar_indicio(
                    regra="glosa_elevada",
                    severidade=severidade,
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    documento=row.get("documento"),
                    data_documento=row.get("data_documento"),
                    valor=glosa,
                    valor_documento=face,
                    valor_glosa=glosa,
                    valor_restituido=restituido,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    descricao=(
                        "A casa legislativa glosou parte relevante do valor de "
                        "face da nota. Glosa é o valor não aceito na conferência "
                        "e não restituído; o motivo e o comprovante precisam ser "
                        "conferidos."
                    ),
                    evidencia=(
                        f"Valor de face {brl(face)}; glosa {brl(glosa)} "
                        f"({percentual:.1%}); {situacao}."
                    ),
                )
            )
        return saida

    def _concentracao_grupo_economico(
        self, cte: str, params: list[Any]
    ) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            , totais AS (
                SELECT parlamentar_id, SUM(valor) AS total
                FROM base
                WHERE valor > 0
                GROUP BY parlamentar_id
            )
            SELECT b.parlamentar_id,
                   b.cnpj_raiz,
                   MIN(b.despesa_id) AS despesa_id,
                   MIN(b.parlamentar) AS parlamentar,
                   MIN(b.partido) AS partido,
                   MIN(b.uf) AS uf,
                   MIN(b.cargo) AS cargo,
                   MIN(b.fonte) AS fonte,
                   MIN(b.ano) AS ano,
                   MIN(b.mes) AS mes,
                   COUNT(*) AS notas,
                   COUNT(DISTINCT b.cnpj_cpf_fornecedor) AS cnpjs,
                   SUM(b.valor) AS total_grupo,
                   GROUP_CONCAT(DISTINCT b.categoria ORDER BY b.categoria
                                SEPARATOR ' | ') AS categorias,
                   GROUP_CONCAT(DISTINCT b.fornecedor ORDER BY b.fornecedor
                                SEPARATOR ' | ') AS fornecedores,
                   GROUP_CONCAT(DISTINCT b.cnpj_cpf_fornecedor
                                ORDER BY b.cnpj_cpf_fornecedor SEPARATOR ',') AS cnpjs_lista,
                   GROUP_CONCAT(DISTINCT b.despesa_id ORDER BY b.despesa_id
                                SEPARATOR ',') AS despesas_ids,
                   t.total AS total_parlamentar,
                   SUM(b.valor) / NULLIF(t.total, 0) AS participacao
            FROM base b
            JOIN totais t ON t.parlamentar_id = b.parlamentar_id
            WHERE b.valor > 0
              AND b.cnpj_raiz IS NOT NULL AND b.cnpj_raiz <> ''
            GROUP BY b.parlamentar_id, b.cnpj_raiz, t.total
            HAVING COUNT(DISTINCT b.cnpj_cpf_fornecedor) >= %s
               AND COUNT(*) >= %s
               AND SUM(b.valor) >= %s
               AND SUM(b.valor) / NULLIF(t.total, 0) >= %s
            ORDER BY participacao DESC, total_grupo DESC
            LIMIT %s
            """,
            [
                *params,
                R.GRUPO_MIN_CNPJS,
                R.GRUPO_MIN_NOTAS,
                R.GRUPO_MIN_VALOR,
                R.GRUPO_MIN_PARTICIPACAO,
                _LIMITE_CRUZAMENTOS,
            ],
            sessao=True,
        )
        saida = []
        for row in rows:
            participacao = _num(row.get("participacao"))
            notas = _inteiro(row.get("notas"))
            cnpjs = _inteiro(row.get("cnpjs"))
            total_grupo = _num(row.get("total_grupo"))
            total_parlamentar = _num(row.get("total_parlamentar"))
            raiz = str(row.get("cnpj_raiz") or "").strip()
            categorias = str(row.get("categorias") or "").strip()
            fornecedores = str(row.get("fornecedores") or "").strip()
            lista_cnpjs = str(row.get("cnpjs_lista") or "").strip()
            saida.append(
                R.criar_indicio(
                    regra="concentracao_grupo_economico",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=categorias.split(" | ")[0] if categorias else "—",
                    fornecedor=fornecedores.split(" | ")[0] if fornecedores else "—",
                    cnpj_raiz=raiz,
                    valor=total_grupo,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    despesas_ids=_ids(row.get("despesas_ids")),
                    descricao=(
                        "CNPJs do mesmo grupo econômico (mesma raiz) concentram "
                        "parcela relevante dos gastos do parlamentar no recorte."
                    ),
                    evidencia=(
                        f"{participacao:.0%} dos gastos ({brl(total_grupo)} de "
                        f"{brl(total_parlamentar)}) em {notas} notas de {cnpjs} "
                        f"CNPJs com raiz {raiz}: {lista_cnpjs}. "
                        f"Fornecedores: {fornecedores or '—'}."
                    ),
                )
            )
        return saida

    def _documento_reapresentado(
        self, cte: str, params: list[Any]
    ) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            SELECT documento, cnpj_cpf_fornecedor, valor,
                   COUNT(*) AS notas,
                   COUNT(DISTINCT data_documento) AS datas,
                   COUNT(DISTINCT ano) AS anos,
                   COUNT(DISTINCT parlamentar_id) AS parlamentares,
                   MIN(data_documento) AS primeira,
                   MAX(data_documento) AS ultima,
                   MIN(despesa_id) AS despesa_id,
                   MIN(parlamentar_id) AS parlamentar_id,
                   MIN(parlamentar) AS parlamentar,
                   MIN(partido) AS partido,
                   MIN(uf) AS uf,
                   MIN(cargo) AS cargo,
                   MIN(categoria) AS categoria,
                   MIN(fornecedor) AS fornecedor,
                   MIN(fonte) AS fonte,
                   MIN(ano) AS ano,
                   MIN(mes) AS mes,
                   SUM(valor) AS total,
                   GROUP_CONCAT(DISTINCT data_documento ORDER BY data_documento
                                SEPARATOR ', ') AS datas_lista,
                   GROUP_CONCAT(DISTINCT parlamentar ORDER BY parlamentar
                                SEPARATOR ' | ') AS nomes,
                   GROUP_CONCAT(DISTINCT despesa_id ORDER BY despesa_id
                                SEPARATOR ',') AS despesas_ids
            FROM base
            WHERE documento IS NOT NULL AND CHAR_LENGTH(TRIM(documento)) >= 3
                  AND UPPER(TRIM(documento)) NOT IN
                      ('0', '-', '—', 'S/N', 'SN', 'S/N.', 'SEM NUMERO',
                       'SEM NÚMERO', 'ND', 'N/D', 'NAO INFORMADO')
              AND cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
              AND data_documento IS NOT NULL
              AND valor > 0
            GROUP BY documento, cnpj_cpf_fornecedor, valor
            HAVING COUNT(DISTINCT data_documento) > 1
               AND MAX(valor) >= %s
            ORDER BY valor DESC, datas DESC
            LIMIT %s
            """,
            [*params, R.REAPRESENTADO_VALOR_MINIMO, _LIMITE_CRUZAMENTOS],
            sessao=True,
        )
        saida = []
        for row in rows:
            datas = _inteiro(row.get("datas"))
            anos = _inteiro(row.get("anos"))
            parlamentares = _inteiro(row.get("parlamentares"))
            lista = str(row.get("datas_lista") or "").strip()
            nomes = str(row.get("nomes") or "").strip()
            total = _num(row.get("total"))
            saida.append(
                R.criar_indicio(
                    regra="documento_reapresentado",
                    severidade="alta" if anos > 1 or parlamentares > 1 else "media",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    documento=row.get("documento"),
                    data_documento=row.get("ultima"),
                    valor=total,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    despesas_ids=_ids(row.get("despesas_ids")),
                    descricao=(
                        "O mesmo documento fiscal, do mesmo fornecedor e com o "
                        "mesmo valor aparece em datas diferentes."
                    ),
                    evidencia=(
                        f"Documento {row.get('documento')} em {datas} datas "
                        f"({lista}); {_inteiro(row.get('notas'))} nota(s), "
                        f"{parlamentares} parlamentar(es)"
                        + (f": {nomes}" if nomes else "")
                        + f". Total {brl(total)}."
                    ),
                )
            )
        return saida

    def _cnae_incompativel(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            SELECT parlamentar_id, cnpj_cpf_fornecedor, categoria, fornecedor,
                   fornecedor_cnae,
                   MIN(fornecedor_cnae_descricao) AS fornecedor_cnae_descricao,
                   COUNT(*) AS notas,
                   SUM(valor) AS total,
                   MIN(despesa_id) AS despesa_id,
                   MIN(parlamentar) AS parlamentar,
                   MIN(partido) AS partido,
                   MIN(uf) AS uf,
                   MIN(cargo) AS cargo,
                   MIN(fonte) AS fonte,
                   MIN(ano) AS ano,
                   MIN(mes) AS mes,
                   GROUP_CONCAT(DISTINCT despesa_id ORDER BY despesa_id
                                SEPARATOR ',') AS despesas_ids
            FROM base
            WHERE valor > 0
              AND fornecedor_cnae IS NOT NULL AND TRIM(fornecedor_cnae) <> ''
            GROUP BY parlamentar_id, cnpj_cpf_fornecedor, categoria, fornecedor,
                     fornecedor_cnae
            HAVING SUM(valor) >= %s
            ORDER BY total DESC
            LIMIT %s
            """,
            [*params, R.CNAE_VALOR_MINIMO, _LIMITE_CNAE],
            sessao=True,
        )
        saida = []
        for row in rows:
            categoria = str(row.get("categoria") or "").strip() or "—"
            cnae = str(row.get("fornecedor_cnae") or "").strip()
            if not CNAE.incompativel(categoria, cnae):
                continue
            total = _num(row.get("total"))
            descricao_cnae = str(row.get("fornecedor_cnae_descricao") or "").strip()
            saida.append(
                R.criar_indicio(
                    regra="cnae_incompativel",
                    severidade="media" if total >= R.CNAE_VALOR_ALTO else "baixa",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=categoria,
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    fornecedor_cnae=cnae,
                    fornecedor_cnae_descricao=descricao_cnae,
                    valor=total,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    despesas_ids=_ids(row.get("despesas_ids")),
                    descricao=(
                        "A atividade principal cadastrada do fornecedor não "
                        "corresponde à categoria da despesa."
                    ),
                    evidencia=(
                        f"CNAE principal {cnae}"
                        + (f" ({descricao_cnae})" if descricao_cnae else "")
                        + f" não está entre as atividades esperadas para "
                        f"{categoria} ({CNAE.descricao_esperada(categoria) or '—'}). "
                        f"{_inteiro(row.get('notas'))} nota(s), {brl(total)}."
                    ),
                )
            )
        saida.sort(key=lambda item: -float(item.get("valor") or 0))
        return saida[: _LIMITE_CRUZAMENTOS]

    def _deslocamento_voo(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            , voos AS (
                SELECT DISTINCT parlamentar_id, data_voo, trecho
                FROM base
                WHERE data_voo IS NOT NULL
                  AND trecho IS NOT NULL AND TRIM(trecho) <> ''
            )
            SELECT v.parlamentar_id, v.data_voo, v.trecho,
                   b.fornecedor_uf,
                   COUNT(*) AS notas,
                   SUM(b.valor) AS total,
                   MIN(b.despesa_id) AS despesa_id,
                   MIN(b.parlamentar) AS parlamentar,
                   MIN(b.partido) AS partido,
                   MIN(b.uf) AS uf,
                   MIN(b.cargo) AS cargo,
                   MIN(b.categoria) AS categoria,
                   MIN(b.fornecedor) AS fornecedor,
                   MIN(b.ano) AS ano,
                   MIN(b.mes) AS mes,
                   MIN(b.fonte) AS fonte,
                   GROUP_CONCAT(DISTINCT b.fornecedor ORDER BY b.fornecedor
                                SEPARATOR ' | ') AS fornecedores,
                   GROUP_CONCAT(DISTINCT b.despesa_id ORDER BY b.despesa_id
                                SEPARATOR ',') AS despesas_ids
            FROM voos v
            JOIN base b ON b.parlamentar_id = v.parlamentar_id
                       AND b.data_documento = v.data_voo
            WHERE b.valor > 0
              AND b.fornecedor_uf IS NOT NULL AND b.fornecedor_uf <> ''
              AND b.categoria NOT IN ('Passagens Aéreas',
                                      'Locomoção, Hospedagem e Alimentação')
            GROUP BY v.parlamentar_id, v.data_voo, v.trecho, b.fornecedor_uf
            ORDER BY total DESC
            LIMIT %s
            """,
            [*params, _LIMITE_CRUZAMENTOS * 4],
            sessao=True,
        )
        agrupado: dict[tuple[Any, Any], dict[str, Any]] = {}
        for row in rows:
            ufs_voo = R.ufs_do_trecho(row.get("trecho"))
            uf_fornecedor = str(row.get("fornecedor_uf") or "").strip().upper()
            if not ufs_voo or not uf_fornecedor or uf_fornecedor in ufs_voo:
                continue
            chave = (row.get("parlamentar_id"), row.get("data_voo"))
            grupo = agrupado.setdefault(
                chave,
                {
                    "trechos": set(),
                    "ufs": set(),
                    "fornecedores": set(),
                    "despesas_ids": [],
                    "valor": 0.0,
                    "notas": 0,
                    "base": row,
                },
            )
            trecho = str(row.get("trecho") or "").strip()
            if trecho:
                grupo["trechos"].add(trecho)
            grupo["ufs"].add(uf_fornecedor)
            fornecedor = str(row.get("fornecedor") or "").strip()
            if fornecedor:
                grupo["fornecedores"].add(fornecedor)
            for despesa_id in _ids(row.get("despesas_ids")):
                if despesa_id not in grupo["despesas_ids"]:
                    grupo["despesas_ids"].append(despesa_id)
            grupo["valor"] += _num(row.get("total"))
            grupo["notas"] += _inteiro(row.get("notas"))

        saida = []
        for grupo in agrupado.values():
            base = grupo["base"]
            valor = round(grupo["valor"], 2)
            trechos = " | ".join(sorted(grupo["trechos"]))
            ufs = ", ".join(sorted(grupo["ufs"]))
            fornecedores = " | ".join(sorted(grupo["fornecedores"])) or "—"
            severidade = (
                "alta"
                if len(grupo["ufs"]) >= 2 or valor >= R.VOO_VALOR_ALTO
                else "media"
            )
            saida.append(
                R.criar_indicio(
                    regra="deslocamento_voo",
                    severidade=severidade,
                    parlamentar_id=base.get("parlamentar_id"),
                    parlamentar=base.get("parlamentar") or "—",
                    partido=base.get("partido"),
                    uf=base.get("uf"),
                    cargo=base.get("cargo"),
                    categoria=base.get("categoria"),
                    fornecedor=fornecedores,
                    documento="—",
                    data_documento=base.get("data_voo"),
                    valor=valor,
                    ano=base.get("ano"),
                    mes=base.get("mes"),
                    fonte=base.get("fonte"),
                    despesa_id=base.get("despesa_id"),
                    despesas_ids=grupo["despesas_ids"],
                    descricao=(
                        "No dia do voo, há notas para fornecedores com sede em UF "
                        "que não é a de origem nem a de destino do trecho."
                    ),
                    evidencia=(
                        f"Voo(s) {trechos or '—'} em "
                        f"{R.data_br(base.get('data_voo'))}; "
                        f"{grupo['notas']} nota(s) de fornecedores com sede em "
                        f"{ufs}: {fornecedores}. Total {brl(valor)}."
                    ),
                )
            )
        saida.sort(key=lambda item: -float(item.get("valor") or 0))
        return saida[: _LIMITE_CRUZAMENTOS]

    def _passageiro_recorrente(
        self,
        cte: str,
        params: list[Any],
        *,
        parlamentar_id: int | None = None,
    ) -> list[dict[str, Any]]:
        """Mesmo passageiro (nome diferente do parlamentar) em várias notas.

        A comparação é tolerante e só usa o nome publicado no bilhete. O
        resultado é um convite à conferência da autorização do deslocamento.

        Quando ``parlamentar_id`` é informado, ``cte`` deve ter sido montada sem
        o filtro de parlamentar: assim o nome ainda é comparado com os demais
        perfis e o recorte é aplicado ao grupo do parlamentar pedido.
        """
        rows = self._executar(
            cte
            + """
            SELECT despesa_id, parlamentar_id, parlamentar, nome_civil,
                   partido, uf, cargo, categoria, fornecedor,
                   cnpj_cpf_fornecedor, data_documento, valor, ano, mes,
                   fonte, passageiro
            FROM base
            WHERE passageiro IS NOT NULL AND TRIM(passageiro) <> ''
            ORDER BY data_documento
            """,
            params,
        )
        grupos: dict[tuple[int, str], dict[str, Any]] = {}
        por_passageiro: dict[str, set[int]] = {}
        for row in rows:
            passageiro = str(row.get("passageiro") or "").strip()
            tokens = R.tokens_nome(passageiro)
            if not tokens:
                continue
            nome_chave = " ".join(tokens)
            pid = _inteiro(row.get("parlamentar_id"))
            por_passageiro.setdefault(nome_chave, set()).add(pid)
            if parlamentar_id and pid != int(parlamentar_id):
                continue
            if _num(row.get("valor")) <= 0:
                continue
            if R.passageiro_do_parlamentar(
                row.get("parlamentar"), passageiro, row.get("nome_civil")
            ):
                continue
            grupo = grupos.setdefault(
                (pid, nome_chave),
                {
                    "base": row,
                    "passageiro": passageiro,
                    "itens": [],
                    "fornecedores": set(),
                    "categorias": set(),
                },
            )
            grupo["itens"].append(row)
            fornecedor = str(row.get("fornecedor") or "").strip()
            if fornecedor:
                grupo["fornecedores"].add(fornecedor)
            categoria = str(row.get("categoria") or "").strip()
            if categoria:
                grupo["categorias"].add(categoria)

        saida = []
        for (pid, nome_chave), grupo in grupos.items():
            itens = grupo["itens"]
            notas = len(itens)
            total = round(sum(_num(item.get("valor")) for item in itens), 2)
            if notas < R.PASSAGEIRO_MIN_NOTAS or total < R.PASSAGEIRO_VALOR_MINIMO:
                continue
            datas = [
                item.get("data_documento")
                for item in itens
                if item.get("data_documento")
            ]
            primeira = min(datas) if datas else None
            ultima = max(datas) if datas else None
            compartilhado = len(por_passageiro.get(nome_chave, set())) > 1
            severidade = (
                "alta"
                if compartilhado
                or (
                    notas >= R.PASSAGEIRO_ALTO_NOTAS
                    and total >= R.PASSAGEIRO_ALTO_VALOR
                )
                else "media"
            )
            base = grupo["base"]
            fornecedores = " | ".join(sorted(grupo["fornecedores"])) or "—"
            passageiro = grupo["passageiro"]
            complemento = (
                f" O mesmo nome aparece em notas de "
                f"{len(por_passageiro.get(nome_chave, set()))} parlamentares."
                if compartilhado
                else ""
            )
            saida.append(
                R.criar_indicio(
                    regra="passageiro_recorrente",
                    severidade=severidade,
                    confianca="nome",
                    parlamentar_id=pid,
                    parlamentar=base.get("parlamentar") or "—",
                    partido=base.get("partido"),
                    uf=base.get("uf"),
                    cargo=base.get("cargo"),
                    categoria=base.get("categoria"),
                    fornecedor=fornecedores,
                    cnpj=None,
                    documento="—",
                    data_documento=primeira,
                    valor=total,
                    ano=base.get("ano"),
                    mes=base.get("mes"),
                    fonte=base.get("fonte"),
                    despesa_id=base.get("despesa_id"),
                    despesas_ids=[
                        item.get("despesa_id")
                        for item in itens
                        if item.get("despesa_id")
                    ],
                    descricao=(
                        "O mesmo passageiro, com nome diferente do parlamentar, "
                        "aparece em várias passagens pagas pelo gabinete. Pode ser "
                        "assessor ou convidado; conferir autorização e vínculo."
                    ),
                    evidencia=(
                        f"Passageiro “{passageiro}” em {notas} nota(s) de "
                        f"{brl(total)}, entre {R.data_br(primeira)} e "
                        f"{R.data_br(ultima)}; fornecedores: {fornecedores}. "
                        "Só o nome foi comparado, de forma aproximada; homônimo "
                        f"ou abreviação é possível.{complemento}"
                    ),
                )
            )
        saida.sort(key=lambda item: -float(item.get("valor") or 0))
        return saida[: _LIMITE_PASSAGEIRO]

    def _glosa_recorrente(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            , glosas AS (
                SELECT parlamentar_id, cnpj_cpf_fornecedor, categoria, fornecedor,
                       COUNT(*) AS notas,
                       SUM(CASE WHEN COALESCE(valor_glosa, 0) > 0
                                THEN 1 ELSE 0 END) AS glosadas,
                       SUM(COALESCE(valor_glosa, 0)) AS glosado,
                       SUM(valor_documento) AS face,
                       MIN(despesa_id) AS despesa_id,
                       MIN(parlamentar) AS parlamentar,
                       MIN(partido) AS partido,
                       MIN(uf) AS uf,
                       MIN(cargo) AS cargo,
                       MIN(ano) AS ano,
                       MIN(mes) AS mes,
                       MIN(fonte) AS fonte,
                       GROUP_CONCAT(DISTINCT despesa_id ORDER BY despesa_id
                                    SEPARATOR ',') AS despesas_ids
                FROM base
                WHERE fonte = 'camara'
                  AND valor_documento > 0
                  AND cnpj_cpf_fornecedor IS NOT NULL
                  AND cnpj_cpf_fornecedor <> ''
                GROUP BY parlamentar_id, cnpj_cpf_fornecedor, categoria, fornecedor
                HAVING COUNT(*) >= %s
                   AND SUM(CASE WHEN COALESCE(valor_glosa, 0) > 0
                                THEN 1 ELSE 0 END) >= %s
                   AND SUM(COALESCE(valor_glosa, 0)) >= %s
            )
            , categorias AS (
                SELECT categoria,
                       SUM(COALESCE(valor_glosa, 0))
                       / NULLIF(SUM(valor_documento), 0) AS taxa
                FROM base
                WHERE fonte = 'camara' AND valor_documento > 0
                GROUP BY categoria
            )
            SELECT g.*, c.taxa AS taxa_categoria,
                   g.glosado / NULLIF(g.face, 0) AS taxa
            FROM glosas g
            JOIN categorias c ON c.categoria = g.categoria
            WHERE g.glosado / NULLIF(g.face, 0) >= %s
              AND g.glosado / NULLIF(g.face, 0) >= COALESCE(c.taxa, 0) + %s
            ORDER BY taxa DESC, g.glosado DESC
            LIMIT %s
            """,
            [
                *params,
                R.GLOSA_RECORRENTE_MIN_NOTAS,
                R.GLOSA_RECORRENTE_MIN_GLOSADAS,
                R.GLOSA_RECORRENTE_VALOR_MINIMO,
                R.GLOSA_RECORRENTE_TAXA_MINIMA,
                R.GLOSA_RECORRENTE_DIFERENCA,
                _LIMITE_CRUZAMENTOS,
            ],
            sessao=True,
        )
        saida = []
        for row in rows:
            taxa = _num(row.get("taxa"))
            taxa_categoria = _num(row.get("taxa_categoria"))
            glosado = _num(row.get("glosado"))
            face = _num(row.get("face"))
            glosadas = _inteiro(row.get("glosadas"))
            severidade = (
                "alta"
                if taxa >= R.GLOSA_RECORRENTE_SEVERIDADE_ALTA_TAXA
                and glosado >= R.GLOSA_RECORRENTE_SEVERIDADE_ALTA_VALOR
                else "media"
            )
            saida.append(
                R.criar_indicio(
                    regra="glosa_recorrente",
                    severidade=severidade,
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor=row.get("fornecedor"),
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    valor=glosado,
                    valor_documento=face,
                    valor_glosa=glosado,
                    valor_restituido=round(face - glosado, 2),
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    despesas_ids=_ids(row.get("despesas_ids")),
                    descricao=(
                        "O mesmo fornecedor tem glosa recorrente e acima do padrão "
                        "da categoria no recorte."
                    ),
                    evidencia=(
                        f"{glosadas} de {_inteiro(row.get('notas'))} notas com glosa; "
                        f"taxa de {taxa:.1%} contra {taxa_categoria:.1%} da "
                        f"categoria {row.get('categoria') or '—'}. Glosado "
                        f"{brl(glosado)} de {brl(face)}."
                    ),
                )
            )
        return saida

    def _salto_de_gasto(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            , mensais AS (
                SELECT parlamentar_id, categoria, ano, mes,
                       SUM(valor) AS total,
                       MIN(despesa_id) AS despesa_id,
                       MIN(parlamentar) AS parlamentar,
                       MIN(partido) AS partido,
                       MIN(uf) AS uf,
                       MIN(cargo) AS cargo,
                       MIN(fonte) AS fonte,
                       GROUP_CONCAT(DISTINCT despesa_id ORDER BY despesa_id
                                    SEPARATOR ',') AS despesas_ids
                FROM base
                WHERE valor > 0
                GROUP BY parlamentar_id, categoria, ano, mes
            ),
            com_media AS (
                SELECT *,
                       AVG(total) OVER (
                           PARTITION BY parlamentar_id, categoria
                           ORDER BY ano, mes
                           ROWS BETWEEN 3 PRECEDING AND 1 PRECEDING
                       ) AS media_anterior,
                       COUNT(*) OVER (
                           PARTITION BY parlamentar_id, categoria
                           ORDER BY ano, mes
                           ROWS BETWEEN 3 PRECEDING AND 1 PRECEDING
                       ) AS meses_anteriores
                FROM mensais
            )
            SELECT parlamentar_id, categoria, ano, mes, total, media_anterior,
                   meses_anteriores, despesa_id, parlamentar, partido, uf, cargo,
                   fonte, despesas_ids
            FROM com_media
            WHERE meses_anteriores >= %s
              AND media_anterior > 0
              AND total >= media_anterior * %s
              AND total >= %s
            ORDER BY total DESC
            LIMIT %s
            """,
            [
                *params,
                R.SALTO_MESES_MINIMOS,
                R.SALTO_FATOR,
                R.SALTO_VALOR_MINIMO,
                _LIMITE_POR_REGRA,
            ],
            sessao=True,
        )
        saida = []
        for row in rows:
            total = _num(row.get("total"))
            media = _num(row.get("media_anterior"))
            fator = total / media if media else 0.0
            severidade = (
                "alta"
                if fator >= R.SALTO_SEVERIDADE_ALTA_FATOR
                or total >= R.SALTO_SEVERIDADE_ALTA_VALOR
                else "media"
            )
            saida.append(
                R.criar_indicio(
                    regra="salto_de_gasto",
                    severidade=severidade,
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria"),
                    fornecedor="—",
                    documento="—",
                    data_documento=None,
                    valor=total,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    despesas_ids=_ids(row.get("despesas_ids")),
                    descricao=(
                        "O gasto do parlamentar em uma categoria, em um mês, "
                        "salta para o dobro ou mais da média dos meses anteriores."
                    ),
                    evidencia=(
                        f"{row.get('categoria') or '—'} em "
                        f"{R.data_br(dt.date(int(row.get('ano') or 0), int(row.get('mes') or 1), 1)) if row.get('ano') and row.get('mes') else '—'}: "
                        f"{brl(total)} contra média anterior de {brl(media)} "
                        f"({fator:.1f}x)."
                    ),
                )
            )
        return saida

    def _socio_parlamentar(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        try:
            rows_pc = self._executar(
                cte
                + """
                SELECT DISTINCT parlamentar_id, cnpj_cpf_fornecedor, fornecedor,
                       parlamentar, categoria, partido, uf, cargo, fonte, ano, mes,
                       despesa_id
                FROM base
                WHERE cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
                """,
                params,
            )
        except Exception:  # noqa: BLE001
            return []
        cnpjs = [str(r.get("cnpj_cpf_fornecedor")) for r in rows_pc]
        try:
            socios_mapa = self._socios_por_cnpjs(cnpjs)
        except Exception:  # noqa: BLE001
            return []
        try:
            with self.db.cursor() as cur:
                cur.execute("SELECT id, nome FROM parlamentares")
                parlamentares = [(int(r["id"]), str(r["nome"] or "")) for r in cur.fetchall()]
        except Exception:  # noqa: BLE001
            return []
        parlamentares_norm = [
            (pid, nome, R.tokens_nome(nome))
            for pid, nome in parlamentares
            if nome
        ]

        # A comparação de nomes é feita uma vez por CNPJ/sócio, e não uma vez
        # por nota: um único fornecedor pode ter milhares de notas no recorte.
        # Um sócio que coincide com o próprio parlamentar da nota vale sempre.
        # Para os demais compradores, só vale quando o nome do parlamentar tem
        # três ou mais tokens: nomes de duas palavras ("Júlio Cesar") geram
        # homônimos em série e inundariam a lista com um único fornecedor.
        parecidos: dict[str, list[tuple[int, str, int, dict[str, Any]]]] = {}
        for cnpj, lista in socios_mapa.items():
            if not lista:
                continue
            for socio in lista:
                ts = R.tokens_nome(str(socio.get("nome") or ""))
                if not ts:
                    continue
                for parl_id, nome_parl, tp in parlamentares_norm:
                    if R.tokens_parecidos(ts, tp):
                        parecidos.setdefault(cnpj, []).append(
                            (int(parl_id), nome_parl, len(tp), socio)
                        )
                        break

        saida = []
        vistos: set[tuple[int, str]] = set()
        for row in rows_pc:
            pid = row.get("parlamentar_id")
            if not pid:
                continue
            cnpj = str(row.get("cnpj_cpf_fornecedor") or "")
            achados = parecidos.get(cnpj) or []
            proprio = next((a for a in achados if a[0] == int(pid)), None)
            if proprio is not None:
                nome_parl, socio, severidade = proprio[1], proprio[3], "alta"
            else:
                cruzado = next((a for a in achados if a[2] >= 3), None)
                if cruzado is None:
                    continue
                nome_parl, socio, severidade = cruzado[1], cruzado[3], "media"
            chave = (int(pid), cnpj)
            if chave in vistos:
                continue
            vistos.add(chave)
            fornecedor = row.get("fornecedor") or "—"
            saida.append(
                R.criar_indicio(
                    regra="socio_parlamentar",
                    severidade=severidade,
                    parlamentar_id=pid,
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria") or "—",
                    fornecedor=fornecedor,
                    cnpj=cnpj,
                    valor=0.0,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    descricao=(
                        "Um sócio do fornecedor tem nome semelhante ao de um "
                        "parlamentar. Homônimo é comum; conferir CPF e vínculo."
                    ),
                    evidencia=(
                        f"Sócio “{socio.get('nome')}” "
                        f"({socio.get('qualificacao') or 'sócio'}) "
                        f"do CNPJ {cnpj} coincide com o parlamentar "
                        f"“{nome_parl}”. Conferir CPF e vínculo antes de "
                        "qualquer conclusão."
                    ),
                )
            )
        return saida

    def _socio_sancionado(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        try:
            rows_pc = self._executar(
                cte
                + """
                SELECT parlamentar_id, cnpj_cpf_fornecedor, fornecedor,
                       MIN(data_documento) AS primeira, MAX(data_documento) AS ultima,
                       MIN(parlamentar) AS parlamentar, MIN(partido) AS partido,
                       MIN(uf) AS uf, MIN(cargo) AS cargo,
                       MIN(categoria) AS categoria, MIN(fonte) AS fonte,
                       MIN(ano) AS ano, MIN(mes) AS mes,
                       MIN(despesa_id) AS despesa_id
                FROM base
                WHERE cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
                GROUP BY parlamentar_id, cnpj_cpf_fornecedor, fornecedor
                """,
                params,
            )
        except Exception:  # noqa: BLE001
            return []
        if not rows_pc:
            return []
        cnpjs = [str(r.get("cnpj_cpf_fornecedor")) for r in rows_pc]
        try:
            socios_mapa = self._socios_por_cnpjs(cnpjs)
        except Exception:  # noqa: BLE001
            return []
        try:
            with self.db.cursor() as cur:
                cur.execute(
                    "SELECT fonte, nome, categoria, orgao, inicio, fim, processo "
                    "FROM sancoes_pessoas WHERE tipo_pessoa = 'F'"
                )
                sancoes = [dict(row) for row in cur.fetchall()]
        except Exception:  # noqa: BLE001
            return []
        if not sancoes:
            return []

        # Índice por pares de tokens: um sócio só pode coincidir com um nome
        # sancionado se compartilhar ao menos um par consecutivo de tokens.
        # Isso evita cruzar milhares de sócios com dezenas de milhares de
        # pessoas sancionadas.
        indice: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for sancao in sancoes:
            tokens = R.tokens_nome(sancao.get("nome"))
            if len(tokens) < 2:
                continue
            sancao["_tokens"] = tokens
            for posicao in range(len(tokens) - 1):
                indice.setdefault(tokens[posicao : posicao + 2], []).append(sancao)

        por_cnpj: dict[str, dict[str, list[tuple[dict[str, Any], dict[str, Any]]]]] = {}
        for cnpj, lista in socios_mapa.items():
            for socio in lista:
                tokens = R.tokens_nome(socio.get("nome"))
                if len(tokens) < 2:
                    continue
                candidatos: dict[int, dict[str, Any]] = {}
                for posicao in range(len(tokens) - 1):
                    for sancao in indice.get(tokens[posicao : posicao + 2], ()):
                        candidatos[id(sancao)] = sancao
                for sancao in candidatos.values():
                    if tokens != sancao["_tokens"]:
                        continue
                    por_cnpj.setdefault(cnpj, {}).setdefault(
                        " ".join(tokens), []
                    ).append((socio, sancao))

        saida: list[dict[str, Any]] = []
        vistos: set[tuple[int, str, str]] = set()
        for row in rows_pc:
            pid = row.get("parlamentar_id")
            if not pid:
                continue
            cnpj = str(row.get("cnpj_cpf_fornecedor") or "")
            primeira = row.get("primeira")
            ultima = row.get("ultima")
            for chave_socio, achados in por_cnpj.get(cnpj, {}).items():
                chave = (int(pid), cnpj, chave_socio)
                if chave in vistos:
                    continue
                ativa = next(
                    (
                        par
                        for par in achados
                        if self._classificar_sancao(par[1], primeira, ultima)
                        == "ativa"
                    ),
                    None,
                )
                historica = next(
                    (
                        par
                        for par in achados
                        if self._classificar_sancao(par[1], primeira, ultima)
                        == "historica"
                    ),
                    None,
                )
                escolhido = ativa or historica
                if escolhido is None:
                    # Sanção posterior às notas não fundamenta indício no
                    # recorte: o pagamento aconteceu antes da sanção.
                    continue
                vistos.add(chave)
                socio, sancao = escolhido
                inicio = sancao.get("inicio")
                fim = sancao.get("fim")
                # A identidade nunca é confirmada: o CPF do sócio não é usado.
                # Por isso a severidade é sempre média, com selo de confiança
                # por nome. Isso evita que um homônimo (ex.: sócio de uma
                # grande empresa nacional) infle o ranking de dezenas de
                # parlamentares.
                saida.append(
                    R.criar_indicio(
                        regra="socio_sancionado",
                        severidade="media",
                        confianca="nome",
                        parlamentar_id=pid,
                        parlamentar=row.get("parlamentar") or "—",
                        partido=row.get("partido"),
                        uf=row.get("uf"),
                        cargo=row.get("cargo"),
                        categoria=row.get("categoria") or "—",
                        fornecedor=row.get("fornecedor") or "—",
                        cnpj=cnpj,
                        valor=0.0,
                        ano=row.get("ano"),
                        mes=row.get("mes"),
                        fonte=row.get("fonte"),
                        despesa_id=row.get("despesa_id"),
                        descricao=(
                            "Um sócio do fornecedor tem nome igual ao de pessoa "
                            "física sancionada. A identidade não foi "
                            "confirmada: só o nome foi comparado."
                        ),
                        evidencia=(
                            f"Sócio “{socio.get('nome')}” "
                            f"({socio.get('qualificacao') or 'sócio'}) do CNPJ "
                            f"{cnpj} tem nome igual ao de pessoa sancionada no "
                            f"{sancao.get('fonte') or 'CEIS/CNEP'}: "
                            f"{sancao.get('categoria') or '—'} "
                            f"({sancao.get('orgao') or '—'}), "
                            f"de {inicio or '—'} a {fim or 'indeterminado'}. "
                            "O CPF do sócio não é comparado; homônimo é "
                            "possível. Conferir CPF, identidade e vínculo "
                            "antes de qualquer conclusão."
                        ),
                    )
                )
        return saida

    @staticmethod
    def _classificar_sancao(
        sancao: dict[str, Any], primeira: Any, ultima: Any
    ) -> str | None:
        """Classifica a sanção em relação ao período das notas.

        Devolve ``"ativa"`` quando a vigência alcança as notas, ``"historica"``
        quando terminou antes da primeira nota e ``None`` quando começa depois
        da última nota (o pagamento é anterior à sanção e não gera indício).
        """
        inicio = sancao.get("inicio")
        fim = sancao.get("fim")
        if inicio and ultima and inicio > ultima:
            return None
        if fim and primeira and fim < primeira:
            return "historica"
        return "ativa"

    def _fornecedor_sancionado(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        try:
            rows_pc = self._executar(
                cte
                + """
                SELECT parlamentar_id, cnpj_cpf_fornecedor, fornecedor,
                       MIN(data_documento) AS primeira, MAX(data_documento) AS ultima,
                       MIN(parlamentar) AS parlamentar, MIN(partido) AS partido,
                       MIN(uf) AS uf, MIN(cargo) AS cargo,
                       MIN(categoria) AS categoria, MIN(fonte) AS fonte,
                       MIN(ano) AS ano, MIN(mes) AS mes,
                       MIN(despesa_id) AS despesa_id
                FROM base
                WHERE cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
                GROUP BY parlamentar_id, cnpj_cpf_fornecedor, fornecedor
                """,
                params,
            )
        except Exception:  # noqa: BLE001
            return []
        cnpjs = [str(r.get("cnpj_cpf_fornecedor")) for r in rows_pc]
        try:
            sancoes_mapa = self._sancoes_por_cnpjs(cnpjs)
        except Exception:  # noqa: BLE001
            return []
        saida = []
        vistos: set[tuple[int, str]] = set()
        for row in rows_pc:
            pid = row.get("parlamentar_id")
            cnpj = str(row.get("cnpj_cpf_fornecedor") or "")
            primeira = row.get("primeira")
            ultima = row.get("ultima")
            ativa = None
            historica = None
            for sancao in sancoes_mapa.get(cnpj, []):
                classe = self._classificar_sancao(sancao, primeira, ultima)
                if classe == "ativa":
                    ativa = sancao
                    break
                if classe == "historica":
                    historica = historica or sancao
            if ativa is not None:
                sancao = ativa
                severidade = "alta"
                descricao = (
                    "O fornecedor tem sanção pública registrada com vigência "
                    "no período da nota."
                )
            elif historica is not None:
                sancao = historica
                severidade = "media"
                descricao = (
                    "O fornecedor tem sanção pública registrada que terminou "
                    "antes das notas do recorte (histórico). Conferir a "
                    "vigência."
                )
            else:
                continue
            chave = (int(pid or 0), cnpj)
            if chave in vistos:
                continue
            vistos.add(chave)
            saida.append(
                R.criar_indicio(
                    regra="fornecedor_sancionado",
                    severidade=severidade,
                    parlamentar_id=pid,
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria") or "—",
                    fornecedor=row.get("fornecedor") or "—",
                    cnpj=cnpj,
                    valor=0.0,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    descricao=descricao,
                    evidencia=(
                        f"Sanção {sancao.get('tipo') or '—'} "
                        f"({sancao.get('fonte') or 'CEIS/CNEP'}; "
                        f"{sancao.get('orgao') or '—'}) "
                        f"de {sancao.get('inicio')} a "
                        f"{sancao.get('fim') or 'indeterminado'}. "
                        f"Motivo: {sancao.get('motivo') or '—'}."
                    ),
                )
            )
        return saida

    def _socios_por_cnpjs(self, cnpjs: list[str]) -> dict[str, list[dict[str, Any]]]:
        limpos = [c for c in cnpjs if c]
        if not limpos:
            return {}
        resultado: dict[str, list[dict[str, Any]]] = {c: [] for c in limpos}
        try:
            with self.db.cursor() as cur:
                bloco = list(dict.fromkeys(limpos))
                placeholders = ", ".join(["%s"] * len(bloco))
                cur.execute(
                    f"SELECT cnpj, nome, documento, qualificacao, desde "
                    f"FROM fornecedores_socios WHERE cnpj IN ({placeholders})",
                    tuple(bloco),
                )
                for row in cur.fetchall():
                    resultado.setdefault(str(row["cnpj"]), []).append(dict(row))
        except Exception:  # noqa: BLE001
            return {}
        return resultado

    def _sancoes_por_cnpjs(self, cnpjs: list[str]) -> dict[str, list[dict[str, Any]]]:
        limpos = [c for c in cnpjs if c]
        if not limpos:
            return {}
        resultado: dict[str, list[dict[str, Any]]] = {c: [] for c in limpos}
        try:
            with self.db.cursor() as cur:
                bloco = list(dict.fromkeys(limpos))
                placeholders = ", ".join(["%s"] * len(bloco))
                cur.execute(
                    f"SELECT cnpj, tipo, orgao, inicio, fim, motivo, fonte "
                    f"FROM fornecedores_sancoes WHERE cnpj IN ({placeholders})",
                    tuple(bloco),
                )
                for row in cur.fetchall():
                    resultado.setdefault(str(row["cnpj"]), []).append(dict(row))
        except Exception:  # noqa: BLE001
            return {}
        return resultado

    def _socio_compartilhado(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        try:
            rows_pc = self._executar(
                cte
                + """
                SELECT DISTINCT parlamentar_id, cnpj_cpf_fornecedor, fornecedor,
                       parlamentar, partido, uf, cargo, fonte, ano, mes,
                       despesa_id, categoria
                FROM base
                WHERE cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
                """,
                params,
            )
        except Exception:  # noqa: BLE001
            return []
        cnpjs = [str(r.get("cnpj_cpf_fornecedor")) for r in rows_pc]
        try:
            socios_mapa = self._socios_por_cnpjs(cnpjs)
        except Exception:  # noqa: BLE001
            return []
        from src.utils.text import normalize_key

        # socio -> {cnpjs, parlamentares, ref}
        mapa: dict[str, dict[str, Any]] = {}
        for row in rows_pc:
            cnpj = str(row.get("cnpj_cpf_fornecedor") or "")
            pid = row.get("parlamentar_id")
            for socio in socios_mapa.get(cnpj, []):
                nome = str(socio.get("nome") or "").strip()
                if not nome:
                    continue
                chave = normalize_key(nome)
                entrada = mapa.setdefault(
                    chave,
                    {
                        "nome": nome,
                        "qualificacao": socio.get("qualificacao"),
                        "cnpjs": set(),
                        "parlamentares": set(),
                        "ref": row,
                    },
                )
                entrada["cnpjs"].add(cnpj)
                if pid is not None:
                    entrada["parlamentares"].add(int(pid))
        saida = []
        for entrada in mapa.values():
            if len(entrada["cnpjs"]) < R.VINCULO_MIN_FORNECEDORES:
                continue
            ref = entrada["ref"]
            parlamentares = len(entrada["parlamentares"])
            severidade = (
                "alta"
                if len(entrada["cnpjs"]) >= 3 or parlamentares >= R.VINCULO_MIN_PARLAMENTARES
                else "media"
            )
            saida.append(
                R.criar_indicio(
                    regra="socio_compartilhado",
                    severidade=severidade,
                    parlamentar_id=ref.get("parlamentar_id"),
                    parlamentar=ref.get("parlamentar") or "—",
                    partido=ref.get("partido"),
                    uf=ref.get("uf"),
                    cargo=ref.get("cargo"),
                    categoria=ref.get("categoria") or "—",
                    fornecedor=", ".join(sorted(entrada["cnpjs"])),
                    cnpj=None,
                    valor=0.0,
                    ano=ref.get("ano"),
                    mes=ref.get("mes"),
                    fonte=ref.get("fonte"),
                    despesa_id=ref.get("despesa_id"),
                    descricao=(
                        "O mesmo sócio aparece no quadro societário de dois ou "
                        "mais fornecedores do recorte."
                    ),
                    evidencia=(
                        f"Sócio “{entrada['nome']}” "
                        f"({entrada['qualificacao'] or 'sócio'}) em "
                        f"{len(entrada['cnpjs'])} CNPJs "
                        f"({', '.join(sorted(entrada['cnpjs']))}) usados por "
                        f"{parlamentares} parlamentar(es)."
                    ),
                )
            )
        return saida

    def _atributo_compartilhado(
        self, cte: str, params: list[Any], campo: str, regra: str, rotulo: str
    ) -> list[dict[str, Any]]:
        try:
            rows = self._executar(
                cte
                + f"""
                SELECT {campo} AS atributo,
                       COUNT(DISTINCT cnpj_cpf_fornecedor) AS cnpjs,
                       GROUP_CONCAT(DISTINCT cnpj_cpf_fornecedor
                                    ORDER BY cnpj_cpf_fornecedor SEPARATOR ', ') AS lista,
                       MIN(parlamentar_id) AS parlamentar_id,
                       MIN(parlamentar) AS parlamentar,
                       MIN(partido) AS partido,
                       MIN(uf) AS uf,
                       MIN(cargo) AS cargo,
                       MIN(categoria) AS categoria,
                       MIN(fonte) AS fonte,
                       MIN(ano) AS ano,
                       MIN(mes) AS mes,
                       MIN(despesa_id) AS despesa_id
                FROM base
                WHERE {campo} IS NOT NULL AND TRIM({campo}) <> ''
                  AND cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
                GROUP BY {campo}
                HAVING COUNT(DISTINCT cnpj_cpf_fornecedor) >= %s
                ORDER BY cnpjs DESC
                LIMIT %s
                """,
                [*params, R.VINCULO_MIN_FORNECEDORES, _LIMITE_CRUZAMENTOS],
            )
        except Exception:  # noqa: BLE001
            return []
        saida = []
        for row in rows:
            atributo = str(row.get("atributo") or "").strip()
            if not atributo:
                continue
            cnpjs = int(row.get("cnpjs") or 0)
            severidade = "alta" if cnpjs >= 3 else "media"
            saida.append(
                R.criar_indicio(
                    regra=regra,
                    severidade=severidade,
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria") or "—",
                    fornecedor=f"{rotulo}: {atributo}",
                    cnpj=None,
                    valor=0.0,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    descricao=(
                        f"Dois ou mais CNPJs distintos compartilham o mesmo "
                        f"{rotulo.lower()} no recorte."
                    ),
                    evidencia=(
                        f"{cnpjs} CNPJs com {rotulo.lower()} “{atributo}”: "
                        f"{row.get('lista') or '—'}."
                    ),
                )
            )
        return saida

    def _endereco_compartilhado(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        from src.utils.text import normalize_key

        try:
            rows = self._executar(
                cte
                + """
                SELECT fornecedor_endereco AS atributo,
                       COUNT(DISTINCT cnpj_cpf_fornecedor) AS cnpjs,
                       GROUP_CONCAT(DISTINCT cnpj_cpf_fornecedor
                                    ORDER BY cnpj_cpf_fornecedor SEPARATOR ', ') AS lista,
                       MIN(parlamentar_id) AS parlamentar_id,
                       MIN(parlamentar) AS parlamentar,
                       MIN(partido) AS partido,
                       MIN(uf) AS uf,
                       MIN(cargo) AS cargo,
                       MIN(categoria) AS categoria,
                       MIN(fonte) AS fonte,
                       MIN(ano) AS ano,
                       MIN(mes) AS mes,
                       MIN(despesa_id) AS despesa_id
                FROM base
                WHERE fornecedor_endereco IS NOT NULL AND TRIM(fornecedor_endereco) <> ''
                  AND cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
                GROUP BY fornecedor_endereco
                HAVING COUNT(DISTINCT cnpj_cpf_fornecedor) >= %s
                ORDER BY cnpjs DESC
                LIMIT %s
                """,
                [*params, R.VINCULO_MIN_FORNECEDORES, _LIMITE_CRUZAMENTOS],
            )
        except Exception:  # noqa: BLE001
            return []
        saida = []
        for row in rows:
            atributo = str(row.get("atributo") or "").strip()
            if not atributo:
                continue
            cnpjs = int(row.get("cnpjs") or 0)
            saida.append(
                R.criar_indicio(
                    regra="endereco_compartilhado",
                    severidade="alta" if cnpjs >= 3 else "media",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria") or "—",
                    fornecedor=f"Endereço: {atributo}",
                    cnpj=None,
                    valor=0.0,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    descricao=(
                        "Dois ou mais CNPJs distintos compartilham o mesmo "
                        "endereço no recorte."
                    ),
                    evidencia=(
                        f"{cnpjs} CNPJs com endereço “{atributo}”: "
                        f"{row.get('lista') or '—'}."
                    ),
                )
            )
        return saida

    def _telefone_compartilhado(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        return self._atributo_compartilhado(cte, params, "fornecedor_telefone", "telefone_compartilhado", "Telefone")

    def _email_compartilhado(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        return self._atributo_compartilhado(cte, params, "fornecedor_email", "email_compartilhado", "E-mail")

    def _capital_baixo_volume_alto(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        try:
            rows = self._executar(
                cte
                + """
                SELECT cnpj_cpf_fornecedor, fornecedor, fornecedor_capital_social,
                       SUM(valor) AS total, COUNT(*) AS notas,
                       MIN(parlamentar_id) AS parlamentar_id,
                       MIN(parlamentar) AS parlamentar,
                       MIN(partido) AS partido,
                       MIN(uf) AS uf,
                       MIN(cargo) AS cargo,
                       MIN(categoria) AS categoria,
                       MIN(fonte) AS fonte,
                       MIN(ano) AS ano,
                       MIN(mes) AS mes,
                       MIN(despesa_id) AS despesa_id
                FROM base
                WHERE cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
                  AND fornecedor_capital_social IS NOT NULL
                  AND fornecedor_capital_social > 0
                  AND fornecedor_capital_social < %s
                GROUP BY cnpj_cpf_fornecedor, fornecedor, fornecedor_capital_social
                HAVING SUM(valor) >= %s
                ORDER BY total DESC
                LIMIT %s
                """,
                [*params, R.CAPITAL_BAIXO_LIMITE, R.CAPITAL_BAIXO_VOLUME_MINIMO, _LIMITE_CRUZAMENTOS],
            )
        except Exception:  # noqa: BLE001
            return []
        saida = []
        for row in rows:
            capital = _num(row.get("fornecedor_capital_social"))
            total = _num(row.get("total"))
            saida.append(
                R.criar_indicio(
                    regra="capital_baixo_volume_alto",
                    severidade="baixa",
                    parlamentar_id=row.get("parlamentar_id"),
                    parlamentar=row.get("parlamentar") or "—",
                    partido=row.get("partido"),
                    uf=row.get("uf"),
                    cargo=row.get("cargo"),
                    categoria=row.get("categoria") or "—",
                    fornecedor=row.get("fornecedor") or "—",
                    cnpj=row.get("cnpj_cpf_fornecedor"),
                    valor=total,
                    ano=row.get("ano"),
                    mes=row.get("mes"),
                    fonte=row.get("fonte"),
                    despesa_id=row.get("despesa_id"),
                    descricao=(
                        "Fornecedor com capital social baixo frente ao volume "
                        "recebido no recorte."
                    ),
                    evidencia=(
                        f"Capital social de {brl(capital)} e "
                        f"{_inteiro(row.get('notas'))} nota(s) totalizando "
                        f"{brl(total)}."
                    ),
                )
            )
        return saida

    def _agregados_parlamentar(self, cte: str, params: list[Any]) -> dict[Any, dict[str, Any]]:
        try:
            rows = self._executar(
                cte
                + """
                SELECT parlamentar_id,
                       COALESCE(SUM(valor), 0) AS total,
                       COUNT(*) AS notas,
                       COALESCE(SUM(COALESCE(valor_glosa, 0)), 0) AS glosado,
                       COALESCE(SUM(valor_documento), 0) AS face,
                       COUNT(DISTINCT cnpj_cpf_fornecedor) AS fornecedores_distintos
                FROM base
                GROUP BY parlamentar_id
                """,
                params,
            )
        except Exception:  # noqa: BLE001
            return {}
        totais: dict[Any, float] = {}
        maxshares: dict[Any, float] = {}
        try:
            rows2 = self._executar(
                cte
                + """
                SELECT parlamentar_id, cnpj_cpf_fornecedor, SUM(valor) AS total_forn
                FROM base
                GROUP BY parlamentar_id, cnpj_cpf_fornecedor
                """,
                params,
            )
        except Exception:  # noqa: BLE001
            rows2 = []
        for r in rows:
            totais[r.get("parlamentar_id")] = _num(r.get("total"))
        for r in rows2:
            pid = r.get("parlamentar_id")
            if pid not in totais or not totais[pid]:
                continue
            share = _num(r.get("total_forn")) / totais[pid]
            if share > maxshares.get(pid, 0.0):
                maxshares[pid] = share
        resultado: dict[Any, dict[str, Any]] = {}
        for r in rows:
            pid = r.get("parlamentar_id")
            resultado[pid] = {
                "total": _num(r.get("total")),
                "notas": _inteiro(r.get("notas")),
                "glosado": _num(r.get("glosado")),
                "face": _num(r.get("face")),
                "fornecedores_distintos": _inteiro(r.get("fornecedores_distintos")),
                "max_share": maxshares.get(pid, 0.0),
            }
        return resultado

    def _mapa_precos_referencia(self) -> dict[str, dict[str, Any]]:
        """Cache local de preços públicos; ausência da tabela não quebra a regra."""
        try:
            rows = self._executar(
                "SELECT categoria, tipo, codigo, nome, unidade, mediana, p25, "
                "p75, minimo, maximo, amostra, periodo_inicio, periodo_fim, "
                "fonte, url, erro, consultado_em FROM precos_referencia",
                [],
            )
        except Exception:  # noqa: BLE001
            return {}
        return {
            str(row.get("categoria") or ""): row
            for row in rows
            if row.get("categoria")
        }

    def _sobrepreco(self, cte: str, params: list[Any]) -> list[dict[str, Any]]:
        from src.services import precos as P

        try:
            rows = self._executar(
                cte
                + """
                SELECT categoria, uf, valor, despesa_id, parlamentar_id, parlamentar,
                       partido, cargo, fonte, ano, mes, fornecedor, cnpj_cpf_fornecedor
                FROM base
                WHERE valor > 0
                """,
                params,
            )
        except Exception:  # noqa: BLE001
            return []
        # mediana por (categoria, uf)
        grupos: dict[tuple[str, str], list[float]] = {}
        for r in rows:
            chave = (str(r.get("categoria") or ""), str(r.get("uf") or ""))
            grupos.setdefault(chave, []).append(_num(r.get("valor")))
        medianas: dict[tuple[str, str], float] = {}
        for chave, valores in grupos.items():
            if len(valores) >= R.SOBREPRECO_AMOSTRA_MINIMA:
                try:
                    medianas[chave] = float(statistics.median(valores))
                except statistics.StatisticsError:
                    medianas[chave] = 0.0

        adicionar_ref = P.aplicar_referencia
        precos = self._mapa_precos_referencia()
        saida = []
        vistos: set[int] = set()
        for r in rows:
            valor = _num(r.get("valor"))
            if valor < R.SOBREPRECO_VALOR_MINIMO:
                continue
            chave = (str(r.get("categoria") or ""), str(r.get("uf") or ""))
            mediana = medianas.get(chave, 0.0)
            if mediana <= 0:
                continue
            fator = valor / mediana
            if fator < R.SOBREPRECO_FATOR_MEDIO:
                continue
            did = r.get("despesa_id")
            if did in vistos:
                continue
            vistos.add(did)
            severidade = "alta" if fator >= R.SOBREPRECO_FATOR_ALTO else "media"
            indicio = R.criar_indicio(
                regra="sobrepreco",
                severidade=severidade,
                parlamentar_id=r.get("parlamentar_id"),
                parlamentar=r.get("parlamentar") or "—",
                partido=r.get("partido"),
                uf=r.get("uf"),
                cargo=r.get("cargo"),
                categoria=r.get("categoria") or "—",
                fornecedor=r.get("fornecedor") or "—",
                cnpj=r.get("cnpj_cpf_fornecedor"),
                valor=valor,
                ano=r.get("ano"),
                mes=r.get("mes"),
                fonte=r.get("fonte"),
                despesa_id=did,
                descricao=(
                    "O valor da nota está muito acima da mediana dos gastos "
                    "da mesma categoria na mesma UF."
                ),
                evidencia=(
                    f"{brl(valor)} contra mediana de {brl(mediana)} "
                    f"({fator:.1f}x) em {len(grupos[chave])} notas da "
                    f"categoria “{r.get('categoria') or '—'}” na UF "
                    f"{r.get('uf') or '—'}."
                ),
            )
            saida.append(adicionar_ref(indicio, precos.get(chave[0])))
        saida.sort(key=lambda item: -float(item.get("valor") or 0))
        return saida[:_LIMITE_POR_REGRA]

    def _fornecedores_compartilhados(
        self, cte: str, params: list[Any]
    ) -> list[dict[str, Any]]:
        rows = self._executar(
            cte
            + """
            SELECT cnpj_cpf_fornecedor AS cnpj,
                   MIN(fornecedor) AS fornecedor,
                   COUNT(DISTINCT parlamentar_id) AS parlamentares,
                   COUNT(*) AS notas,
                   SUM(valor) AS total,
                   GROUP_CONCAT(DISTINCT fonte ORDER BY fonte SEPARATOR ' + ') AS fontes,
                   GROUP_CONCAT(DISTINCT parlamentar ORDER BY parlamentar SEPARATOR ' | ') AS nomes
            FROM base
            WHERE cnpj_cpf_fornecedor IS NOT NULL AND cnpj_cpf_fornecedor <> ''
            GROUP BY cnpj_cpf_fornecedor
            HAVING COUNT(DISTINCT parlamentar_id) >= %s
               AND COUNT(*) >= %s
            ORDER BY parlamentares DESC, total DESC
            LIMIT %s
            """,
            [
                *params,
                R.FORNECEDOR_COMPARTILHADO_MIN_PARLAMENTARES,
                R.FORNECEDOR_COMPARTILHADO_MIN_NOTAS,
                _LIMITE_FORNECEDORES,
            ],
        )
        saida = []
        for row in rows:
            cnpj = row.get("cnpj")
            saida.append(
                {
                    "cnpj_cpf_fornecedor": cnpj,
                    "cnpj_fmt": cnpj_cpf(cnpj) if cnpj else "—",
                    "fornecedor": row.get("fornecedor") or "—",
                    "parlamentares": _inteiro(row.get("parlamentares")),
                    "notas": _inteiro(row.get("notas")),
                    "total": round(_num(row.get("total")), 2),
                    "fontes": row.get("fontes") or "—",
                    "nomes": row.get("nomes") or "",
                }
            )
        return saida
