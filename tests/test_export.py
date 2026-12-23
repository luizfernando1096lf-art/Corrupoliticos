"""Testes da exportação CSV e XLSX."""
from __future__ import annotations

import csv
import datetime as dt
from decimal import Decimal

from openpyxl import load_workbook

from src.utils.export import exportar

COLUNAS = [
    ("nome", "Parlamentar"),
    ("valor", "Total (R$)"),
    ("data", "Data"),
]

LINHAS = [
    {"nome": "José D'Ávila", "valor": Decimal("1234.56"), "data": dt.date(2024, 1, 16)},
    {"nome": "Maria Silva", "valor": Decimal("890.00"), "data": None},
]


def test_exportar_csv(tmp_path) -> None:
    destino = exportar(tmp_path / "dados.csv", COLUNAS, LINHAS)

    bruto = destino.read_bytes()
    assert bruto.startswith(b"\xef\xbb\xbf")  # BOM para o Excel abrir em UTF-8

    with destino.open("r", encoding="utf-8-sig", newline="") as arquivo:
        leitor = csv.reader(arquivo, delimiter=";")
        linhas = list(leitor)

    assert linhas[0] == ["Parlamentar", "Total (R$)", "Data"]
    assert linhas[1] == ["José D'Ávila", "1234.56", "2024-01-16"]
    assert linhas[2] == ["Maria Silva", "890.0", ""]


def test_exportar_xlsx(tmp_path) -> None:
    destino = exportar(
        tmp_path / "dados.xlsx", COLUNAS, LINHAS, titulo="Ranking de gastos"
    )

    wb = load_workbook(destino)
    ws = wb.active

    assert ws.title == "Ranking de gastos"
    assert [ws.cell(row=1, column=c).value for c in range(1, 4)] == [
        "Parlamentar",
        "Total (R$)",
        "Data",
    ]
    assert ws.cell(row=2, column=1).value == "José D'Ávila"
    assert ws.cell(row=2, column=2).value == 1234.56
    assert ws.cell(row=2, column=3).value == "2024-01-16"
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref is not None


def test_exportar_cria_diretorios_intermediarios(tmp_path) -> None:
    destino = exportar(tmp_path / "sub" / "relatorio.xlsx", COLUNAS, LINHAS)
    assert destino.exists()
