"""Tela de Auditoria: cruzamento de dados, indícios, prioridades e IA."""
from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from src.audit import regras as R
from src.audit.ia import ConfigIA, config_ia, gerar_analise, validar_indicio
from src.ui import theme
from src.ui.dialogs.metodologia import MetodologiaDialog
from src.ui.widgets.common import Card, HeaderBlock, StatCard
from src.ui.widgets.filters import LabeledField, PeriodoSelector
from src.ui.widgets.table import Column, DataTable
from src.utils.export import exportar
from src.utils.formatting import brl, format_int

logger = logging.getLogger("corrupoliticos.ui.auditoria")


class AuditWorker(QThread):
    concluido = Signal(object)
    falhou = Signal(str)

    def __init__(self, repo, filtros: dict[str, Any], parent=None) -> None:
        super().__init__(parent)
        self.repo = repo
        self.filtros = filtros

    def run(self) -> None:  # pragma: no cover - executado em thread
        try:
            self.concluido.emit(self.repo.auditar(**self.filtros))
        except Exception as exc:  # noqa: BLE001
            logger.exception("Falha ao executar a auditoria")
            self.falhou.emit(str(exc))


class IAWorker(QThread):
    concluido = Signal(str)
    falhou = Signal(str)

    def __init__(self, relatorio: dict[str, Any], config: ConfigIA, parent=None) -> None:
        super().__init__(parent)
        self.relatorio = relatorio
        self.config = config

    def run(self) -> None:  # pragma: no cover - executado em thread
        try:
            self.concluido.emit(gerar_analise(self.relatorio, self.config))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Falha na análise assistida por IA: %s", exc)
            self.falhou.emit(str(exc))


class IAIndicioWorker(QThread):
    """Valida um único indício/cruzamento com a IA configurada."""

    concluido = Signal(object, object)
    falhou = Signal(object, str)

    def __init__(
        self,
        chave: object,
        indicio: dict[str, Any],
        config: ConfigIA,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.chave = chave
        self.indicio = dict(indicio)
        self.config = config

    def run(self) -> None:  # pragma: no cover - executado em thread
        try:
            self.concluido.emit(self.chave, validar_indicio(self.indicio, self.config))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Falha na validação do indício por IA: %s", exc)
            self.falhou.emit(self.chave, str(exc))


class AuditPage(QWidget):
    abrir_perfil = Signal(int)
    abrir_perfil_indicio = Signal(int, object, object, object, object)

    def __init__(self, repo, settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo = repo
        self.settings = settings
        self.config_ia = config_ia(settings)
        self.relatorio: dict[str, Any] | None = None
        self._tem_dados = False
        self._carregado = False
        self._pendente = False
        self._texto_analise = ""
        self._indicio_selecionado: dict[str, Any] | None = None
        self._cruzamento_selecionado: dict[str, Any] | None = None
        self._pareceres_cruzamento: dict[object, dict[str, Any]] = {}
        self._notas_cruzamento: dict[object, list[dict[str, Any]]] = {}
        self.worker: AuditWorker | None = None
        self.worker_ia: IAWorker | None = None
        self.worker_ia_indicio: IAIndicioWorker | None = None

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(480)
        self._timer.timeout.connect(self._disparar)

        self._construir()
        self._conectar_filtros()
        self.recarregar_opcoes()

    # ---------------------------------------------------------------- UI
    def _construir(self) -> None:
        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(28, 24, 28, 24)
        raiz.setSpacing(14)

        topo = QHBoxLayout()
        topo.setSpacing(10)
        topo.addWidget(
            HeaderBlock(
                "Auditoria",
                "Cruzamento automático de notas, fornecedores e parlamentares "
                "para priorizar a fiscalização.",
            ),
            1,
        )
        self.btn_metodologia = QPushButton("Metodologia")
        self.btn_metodologia.setProperty("variant", "ghost")
        self.btn_metodologia.clicked.connect(self._abrir_metodologia)
        topo.addWidget(self.btn_metodologia, 0, Qt.AlignmentFlag.AlignBottom)

        self.btn_exportar = QPushButton("Exportar")
        self.btn_exportar.setProperty("variant", "ghost")
        self.btn_exportar.clicked.connect(self.exportar)
        topo.addWidget(self.btn_exportar, 0, Qt.AlignmentFlag.AlignBottom)

        self.btn_analisar = QPushButton("Analisar recorte")
        self.btn_analisar.setProperty("variant", "primary")
        self.btn_analisar.setFixedHeight(38)
        self.btn_analisar.clicked.connect(self.analisar)
        topo.addWidget(self.btn_analisar, 0, Qt.AlignmentFlag.AlignBottom)
        raiz.addLayout(topo)

        self.banner = QLabel("")
        self.banner.setObjectName("infoBanner")
        self.banner.setWordWrap(True)
        self.banner.setVisible(False)
        raiz.addWidget(self.banner)

        raiz.addWidget(self._filtros_card())

        cards = QHBoxLayout()
        cards.setSpacing(14)
        self.card_indicios = StatCard(
            "Indícios encontrados", "0", "Nenhuma análise executada", theme.RED
        )
        self.card_valor = StatCard(
            "Valor citado", "R$ 0,00", "Soma dos indícios (pode haver sobreposição)", theme.AMBER
        )
        self.card_parlamentares = StatCard(
            "Parlamentares sinalizados", "0", "Ao menos um indício no recorte", theme.BLUE
        )
        self.card_fornecedores = StatCard(
            "Fornecedores compartilhados", "0", "Usados por 5+ parlamentares", theme.PURPLE
        )
        self.card_cruzamentos = StatCard(
            "Cruzamentos", "0", "Documento, dia, voo ou cadastro do fornecedor", theme.TEAL
        )
        for card in (
            self.card_indicios,
            self.card_valor,
            self.card_parlamentares,
            self.card_fornecedores,
            self.card_cruzamentos,
        ):
            cards.addWidget(card, 1)
        raiz.addLayout(cards)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)

        self.tabela_indicios = DataTable(
            [
                Column(
                    "severidade_rotulo",
                    "Severidade",
                    84,
                    formato=lambda v: str(v or "").upper(),
                    tipo="severidade",
                    cor_chave="severidade_cor",
                ),
                Column("regra_titulo", "Regra", 160),
                Column(
                    "parlamentar",
                    "Parlamentar",
                    200,
                    tipo="avatar",
                    subtitulo="partido_uf",
                ),
                Column("categoria", "Categoria", 140),
                Column(
                    "fornecedor",
                    "Fornecedor",
                    165,
                    tipo="texto_duplo",
                    subtitulo="cnpj_fmt",
                ),
                Column("data_fmt", "Data", 82),
                Column(
                    "valor",
                    "Valor",
                    112,
                    alinhamento=Qt.AlignmentFlag.AlignRight,
                    tipo="dinheiro",
                ),
                Column(
                    "notas_envolvidas",
                    "Notas",
                    58,
                    alinhamento=Qt.AlignmentFlag.AlignCenter,
                ),
                Column("evidencia", "Evidência", esticar=True),
            ],
            altura=56,
        )
        self.tabela_indicios.linha_clicada.connect(self._selecionar_indicio)
        self.tabela_indicios.linha_duplo_clique.connect(self._abrir_notas_de)
        self.status_indicios = QLabel("")
        self.status_indicios.setObjectName("dim")
        self.status_indicios.setWordWrap(True)
        self.tabs.addTab(
            self._aba_tabela(
                self.tabela_indicios,
                "Nenhum indício com os filtros atuais. Ajuste o recorte e clique em "
                "“Analisar recorte”.",
                "vazio_indicios",
                barra=self._barra_indicios(),
                rodape=self.status_indicios,
            ),
            "Indícios",
        )

        self.tabs.addTab(self._aba_cruzamentos(), "Cruzamentos")

        self.tabela_prioridades = DataTable(
            [
                Column("posicao", "#", 46),
                Column(
                    "parlamentar",
                    "Parlamentar",
                    240,
                    tipo="avatar",
                    subtitulo="partido_uf",
                ),
                Column(
                    "score",
                    "Score",
                    70,
                    alinhamento=Qt.AlignmentFlag.AlignCenter,
                    tipo="severidade",
                ),
                Column("nivel", "Nível", 84, cor_chave="nivel_cor", tipo="severidade"),
                Column(
                    "indicios",
                    "Indícios",
                    74,
                    alinhamento=Qt.AlignmentFlag.AlignCenter,
                ),
                Column("altos", "Altos", 58, alinhamento=Qt.AlignmentFlag.AlignCenter),
                Column(
                    "valor",
                    "Valor citado",
                    120,
                    alinhamento=Qt.AlignmentFlag.AlignRight,
                    tipo="dinheiro",
                ),
                Column("regras_resumo", "Principais regras", esticar=True),
                Column(
                    "score_ml_rotulo",
                    "Risco ML",
                    78,
                    alinhamento=Qt.AlignmentFlag.AlignCenter,
                ),
            ],
            altura=54,
        )
        self.tabela_prioridades.linha_duplo_clique.connect(self._abrir_parlamentar)
        self.status_prioridades = QLabel("")
        self.status_prioridades.setObjectName("dim")
        self.status_prioridades.setWordWrap(True)
        self.tabs.addTab(
            self._aba_tabela(
                self.tabela_prioridades,
                "Nenhum parlamentar sinalizado no recorte atual.",
                "vazio_prioridades",
                rodape=self.status_prioridades,
            ),
            "Prioridades",
        )

        self.tabela_fornecedores = DataTable(
            [
                Column("posicao", "#", 46),
                Column(
                    "fornecedor",
                    "Fornecedor",
                    270,
                    tipo="texto_duplo",
                    subtitulo="cnpj_fmt",
                ),
                Column(
                    "parlamentares",
                    "Parlamentares",
                    108,
                    alinhamento=Qt.AlignmentFlag.AlignCenter,
                ),
                Column("notas", "Notas", 68, alinhamento=Qt.AlignmentFlag.AlignCenter),
                Column(
                    "total",
                    "Total",
                    122,
                    alinhamento=Qt.AlignmentFlag.AlignRight,
                    tipo="dinheiro",
                ),
                Column("fontes", "Fontes", 100),
                Column("nomes", "Quem usou", esticar=True),
            ],
            altura=54,
        )
        self.tabs.addTab(
            self._aba_tabela(
                self.tabela_fornecedores,
                "Nenhum fornecedor usado por 5 ou mais parlamentares neste recorte.",
                "vazio_fornecedores",
            ),
            "Fornecedores compartilhados",
        )

        # ---------------------------------------------------- conferências
        self.tabela_conferencias = DataTable(
            [
                Column("id", "#", 56, alinhamento=Qt.AlignmentFlag.AlignCenter),
                Column("parlamentar", "Parlamentar", 180),
                Column("regra", "Regra", 180),
                Column("status", "Status", 110),
                Column("despesas_ids", "Notas", 120),
                Column("responsavel", "Responsável", 140),
                Column("justificativa", "Justificativa", esticar=True),
                Column("atualizado_fmt", "Atualizado em", 130),
            ],
            altura=54,
        )
        self.tabela_conferencias.linha_duplo_clique.connect(self._editar_conferencia)
        barra_conf = QWidget()
        layout_conf = QHBoxLayout(barra_conf)
        layout_conf.setContentsMargins(2, 0, 2, 0)
        self.btn_conf_nova = QPushButton("Nova conferência")
        self.btn_conf_nova.setProperty("variant", "ghost")
        self.btn_conf_nova.setFixedHeight(30)
        self.btn_conf_nova.clicked.connect(self._nova_conferencia)
        layout_conf.addWidget(self.btn_conf_nova)
        self.btn_conf_editar = QPushButton("Editar")
        self.btn_conf_editar.setProperty("variant", "ghost")
        self.btn_conf_editar.setFixedHeight(30)
        self.btn_conf_editar.setEnabled(False)
        self.btn_conf_editar.clicked.connect(self._editar_conferencia_selecionada)
        layout_conf.addWidget(self.btn_conf_editar)
        layout_conf.addStretch(1)
        self.tabela_conferencias.linha_clicada.connect(lambda d: self.btn_conf_editar.setEnabled(True))
        self.tabs.addTab(
            self._aba_tabela(
                self.tabela_conferencias,
                "Nenhuma conferência registrada. Use “Nova conferência” ou o botão "
                "Conferência no perfil do parlamentar.",
                "vazio_conferencias",
                barra=barra_conf,
            ),
            "Conferências",
        )

        self.tabs.addTab(self._aba_analise(), "Análise assistida")
        raiz.addWidget(self.tabs, 1)

        self._conectar_consentimento()

    # ------------------------------------------------------------- filtros
    def _filtros_card(self) -> Card:
        card = Card(padding=14)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(9)

        self.periodo = PeriodoSelector(self)
        grid.addWidget(LabeledField("Período", self.periodo), 0, 0)

        self.combo_fonte = QComboBox()
        self.combo_fonte.addItem("Todas as fontes", None)
        self.combo_fonte.addItem("Câmara dos Deputados", "camara")
        self.combo_fonte.addItem("Senado Federal", "senado")
        grid.addWidget(LabeledField("Fonte", self.combo_fonte), 0, 1)

        self.combo_categoria = QComboBox()
        grid.addWidget(LabeledField("Categoria", self.combo_categoria), 0, 2)

        self.spin_valor = QDoubleSpinBox()
        self.spin_valor.setDecimals(2)
        self.spin_valor.setRange(0, 1_000_000_000)
        self.spin_valor.setSingleStep(500)
        self.spin_valor.setPrefix("R$ ")
        self.spin_valor.setSpecialValueText("Sem mínimo")
        self.spin_valor.setToolTip("Considera apenas notas com valor igual ou superior")
        grid.addWidget(LabeledField("Valor mínimo", self.spin_valor), 0, 3)

        self.combo_partido = QComboBox()
        grid.addWidget(LabeledField("Partido", self.combo_partido), 1, 0)

        self.combo_uf = QComboBox()
        grid.addWidget(LabeledField("UF", self.combo_uf), 1, 1)

        self.combo_severidade = QComboBox()
        self.combo_severidade.addItem("Todas as severidades", None)
        for sev in R.SEVERIDADES:
            self.combo_severidade.addItem(R.ROTULO_SEVERIDADE[sev], sev)
        grid.addWidget(LabeledField("Severidade", self.combo_severidade), 1, 2)

        self.combo_regra = QComboBox()
        self.combo_regra.addItem("Todas as regras", None)
        for regra in R.REGRAS.values():
            self.combo_regra.addItem(regra.titulo, regra.id)
        grid.addWidget(LabeledField("Regra", self.combo_regra), 1, 3)

        self.campo_fornecedor = QLineEdit()
        self.campo_fornecedor.setPlaceholderText("Buscar fornecedor por nome…")
        self.campo_fornecedor.setClearButtonEnabled(True)
        grid.addWidget(LabeledField("Fornecedor", self.campo_fornecedor), 2, 0, 1, 3)

        self.status_label = QLabel("Pronto para analisar.")
        self.status_label.setObjectName("dim")
        self.status_label.setWordWrap(True)
        self.status_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom
        )
        grid.addWidget(self.status_label, 2, 3)

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        grid.setColumnStretch(3, 1)
        card.body.addLayout(grid)
        return card

    def _aba_tabela(
        self,
        tabela: DataTable,
        texto_vazio: str,
        atributo: str,
        *,
        barra: QWidget | None = None,
        rodape: QWidget | None = None,
    ) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)
        vazio = QLabel(texto_vazio)
        vazio.setObjectName("dim")
        vazio.setWordWrap(True)
        vazio.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(vazio)
        if barra is not None:
            layout.addWidget(barra)
        layout.addWidget(tabela, 1)
        if rodape is not None:
            layout.addWidget(rodape)
        setattr(self, atributo, vazio)
        return container

    def _barra_indicios(self) -> QWidget:
        barra = QWidget()
        layout = QHBoxLayout(barra)
        layout.setContentsMargins(2, 0, 2, 0)
        layout.setSpacing(8)
        dica = QLabel(
            "Selecione um indício e use “Ver notas do indício” (ou dê duplo clique) "
            "para abrir o perfil já filtrado nas notas envolvidas e com a nota "
            "clicada em destaque."
        )
        dica.setObjectName("dim")
        dica.setWordWrap(True)
        layout.addWidget(dica, 1)
        self.btn_ver_notas = QPushButton("Ver notas do indício")
        self.btn_ver_notas.setProperty("variant", "ghost")
        self.btn_ver_notas.setFixedHeight(30)
        self.btn_ver_notas.setEnabled(False)
        self.btn_ver_notas.clicked.connect(self._abrir_notas_indicio)
        layout.addWidget(self.btn_ver_notas)

        self.btn_rastrear_indicio = QPushButton("Rastrear na web")
        self.btn_rastrear_indicio.setProperty("variant", "ghost")
        self.btn_rastrear_indicio.setFixedHeight(30)
        self.btn_rastrear_indicio.setEnabled(False)
        self.btn_rastrear_indicio.clicked.connect(self._abrir_rastreio_indicio)
        layout.addWidget(self.btn_rastrear_indicio)

        self.btn_rede_indicio = QPushButton("Rede de vínculos")
        self.btn_rede_indicio.setProperty("variant", "ghost")
        self.btn_rede_indicio.setFixedHeight(30)
        self.btn_rede_indicio.setEnabled(False)
        self.btn_rede_indicio.clicked.connect(self._abrir_rede_indicio)
        layout.addWidget(self.btn_rede_indicio)
        self.barra_indicios = barra
        barra.setVisible(False)
        return barra

    def _aba_cruzamentos(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        barra = QWidget()
        barra_layout = QHBoxLayout(barra)
        barra_layout.setContentsMargins(2, 0, 2, 0)
        barra_layout.setSpacing(8)
        dica = QLabel(
            "Cruzamentos comparam o mesmo documento, o mesmo dia, os valores, os "
            "voos e o cadastro do fornecedor. Selecione uma linha para ver as "
            "evidências, a base legal genérica e as notas envolvidas."
        )
        dica.setObjectName("dim")
        dica.setWordWrap(True)
        barra_layout.addWidget(dica, 1)

        self.btn_cruz_notas = QPushButton("Ver notas do cruzamento")
        self.btn_cruz_notas.setProperty("variant", "ghost")
        self.btn_cruz_notas.setFixedHeight(30)
        self.btn_cruz_notas.setEnabled(False)
        self.btn_cruz_notas.clicked.connect(self._abrir_notas_cruzamento)
        barra_layout.addWidget(self.btn_cruz_notas)

        self.btn_cruz_ia = QPushButton("Validar com IA")
        self.btn_cruz_ia.setProperty("variant", "ghost")
        self.btn_cruz_ia.setFixedHeight(30)
        self.btn_cruz_ia.setEnabled(False)
        self.btn_cruz_ia.clicked.connect(self._validar_cruzamento_ia)
        barra_layout.addWidget(self.btn_cruz_ia)

        self.btn_cruz_rastrear = QPushButton("Rastrear na web")
        self.btn_cruz_rastrear.setProperty("variant", "ghost")
        self.btn_cruz_rastrear.setFixedHeight(30)
        self.btn_cruz_rastrear.setEnabled(False)
        self.btn_cruz_rastrear.clicked.connect(self._abrir_rastreio_cruzamento)
        barra_layout.addWidget(self.btn_cruz_rastrear)

        layout.addWidget(barra)

        self.chk_consent_cruz = QCheckBox(
            "Autorizo enviar este indício ao provedor de IA configurado"
        )
        self.chk_consent_cruz.setEnabled(self.config_ia.disponivel)
        layout.addWidget(self.chk_consent_cruz)

        self.vazio_cruzamentos = QLabel(
            "Nenhum cruzamento com os filtros atuais. As regras de cruzamento "
            "dependem de documento, data, valores e cadastro do fornecedor."
        )
        self.vazio_cruzamentos.setObjectName("dim")
        self.vazio_cruzamentos.setWordWrap(True)
        self.vazio_cruzamentos.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.vazio_cruzamentos)

        self.split_cruzamentos = QSplitter(Qt.Orientation.Vertical)
        self.split_cruzamentos.setChildrenCollapsible(False)

        self.tabela_cruzamentos = DataTable(
            [
                Column(
                    "severidade_rotulo",
                    "Severidade",
                    84,
                    formato=lambda v: str(v or "").upper(),
                    tipo="severidade",
                    cor_chave="severidade_cor",
                ),
                Column("regra_titulo", "Cruzamento", 180),
                Column(
                    "parlamentar",
                    "Parlamentar",
                    200,
                    tipo="avatar",
                    subtitulo="partido_uf",
                ),
                Column(
                    "fornecedor",
                    "Fornecedor",
                    165,
                    tipo="texto_duplo",
                    subtitulo="cnpj_fmt",
                ),
                Column("data_fmt", "Data", 82),
                Column(
                    "valor",
                    "Valor",
                    112,
                    alinhamento=Qt.AlignmentFlag.AlignRight,
                    tipo="dinheiro",
                ),
                Column(
                    "notas_envolvidas",
                    "Notas",
                    58,
                    alinhamento=Qt.AlignmentFlag.AlignCenter,
                ),
                Column("evidencia", "Evidência", esticar=True),
            ],
            altura=56,
        )
        self.tabela_cruzamentos.linha_clicada.connect(self._selecionar_cruzamento)
        self.tabela_cruzamentos.linha_duplo_clique.connect(self._abrir_notas_de)
        self.split_cruzamentos.addWidget(self.tabela_cruzamentos)

        self.detalhe_cruzamento = QTextBrowser()
        self.detalhe_cruzamento.setObjectName("analiseTexto")
        self.detalhe_cruzamento.setOpenExternalLinks(False)
        self.detalhe_cruzamento.setMinimumHeight(150)
        self.detalhe_cruzamento.setPlaceholderText(
            "Selecione um cruzamento na tabela para ver os detalhes."
        )
        self.split_cruzamentos.addWidget(self.detalhe_cruzamento)
        self.split_cruzamentos.setStretchFactor(0, 3)
        self.split_cruzamentos.setStretchFactor(1, 2)
        self.split_cruzamentos.setSizes([330, 240])
        self.split_cruzamentos.setVisible(False)
        layout.addWidget(self.split_cruzamentos, 1)

        self.status_cruz = QLabel("")
        self.status_cruz.setObjectName("dim")
        self.status_cruz.setWordWrap(True)
        layout.addWidget(self.status_cruz)

        self.barra_cruzamentos = barra
        return container

    def _aba_analise(self) -> QWidget:
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        self.banner_ia = QLabel("")
        self.banner_ia.setObjectName("infoBanner")
        self.banner_ia.setWordWrap(True)
        if self.config_ia.disponivel:
            self.banner_ia.setText(
                "IA configurada: "
                f"{self.config_ia.descricao}. O resumo dos indícios só é enviado "
                "ao provedor depois que você marcar o consentimento abaixo."
            )
        else:
            self.banner_ia.setText(
                "IA opcional não configurada. A análise automática local continua "
                "disponível. Para habilitar, defina AI_API_KEY no .env."
            )
        layout.addWidget(self.banner_ia)

        linha = QHBoxLayout()
        linha.setSpacing(10)
        self.chk_consent = QCheckBox(
            "Autorizo enviar um resumo dos indícios ao provedor de IA configurado"
        )
        self.chk_consent.setEnabled(self.config_ia.disponivel)
        self.chk_consent.stateChanged.connect(self._atualizar_botao_ia)
        linha.addWidget(self.chk_consent, 1)

        self.btn_ia = QPushButton("Gerar análise com IA")
        self.btn_ia.setProperty("variant", "ghost")
        self.btn_ia.setEnabled(False)
        self.btn_ia.clicked.connect(self._gerar_ia)
        linha.addWidget(self.btn_ia)

        self.btn_local = QPushButton("Análise automática")
        self.btn_local.setProperty("variant", "ghost")
        self.btn_local.clicked.connect(self._restaurar_narrativa)
        linha.addWidget(self.btn_local)
        layout.addLayout(linha)

        self.status_ia = QLabel("")
        self.status_ia.setObjectName("dim")
        self.status_ia.setWordWrap(True)
        layout.addWidget(self.status_ia)

        self.analise = QTextBrowser()
        self.analise.setObjectName("analiseTexto")
        self.analise.setOpenExternalLinks(False)
        self.analise.setPlaceholderText(
            "A análise automática aparece aqui depois da primeira execução."
        )
        layout.addWidget(self.analise, 1)
        return container

    def _conectar_filtros(self) -> None:
        self.periodo.alterado.connect(self._agendar)
        for combo in (
            self.combo_fonte,
            self.combo_categoria,
            self.combo_partido,
            self.combo_uf,
            self.combo_severidade,
            self.combo_regra,
        ):
            combo.currentIndexChanged.connect(self._agendar)
        self.spin_valor.valueChanged.connect(self._agendar)
        self.campo_fornecedor.textChanged.connect(self._agendar)

    def _conectar_consentimento(self) -> None:
        """Mantém o mesmo consentimento nas abas Análise e Cruzamentos."""
        self.chk_consent.stateChanged.connect(self._sincronizar_consentimento)
        self.chk_consent_cruz.stateChanged.connect(self._sincronizar_consentimento)

    def _sincronizar_consentimento(self, estado: int) -> None:
        marcado = bool(estado)
        for check in (self.chk_consent, self.chk_consent_cruz):
            if check.isChecked() != marcado:
                check.blockSignals(True)
                check.setChecked(marcado)
                check.blockSignals(False)
        self._atualizar_botao_ia()
        self._atualizar_botao_ia_indicio()

    # ------------------------------------------------------------- opções
    @staticmethod
    def _preencher_combo(combo: QComboBox, itens: list[Any], primeiro: str) -> None:
        atual = combo.currentData()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(primeiro, None)
        for item in itens:
            combo.addItem(str(item), item)
        indice = combo.findData(atual) if atual is not None else 0
        combo.setCurrentIndex(max(0, indice))
        combo.blockSignals(False)

    def recarregar_opcoes(self) -> None:
        try:
            anos = self.repo.anos_disponiveis()
            opcoes = self.repo.opcoes_filtros()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Falha ao carregar opções da auditoria: %s", exc)
            anos, opcoes = [], {}

        self._tem_dados = bool(anos)
        atual = self.periodo.ano()
        if anos:
            padrao = atual if atual in anos else anos[0]
            self.periodo.popular_anos(anos, padrao)
        else:
            self.periodo.popular_anos([], None, ano_atual_se_vazio=False)

        self._preencher_combo(
            self.combo_categoria, opcoes.get("categorias", []), "Todas as categorias"
        )
        self._preencher_combo(
            self.combo_partido, opcoes.get("partidos", []), "Todos os partidos"
        )
        self._preencher_combo(self.combo_uf, opcoes.get("ufs", []), "Todas as UFs")

        if not self._tem_dados:
            self._mostrar_sem_dados()

    def _mostrar_sem_dados(self) -> None:
        self.banner.setObjectName("infoBanner")
        self.banner.style().unpolish(self.banner)
        self.banner.style().polish(self.banner)
        self.banner.setText(
            "Nenhuma despesa sincronizada ainda. Abra a tela Sincronização para "
            "baixar os gastos oficiais da Câmara e do Senado e depois volte aqui."
        )
        self.banner.setVisible(True)
        self.status_label.setText("Sem dados para analisar.")
        self.card_indicios.atualizar("0", "Nenhuma despesa carregada")
        self.card_valor.atualizar("R$ 0,00", "—")
        self.card_parlamentares.atualizar("0", "—")
        self.card_fornecedores.atualizar("0", "—")
        self.card_cruzamentos.atualizar("0", "—")
        self.tabela_indicios.limpar()
        self.tabela_prioridades.limpar()
        self.tabela_fornecedores.limpar()
        self.tabela_cruzamentos.limpar()
        self.barra_indicios.setVisible(False)
        self.btn_ver_notas.setEnabled(False)
        self.vazio_cruzamentos.setVisible(True)
        self.split_cruzamentos.setVisible(False)
        self.detalhe_cruzamento.clear()
        self.btn_cruz_notas.setEnabled(False)
        self.btn_cruz_ia.setEnabled(False)
        self.status_cruz.clear()
        self._indicio_selecionado = None
        self._cruzamento_selecionado = None
        for nome in ("vazio_indicios", "vazio_prioridades", "vazio_fornecedores"):
            getattr(self, nome).setVisible(True)
        self._texto_analise = ""
        self.analise.clear()
        self.relatorio = None

    def _limpar_banner(self) -> None:
        self.banner.setVisible(False)

    # --------------------------------------------------------------- fluxo
    def _agendar(self) -> None:
        if not self._tem_dados:
            return
        self._timer.start()

    def _disparar(self) -> None:
        self.analisar()

    def _filtros(self) -> dict[str, Any]:
        return {
            "ano": self.periodo.ano(),
            "mes": self.periodo.mes(),
            "fonte": self.combo_fonte.currentData(),
            "categoria": self.combo_categoria.currentData(),
            "partido": self.combo_partido.currentData(),
            "uf": self.combo_uf.currentData(),
            "fornecedor": self.campo_fornecedor.text().strip() or None,
            "valor_min": float(self.spin_valor.value()) or None,
            "severidade": self.combo_severidade.currentData(),
            "regra": self.combo_regra.currentData(),
        }

    def analisar(self) -> None:
        if not self._tem_dados:
            self._mostrar_sem_dados()
            return
        if self.worker is not None and self.worker.isRunning():
            self._pendente = True
            return

        self._limpar_banner()
        self._indicio_selecionado = None
        self._cruzamento_selecionado = None
        self._pareceres_cruzamento.clear()
        self._notas_cruzamento.clear()
        self.btn_ver_notas.setEnabled(False)
        self.btn_cruz_notas.setEnabled(False)
        self.btn_cruz_ia.setEnabled(False)
        self.detalhe_cruzamento.clear()
        self.status_cruz.clear()
        if hasattr(self, "status_indicios"):
            self.status_indicios.clear()
        self.status_label.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")
        self.status_label.setText("Analisando o recorte…")
        self.btn_analisar.setEnabled(False)
        self.worker = AuditWorker(self.repo, self._filtros(), self)
        self.worker.concluido.connect(self._ao_concluir)
        self.worker.falhou.connect(self._ao_falhar)
        self.worker.finished.connect(self._finalizar_worker)
        self.worker.start()

    def _ao_concluir(self, relatorio: dict[str, Any]) -> None:
        self.relatorio = relatorio
        self._carregado = True
        resumo = relatorio.get("resumo") or {}
        total = int(resumo.get("total_indicios") or 0)
        notas = int(resumo.get("despesas_analisadas") or 0)
        restituido = float(resumo.get("valor_analisado") or 0)
        glosado = float(resumo.get("valor_glosado") or 0)
        com_glosa = int(resumo.get("notas_com_glosa") or 0)
        informadas = int(resumo.get("notas_glosa_informada") or 0)
        notas = int(resumo.get("despesas_analisadas") or 0)
        detalhe_glosa = (
            f" · glosado {brl(glosado)} em {format_int(com_glosa)} nota(s)"
            if glosado > 0
            else ""
        )
        if notas > 0 and informadas < notas:
            detalhe_glosa += (
                f" · glosa não informada em {format_int(notas - informadas)} "
                "nota(s)"
            )
        self.status_label.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")
        self.status_label.setText(
            f"{format_int(total)} indício(s) em {format_int(notas)} nota(s) analisada(s) · "
            f"restituído {brl(restituido)}{detalhe_glosa}."
        )
        self._popular(relatorio)

    def _ao_falhar(self, mensagem: str) -> None:
        self.status_label.setStyleSheet(f"color: {theme.RED}; font-size: 11px;")
        self.status_label.setText(f"Falha na auditoria: {mensagem}")
        self.banner.setObjectName("errorBanner")
        self.banner.style().unpolish(self.banner)
        self.banner.style().polish(self.banner)
        self.banner.setText(f"Não foi possível executar a auditoria: {mensagem}")
        self.banner.setVisible(True)

    def _finalizar_worker(self) -> None:
        self.btn_analisar.setEnabled(True)
        if self.worker is not None:
            self.worker.deleteLater()
            self.worker = None
        if self._pendente:
            self._pendente = False
            self._timer.start()

    def _popular(self, relatorio: dict[str, Any]) -> None:
        resumo = relatorio.get("resumo") or {}
        sev = resumo.get("por_severidade") or {}
        total = int(resumo.get("total_indicios") or 0)
        self.card_indicios.atualizar(
            format_int(total),
            f"{format_int(sev.get('alta', 0))} altos · "
            f"{format_int(sev.get('media', 0))} médios · "
            f"{format_int(sev.get('baixa', 0))} baixos",
        )
        self.card_valor.atualizar(
            brl(resumo.get("valor_envolvido")),
            f"{format_int(resumo.get('despesas_analisadas', 0))} notas analisadas",
        )
        self.card_parlamentares.atualizar(
            format_int(resumo.get("parlamentares_sinalizados")),
            "Prioridade calculada por soma de pesos",
        )
        self.card_fornecedores.atualizar(
            format_int(resumo.get("fornecedores_compartilhados")),
            "CNPJ usado por 5+ parlamentares",
        )
        total_cnpj = int(resumo.get("fornecedores_total") or 0)
        conhecidos = int(resumo.get("fornecedores_conhecidos") or 0)
        self.card_cruzamentos.atualizar(
            format_int(resumo.get("cruzamentos")),
            (
                f"{format_int(conhecidos)} de {format_int(total_cnpj)} CNPJs "
                "enriquecidos"
                if total_cnpj
                else "Documento, dia ou cadastro do fornecedor"
            ),
        )

        indicios = list(relatorio.get("indicios") or [])
        for item in indicios:
            item["severidade_rotulo"] = item.get("severidade_rotulo") or R.ROTULO_SEVERIDADE.get(
                item.get("severidade"), "—"
            )
            ids = item.get("despesas_ids") or []
            if not ids and item.get("despesa_id"):
                ids = [item["despesa_id"]]
            item["notas_envolvidas"] = len(ids)
        self.tabela_indicios.set_rows(indicios)
        self.vazio_indicios.setVisible(not indicios)
        self.tabela_indicios.setVisible(bool(indicios))
        self.barra_indicios.setVisible(bool(indicios))
        self.status_indicios.setText(self._resumo_regras_indicios())
        self._indicio_selecionado = None
        self.btn_ver_notas.setEnabled(False)

        cruzamentos = list(relatorio.get("cruzamentos") or [])
        for item in cruzamentos:
            item["severidade_rotulo"] = item.get("severidade_rotulo") or R.ROTULO_SEVERIDADE.get(
                item.get("severidade"), "—"
            )
            item["notas_envolvidas"] = len(self._ids_de(item))
        self.tabela_cruzamentos.set_rows(cruzamentos)
        self.vazio_cruzamentos.setVisible(not cruzamentos)
        self.split_cruzamentos.setVisible(bool(cruzamentos))
        self.detalhe_cruzamento.clear()
        self._cruzamento_selecionado = None
        self.btn_cruz_notas.setEnabled(False)
        self._atualizar_botao_ia_indicio()
        if cruzamentos:
            self.detalhe_cruzamento.setPlaceholderText(
                "Selecione um cruzamento na tabela para ver os detalhes."
            )
            self.status_cruz.setText(
                f"{format_int(len(cruzamentos))} cruzamento(s) no recorte. "
                "A UF e a data de abertura do fornecedor vêm do cadastro público "
                "do CNPJ e são uma aproximação, não o local da prestação."
            )
        else:
            self.status_cruz.setText("")

        scores = {s.get("parlamentar_id"): s for s in (relatorio.get("scores_parlamentares") or [])}
        prioridades = list(relatorio.get("prioridades") or [])
        for p in prioridades:
            sc = scores.get(p.get("parlamentar_id")) or {}
            p["score_ml"] = sc.get("score")
            p["nivel_risco"] = sc.get("nivel")
            p["explicacao_risco"] = sc.get("explicacao") or []
            p["score_ml_rotulo"] = (
                f"{sc.get('score'):.0f}" if isinstance(sc.get("score"), (int, float)) else "—"
            )
        # se não houver prioridades, monta a partir dos scores
        if not prioridades and scores:
            for sc in scores.values():
                prioridades.append(
                    {
                        "posicao": sc.get("posicao", 0),
                        "parlamentar": sc.get("parlamentar"),
                        "partido_uf": "",
                        "score": 0,
                        "nivel": "Baixo",
                        "nivel_cor": "#8FA0B5",
                        "indicios": sc.get("indicios", 0),
                        "altos": 0,
                        "valor": 0,
                        "regras_resumo": "",
                        "score_ml": sc.get("score"),
                        "nivel_risco": sc.get("nivel"),
                        "explicacao_risco": sc.get("explicacao") or [],
                        "score_ml_rotulo": f"{sc.get('score'):.0f}",
                    }
                )
        self.tabela_prioridades.set_rows(prioridades)
        top = sorted(prioridades, key=lambda p: -(p.get("score_ml") or 0))[:3]
        if top:
            self.status_prioridades.setText(
                "Maiores riscos (ML): "
                + ", ".join(f"{p.get('parlamentar')} ({p.get('score_ml_rotulo')})" for p in top)
                + ". Score composto (0-100), não é acusação."
            )
        else:
            self.status_prioridades.clear()
        self.vazio_prioridades.setVisible(not prioridades)
        self.tabela_prioridades.setVisible(bool(prioridades))

        fornecedores = list(relatorio.get("fornecedores") or [])
        self.tabela_fornecedores.set_rows(fornecedores)
        self.vazio_fornecedores.setVisible(not fornecedores)
        self.tabela_fornecedores.setVisible(bool(fornecedores))

        try:
            confs = self.repo.listar_conferencias()
        except Exception:  # noqa: BLE001
            confs = []
        for c in confs:
            c["atualizado_fmt"] = (
                c.get("atualizado_em").strftime("%d/%m/%Y %H:%M")
                if hasattr(c.get("atualizado_em"), "strftime")
                else str(c.get("atualizado_em") or "—")
            )
        self.tabela_conferencias.set_rows(confs)
        self.vazio_conferencias.setVisible(not confs)
        self.tabela_conferencias.setVisible(bool(confs))

        self._restaurar_narrativa()
        self._atualizar_botao_ia()

    # ----------------------------------------------------------- narrativa
    def _restaurar_narrativa(self) -> None:
        if not self.relatorio:
            return
        self._texto_analise = R.gerar_narrativa(self.relatorio)
        self.analise.setMarkdown(self._texto_analise)
        self.status_ia.setText(
            "Análise automática local. Nenhum dado foi enviado a serviços externos."
        )
        self.status_ia.setStyleSheet(f"color: {theme.MUTED_DIM}; font-size: 11px;")

    def _atualizar_botao_ia(self) -> None:
        pronto = (
            self.config_ia.disponivel
            and self.chk_consent.isChecked()
            and self.relatorio is not None
            and (self.worker_ia is None or not self.worker_ia.isRunning())
        )
        self.btn_ia.setEnabled(bool(pronto))

    def _gerar_ia(self) -> None:
        if not self.relatorio:
            QMessageBox.information(
                self, "Auditoria", "Execute a análise do recorte antes de pedir a IA."
            )
            return
        if not self.config_ia.disponivel:
            QMessageBox.information(
                self,
                "IA não configurada",
                "Defina AI_API_KEY (ou OPENAI_API_KEY) no .env e reabra o aplicativo.",
            )
            return
        if not self.chk_consent.isChecked():
            QMessageBox.information(
                self,
                "Consentimento",
                "Marque a autorização para enviar o resumo dos indícios ao provedor.",
            )
            return
        if self.worker_ia is not None and self.worker_ia.isRunning():
            return

        self.btn_ia.setEnabled(False)
        self.btn_ia.setText("Gerando análise…")
        self.status_ia.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")
        self.status_ia.setText(
            f"Consultando {self.config_ia.descricao}. Isso pode levar alguns segundos…"
        )
        self.worker_ia = IAWorker(self.relatorio, self.config_ia, self)
        self.worker_ia.concluido.connect(self._ao_concluir_ia)
        self.worker_ia.falhou.connect(self._ao_falhar_ia)
        self.worker_ia.finished.connect(self._finalizar_ia)
        self.worker_ia.start()

    def _ao_concluir_ia(self, texto: str) -> None:
        agora = dt.datetime.now().strftime("%d/%m/%Y %H:%M")
        self._texto_analise = (
            f"> **Análise assistida por IA** · {self.config_ia.descricao} · {agora}\n"
            "> Texto gerado automaticamente. Indícios não são prova e devem ser "
            "conferidos na documentação oficial.\n\n"
            + texto
        )
        self.analise.setMarkdown(self._texto_analise)
        self.status_ia.setStyleSheet(f"color: {theme.ACCENT}; font-size: 11px;")
        self.status_ia.setText(
            "Análise de IA concluída. Confira os limites no fim do texto."
        )

    def _ao_falhar_ia(self, mensagem: str) -> None:
        self.status_ia.setStyleSheet(f"color: {theme.RED}; font-size: 11px;")
        self.status_ia.setText(f"Falha na IA: {mensagem}")
        QMessageBox.warning(self, "Análise assistida por IA", mensagem)

    def _finalizar_ia(self) -> None:
        self.btn_ia.setText("Gerar análise com IA")
        if self.worker_ia is not None:
            self.worker_ia.deleteLater()
            self.worker_ia = None
        self._atualizar_botao_ia()

    # ------------------------------------------------------------- perfil
    @staticmethod
    def _ids_de(dados: dict[str, Any]) -> list[int]:
        ids = dados.get("despesas_ids") or []
        if not ids and dados.get("despesa_id"):
            ids = [dados["despesa_id"]]
        saida: list[int] = []
        for bruto in ids:
            try:
                valor = int(bruto)
            except (TypeError, ValueError):
                continue
            if valor and valor not in saida:
                saida.append(valor)
        return saida

    def _chave_cruzamento(self, dados: dict[str, Any] | None) -> tuple[str, tuple[int, ...]]:
        if not dados:
            return ("", ())
        return (str(dados.get("regra") or ""), tuple(sorted(self._ids_de(dados))))

    def _todos_indicios(self) -> list[dict[str, Any]]:
        """Indícios e cruzamentos, sem repetir os objetos já listados."""
        relatorio = self.relatorio or {}
        vistos: set[int] = set()
        saida: list[dict[str, Any]] = []
        for item in list(relatorio.get("indicios") or []) + list(
            relatorio.get("cruzamentos") or []
        ):
            if id(item) in vistos:
                continue
            vistos.add(id(item))
            saida.append(item)
        return saida

    def _notas_do_cruzamento(self, dados: dict[str, Any]) -> list[dict[str, Any]]:
        chave = self._chave_cruzamento(dados)
        if chave in self._notas_cruzamento:
            return self._notas_cruzamento[chave]
        ids = self._ids_de(dados)
        if not ids:
            self._notas_cruzamento[chave] = []
            return []
        try:
            notas = list(self.repo.despesas_por_ids(ids))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Falha ao carregar notas do cruzamento: %s", exc)
            notas = []
        self._notas_cruzamento[chave] = notas
        return notas

    def _selecionar_cruzamento(self, dados: dict[str, Any]) -> None:
        self._cruzamento_selecionado = dados
        self.btn_cruz_notas.setEnabled(bool(self._ids_de(dados)))
        self.btn_cruz_rastrear.setEnabled(bool(self._ids_de(dados)))
        self._renderizar_cruzamento(dados)
        self._atualizar_botao_ia_indicio()

    def _abrir_notas_cruzamento(self) -> None:
        if self._cruzamento_selecionado:
            self._abrir_notas_de(self._cruzamento_selecionado)

    def _abrir_rastreio_cruzamento(self) -> None:
        dados = self._cruzamento_selecionado
        if not dados:
            return
        ids = dados.get("despesas_ids") or ([dados.get("despesa_id")] if dados.get("despesa_id") else [])
        try:
            nota = (self.repo.despesas_por_ids(list(ids)))[:1]
        except Exception:  # noqa: BLE001
            nota = []
        if not nota:
            QMessageBox.information(self, "Rastreamento", "Não foi possível carregar a nota deste cruzamento.")
            return
        self._abrir_rastreio(nota[0], self._todos_indicios())

    def _abrir_rastreio(self, nota: dict[str, Any], indicios: list[dict[str, Any]]) -> None:
        try:
            from src.ui.dialogs.rastreio import RastreioDialog
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Rastreamento", str(exc))
            return
        try:
            RastreioDialog(self.repo, nota, self, indicios=indicios).exec()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Rastreamento", str(exc))

    @staticmethod
    def _lista_md(titulo: str, itens: list[str]) -> list[str]:
        if not itens:
            return []
        linhas = [f"**{titulo}:**"]
        linhas.extend(f"- {item}" for item in itens)
        return linhas

    def _renderizar_cruzamento(self, dados: dict[str, Any]) -> None:
        info = R.REGRAS.get(str(dados.get("regra") or ""))
        titulo = dados.get("regra_titulo") or (info.titulo if info else "Cruzamento")
        severidade = dados.get("severidade_rotulo") or R.ROTULO_SEVERIDADE.get(
            dados.get("severidade"), "—"
        )
        uf_fornecedor = dados.get("fornecedor_uf") or "—"
        municipio = dados.get("fornecedor_municipio") or "—"
        abertura = dados.get("fornecedor_abertura_fmt") or "—"

        partes = [f"### {titulo}", ""]
        partes.append(
            f"**Severidade:** {severidade} · **Regra:** `{dados.get('regra') or '—'}`"
        )
        partes.append("")
        regra_id = str(dados.get("regra") or "")
        agregado = regra_id in {
            "documento_valor_divergente",
            "deslocamento_incompativel",
        }
        rotulo_parlamentar = "Parlamentar de referência" if agregado else "Parlamentar"
        rotulo_fornecedor = "Fornecedor de referência" if agregado else "Fornecedor"
        partes.append(
            f"**{rotulo_parlamentar}:** {dados.get('parlamentar') or '—'} "
            f"({dados.get('partido_uf') or '—'})"
        )
        partes.append(f"**Categoria:** {dados.get('categoria') or '—'}")
        partes.append(
            f"**{rotulo_fornecedor}:** {dados.get('fornecedor') or '—'} · "
            f"{dados.get('cnpj_fmt') or 'sem CNPJ'}"
        )
        partes.append(
            f"**Sede {'do fornecedor de referência' if agregado else 'cadastrada'}:** "
            f"{municipio}/{uf_fornecedor} · **Abertura:** {abertura}"
        )
        partes.append(
            f"**Data da nota:** {dados.get('data_fmt') or '—'} · "
            f"**Documento:** {dados.get('documento') or '—'} · "
            f"**Valor citado:** {brl(dados.get('valor'))}"
        )
        partes.append("")
        partes.append(f"**Por que foi sinalizado:** {dados.get('descricao') or '—'}")
        partes.append("")
        if dados.get("evidencia"):
            partes.append(f"**Evidência:** {dados['evidencia']}")
            partes.append("")
        if dados.get("base_legal"):
            partes.append(f"**Base legal (conferir):** {dados['base_legal']}")
            partes.append("")

        ids_cruzamento = set()
        for bruto in (dados.get("despesas_ids") or [dados.get("despesa_id")]):
            try:
                ids_cruzamento.add(int(bruto))
            except (TypeError, ValueError):
                pass
        outros_indicios = []
        for item in (self.relatorio or {}).get("indicios") or []:
            if item.get("regra") == dados.get("regra"):
                continue
            ids_item = set()
            for bruto in (item.get("despesas_ids") or [item.get("despesa_id")]):
                try:
                    ids_item.add(int(bruto))
                except (TypeError, ValueError):
                    pass
            if ids_cruzamento and ids_item & ids_cruzamento:
                outros_indicios.append(
                    f"- {item.get('regra_titulo') or item.get('regra')} "
                    f"({item.get('severidade') or '—'})"
                )
        if outros_indicios:
            partes.append("#### Outros indícios nas mesmas notas")
            partes.append("")
            partes.extend(outros_indicios)
            partes.append("")

        notas = self._notas_do_cruzamento(dados)
        partes.append(f"#### Notas envolvidas ({format_int(len(notas))})")
        partes.append("")
        if notas:
            for nota in notas:
                documento = nota.get("documento") or "—"
                fornecedor = nota.get("fornecedor") or "—"
                valor = brl(nota.get("valor_liquido") or nota.get("valor_documento"))
                partes.append(
                    f"- **{R.data_br(nota.get('data_documento'))}** · "
                    f"doc `{documento}` · {fornecedor} · **{valor}** restituídos"
                )
                glosa = nota.get("valor_glosa")
                face = nota.get("valor_documento")
                if glosa in (None, ""):
                    partes.append("  - Glosa não informada pela fonte.")
                elif float(glosa) > 0:
                    percentual = (
                        f" ({float(glosa) / float(face):.1%})"
                        if face and float(face) > 0
                        else ""
                    )
                    partes.append(
                        f"  - Valor de face {brl(face)} · glosa **{brl(glosa)}**"
                        f"{percentual} · restituído {brl(nota.get('valor_liquido'))}"
                    )
                else:
                    partes.append(
                        f"  - Valor de face {brl(face)} · sem glosa · "
                        f"restituído {brl(nota.get('valor_liquido'))}"
                    )
                partes.append(
                    f"  - {nota.get('fonte') or '—'} · "
                    f"{nota.get('categoria') or '—'} · "
                    f"{nota.get('parlamentar') or '—'} "
                    f"({nota.get('partido') or '—'}/{nota.get('uf') or '—'})"
                )
                voo_partes: list[str] = []
                if nota.get("passageiro"):
                    voo_partes.append(f"passageiro **{nota['passageiro']}**")
                if nota.get("trecho"):
                    voo_partes.append(f"trecho **{nota['trecho']}**")
                if nota.get("voo"):
                    voo_partes.append(f"voo **{nota['voo']}**")
                if nota.get("localizador"):
                    voo_partes.append(f"localizador **{nota['localizador']}**")
                if nota.get("data_voo"):
                    voo_partes.append(
                        f"data do voo **{R.data_br(nota.get('data_voo'))}**"
                    )
                if voo_partes:
                    partes.append("  - Dados do voo: " + " · ".join(voo_partes))
        elif self._ids_de(dados):
            partes.append(
                "Não foi possível carregar as notas individuais deste cruzamento."
            )
        else:
            partes.append("O indício não trouxe os IDs das notas envolvidas.")
        partes.append("")

        chave = self._chave_cruzamento(dados)
        parecer = self._pareceres_cruzamento.get(chave)
        ocupado = (
            self.worker_ia_indicio is not None
            and self.worker_ia_indicio.isRunning()
            and self.worker_ia_indicio.chave == chave
        )
        if ocupado:
            partes.append("#### Parecer da IA")
            partes.append("")
            partes.append("_Validando este indício com a IA configurada…_")
            partes.append("")
        elif parecer and parecer.get("erro"):
            partes.append("#### Parecer da IA")
            partes.append("")
            partes.append(f"**Falha ao consultar a IA:** {parecer['erro']}")
            partes.append("")
        elif parecer:
            partes.append(
                f"#### Parecer da IA · confiança "
                f"{parecer.get('confianca_rotulo') or '—'}"
            )
            partes.append("")
            partes.append(str(parecer.get("parecer") or "—"))
            partes.append("")
            partes.extend(self._lista_md("Por que", parecer.get("por_que") or []))
            if parecer.get("por_que"):
                partes.append("")
            partes.extend(self._lista_md("Verificar", parecer.get("verificar") or []))
            if parecer.get("verificar"):
                partes.append("")
            partes.extend(self._lista_md("Documentos", parecer.get("documentos") or []))
            if parecer.get("documentos"):
                partes.append("")
            partes.extend(
                self._lista_md("Base legal citada", parecer.get("base_legal") or [])
            )
            if parecer.get("base_legal"):
                partes.append("")
            if parecer.get("ressalva"):
                partes.append(f"> {parecer['ressalva']}")
                partes.append("")
            if parecer.get("modelo"):
                partes.append(f"_Modelo: {parecer['modelo']}_")
                partes.append("")

        partes.append("---")
        partes.append(
            "**Limite da análise:** indício automatizado não é prova. A base "
            "oficial informa apenas a data da nota; não há hora, local da "
            "prestação nem comprovante de deslocamento. A UF acima é a sede "
            "cadastrada do fornecedor, não o local do serviço. Confirme na "
            "documentação oficial."
        )
        self.detalhe_cruzamento.setMarkdown("\n".join(partes))

    def _atualizar_botao_ia_indicio(self) -> None:
        if not hasattr(self, "btn_cruz_ia"):
            return
        ocupado = (
            self.worker_ia_indicio is not None
            and self.worker_ia_indicio.isRunning()
        )
        pronto = (
            self.config_ia.disponivel
            and self.chk_consent_cruz.isChecked()
            and self._cruzamento_selecionado is not None
            and not ocupado
        )
        self.btn_cruz_ia.setEnabled(bool(pronto))
        if ocupado:
            return
        chave = self._chave_cruzamento(self._cruzamento_selecionado)
        self.btn_cruz_ia.setText(
            "Atualizar parecer"
            if chave in self._pareceres_cruzamento
            else "Validar com IA"
        )

    def _validar_cruzamento_ia(self) -> None:
        dados = self._cruzamento_selecionado
        if not dados:
            QMessageBox.information(
                self, "Cruzamentos", "Selecione um cruzamento na tabela primeiro."
            )
            return
        if not self.config_ia.disponivel:
            QMessageBox.information(
                self,
                "IA não configurada",
                "Defina AI_API_KEY (ou OPENAI_API_KEY) no .env e reabra o aplicativo.",
            )
            return
        if not self.chk_consent_cruz.isChecked():
            QMessageBox.information(
                self,
                "Consentimento",
                "Marque a autorização para enviar este indício ao provedor de IA.",
            )
            return
        if self.worker_ia_indicio is not None and self.worker_ia_indicio.isRunning():
            return

        chave = self._chave_cruzamento(dados)
        if chave in self._pareceres_cruzamento:
            self._renderizar_cruzamento(dados)
            self.status_cruz.setStyleSheet(
                f"color: {theme.MUTED}; font-size: 11px;"
            )
            self.status_cruz.setText(
                "Parecer já gerado para este cruzamento; exibindo o resultado em cache."
            )
            return

        self.btn_cruz_ia.setEnabled(False)
        self.btn_cruz_ia.setText("Validando…")
        self.status_cruz.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px;")
        self.status_cruz.setText(
            f"Consultando {self.config_ia.descricao}. Isso pode levar alguns segundos…"
        )
        self.worker_ia_indicio = IAIndicioWorker(
            chave, dados, self.config_ia, self
        )
        self.worker_ia_indicio.concluido.connect(self._ao_concluir_ia_indicio)
        self.worker_ia_indicio.falhou.connect(self._ao_falhar_ia_indicio)
        self.worker_ia_indicio.finished.connect(self._finalizar_ia_indicio)
        self.worker_ia_indicio.start()
        self._renderizar_cruzamento(dados)

    def _ao_concluir_ia_indicio(self, chave: object, parecer: dict[str, Any]) -> None:
        self._pareceres_cruzamento[chave] = dict(parecer or {})
        atual = (
            self._cruzamento_selecionado is not None
            and self._chave_cruzamento(self._cruzamento_selecionado) == chave
        )
        if atual:
            self._renderizar_cruzamento(self._cruzamento_selecionado)
        self._atualizar_botao_ia_indicio()
        self.status_cruz.setStyleSheet(f"color: {theme.ACCENT}; font-size: 11px;")
        self.status_cruz.setText(
            "Parecer da IA gerado. Indício não é prova; confira os documentos e "
            "os limites indicados no painel."
        )

    def _ao_falhar_ia_indicio(self, chave: object, mensagem: str) -> None:
        self._pareceres_cruzamento[chave] = {"erro": mensagem}
        atual = (
            self._cruzamento_selecionado is not None
            and self._chave_cruzamento(self._cruzamento_selecionado) == chave
        )
        if atual:
            self._renderizar_cruzamento(self._cruzamento_selecionado)
        self.status_cruz.setStyleSheet(f"color: {theme.RED}; font-size: 11px;")
        self.status_cruz.setText(f"Falha na validação por IA: {mensagem}")

    def _finalizar_ia_indicio(self) -> None:
        if self.worker_ia_indicio is not None:
            self.worker_ia_indicio.deleteLater()
            self.worker_ia_indicio = None
        self.btn_cruz_ia.setText("Validar com IA")
        self._atualizar_botao_ia_indicio()

    def _selecionar_indicio(self, dados: dict[str, Any]) -> None:
        self._indicio_selecionado = dados
        self.btn_ver_notas.setEnabled(bool(dados.get("parlamentar_id")))
        self.btn_rastrear_indicio.setEnabled(bool(dados.get("parlamentar_id")))
        self.btn_rede_indicio.setEnabled(bool(dados.get("parlamentar_id")))
        self._atualizar_rodape_indicios(dados)

    def _abrir_notas_indicio(self) -> None:
        if self._indicio_selecionado:
            self._abrir_notas_de(self._indicio_selecionado)

    def _atualizar_rodape_indicios(self, dados: dict[str, Any] | None) -> None:
        if not dados:
            self.status_indicios.setText(self._resumo_regras_indicios())
            return
        titulo = dados.get("regra_titulo") or dados.get("regra") or "Indício"
        severidade = dados.get("severidade_rotulo") or dados.get("severidade") or ""
        ids = set()
        for bruto in (dados.get("despesas_ids") or [dados.get("despesa_id")]):
            try:
                ids.add(int(bruto))
            except (TypeError, ValueError):
                pass
        outros: list[str] = []
        for item in (self.relatorio or {}).get("indicios") or []:
            if item.get("regra") == dados.get("regra"):
                continue
            ids_item = set()
            for bruto in (item.get("despesas_ids") or [item.get("despesa_id")]):
                try:
                    ids_item.add(int(bruto))
                except (TypeError, ValueError):
                    pass
            if ids and ids_item & ids:
                outros.append(item.get("regra_titulo") or item.get("regra") or "")
        texto = f"Selecionado: {titulo} ({severidade})."
        if outros:
            texto += " Outras regras nas mesmas notas: " + ", ".join(dict.fromkeys(outros)) + "."
        texto += "  " + self._resumo_regras_indicios()
        self.status_indicios.setText(texto)

    def _resumo_regras_indicios(self) -> str:
        resumo = (self.relatorio or {}).get("resumo") or {}
        por_regra = resumo.get("por_regra") or []
        partes = [f"{r['regra_titulo']} ({r['total']})" for r in por_regra[:6]]
        if not partes:
            return ""
        return "Regras acionadas no recorte: " + ", ".join(partes) + "."

    def _abrir_rastreio_indicio(self) -> None:
        dados = self._indicio_selecionado
        if not dados:
            return
        ids = dados.get("despesas_ids") or ([dados.get("despesa_id")] if dados.get("despesa_id") else [])
        try:
            nota = (self.repo.despesas_por_ids(list(ids)))[:1]
        except Exception:  # noqa: BLE001
            nota = []
        if not nota:
            QMessageBox.information(self, "Rastreamento", "Não foi possível carregar a nota deste indício.")
            return
        self._abrir_rastreio(nota[0], self._todos_indicios())

    def _editar_conferencia_selecionada(self) -> None:
        selecionada = None
        try:
            selecionada = self.tabela_conferencias.selecionada
        except Exception:  # noqa: BLE001
            selecionada = None
        if not selecionada:
            rows = self.tabela_conferencias.rows or []
            selecionada = rows[0] if rows else None
        if selecionada:
            self._editar_conferencia(selecionada)

    def _editar_conferencia(self, dados: dict[str, Any]) -> None:
        try:
            from src.ui.dialogs.conferencia import ConferenciaDialog
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Conferência", str(exc))
            return
        dialogo = ConferenciaDialog(
            self.repo,
            parlamentar_id=dados.get("parlamentar_id"),
            regra=dados.get("regra") or "manual",
            despesas_ids=dados.get("despesas_ids"),
            status_atual=dados.get("status") or "em_analise",
            justificativa_atual=dados.get("justificativa") or "",
            responsavel_atual=dados.get("responsavel") or "",
            parent=self,
        )
        if dialogo.exec():
            self._recarregar_conferencias()

    def _nova_conferencia(self) -> None:
        try:
            from src.ui.dialogs.conferencia import ConferenciaDialog
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Conferência", str(exc))
            return
        dialogo = ConferenciaDialog(
            self.repo,
            parlamentar_id=None,
            regra="manual",
            despesas_ids=None,
            parent=self,
        )
        if dialogo.exec():
            self._recarregar_conferencias()

    def _recarregar_conferencias(self) -> None:
        try:
            confs = self.repo.listar_conferencias()
        except Exception:  # noqa: BLE001
            confs = []
        for c in confs:
            c["atualizado_fmt"] = (
                c.get("atualizado_em").strftime("%d/%m/%Y %H:%M")
                if hasattr(c.get("atualizado_em"), "strftime")
                else str(c.get("atualizado_em") or "—")
            )
        self.tabela_conferencias.set_rows(confs)
        self.vazio_conferencias.setVisible(not confs)
        self.tabela_conferencias.setVisible(bool(confs))

    def _abrir_rede_indicio(self) -> None:
        dados = self._indicio_selecionado
        if not dados:
            return
        ids = dados.get("despesas_ids") or ([dados.get("despesa_id")] if dados.get("despesa_id") else [])
        try:
            despesas = self.repo.despesas_por_ids(list(ids))
        except Exception:  # noqa: BLE001
            despesas = []
        if not despesas:
            QMessageBox.information(self, "Rede de vínculos", "Não foi possível carregar as notas deste indício.")
            return
        try:
            from src.audit.grafo import construir_grafo, exportar_html
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Rede de vínculos", str(exc))
            return
        cnpjs = list({str(d.get("cnpj_cpf_fornecedor") or d.get("cnpj") or "") for d in despesas})
        cnpjs = [c for c in cnpjs if c]
        cache = {}
        try:
            cache = self.repo.fornecedores_mapa(cnpjs)
        except Exception:  # noqa: BLE001
            cache = {}
        nos, arestas = construir_grafo(despesas, cache)
        if not nos:
            QMessageBox.information(self, "Rede de vínculos", "Não foi possível montar o grafo.")
            return
        import tempfile
        from pathlib import Path

        caminho = Path(tempfile.gettempdir()) / f"rede_vinculos_indicio.html"
        try:
            exportar_html(caminho, nos, arestas, titulo="Rede de vínculos — indício")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Rede de vínculos", str(exc))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(caminho)))

    def _abrir_notas_de(self, dados: dict[str, Any]) -> None:
        try:
            parlamentar_id = int(dados.get("parlamentar_id"))
        except (TypeError, ValueError):
            return
        if not parlamentar_id:
            return
        despesa_id = dados.get("despesa_id")
        if not despesa_id:
            ids = dados.get("despesas_ids") or []
            despesa_id = ids[0] if ids else None
        self.abrir_perfil_indicio.emit(
            parlamentar_id,
            self._todos_indicios(),
            despesa_id,
            self.periodo.ano(),
            self.periodo.mes(),
        )

    def _abrir_parlamentar(self, dados: dict[str, Any]) -> None:
        try:
            parlamentar_id = int(dados.get("parlamentar_id"))
        except (TypeError, ValueError):
            return
        if parlamentar_id:
            self.abrir_perfil_indicio.emit(
                parlamentar_id,
                self._todos_indicios(),
                None,
                self.periodo.ano(),
                self.periodo.mes(),
            )

    # ------------------------------------------------------------ exportar
    def _colunas_exportacao(self, indice: int) -> tuple[list[tuple[str, str]], list[dict[str, Any]]]:
        if indice == 0:
            colunas = [
                ("severidade_rotulo", "Severidade"),
                ("regra_titulo", "Regra"),
                ("parlamentar", "Parlamentar"),
                ("partido_uf", "Partido/UF"),
                ("categoria", "Categoria"),
                ("fornecedor", "Fornecedor"),
                ("cnpj_fmt", "CNPJ/CPF"),
                ("data_fmt", "Data"),
                ("valor_documento", "Valor de face (R$)"),
                ("valor_glosa", "Glosa (R$)"),
                ("valor_restituido", "Valor restituído (R$)"),
                ("percentual_glosa", "Glosa (%)"),
                ("valor", "Valor citado"),
                ("notas_envolvidas", "Notas envolvidas"),
                ("evidencia", "Evidência"),
                ("descricao", "Descrição"),
            ]
            return colunas, list((self.relatorio or {}).get("indicios") or [])
        if indice == 1:
            colunas = [
                ("severidade_rotulo", "Severidade"),
                ("regra_titulo", "Cruzamento"),
                ("parlamentar", "Parlamentar"),
                ("partido_uf", "Partido/UF"),
                ("categoria", "Categoria"),
                ("fornecedor", "Fornecedor"),
                ("cnpj_fmt", "CNPJ/CPF"),
                ("fornecedor_uf", "UF do fornecedor"),
                ("fornecedor_municipio", "Município do fornecedor"),
                ("fornecedor_abertura_fmt", "Abertura do fornecedor"),
                ("data_fmt", "Data"),
                ("documento", "Documento"),
                ("valor_documento", "Valor de face (R$)"),
                ("valor_glosa", "Glosa (R$)"),
                ("valor_restituido", "Valor restituído (R$)"),
                ("percentual_glosa", "Glosa (%)"),
                ("valor", "Valor citado"),
                ("notas_envolvidas", "Notas envolvidas"),
                ("evidencia", "Evidência"),
                ("descricao", "Descrição"),
                ("base_legal", "Base legal (conferir)"),
            ]
            return colunas, list((self.relatorio or {}).get("cruzamentos") or [])
        if indice == 2:
            colunas = [
                ("score", "Score"),
                ("nivel", "Nível"),
                ("parlamentar", "Parlamentar"),
                ("partido_uf", "Partido/UF"),
                ("indicios", "Indícios"),
                ("altos", "Altos"),
                ("medios", "Médios"),
                ("baixos", "Baixos"),
                ("valor", "Valor citado"),
                ("regras_todas", "Regras"),
            ]
            return colunas, list((self.relatorio or {}).get("prioridades") or [])
        colunas = [
            ("fornecedor", "Fornecedor"),
            ("cnpj_fmt", "CNPJ/CPF"),
            ("parlamentares", "Parlamentares"),
            ("notas", "Notas"),
            ("total", "Total"),
            ("fontes", "Fontes"),
            ("nomes", "Quem usou"),
        ]
        return colunas, list((self.relatorio or {}).get("fornecedores") or [])

    def exportar(self) -> None:
        if not self.relatorio:
            QMessageBox.information(
                self, "Exportar", "Execute a análise do recorte antes de exportar."
            )
            return
        indice = self.tabs.currentIndex()
        data = dt.date.today().strftime("%Y-%m-%d")

        if indice == 4:
            caminho, _ = QFileDialog.getSaveFileName(
                self,
                "Exportar análise",
                f"auditoria_analise_{data}.md",
                "Markdown (*.md);;Texto (*.txt)",
            )
            if not caminho:
                return
            destino = Path(caminho)
            if not destino.suffix:
                destino = destino.with_suffix(".md")
            destino.write_text(self._texto_analise or "", encoding="utf-8")
            QMessageBox.information(
                self, "Exportar", f"Análise gravada em:\n{destino}"
            )
            return

        colunas, linhas = self._colunas_exportacao(indice)
        nomes = {
            0: "indicios",
            1: "cruzamentos",
            2: "prioridades",
            3: "fornecedores",
        }
        rotulos = {
            0: "Indícios",
            1: "Cruzamentos",
            2: "Prioridades",
            3: "Fornecedores compartilhados",
        }
        caminho, filtro = QFileDialog.getSaveFileName(
            self,
            "Exportar auditoria",
            f"auditoria_{nomes.get(indice, 'dados')}_{data}.csv",
            "CSV (*.csv);;Excel (*.xlsx)",
        )
        if not caminho:
            return
        destino = Path(caminho)
        if not destino.suffix:
            destino = destino.with_suffix(".xlsx" if "Excel" in filtro else ".csv")
        try:
            exportar(
                destino,
                colunas,
                linhas,
                titulo=f"Auditoria - {rotulos.get(indice, 'Resultados')}",
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Falha ao exportar auditoria")
            QMessageBox.critical(self, "Exportar", f"Não foi possível exportar: {exc}")
            return
        QMessageBox.information(self, "Exportar", f"Arquivo gravado em:\n{destino}")

    # -------------------------------------------------------------- páginas
    def _abrir_metodologia(self) -> None:
        MetodologiaDialog(self).exec()

    def ao_exibir(self) -> None:
        self.recarregar_opcoes()
        if not self._tem_dados:
            return
        if not self._carregado:
            self.analisar()

    def recarregar(self) -> None:
        self._carregado = False
        self.recarregar_opcoes()
        if self.isVisible():
            self.ao_exibir()

    def atualizar_repo(self, repo) -> None:
        self.repo = repo
        self.recarregar()

    def encerrar(self) -> None:
        for worker in (self.worker, self.worker_ia, self.worker_ia_indicio):
            if worker is None or not worker.isRunning():
                continue
            worker.requestInterruption()
            if not worker.wait(5000):
                # Último recurso no fechamento: evita destruir uma QThread ativa.
                worker.terminate()
                worker.wait(1500)
