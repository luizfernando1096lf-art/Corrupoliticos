"""Ponto de entrada do Corrupoliticos.

Uso:
    python run.py              # abre com MySQL configurado (.env/config)
    python run.py --local      # sobe o MySQL portátil do projeto e abre
    python run.py --demo       # pré-visualização com dados fictícios
    python run.py --api        # sobe a API HTTP / interface web
    python run.py --localdb status   # controla o banco local (uso avançado)
"""
from __future__ import annotations

import os
import sys


def _preparar_caminho() -> None:
    base = os.path.dirname(os.path.abspath(__file__))
    if base not in sys.path:
        sys.path.insert(0, base)


def _garantir_saida() -> None:
    """Evita erro de print no .exe em modo janela, que não tem console."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


if __name__ == "__main__":
    _preparar_caminho()
    if "--localdb" in sys.argv:
        sys.argv.remove("--localdb")
        _garantir_saida()
        from src.localdb import main as localdb_main

        sys.exit(localdb_main())
    if "--api" in sys.argv:
        sys.argv.remove("--api")
        from src.api.server import main as api_main

        sys.exit(api_main())
    from src.ui.app import main

    sys.exit(main())
