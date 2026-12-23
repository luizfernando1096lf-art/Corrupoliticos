"""Enriquecimento do nome civil completo dos parlamentares.

A lista de deputados da Câmara publica apenas o nome de urna. O nome civil
completo, que os bilhetes aéreos costumam usar (inclusive de forma abreviada),
vem do detalhe de cada deputado. O Senado já informa o nome completo na
listagem, então este serviço só consulta a Câmara.
"""
from __future__ import annotations

import threading
from typing import Callable

from src.api.camara import CamaraClient
from src.api.http import ApiError, CancelledError
from src.api.models import FONTE_CAMARA
from src.database.repository import Repository
from src.utils.logging_setup import get_logger

logger = get_logger("corrupoliticos.nomes_civis")

ProgressCallback = Callable[[int, int, str], None]


def enriquecer_nomes_civis_camara(
    repo: Repository,
    camara: CamaraClient,
    *,
    progress: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
    limite: int | None = None,
) -> dict[str, int]:
    """Grava o nome civil dos deputados que ainda não o têm.

    Consulta apenas os cadastros pendentes: depois da primeira carga, uma nova
    sincronização não repete centenas de requisições. Falhas individuais não
    interrompem o lote; o resumo informa quantos nomes foram gravados, quantos
    não existem na API e quantos deram erro.
    """
    resultado = {"pendentes": 0, "gravados": 0, "sem_nome": 0, "erros": 0}
    try:
        pendentes = repo.parlamentares_sem_nome_civil(FONTE_CAMARA)
    except Exception:  # noqa: BLE001
        logger.warning("Não foi possível listar deputados sem nome civil", exc_info=True)
        return resultado

    total = len(pendentes)
    resultado["pendentes"] = total
    if limite is not None and limite >= 0:
        pendentes = pendentes[:limite]
    if not pendentes:
        return resultado

    for posicao, item in enumerate(pendentes, start=1):
        if cancel_event is not None and cancel_event.is_set():
            raise CancelledError("Enriquecimento do nome civil cancelado.")
        id_externo = str(item.get("id_externo") or "")
        if not id_externo:
            resultado["sem_nome"] += 1
            continue
        falhou = False
        try:
            nome_civil = camara.nome_civil_deputado(id_externo)
        except CancelledError:
            raise
        except ApiError as exc:
            resultado["erros"] += 1
            falhou = True
            logger.warning(
                "Nome civil do deputado %s indisponível: %s", id_externo, exc
            )
            nome_civil = None
        except Exception:  # noqa: BLE001
            resultado["erros"] += 1
            falhou = True
            logger.warning(
                "Falha ao buscar o nome civil do deputado %s",
                id_externo,
                exc_info=True,
            )
            nome_civil = None

        if not falhou:
            if nome_civil:
                try:
                    gravados = repo.atualizar_nome_civil(
                        FONTE_CAMARA, id_externo, nome_civil
                    )
                except Exception:  # noqa: BLE001
                    resultado["erros"] += 1
                    logger.warning(
                        "Falha ao gravar o nome civil do deputado %s",
                        id_externo,
                        exc_info=True,
                    )
                else:
                    resultado["gravados"] += gravados
            else:
                resultado["sem_nome"] += 1

        if progress is not None:
            progress(posicao, total, id_externo)

    logger.info(
        "Nome civil: %d gravado(s), %d sem nome na API, %d erro(s) de %d pendente(s)",
        resultado["gravados"],
        resultado["sem_nome"],
        resultado["erros"],
        resultado["pendentes"],
    )
    return resultado
