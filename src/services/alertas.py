"""Geração de alertas proativos a partir de sincronizações e auditorias."""
from __future__ import annotations

from typing import Any

from src.audit import regras as R


def registrar_sync(
    repo: Any,
    *,
    fonte: str,
    ano: int | None,
    novas: int,
    atualizadas: int,
    erros: int = 0,
) -> int:
    """Registra um alerta de sincronização concluída."""
    titulo = f"Sincronização {fonte.upper()} {ano or ''} concluída".strip()
    descricao = (
        f"{novas} nota(s) nova(s), {atualizadas} atualizada(s)"
        + (f", {erros} erro(s)." if erros else ".")
    )
    chave = f"sync:{fonte}:{ano}:{novas}:{atualizadas}"
    return repo.criar_alerta(
        tipo="sync_concluida",
        titulo=titulo,
        descricao=descricao,
        chave=chave,
    )


def detectar_novos_indicios(
    repo: Any,
    *,
    ano: int | None = None,
    mes: int | None = None,
    fonte: str | None = None,
    parlamentar_id: int | None = None,
) -> int:
    """Roda a auditoria e cria alertas para indícios novos (por chave).

    A chave é (parlamentar, regra, despesas_ids ordenados). Indícios já
    alertados não geram duplicata.
    """
    try:
        relatorio = repo.auditar(ano=ano, mes=mes, fonte=fonte, parlamentar_id=parlamentar_id)
    except Exception:  # noqa: BLE001
        return 0
    criados = 0
    for item in relatorio.get("indicios") or []:
        ids = sorted(int(x) for x in (item.get("despesas_ids") or [item.get("despesa_id")]) if x)
        chave = f"indicio:{item.get('parlamentar_id')}:{item.get('regra')}:{','.join(map(str, ids))}"
        titulo = f"Novo indício: {item.get('regra_titulo') or item.get('regra')}"
        descricao = (
            f"{item.get('parlamentar') or '—'} · {item.get('categoria') or '—'} · "
            f"{R.brl(item.get('valor'))} · {item.get('evidencia') or ''}"
        )
        alerta_id = repo.criar_alerta(
            tipo="novo_indicio",
            titulo=titulo,
            descricao=descricao,
            chave=chave,
            parlamentar_id=item.get("parlamentar_id"),
            fornecedor=item.get("fornecedor"),
            cnpj=item.get("cnpj_cpf_fornecedor") or item.get("cnpj"),
            despesa_id=(ids[0] if ids else None),
            regra=item.get("regra"),
        )
        if alerta_id:
            criados += 1
    # cruzamentos também
    for item in relatorio.get("cruzamentos") or []:
        ids = sorted(int(x) for x in (item.get("despesas_ids") or [item.get("despesa_id")]) if x)
        chave = f"cruzamento:{item.get('parlamentar_id')}:{item.get('regra')}:{','.join(map(str, ids))}"
        titulo = f"Novo cruzamento: {item.get('regra_titulo') or item.get('regra')}"
        descricao = (
            f"{item.get('parlamentar') or '—'} · {item.get('evidencia') or ''}"
        )
        alerta_id = repo.criar_alerta(
            tipo="novo_cruzamento",
            titulo=titulo,
            descricao=descricao,
            chave=chave,
            parlamentar_id=item.get("parlamentar_id"),
            fornecedor=item.get("fornecedor"),
            cnpj=item.get("cnpj_cpf_fornecedor") or item.get("cnpj"),
            despesa_id=(ids[0] if ids else None),
            regra=item.get("regra"),
        )
        if alerta_id:
            criados += 1
    return criados