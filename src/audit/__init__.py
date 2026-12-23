"""Auditoria automática de despesas parlamentares.

O pacote reúne três camadas:

- :mod:`src.audit.regras` — metadados, pontuação, filtros e narrativa
  determinística (sem banco e sem rede);
- :mod:`src.audit.engine` — detecção em SQL para o banco MySQL/MariaDB;
- :mod:`src.audit.local` — a mesma detecção em memória, usada pelo modo
  demonstração e pelos testes;
- :mod:`src.audit.ia` — camada opcional de análise assistida por IA.
"""
from __future__ import annotations

from src.audit.engine import AuditEngine
from src.audit.regras import (
    COR_SEVERIDADE,
    LIMITE_INDICIOS,
    PESO_SEVERIDADE,
    REGRAS,
    SEVERIDADES,
    consolidar,
    descrever_filtros,
    filtrar_indicios,
    gerar_narrativa,
    metodologia_markdown,
)

__all__ = [
    "AuditEngine",
    "COR_SEVERIDADE",
    "LIMITE_INDICIOS",
    "PESO_SEVERIDADE",
    "REGRAS",
    "SEVERIDADES",
    "consolidar",
    "descrever_filtros",
    "filtrar_indicios",
    "gerar_narrativa",
    "metodologia_markdown",
]
