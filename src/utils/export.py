"""Exportação de resultados para CSV e Excel."""
from __future__ import annotations

import csv
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Sequence

MAX_ROWS_EXCEL = 1_000_000


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def exportar(
    caminho: str | Path,
    colunas: Sequence[tuple[str, str]],
    linhas: Sequence[dict[str, Any]],
    *,
    titulo: str = "Resultados",
) -> Path:
    """Exporta conforme a extensão: .csv (;) ou .xlsx."""
    destino = Path(caminho)
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.suffix.lower() == ".xlsx":
        return _exportar_xlsx(destino, colunas, linhas, titulo)
    return _exportar_csv(destino, colunas, linhas)


def _exportar_csv(
    destino: Path, colunas: Sequence[tuple[str, str]], linhas: Sequence[dict[str, Any]]
) -> Path:
    with destino.open("w", encoding="utf-8-sig", newline="") as arquivo:
        writer = csv.writer(arquivo, delimiter=";", quoting=csv.QUOTE_MINIMAL)
        writer.writerow([rotulo for _, rotulo in colunas])
        for linha in linhas:
            writer.writerow([_plain(linha.get(chave)) for chave, _ in colunas])
    return destino


def _exportar_xlsx(
    destino: Path,
    colunas: Sequence[tuple[str, str]],
    linhas: Sequence[dict[str, Any]],
    titulo: str,
) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = (titulo or "Resultados")[:31]

    header_fill = PatternFill("solid", fgColor="0F172A")
    header_font = Font(color="FFFFFF", bold=True)
    for idx, (_, rotulo) in enumerate(colunas, start=1):
        cell = ws.cell(row=1, column=idx, value=rotulo)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for r_idx, linha in enumerate(linhas[:MAX_ROWS_EXCEL], start=2):
        for c_idx, (chave, _) in enumerate(colunas, start=1):
            ws.cell(row=r_idx, column=c_idx, value=_plain(linha.get(chave)))

    for idx, (chave, rotulo) in enumerate(colunas, start=1):
        largura = max(len(rotulo), 12)
        if linhas:
            amostra = [str(_plain(linha.get(chave)) or "")[:40] for linha in linhas[:200]]
            largura = max(largura, min(48, max(len(s) for s in amostra) + 2))
        ws.column_dimensions[get_column_letter(idx)].width = largura

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(destino)
    return destino
