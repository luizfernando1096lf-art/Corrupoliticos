"""Orquestração do ETL: coleta nas APIs oficiais e gravação idempotente no MySQL."""
from __future__ import annotations

import hashlib
import threading
import time
from dataclasses import dataclass
from typing import Callable, Sequence

from src.api.camara import CamaraClient
from src.api.categorias import normalizar_categoria
from src.api.http import ApiError, CancelledError
from src.api.models import (
    CARGO_SENADOR,
    FONTE_CAMARA,
    FONTE_SENADO,
    DespesaDTO,
    ParlamentarDTO,
    SyncStats,
)
from src.api.senado import SenadoClient
from src.database.repository import Repository
from src.services.voos import consolidar_voos_camara
from src.utils.logging_setup import get_logger
from src.utils.text import normalize_key, slugify

logger = get_logger("corrupoliticos.sync")


@dataclass
class Progresso:
    etapa: str = ""
    mensagem: str = ""
    atual: int = 0
    total: int = 0
    percentual: float = 0.0

    def __post_init__(self) -> None:
        if self.total > 0:
            self.percentual = min(100.0, max(0.0, self.atual / self.total * 100.0))


ProgressCallback = Callable[[Progresso], None]


class SyncService:
    """Executa a sincronização completa ou por fonte/ano."""

    def __init__(
        self,
        repository: Repository,
        camara: CamaraClient,
        senado: SenadoClient,
        *,
        progress: ProgressCallback | None = None,
        cancel_event: threading.Event | None = None,
    ) -> None:
        self.repo = repository
        self.camara = camara
        self.senado = senado
        self.progress = progress
        self.cancel_event = cancel_event or threading.Event()

    # ------------------------------------------------------------- helpers
    def _emitir(self, etapa: str, mensagem: str, atual: int, total: int) -> None:
        if self.progress:
            self.progress(Progresso(etapa, mensagem, atual, total))

    def _cancelado(self) -> bool:
        return self.cancel_event.is_set()

    def _verificar_cancelamento(self) -> None:
        if self._cancelado():
            raise CancelledError("Sincronização cancelada pelo usuário.")

    # ---------------------------------------------------------------- run
    def run(
        self,
        anos: Sequence[int],
        *,
        fontes: Sequence[str] = (FONTE_CAMARA, FONTE_SENADO),
        incluir_parlamentares: bool = True,
    ) -> SyncStats:
        anos = sorted({int(ano) for ano in anos if 2000 <= int(ano) <= 2100})
        if not anos:
            raise ValueError("Selecione ao menos um ano para sincronizar.")
        if self._cancelado():
            raise CancelledError("Sincronização cancelada pelo usuário.")

        inicio = time.monotonic()
        stats = SyncStats()
        fonte_rotulo = "ambos" if len(set(fontes)) > 1 else next(iter(fontes))
        sync_id = self.repo.iniciar_sincronizacao(fonte_rotulo, None)
        status = "concluido"
        mensagem_final = ""

        try:
            self._emitir("conexao", "Verificando conexão com o banco…", 0, 1)
            if not self.repo.db.is_connected:
                self.repo.db.connect()

            deputados: list[ParlamentarDTO] = []
            senadores: list[ParlamentarDTO] = []

            # ------------------------------------------------ parlamentares
            if incluir_parlamentares:
                self._emitir("parlamentares", "Baixando lista de deputados federais…", 0, 2)
                if FONTE_CAMARA in fontes:
                    deputados = self.camara.listar_deputados()
                    self.repo.upsert_parlamentares(deputados)
                    stats.parlamentares += len(deputados)
                    self._enriquecer_nomes_civis()
                self._verificar_cancelamento()
                self._emitir("parlamentares", "Baixando lista de senadores…", 1, 2)
                if FONTE_SENADO in fontes:
                    senadores = self.senado.listar_senadores()
                    self.repo.upsert_parlamentares(senadores)
                    stats.parlamentares += len(senadores)
                self._emitir("parlamentares", "Parlamentares atualizados.", 2, 2)
            else:
                if FONTE_CAMARA in fontes:
                    deputados = self.camara.listar_deputados()
                if FONTE_SENADO in fontes:
                    senadores = self.senado.listar_senadores()

            mapa = self.repo.carregar_mapa_parlamentares()
            cat_map = self.repo.carregar_categorias()

            total_tarefas = 0
            if FONTE_CAMARA in fontes:
                total_tarefas += len(deputados) * len(anos) + len(anos)
            if FONTE_SENADO in fontes:
                total_tarefas += len(anos)
            tarefa = 0

            # ------------------------------------------------------- Câmara
            if FONTE_CAMARA in fontes and deputados:
                self._emitir(
                    "camara",
                    f"Coletando despesas de {len(deputados)} deputados em {len(anos)} ano(s)…",
                    tarefa,
                    total_tarefas,
                )
                erros_consecutivos = 0
                for ano in anos:
                    for deputado in deputados:
                        self._verificar_cancelamento()
                        despesas: list[DespesaDTO] = []
                        try:
                            despesas = self.camara.despesas_deputado(deputado.id_externo, ano)
                            novas, atualizadas = self._gravar(despesas, mapa, cat_map)
                            stats.despesas_novas += novas
                            stats.despesas_atualizadas += atualizadas
                            stats.despesas_processadas += len(despesas)
                            erros_consecutivos = 0
                        except CancelledError:
                            raise
                        except ApiError as exc:
                            erros_consecutivos += 1
                            stats.registrar_erro(f"Câmara {deputado.id_externo}/{ano}: {exc}")
                            logger.warning(
                                "Erro ao coletar despesas de %s (%s): %s",
                                deputado.nome,
                                ano,
                                exc,
                            )
                            if erros_consecutivos >= 8:
                                raise ApiError(
                                    "Muitas falhas consecutivas na API da Câmara. "
                                    "Verifique sua conexão e tente novamente."
                                ) from exc
                        except Exception as exc:  # pragma: no cover - defensivo
                            stats.registrar_erro(f"Câmara {deputado.id_externo}/{ano}: {exc}")
                            logger.exception("Erro inesperado ao processar deputado %s", deputado.nome)
                        tarefa += 1
                        self._emitir(
                            "camara",
                            f"Câmara: {deputado.nome} — {ano} ({len(despesas)} notas)",
                            tarefa,
                            total_tarefas,
                        )

            # O CSV anual é a única fonte pública com passageiro e trecho das
            # passagens. É baixado uma vez por ano e completa as notas já
            # gravadas. Roda mesmo quando a lista de deputados vem vazia (por
            # exemplo, numa base já populada), para não deixar de enriquecer.
            if FONTE_CAMARA in fontes:
                for ano in anos:
                    self._verificar_cancelamento()
                    self._emitir(
                        "camara_voos",
                        f"Câmara: completando dados de voo de {ano}…",
                        tarefa,
                        total_tarefas,
                    )
                    try:
                        voos = self.camara.baixar_voos_ano(
                            ano,
                            progress=lambda baixado, total, a=ano: self._progresso_download(
                                a,
                                baixado,
                                total,
                                etapa="camara_voos",
                                rotulo="CSV da Câmara",
                            ),
                        )
                        detalhes = consolidar_voos_camara(voos)
                        atualizados = self.repo.atualizar_voos_camara(ano, detalhes)
                        logger.info(
                            "Câmara: %d nota(s) com dados de voo completados em %s",
                            atualizados,
                            ano,
                        )
                        self._emitir(
                            "camara_voos",
                            f"Câmara: {atualizados} nota(s) de voo completadas em {ano}.",
                            tarefa + 1,
                            total_tarefas,
                        )
                    except CancelledError:
                        raise
                    except Exception as exc:  # noqa: BLE001 - enriquecimento opcional
                        stats.registrar_erro(f"Câmara voos/{ano}: {exc}")
                        logger.warning(
                            "Falha ao completar dados de voo da Câmara em %s: %s",
                            ano,
                            exc,
                        )
                    tarefa += 1

            # ------------------------------------------------------- Senado
            if FONTE_SENADO in fontes:
                self._emitir(
                    "senado",
                    "Preparando despesas da CEAPS do Senado…",
                    tarefa,
                    total_tarefas,
                )
                mapa = self.repo.carregar_mapa_parlamentares()

                for ano in anos:
                    self._verificar_cancelamento()
                    try:
                        despesas = self.senado.baixar_despesas_ano(
                            ano,
                            progress=lambda baixado, total: self._progresso_download(
                                ano, baixado, total
                            ),
                        )
                        novas, atualizadas = self._gravar(
                            despesas, mapa, cat_map, criar_parlamentares=True
                        )
                        stats.despesas_novas += novas
                        stats.despesas_atualizadas += atualizadas
                        stats.despesas_processadas += len(despesas)
                        mapa = self.repo.carregar_mapa_parlamentares()
                        self._emitir(
                            "senado",
                            f"Senado: {len(despesas)} despesas da CEAPS de {ano}.",
                            tarefa + 1,
                            total_tarefas,
                        )
                    except CancelledError:
                        raise
                    except ApiError as exc:
                        stats.registrar_erro(f"Senado/{ano}: {exc}")
                        logger.warning("Erro na CEAPS %s: %s", ano, exc)
                    except Exception as exc:  # pragma: no cover - defensivo
                        stats.registrar_erro(f"Senado/{ano}: {exc}")
                        logger.exception("Erro inesperado na CEAPS %s", ano)
                    tarefa += 1

            if stats.despesas_processadas == 0 and stats.erros == 0:
                mensagem_final = "Nenhuma despesa encontrada para os anos selecionados."
            self._emitir("concluido", "Sincronização concluída.", total_tarefas, total_tarefas)

        except CancelledError:
            status = "cancelado"
            mensagem_final = "Sincronização cancelada pelo usuário."
            logger.info(mensagem_final)
            raise
        except Exception as exc:
            status = "erro"
            mensagem_final = str(exc)
            logger.exception("Sincronização interrompida")
            raise
        finally:
            stats.duracao_segundos = round(time.monotonic() - inicio, 2)
            self.repo.finalizar_sincronizacao(
                sync_id, status, stats.despesas_processadas, mensagem_final or None
            )

        return stats

    # ------------------------------------------------------------ gravação
    def _gravar(
        self,
        despesas: Sequence[DespesaDTO],
        mapa: dict[tuple[str, str], int],
        cat_map: dict[str, int],
        *,
        criar_parlamentares: bool = False,
    ) -> tuple[int, int]:
        if not despesas:
            return 0, 0

        novas_categorias = {
            (d.descricao_original, normalizar_categoria(d.descricao_original))
            for d in despesas
            if d.descricao_original not in cat_map
        }
        if novas_categorias:
            cat_map.update(self.repo.upsert_categorias(novas_categorias))

        faltantes: dict[str, str] = {}
        for despesa in despesas:
            if despesa.fonte != FONTE_SENADO or despesa.id_externo_parlamentar:
                continue
            chave_nome = normalize_key(despesa.nome_parlamentar)
            if (FONTE_SENADO, "nome:" + chave_nome) in mapa:
                continue
            faltantes.setdefault(chave_nome, despesa.nome_parlamentar or chave_nome)

        if faltantes and criar_parlamentares:
            self._criar_senadores_historicos(faltantes)
            mapa = self.repo.carregar_mapa_parlamentares()

        registros: list[dict] = []
        ignorados = 0
        for despesa in despesas:
            pid = None
            if despesa.fonte == FONTE_SENADO and not despesa.id_externo_parlamentar:
                pid = mapa.get((FONTE_SENADO, "nome:" + normalize_key(despesa.nome_parlamentar)))
            if pid is None and despesa.id_externo_parlamentar:
                pid = mapa.get((despesa.fonte, despesa.id_externo_parlamentar))
            if pid is None:
                ignorados += 1
                continue
            categoria_id = cat_map.get(despesa.descricao_original)
            if categoria_id is None:
                ignorados += 1
                continue
            registros.append(
                {
                    "parlamentar_id": pid,
                    "categoria_id": categoria_id,
                    "fonte": despesa.fonte,
                    "ano": int(despesa.ano),
                    "mes": int(despesa.mes),
                    "data_documento": despesa.data_documento,
                    "documento": despesa.documento,
                    "fornecedor": despesa.fornecedor,
                    "cnpj_cpf_fornecedor": despesa.cnpj_cpf or None,
                    "valor_documento": despesa.valor_documento,
                    "valor_glosa": despesa.valor_glosa,
                    "valor_liquido": despesa.valor_liquido,
                    "url_documento": despesa.url_documento,
                    "passageiro": despesa.passageiro,
                    "trecho": despesa.trecho,
                    "localizador": despesa.localizador,
                    "voo": despesa.voo,
                    "data_voo": despesa.data_voo,
                    "detalhe_voo": despesa.detalhe_voo,
                    "hash_unico": despesa.hash_unico(),
                }
            )

        if ignorados:
            logger.warning("%d despesas ignoradas por falta de parlamentar/categoria", ignorados)
        return self.repo.upsert_despesas(registros)

    def _criar_senadores_historicos(self, faltantes: dict[str, str]) -> None:
        dtos: list[ParlamentarDTO] = []
        for chave, nome in faltantes.items():
            sufixo = hashlib.md5(chave.encode("utf-8")).hexdigest()[:6]
            dtos.append(
                ParlamentarDTO(
                    fonte=FONTE_SENADO,
                    id_externo=f"csv:{slugify(nome, 26)}-{sufixo}",
                    nome=nome.title() if nome.isupper() else nome,
                    cargo=CARGO_SENADOR,
                    partido=None,
                    uf=None,
                    url_foto=None,
                    email=None,
                    ativo=False,
                )
            )
        if dtos:
            self.repo.upsert_parlamentares(dtos, desativar_ausentes=False)
            logger.info("Cadastrados %d senadores citados na CEAPS e fora da lista atual", len(dtos))

    def _enriquecer_nomes_civis(self) -> None:
        """Completa o nome civil dos deputados já gravados.

        A lista da Câmara publica apenas o nome de urna; o nome civil completo
        (que aparece nos bilhetes aéreos) vem do detalhe de cada deputado.
        Consulta somente quem ainda não tem o campo, para não repetir centenas
        de requisições a cada sincronização.
        """
        from src.services.nomes_civis import enriquecer_nomes_civis_camara

        enriquecer_nomes_civis_camara(
            self.repo,
            self.camara,
            progress=lambda posicao, total, _id: self._emitir(
                "nome_civil",
                f"Nome civil: {posicao}/{total} deputados conferidos",
                posicao,
                total,
            ),
            cancel_event=self.cancel_event,
        )

    def _progresso_download(
        self,
        ano: int,
        baixado: int,
        total: int,
        *,
        etapa: str = "senado",
        rotulo: str = "CEAPS",
    ) -> None:
        if total > 0:
            pct = min(100, int(baixado / total * 100))
            self._emitir(
                etapa,
                f"Baixando {rotulo} {ano}… {pct}% ({baixado / 1_048_576:.1f} MB)",
                0,
                0,
            )
