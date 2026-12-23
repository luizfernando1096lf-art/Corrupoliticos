"""Formatação pt-BR para valores exibidos na interface."""
from __future__ import annotations

from decimal import Decimal


def _as_float(value: object) -> float:
    if value is None:
        return 0.0
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def format_int(value: object) -> str:
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        number = 0
    return f"{number:,}".replace(",", ".")


def brl(value: object, prefix: bool = True) -> str:
    number = _as_float(value)
    text = f"{abs(number):,.2f}"
    text = text.replace(",", "\u00a0").replace(".", ",").replace("\u00a0", ".")
    sign = "-" if number < 0 else ""
    return f"{sign}{'R$ ' if prefix else ''}{text}"


def brl_compact(value: object) -> str:
    number = _as_float(value)
    sign = "-" if number < 0 else ""
    number = abs(number)
    if number >= 1_000_000_000:
        return f"{sign}R$ {number / 1_000_000_000:.2f} bi".replace(".", ",")
    if number >= 1_000_000:
        return f"{sign}R$ {number / 1_000_000:.2f} mi".replace(".", ",")
    if number >= 1_000:
        return f"{sign}R$ {number / 1_000:.1f} mil".replace(".", ",")
    return brl(-number if sign else number)


def percent(value: object, decimals: int = 1) -> str:
    number = _as_float(value)
    return f"{number:.{decimals}f}%".replace(".", ",")


def initials(name: str | None) -> str:
    parts = [p for p in (name or "").split() if len(p) > 1]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def month_name(month: int) -> str:
    names = (
        "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
        "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
    )
    if 1 <= int(month) <= 12:
        return names[int(month) - 1]
    return ""


def party_label(party: str | None) -> str:
    text = (party or "").strip()
    return text or "—"


def cnpj_cpf(value: str | None) -> str:
    digits = "".join(ch for ch in (value or "") if ch.isdigit())
    if len(digits) == 14:
        return f"{digits[:2]}.{digits[2:5]}.{digits[5:8]}/{digits[8:12]}-{digits[12:]}"
    if len(digits) == 11:
        return f"{digits[:3]}.{digits[3:6]}.{digits[6:9]}-{digits[9:]}"
    return value or "—"
