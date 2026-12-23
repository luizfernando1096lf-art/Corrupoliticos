"""Normalização de texto, datas e valores monetários."""
from __future__ import annotations

import datetime as _dt
import re
import unicodedata
from decimal import Decimal, InvalidOperation

_WS_RE = re.compile(r"\s+")
_NON_ALNUM_RE = re.compile(r"[^A-Za-z0-9 ]+")
_DIGITS_RE = re.compile(r"\d+")


def strip_accents(value: str) -> str:
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def normalize_key(value: str | None) -> str:
    """Chave de comparação: sem acento, maiúscula, sem pontuação, espaços únicos."""
    if not value:
        return ""
    text = strip_accents(str(value)).upper()
    text = _NON_ALNUM_RE.sub(" ", text)
    return _WS_RE.sub(" ", text).strip()


def normalize_name(value: str | None) -> str:
    return normalize_key(value)


def slugify(value: str | None, max_length: int = 48) -> str:
    text = normalize_key(value).lower().replace(" ", "-")
    text = re.sub(r"-{2,}", "-", text).strip("-")
    return text[:max_length] or "sem-nome"


def only_digits(value: str | None) -> str:
    if not value:
        return ""
    return "".join(_DIGITS_RE.findall(str(value)))


def normalize_documento(value: str | None) -> str:
    """Chave de comparação do número do documento/bilhete.

    A Câmara publica o mesmo bilhete como ``9572213579280`` na API e como
    ``Bilhete: 9572213579280`` no CSV anual. O prefixo ``Bilhete:`` e os
    espaços são removidos para permitir o casamento exato entre as fontes.
    Não remove dígitos nem pontuação interna, para não criar falsos positivos
    entre localizadores alfanuméricos diferentes.
    """
    if not value:
        return ""
    text = str(value).strip().upper()
    text = re.sub(r"^BILHETE\s*:\s*", "", text)
    return _WS_RE.sub("", text)


def clean_text(value: str | None) -> str:
    if value is None:
        return ""
    return _WS_RE.sub(" ", str(value)).strip()


def truncate(value: str | None, length: int) -> str:
    text = value or ""
    return text if len(text) <= length else text[: length - 1].rstrip() + "…"


def parse_money(value: object) -> Decimal:
    """Converte '1.234,56', '1234.56' ou números em Decimal (positivo)."""
    if value is None or value == "":
        return Decimal("0.00")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = str(value).strip().replace("\u00a0", " ").replace("R$", "").strip()
    if not text:
        return Decimal("0.00")
    negative = text.startswith("(") and text.endswith(")") or text.startswith("-")
    text = text.strip("()")
    text = text.replace("+", "").replace("-", "").replace(" ", "")
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        result = Decimal(text)
    except InvalidOperation:
        return Decimal("0.00")
    return -result if negative else result


def parse_date(value: object) -> _dt.date | None:
    """Aceita '2024-01-16T00:00:00', '2024-01-16', '16/01/2024' e '16/01/2024 00:00'."""
    if value is None or value == "":
        return None
    if isinstance(value, _dt.datetime):
        return value.date()
    if isinstance(value, _dt.date):
        return value
    text = str(value).strip()
    if not text:
        return None
    candidate = text[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return _dt.datetime.strptime(candidate, fmt).date()
        except ValueError:
            continue
    return None


def format_date_br(value: object) -> str:
    date = parse_date(value)
    return date.strftime("%d/%m/%Y") if date else "—"
