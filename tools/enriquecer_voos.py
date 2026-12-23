"""Completa passageiro, trecho e data de voo nas notas já gravadas.

As fontes oficiais publicam os detalhes do bilhete em arquivos anuais:

* Câmara: ``Ano-AAAA.csv.zip`` (``txtPassageiro``/``txtTrecho``);
* Senado: ``despesa_ceaps_AAAA.csv`` (coluna ``DETALHAMENTO``).

A sincronização normal já aplica o enriquecimento. Este utilitário serve para
completar uma base antiga sem refazer toda a coleta.

Uso:
    python -m src.localdb start
    python tools/enriquecer_voos.py --ano 2025
    python tools/enriquecer_voos.py --fonte senado --ano 2026
    python tools/enriquecer_voos.py --fonte ambos --dry-run
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from src.api.camara import CamaraClient  # noqa: E402
from src.api.senado import SenadoClient  # noqa: E402
from src.config import Settings  # noqa: E402
from src.database.connection import Database  # noqa: E402
from src.database.repository import Repository  # noqa: E402
from src.services.voos import consolidar_voos_camara  # noqa: E402


def _progresso(ano: int, baixado: int, total: int) -> None:
    if total <= 0:
        return
    pct = min(100, int(baixado / total * 100))
    if pct in (0, 100) or pct % 20 == 0:
        print(f"  baixando {ano}: {pct}% ({baixado / 1_048_576:.1f} MB)")


def _contar_com_detalhe(despesas) -> int:
    return sum(
        1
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
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Completa dados de voo (passageiro, trecho, localizador, data)."
    )
    parser.add_argument(
        "--fonte",
        choices=("camara", "senado", "ambos"),
        default="ambos",
        help="Fonte a enriquecer (padrão: ambos)",
    )
    parser.add_argument(
        "--ano",
        type=int,
        action="append",
        default=None,
        help="Ano específico (pode repetir). Padrão: todos os anos da base.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Só mostra o que seria feito")
    parser.add_argument("--json", metavar="ARQUIVO", help="Grava o resumo em JSON")
    parser.add_argument("--timeout", type=int, default=180, help="Timeout por download (s)")
    args = parser.parse_args(argv)

    settings = Settings.load()
    db = Database(settings.db, pool_size=2)
    db.connect()
    repo = Repository(db)
    anos = sorted({int(a) for a in (args.ano or repo.anos_disponiveis())}, reverse=True)
    if not anos:
        print("A base não tem anos de despesas. Sincronize primeiro.")
        db.close()
        return 1

    fontes = ("camara", "senado") if args.fonte == "ambos" else (args.fonte,)
    resumo: dict[str, object] = {"anos": anos, "fontes": list(fontes), "dry_run": args.dry_run}

    try:
        for fonte in fontes:
            if fonte == "camara":
                cliente = CamaraClient(timeout=args.timeout, min_interval=0.2)
                total = 0
                por_ano: dict[int, int] = {}
                print("Câmara: baixando CSV anual de passagens…")
                for ano in anos:
                    registros = cliente.baixar_voos_ano(
                        ano,
                        progress=lambda b, t, a=ano: _progresso(a, b, t),
                    )
                    detalhes = consolidar_voos_camara(registros)
                    if args.dry_run:
                        atualizados = len(detalhes)
                    else:
                        atualizados = repo.atualizar_voos_camara(ano, detalhes)
                    por_ano[ano] = atualizados
                    total += atualizados
                    print(
                        f"  {ano}: {len(registros)} linha(s) no CSV, "
                        f"{len(detalhes)} documento(s) com dados, "
                        f"{atualizados} nota(s) completada(s)"
                    )
                resumo["camara"] = {"total": total, "por_ano": por_ano}

            if fonte == "senado":
                cliente = SenadoClient(timeout=args.timeout, min_interval=0.2)
                total = 0
                por_ano = {}
                print("Senado: baixando CSV da CEAPS…")
                for ano in anos:
                    despesas = cliente.baixar_despesas_ano(
                        ano,
                        progress=lambda b, t, a=ano: _progresso(a, b, t),
                    )
                    com_detalhe = _contar_com_detalhe(despesas)
                    if args.dry_run:
                        atualizados = com_detalhe
                    else:
                        atualizados = repo.atualizar_voos_senado(ano, despesas)
                    por_ano[ano] = atualizados
                    total += atualizados
                    print(
                        f"  {ano}: {len(despesas)} despesa(s), "
                        f"{com_detalhe} com detalhe de voo, "
                        f"{atualizados} nota(s) completada(s)"
                    )
                resumo["senado"] = {"total": total, "por_ano": por_ano}

        print("Concluído." + (" (simulação, nada foi gravado)" if args.dry_run else ""))
        if args.json:
            destino = Path(args.json)
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(
                json.dumps(resumo, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(f"Resumo salvo em {destino}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
