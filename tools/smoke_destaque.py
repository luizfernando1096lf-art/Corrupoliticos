"""Smoke test offscreen do destaque e filtro de notas com indício (modo demo)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from PySide6.QtWidgets import QApplication  # noqa: E402

from src.demo import DemoRepository  # noqa: E402
from src.ui import theme  # noqa: E402
from src.ui.dialogs.profile import ProfileDialog  # noqa: E402


def main() -> int:
    app = QApplication([])
    theme.apply_theme(app)

    repo = DemoRepository(parlamentares=24, seed=7)
    ano = repo.anos_disponiveis()[0]
    relatorio = repo.auditar(ano=ano)
    achado = next(
        item for item in relatorio["indicios"] if len(item.get("despesas_ids") or []) > 1
    )
    pid = int(achado["parlamentar_id"])
    despesa_id = achado["despesa_id"] or achado["despesas_ids"][0]
    print(
        "indicio:",
        achado["regra"],
        "| parlamentar:",
        pid,
        "| notas:",
        len(achado["despesas_ids"]),
        "| nota alvo:",
        despesa_id,
    )

    dialogo = ProfileDialog(
        repo,
        pid,
        ano=ano,
        indicios=relatorio["indicios"],
        despesa_id=despesa_id,
    )
    dialogo.show()
    app.processEvents()

    linhas = dialogo.tabela.rows
    print("checkbox visivel:", not dialogo.chk_indicio.isHidden())
    print("checkbox marcado:", dialogo.chk_indicio.isChecked())
    print("coluna indicio oculta:", dialogo.tabela.isColumnHidden(dialogo._coluna_indicio))
    print("linhas filtradas:", len(linhas))
    print("todas com indicio:", all(linha.get("tem_indicio") for linha in linhas))
    print("fundo aplicado:", all(bool(linha.get("_fundo")) for linha in linhas))
    selecionada = dialogo._selecionado or {}
    print("nota selecionada:", selecionada.get("id"), "| alvo:", despesa_id)
    print("coluna visivel no meio:", not dialogo.tabela.isColumnHidden(dialogo._coluna_indicio))

    dialogo.chk_indicio.setChecked(False)
    app.processEvents()
    print("linhas sem filtro:", len(dialogo.tabela.rows))
    print(
        "resumo:",
        dialogo.resumo_indicios.text()[:90],
    )

    fallback_pid = None
    for candidato in range(1, 25):
            if repo.auditar(ano=ano, parlamentar_id=candidato)["indicios"]:
                fallback_pid = candidato
                break
    if fallback_pid is None:
        print("fallback sem parlamentar com indicio proprio: pulado")
    else:
        fallback = ProfileDialog(repo, fallback_pid, ano=ano)
        fallback.show()
        app.processEvents()
        print("fallback parlamentar:", fallback_pid)
        print("fallback com indicios:", len(fallback._mapa_indicios))
        print("fallback checkbox:", not fallback.chk_indicio.isHidden())
        fallback.close()
    dialogo.close()

    from types import SimpleNamespace

    from src.ui.pages.audit import AuditPage

    settings = SimpleNamespace(
        ai_api_key="", ai_base_url="", ai_model="", ai_timeout=5
    )
    pagina = AuditPage(repo, settings)
    pagina.relatorio = relatorio
    pagina._popular(relatorio)
    capturado: dict = {}
    pagina.abrir_perfil_indicio.connect(
        lambda *args: capturado.setdefault("args", args)
    )
    linha = pagina.tabela_indicios.rows[0]
    print("notas na tabela:", linha["notas_envolvidas"])
    pagina.tabela_indicios.linha_duplo_clique.emit(linha)
    args = capturado.get("args") or ()
    print(
        "sinal duplo clique: pid",
        args[0] if args else None,
        "| despesa",
        args[2] if args else None,
        "| indicios",
        len(args[1] or []) if args else 0,
    )
    print("periodo no sinal:", args[3:] if args else ())
    pagina._selecionar_indicio(linha)
    print("botao habilitado:", pagina.btn_ver_notas.isEnabled())
    capturado.clear()
    pagina.btn_ver_notas.click()
    args = capturado.get("args") or ()
    print(
        "sinal botao: pid",
        args[0] if args else None,
        "| despesa",
        args[2] if args else None,
    )
    pagina.close()

    print("fim")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
