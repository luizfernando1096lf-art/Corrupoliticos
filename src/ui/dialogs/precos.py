"""Diálogo de preços públicos de referência (Compras.gov.br)."""
from __future__ import annotations

import datetime as dt
import threading

from PySide6.QtCore import Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from src.services import precos as P
from src.ui import theme
from src.ui.widgets.common import Card, HLine
from src.ui.widgets.table import Column, DataTable
from src.utils.formatting import brl, format_int
from src.utils.text import format_date_br


class PrecosWorker(QThread):
    progresso = Signal(int, int, str)
    concluido = Signal(object)
    falhou = Signal(str)

    def __init__(self, repo, *, meses: int, parent=None) -> None:
        super().__init__(parent)
        self.repo = repo
        self.meses = meses
        self.cancel_event = threading.Event()

    def cancelar(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:  # pragma: no cover - executado em thread
        try:
            resultado = P.atualizar_referencias(
                self.repo,
                meses=self.meses,
                progresso=lambda atual, total, mensagem: self.progresso.emit(
                    atual, total, mensagem
                ),
                cancel_event=self.cancel_event,
            )
            self.concluido.emit(resultado)
        except Exception as exc:  # noqa: BLE001
            self.falhou.emit(str(exc))


class PrecosDialog(QDialog):
    """Tabela de referências, quantidade implícita e atualização do cache."""

    def __init__(self, repo, parent=None, *, categoria_foco: str | None = None) -> None:
        super().__init__(parent)
        self.repo = repo
        self.categoria_foco = categoria_foco
        self._linhas: list[dict] = []
        self._worker: PrecosWorker | None = None
        self.setWindowTitle("Preços públicos de referência")
        self.resize(1240, 820)
        self.setMinimumSize(1000, 640)
        self.setWindowState(self.windowState() | Qt.WindowState.WindowMaximized)
        self._construir()
        self._carregar()

    # ------------------------------------------------------------------ UI
    def _construir(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(24, 20, 24, 20)
        raiz.setSpacing(12)

        titulo = QLabel("Preços públicos de referência")
        titulo.setStyleSheet("font-size: 20px; font-weight: 800;")
        raiz.addWidget(titulo)

        sub = QLabel(
            "Medianas de preços praticados em compras públicas do Compras.gov.br. "
            "As notas da CEAP/CEAPS não informam quantidade nem código de catálogo: "
            "a quantidade implícita é apenas uma ordem de grandeza para conferência. "
            "Referência acima da mediana não prova sobrepreço."
        )
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        raiz.addWidget(sub)

        aviso = QLabel(
            "Fonte: Compras.gov.br — Dados Abertos. Estatística robusta: mediana "
            f"com winsorização p10–p90 e amostra mínima de {P.AMOSTRA_MINIMA} "
            "observações. A unidade mais frequente evita misturar diárias, "
            "quilômetros e contratos inteiros."
        )
        aviso.setObjectName("dim")
        aviso.setWordWrap(True)
        raiz.addWidget(aviso)

        stats = QHBoxLayout()
        stats.setSpacing(24)
        self.stat_total = self._stat("REFERÊNCIAS", "0", stats)
        self.stat_confiaveis = self._stat("COM AMOSTRA SUFICIENTE", "0", stats)
        self.stat_atualizado = self._stat("ATUALIZADO EM", "—", stats)
        self.stat_minima = self._stat("AMOSTRA MÍNIMA", str(P.AMOSTRA_MINIMA), stats)
        raiz.addLayout(stats)

        card = Card(padding=10)
        topo = QHBoxLayout()
        topo.setSpacing(8)
        titulo_tabela = QLabel("Referências por categoria")
        titulo_tabela.setObjectName("sectionTitle")
        topo.addWidget(titulo_tabela)
        topo.addStretch(1)
        self.btn_abrir = QPushButton("Abrir fonte da linha")
        self.btn_abrir.setProperty("variant", "ghost")
        self.btn_abrir.setEnabled(False)
        self.btn_abrir.clicked.connect(self._abrir_fonte)
        topo.addWidget(self.btn_abrir)
        card.body.addLayout(topo)

        colunas = [
            Column("categoria", "CATEGORIA", largura=272),
            Column("nome", "ITEM DE REFERÊNCIA", esticar=True),
            Column("unidade", "UNIDADE", largura=74, alinhamento=Qt.AlignmentFlag.AlignCenter),
            Column(
                "mediana",
                "MEDIANA",
                largura=118,
                alinhamento=Qt.AlignmentFlag.AlignRight,
                tipo="dinheiro",
            ),
            Column(
                "amostra",
                "AMOSTRA",
                largura=88,
                alinhamento=Qt.AlignmentFlag.AlignRight,
            ),
            Column("periodo", "PERÍODO", largura=178),
            Column(
                "situacao",
                "SITUAÇÃO",
                largura=160,
                cor_chave="_cor",
            ),
        ]
        self.tabela = DataTable(colunas, altura=44)
        self.tabela.linha_clicada.connect(self._selecionar)
        self.tabela.linha_duplo_clique.connect(self._abrir_fonte)
        card.body.addWidget(self.tabela, 1)
        raiz.addWidget(card, 1)

        linha_calculo = QHBoxLayout()
        linha_calculo.setSpacing(10)
        rotulo = QLabel("Quantidade implícita:")
        rotulo.setStyleSheet("font-weight: 700;")
        linha_calculo.addWidget(rotulo)
        self.valor = QDoubleSpinBox()
        self.valor.setPrefix("R$ ")
        self.valor.setDecimals(2)
        self.valor.setMaximum(1_000_000_000.0)
        self.valor.setSingleStep(100.0)
        self.valor.setMinimumWidth(180)
        linha_calculo.addWidget(self.valor)
        btn_calcular = QPushButton("Calcular")
        btn_calcular.clicked.connect(self._calcular)
        linha_calculo.addWidget(btn_calcular)
        self.resultado = QLabel("Selecione uma referência com mediana e informe o valor.")
        self.resultado.setObjectName("muted")
        self.resultado.setWordWrap(True)
        linha_calculo.addWidget(self.resultado, 1)
        raiz.addLayout(linha_calculo)

        raiz.addWidget(HLine())

        rodape = QHBoxLayout()
        rodape.setSpacing(10)
        self.status = QLabel("Cache local carregado.")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        rodape.addWidget(self.status, 1)
        self.progresso = QProgressBar()
        self.progresso.setRange(0, 100)
        self.progresso.setValue(0)
        self.progresso.setTextVisible(False)
        self.progresso.setFixedHeight(12)
        self.progresso.setFixedWidth(220)
        rodape.addWidget(self.progresso)
        self.btn_atualizar = QPushButton("Atualizar referências")
        self.btn_atualizar.setProperty("variant", "primary")
        self.btn_atualizar.clicked.connect(self._atualizar)
        rodape.addWidget(self.btn_atualizar)
        self.btn_cancelar = QPushButton("Cancelar atualização")
        self.btn_cancelar.setProperty("variant", "danger")
        self.btn_cancelar.setVisible(False)
        self.btn_cancelar.clicked.connect(self._cancelar)
        rodape.addWidget(self.btn_cancelar)
        btn_fechar = QPushButton("Fechar")
        btn_fechar.setProperty("variant", "ghost")
        btn_fechar.clicked.connect(self.accept)
        rodape.addWidget(btn_fechar)
        raiz.addLayout(rodape)

        sem_ref = QLabel(
            "Sem referência externa confiável: "
            + "; ".join(item["categoria"] for item in P.categorias_sem_referencia())
            + ". O motivo aparece na metodologia e na API."
        )
        sem_ref.setObjectName("dim")
        sem_ref.setWordWrap(True)
        raiz.addWidget(sem_ref)

    def _stat(self, rotulo: str, valor: str, destino: QHBoxLayout) -> QLabel:
        bloco = QVBoxLayout()
        bloco.setSpacing(2)
        titulo = QLabel(rotulo)
        titulo.setObjectName("statLabel")
        numero = QLabel(valor)
        numero.setObjectName("statValue")
        bloco.addWidget(titulo)
        bloco.addWidget(numero)
        destino.addLayout(bloco, 1)
        return numero

    # -------------------------------------------------------------- dados
    def _carregar(self) -> None:
        try:
            cache = {item.get("categoria"): item for item in self.repo.precos_referencia()}
        except Exception as exc:  # noqa: BLE001
            cache = {}
            self.status.setText(f"Falha ao ler o cache local: {exc}")
        catalogo = {item["categoria"]: item for item in P.catalogo_referencias()}
        linhas = []
        for categoria, meta in catalogo.items():
            item = cache.get(categoria) or {}
            mediana = float(item.get("mediana") or 0)
            amostra = int(item.get("amostra") or 0)
            if mediana > 0 and amostra >= P.AMOSTRA_MINIMA:
                situacao = "Confiável"
                cor = theme.ACCENT
            elif item:
                situacao = "Amostra insuficiente"
                cor = theme.AMBER
            else:
                situacao = "Sem cache local"
                cor = theme.MUTED
            inicio = item.get("periodo_inicio")
            fim = item.get("periodo_fim")
            periodo = (
                f"{format_date_br(inicio)} a {format_date_br(fim)}"
                if inicio and fim
                else "—"
            )
            linhas.append(
                {
                    "categoria": categoria,
                    "nome": item.get("nome") or meta.get("nome") or "",
                    "unidade": item.get("unidade") or "—",
                    "mediana": mediana or None,
                    "amostra": amostra,
                    "periodo": periodo,
                    "situacao": situacao,
                    "_cor": cor,
                    "url": item.get("url") or meta.get("url") or P.FONTE_URL,
                    "_item": item,
                }
            )
        self._linhas = linhas
        self.tabela.set_rows(linhas)
        if self.categoria_foco:
            escolhida = next(
                (linha for linha in linhas if linha["categoria"] == self.categoria_foco),
                None,
            )
            if escolhida:
                self.tabela.selecionar_por("categoria", self.categoria_foco)
                self._selecionar(escolhida)
        resumo = P.resumo_cache(cache.values())
        self.stat_total.setText(format_int(resumo["total"]))
        self.stat_confiaveis.setText(format_int(resumo["confiaveis"]))
        atualizado = resumo.get("atualizado_em")
        self.stat_atualizado.setText(
            atualizado.strftime("%d/%m/%Y %H:%M")
            if isinstance(atualizado, (dt.date, dt.datetime))
            else "—"
        )
        if cache:
            self.status.setText(
                f"{format_int(resumo['total'])} referência(s) em cache; "
                f"{format_int(resumo['confiaveis'])} com amostra suficiente."
            )

    # ------------------------------------------------------------ ações
    def _selecionar(self, linha: dict | None) -> None:
        if not linha:
            self.btn_abrir.setEnabled(False)
            return
        item = linha.get("_item") or {}
        tem_url = bool(linha.get("url"))
        self.btn_abrir.setEnabled(tem_url)
        mediana = float(item.get("mediana") or 0)
        amostra = int(item.get("amostra") or 0)
        if mediana > 0:
            self.resultado.setText(
                f"{linha['categoria']}: mediana de {brl(mediana)} por "
                f"{linha.get('unidade') or 'UN'} em {format_int(amostra)} compra(s)."
            )
        else:
            self.resultado.setText(
                f"{linha['categoria']}: sem mediana em cache. "
                "Use “Atualizar referências” para consultar a fonte."
            )

    def _calcular(self) -> None:
        linha = self.tabela.rows[self.tabela.currentIndex().row()] if self.tabela.currentIndex().isValid() else None
        if linha is None and self._linhas:
            linha = self._linhas[0]
        if not linha:
            self.resultado.setText("Nenhuma referência disponível.")
            return
        item = linha.get("_item") or {}
        mediana = float(item.get("mediana") or 0)
        valor = float(self.valor.value())
        quantidade = P.quantidade_implicita(valor, mediana)
        if not quantidade:
            self.resultado.setText(
                "Informe um valor maior que zero e atualize a referência da categoria."
            )
            return
        self.resultado.setText(
            f"{brl(valor)} ÷ {brl(mediana)}/{linha.get('unidade') or 'UN'} = "
            f"cerca de {self._numero(quantidade)} unidade(s) de referência. "
            "Isso não é a quantidade comprovada da nota."
        )

    @staticmethod
    def _numero(valor: float) -> str:
        return f"{valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    def _abrir_fonte(self, linha: dict | None = None) -> None:
        if not isinstance(linha, dict):
            linha = (
                self.tabela.rows[self.tabela.currentIndex().row()]
                if self.tabela.currentIndex().isValid()
                else None
            )
        if not linha:
            return
        QDesktopServices.openUrl(QUrl(str(linha.get("url") or P.FONTE_URL)))

    # -------------------------------------------------------- atualização
    def _atualizar(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            return
        self.progresso.setValue(0)
        self.btn_atualizar.setEnabled(False)
        self.btn_cancelar.setVisible(True)
        self.btn_cancelar.setEnabled(True)
        self.status.setText("Consultando Compras.gov.br…")
        self._worker = PrecosWorker(self.repo, meses=P.PERIODO_PADRAO_MESES, parent=self)
        self._worker.progresso.connect(self._ao_progresso)
        self._worker.concluido.connect(self._ao_concluir)
        self._worker.falhou.connect(self._ao_falhar)
        self._worker.finished.connect(self._finalizar)
        self._worker.start()

    def _cancelar(self) -> None:
        if self._worker is not None:
            self.btn_cancelar.setEnabled(False)
            self._worker.cancelar()
            self.status.setText("Cancelando a consulta…")

    def _ao_progresso(self, atual: int, total: int, mensagem: str) -> None:
        self.progresso.setRange(0, max(1, total))
        self.progresso.setValue(atual)
        self.status.setText(f"{mensagem} ({atual}/{total})")

    def _ao_concluir(self, resultado) -> None:
        self.progresso.setRange(0, 100)
        self.progresso.setValue(100)
        self._carregar()
        dados = resultado if isinstance(resultado, dict) else {}
        falhas = dados.get("falhas") or []
        texto = (
            f"{dados.get('atualizadas', 0)} referência(s) gravada(s); "
            f"{len(falhas)} aviso(s)."
        )
        self.status.setText(texto)
        if falhas:
            QMessageBox.warning(
                self,
                "Preços públicos",
                texto + "\n\n" + "\n".join(str(f) for f in falhas[:8]),
            )
        else:
            QMessageBox.information(self, "Preços públicos", texto)

    def _ao_falhar(self, mensagem: str) -> None:
        self.status.setText(f"Falha: {mensagem}")
        QMessageBox.warning(self, "Preços públicos", mensagem)

    def _finalizar(self) -> None:
        self.btn_atualizar.setEnabled(True)
        self.btn_cancelar.setVisible(False)
        self._worker = None

    def reject(self) -> None:  # noqa: D401
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancelar()
            self._worker.wait(5000)
        super().reject()
