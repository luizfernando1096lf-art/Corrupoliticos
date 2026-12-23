"""Consulta o cadastro público dos fornecedores (BrasilAPI) por CNPJ.

Grava município, UF, situação, data de abertura e CNAE na tabela
``fornecedores``. A consulta usa apenas o CNPJ público do fornecedor e pode
ser repetida sem duplicar linhas.

Uso:
    python -m src.localdb start
    python tools/enriquecer_fornecedores.py --limite 300
    python tools/enriquecer_fornecedores.py --ano 2025 --valor-min 1000 --limite 500
    python tools/enriquecer_fornecedores.py --refazer --limite 100 --json saida.json
    python tools/enriquecer_fornecedores.py --cnpj 11222333000144 --cnpj 55666777000188
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from src.config import Settings  # noqa: E402
from src.database.connection import Database  # noqa: E402
from src.database.repository import Repository  # noqa: E402
from src.services.fornecedores import (  # noqa: E402
    BrasilApiClient,
    enriquecer_fornecedores,
)


def _progresso(posicao: int, total: int, cnpj: str, status: str) -> None:
    if posicao == 1 or posicao % 25 == 0 or posicao == total:
        print(f"[{posicao}/{total}] {cnpj} — {status}", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Enriquece o cadastro de fornecedores por CNPJ usando a BrasilAPI."
    )
    parser.add_argument("--ano", type=int, default=None, help="Ano das despesas (padrão: todos)")
    parser.add_argument("--mes", type=int, default=None, help="Mês das despesas")
    parser.add_argument(
        "--valor-min", type=float, default=None, help="Considera apenas notas acima deste valor"
    )
    parser.add_argument("--limite", type=int, default=300, help="Máximo de CNPJs (padrão: 300)")
    parser.add_argument(
        "--todos",
        action="store_true",
        help="Consulta todos os CNPJs pendentes (ignora --limite)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Consultas simultâneas; cada uma usa conexão própria (padrão: 1)",
    )
    parser.add_argument(
        "--refazer",
        action="store_true",
        help="Reconsulta inclusive CNPJs já gravados",
    )
    parser.add_argument(
        "--cnpj",
        action="append",
        default=None,
        help="CNPJ específico (pode repetir). Ignora a seleção por ano/valor.",
    )
    parser.add_argument("--intervalo", type=float, default=0.3, help="Intervalo entre consultas (s)")
    parser.add_argument("--timeout", type=int, default=30, help="Timeout por consulta (s)")
    parser.add_argument("--dry-run", action="store_true", help="Lista os CNPJs sem consultar")
    parser.add_argument("--json", metavar="ARQUIVO", help="Grava o resumo em JSON")
    args = parser.parse_args(argv)

    settings = Settings.load()
    db = Database(settings.db, pool_size=2)
    db.connect()
    repo = Repository(db)
    limite = 10**9 if args.todos else args.limite

    try:
        if args.dry_run:
            if args.cnpj:
                alvos = [{"cnpj": c, "fornecedor": "", "notas": 0, "total": 0.0} for c in args.cnpj]
            else:
                alvos = repo.fornecedores_para_enriquecer(
                    args.ano,
                    args.mes,
                    valor_min=args.valor_min,
                    limite=limite,
                    refazer=args.refazer,
                )
            print(f"{len(alvos)} CNPJ(s) seriam consultados:")
            for alvo in alvos:
                print(f"  {alvo.get('cnpj')}  {alvo.get('fornecedor') or '—'}")
            return 0

        cobertura_antes = repo.cobertura_fornecedores(args.ano, args.mes)
        print(
            "Cobertura antes: "
            f"{cobertura_antes['conhecidos']}/{cobertura_antes['total']} CNPJs já consultados "
            f"({cobertura_antes['com_uf']} com cadastro, "
            f"{cobertura_antes['com_abertura']} com data de abertura)."
        )

        client = BrasilApiClient(timeout=args.timeout, min_interval=args.intervalo)
        resumo = enriquecer_fornecedores(
            repo,
            cnpjs=args.cnpj,
            ano=args.ano,
            mes=args.mes,
            valor_min=args.valor_min,
            limite=limite,
            refazer=args.refazer,
            client=client,
            progresso=_progresso,
            workers=max(1, args.workers),
        )
        resumo.pop("inicio", None)
        resumo.pop("fim", None)

        cobertura = repo.cobertura_fornecedores(args.ano, args.mes)
        print("")
        print(
            f"Consultados: {resumo['consultados']} · encontrados: {resumo['encontrados']} · "
            f"não encontrados: {resumo['nao_encontrados']} · erros: {resumo['erros']} · "
            f"ignorados: {resumo['ignorados']}"
        )
        print(
            f"Gravados: {resumo['gravados']} · sócios: {resumo.get('socios', 0)} · "
            f"duração: {resumo['duracao_segundos']}s"
            + (" · CANCELADO" if resumo.get("cancelado") else "")
        )
        print(
            "Cobertura depois: "
            f"{cobertura['conhecidos']}/{cobertura['total']} CNPJs já consultados "
            f"({cobertura['com_uf']} com cadastro, "
            f"{cobertura['com_abertura']} com data de abertura, "
            f"{cobertura['com_erro']} sem cadastro)."
        )

        if args.json:
            destino = Path(args.json)
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(
                json.dumps(
                    {"resumo": resumo, "cobertura": cobertura},
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                ),
                encoding="utf-8",
            )
            print(f"Resumo gravado em {destino}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
