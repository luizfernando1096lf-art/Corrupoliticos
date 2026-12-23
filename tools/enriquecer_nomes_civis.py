"""Completa o nome civil dos deputados na base já sincronizada.

A lista de deputados da Câmara traz apenas o nome de urna. O nome civil
completo, usado nos bilhetes aéreos, é obtido no detalhe de cada deputado e
gravado na coluna ``parlamentares.nome_civil``. O serviço consulta somente
quem ainda não tem o campo, então pode ser repetido sem refazer tudo.

Uso:
    python -m src.localdb start
    python tools/enriquecer_nomes_civis.py
    python tools/enriquecer_nomes_civis.py --limite 50
    python tools/enriquecer_nomes_civis.py --dry-run

No Senado o nome completo já vem da listagem; rode uma sincronização da fonte
Senado se os senadores ainda estiverem sem o campo.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from src.api.camara import CamaraClient  # noqa: E402
from src.config import Settings  # noqa: E402
from src.database.connection import Database  # noqa: E402
from src.database.repository import Repository  # noqa: E402
from src.services.nomes_civis import enriquecer_nomes_civis_camara  # noqa: E402


def _progresso(posicao: int, total: int, id_externo: str) -> None:
    if posicao == 1 or posicao % 25 == 0 or posicao == total:
        print(f"[{posicao}/{total}] deputado {id_externo}", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Grava o nome civil completo dos deputados federais."
    )
    parser.add_argument(
        "--limite",
        type=int,
        default=None,
        help="Máximo de deputados pendentes a consultar (padrão: todos)",
    )
    parser.add_argument(
        "--intervalo",
        type=float,
        default=0.2,
        help="Intervalo entre consultas em segundos (padrão: 0,2)",
    )
    parser.add_argument("--timeout", type=int, default=45, help="Timeout por consulta (s)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Lista quantos deputados estão pendentes sem consultar a API",
    )
    parser.add_argument("--json", metavar="ARQUIVO", help="Grava o resumo em JSON")
    args = parser.parse_args(argv)

    settings = Settings.load()
    db = Database(settings.db, pool_size=2)
    db.connect()
    repo = Repository(db)
    try:
        pendentes = repo.parlamentares_sem_nome_civil("camara")
        print(f"Deputados sem nome civil: {len(pendentes)}", flush=True)
        if args.dry_run:
            resumo = {"pendentes": len(pendentes), "gravados": 0, "sem_nome": 0, "erros": 0}
        else:
            camara = CamaraClient(
                timeout=args.timeout, min_interval=max(0.0, args.intervalo)
            )
            resumo = enriquecer_nomes_civis_camara(
                repo, camara, progress=_progresso, limite=args.limite
            )
        print(
            "Resumo: "
            f"{resumo['gravados']} gravado(s), "
            f"{resumo['sem_nome']} sem nome na API, "
            f"{resumo['erros']} erro(s).",
            flush=True,
        )
        if args.json:
            Path(args.json).write_text(
                json.dumps(resumo, ensure_ascii=False, indent=2), encoding="utf-8"
            )
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
