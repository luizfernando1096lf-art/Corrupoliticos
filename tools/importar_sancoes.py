"""Importa as sanções públicas CEIS/CNEP do Portal da Transparência.

Baixa as planilhas oficiais (sem chave de API) e grava:

* pessoas físicas e jurídicas em ``sancoes_pessoas``;
* o CNPJ de pessoas jurídicas em ``fornecedores_sancoes``.

Pessoas físicas são identificadas apenas pelo nome; o CPF não é armazenado.
O cruzamento com sócios de fornecedores é feito pelo motor de auditoria com
aviso de homônimo.

Uso:
    python -m src.localdb start
    python tools/importar_sancoes.py
    python tools/importar_sancoes.py --dataset ceis
    python tools/importar_sancoes.py --data 20261116 --json resumo.json
    python tools/importar_sancoes.py --dataset cnep --arquivo cnep.zip --dry-run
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
from src.services.sancoes_publicas import DATASETS, importar_sancoes  # noqa: E402


def _progresso(mensagem: str) -> None:
    print(mensagem, flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Importa sanções públicas CEIS/CNEP para marcar fornecedores e sócios."
    )
    parser.add_argument(
        "--dataset",
        choices=(*DATASETS, "ambos"),
        default="ambos",
        help="Conjunto a importar (padrão: ambos)",
    )
    parser.add_argument(
        "--data",
        default=None,
        help="Data de referência do Portal no formato AAAAMMDD (padrão: hoje)",
    )
    parser.add_argument(
        "--arquivo",
        default=None,
        help="ZIP ou CSV local; exige --dataset ceis ou --dataset cnep",
    )
    parser.add_argument("--timeout", type=int, default=180, help="Timeout do download (s)")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Baixa e interpreta, mas não grava no banco",
    )
    parser.add_argument("--json", metavar="ARQUIVO", help="Grava o resumo em JSON")
    args = parser.parse_args(argv)

    datasets = list(DATASETS) if args.dataset == "ambos" else [args.dataset]
    if args.arquivo and len(datasets) != 1:
        parser.error("Com --arquivo, informe --dataset ceis ou --dataset cnep.")

    settings = Settings.load()
    db = Database(settings.db, pool_size=2)
    db.connect()
    repo = Repository(db)
    try:
        resumo = importar_sancoes(
            repo,
            datasets,
            data=args.data,
            arquivo=args.arquivo,
            timeout=max(30, args.timeout),
            dry_run=args.dry_run,
            progresso=_progresso,
        )
    finally:
        db.close()

    print(
        f"\nTotal: {resumo['total']} registros · "
        f"{resumo['pessoas_fisicas']} pessoa(s) física(s) · "
        f"{resumo['pessoas_juridicas']} pessoa(s) jurídica(s) · "
        f"{resumo['com_cnpj']} com CNPJ."
    )
    for item in resumo["datasets"]:
        gravados = item.get("gravados") or {}
        print(
            f"  {item['fonte']} "
            f"({item.get('referencia') or 'arquivo local'}): "
            f"{item['total']} registros · gravados {gravados.get('pessoas', 0)} "
            f"pessoas e {gravados.get('fornecedores', 0)} fornecedores."
        )
    if resumo["dry_run"]:
        print("Dry-run: nada foi gravado.")
    if args.json:
        Path(args.json).write_text(
            json.dumps(resumo, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )
        print(f"Resumo gravado em {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
